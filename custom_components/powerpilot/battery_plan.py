"""Battery planner runtime (shadow mode: it plans, it never commands).

Feeds the pure planner (``planner.py``) from Home Assistant: the battery's
level, the total prices, an estimate of what the house uses and, when mapped,
the solar forecast (one or more sensors, summed). House use is estimated
per clock hour (``load_profile.py``). It also records what the battery really did each hour,
so the dashboard can show the plan against the outcome.

Planned EV charging (v0.10.0, from an EV charger's charge plan) is an extra
load per hour. The chargers' measured power is taken out of the house use
the profile learns, so the car is not counted twice. By default the battery
does not cover the car (setting ``covers_ev``).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
import logging
import math

from homeassistant.const import SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET
from homeassistant.core import HomeAssistant
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from .const import (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_MAX_CYCLES,
    CONF_BATTERY_MIN_SOC,
    CONF_BATTERY_MIN_SPREAD,
    CONF_BATTERY_RESERVE_SOC,
    CONF_BATTERY_WEAR_COST,
    CONF_SOLAR_FORECAST_TODAY,
    CONF_SOLAR_FORECAST_TOMORROW,
    DEFAULT_BATTERY_MIN_SOC,
    DEFAULT_HOUSE_LOAD_KW,
    LOAD_AVERAGE_WEIGHT,
    PLAN_HISTORY_HOURS,
    DEFAULT_DEVICE_MODE,
    DEVICE_MODE_SHADOW,
    DEVICE_MODES_OFFERED,
    PLAN_INTERVAL_SECONDS,
    PLANNER_SETTING_KEYS,
    battery_powers,
    entity_list,
)
from .heat_pump import _number, energy_to_kwh
from .heat_pump_eco import cover_share
from .energy_meters import PARTS as METER_PARTS, choose, power_parts
from .house import HouseSnapshot
from .battery_cost import (
    battery_from_stored,
    clean_cost,
    cost_after,
    hour_value,
    seed_from_days,
    soc_energy,
)
from .hour_lock import (
    HourLock,
    as_locked,
    cover_first_hour,
    current_lock,
    fits_no_step,
    keep_locked,
    needs_held_plan,
)
from .history_wipe import wipe_days, wipe_timed
from .quarter_outcome import (
    QuarterMeter,
    history_fields,
    learning_parts,
    quarter_charge,
    quarter_saving,
)
from .inverter_learning import HourFacts, InverterLearning, lesson, stored_value, summarize
from .load_profile import LoadProfile
from .weather import temps_ahead
from .planner import (
    ACTION_DISCHARGE,
    DEFAULT_MAIN_MODE,
    MAIN_MODE_MANUAL,
    MAIN_MODES,
    REASON_INVERTER,
    STRATEGIES,
    STRATEGY_INVERTER,
    battery_mode,
    no_plan_reason,
    BatterySpec,
    PlanHour,
    battery_to_house,
    classify_actual,
    clean_hour_plan,
    distribute_solar,
    BASIS_KEYS,
    hour_start_plan,
    idle_cost,
    plan_battery,
    plan_cost,
    plan_saving,
    quarter_action,
    remaining_hour,
    surplus_export,
    shown_levels,
)
from .price import price_level
from .savings import (
    actual_saving,
    add_hour,
    charge_split,
    clean_days,
    correct_actual,
    correct_stored,
    planned_saving,
)

_LOGGER = logging.getLogger(__name__)

REASON_READ_MODE = "read_mode"
REASON_NO_SOC = "no_soc"
REASON_NO_PRICES = "no_prices"

# A gap between two readings longer than this counts only this long.
_MAX_SAMPLE_SECONDS = 300.0


@dataclass
class PlanSnapshot:
    """What the plan sensor publishes."""

    action: str | None = None
    reason: str | None = None
    hours: list[dict] = field(default_factory=list)    # from the current hour
    history: list[dict] = field(default_factory=list)  # past hours
    # The plan's decision for the hour now as it stood when the hour began
    # (v0.39.0), kept over a restart.
    hour_plan: dict | None = None
    load_kw: float = DEFAULT_HOUSE_LOAD_KW      # estimate for the current hour
    load_average_kw: float = DEFAULT_HOUSE_LOAD_KW
    load_profile: dict = field(default_factory=dict)
    saving: float | None = None
    solar_kwh: float | None = None   # forecast left in the plan's hours
    discharged_today_kwh: float | None = None  # measured, out of the battery
    ev_kwh: float | None = None      # planned EV charging in the plan's hours
    days: list[dict] = field(default_factory=list)  # plan against outcome per day
    updated: datetime | None = None
    # Outdoor temperature now and how much more the house uses per degree
    # colder (v0.14.0).
    outdoor_c: float | None = None
    load_slope_kw_per_c: float = 0.0
    # The inverter's own AI (v0.70.0): the hours are PowerPilot's suggestion
    # with the active profile's strategy, shown in the price chart; the
    # decision now is only ``suggestion_action``, so no plan notice follows it.
    suggestion: bool = False
    suggestion_action: str | None = None


@dataclass
class _HourAverage:
    """Time-weighted averages of one hour's readings."""

    start: datetime
    seconds: float = 0.0
    battery: float = 0.0
    grid: float = 0.0
    house: float = 0.0
    ev: float = 0.0
    battery_s: float = 0.0
    grid_s: float = 0.0
    house_s: float = 0.0
    ev_s: float = 0.0
    temp: float = 0.0
    temp_s: float = 0.0
    # The hour's buy and sell price as seen while it ran (v0.49.0): the
    # price read at midnight only holds the new day, so the hour 23-24 used
    # to close without its price.
    price: float | None = None
    sell: float | None = None
    # The battery level at the hour's first reading (v0.49.0).
    soc_start: float | None = None
    # Energy meters (v0.52.0): kWh per part this hour (energy_meters.PARTS),
    # and the power per part (W·s) they replace.
    meter: dict = field(default_factory=dict)
    part_ws: dict = field(default_factory=dict)
    # The same per quarter, charging and discharging each on its own
    # (v0.71.0, ``quarter_outcome.py``).
    quarters: QuarterMeter | None = None
    # Each quarter's buy and sell price as seen while it ran.
    qbuy: list = field(default_factory=lambda: [None] * 4)
    qsell: list = field(default_factory=lambda: [None] * 4)

    def __post_init__(self) -> None:
        if self.quarters is None:
            self.quarters = QuarterMeter(self.start)

    def add(
        self,
        house: HouseSnapshot,
        seconds: float,
        ev_w: float | None = None,
        temp_c: float | None = None,
        at: datetime | None = None,
    ) -> None:
        self.seconds += seconds
        if self.soc_start is None and house.battery_soc is not None:
            self.soc_start = float(house.battery_soc)
        if temp_c is not None:
            self.temp += temp_c * seconds
            self.temp_s += seconds
        if ev_w is not None:
            self.ev += ev_w * seconds
            self.ev_s += seconds
        parts = power_parts(
            {
                "solar": house.solar_w,
                "battery": house.battery_w,
                "import": None if house.grid_w is None else max(0.0, house.grid_w),
                "export": None if house.grid_w is None else max(0.0, -house.grid_w),
            }
        )
        for part, w in parts.items():
            if w is not None:
                self.part_ws[part] = self.part_ws.get(part, 0.0) + w * seconds
        if at is not None:
            self.quarters.add_power(at, seconds, parts, house.battery_soc)
        if house.battery_w is not None:
            self.battery += house.battery_w * seconds
            self.battery_s += seconds
        if house.grid_w is not None:
            self.grid += house.grid_w * seconds
            self.grid_s += seconds
        if house.house_w is not None:
            self.house += house.house_w * seconds
            self.house_s += seconds

    @staticmethod
    def _avg(total: float, seconds: float) -> float | None:
        return total / seconds if seconds > 0 else None

    @property
    def battery_w(self) -> float | None:
        return self._avg(self.battery, self.battery_s)

    @property
    def grid_w(self) -> float | None:
        return self._avg(self.grid, self.grid_s)

    def add_kwh(self, meter_kwh: dict | None, at: datetime | None = None) -> None:
        """Energy meters' increases (kWh per part, v0.52.0)."""
        if at is not None:
            self.quarters.add_kwh(at, meter_kwh)
        for part, kwh in (meter_kwh or {}).items():
            if part in METER_PARTS and isinstance(kwh, (int, float)) and not isinstance(kwh, bool):
                self.meter[part] = self.meter.get(part, 0.0) + max(0.0, float(kwh))

    def metered(self) -> dict | None:
        """The hour's energy with the meters winning (``energy_meters.choose``),
        None without any meter or time."""
        if not self.meter or self.seconds <= 0:
            return None
        power = {k: v / 3_600_000 for k, v in self.part_ws.items()}
        return choose(power, self.meter)

    def metered_w(self, key: str) -> float | None:
        """A metered amount as the hour's mean power (W)."""
        energy = self.metered()
        if energy is None or energy.get(key) is None:
            return None
        return energy[key] * 3_600_000 / self.seconds

    @property
    def house_w(self) -> float | None:
        return self._avg(self.house, self.house_s)

    @property
    def temp_c(self) -> float | None:
        return self._avg(self.temp, self.temp_s)

    @property
    def base_w(self) -> float | None:
        """The house without the planned EV chargers (what the profile learns)."""
        house = self.metered_w("house")
        if house is None:
            house = self.house_w
        ev = self._avg(self.ev, self.ev_s)
        if house is None or ev is None:
            return house
        return max(0.0, house - ev)


class BatteryPlanner:
    """Shadow planner for the home battery."""

    def __init__(self, hass: HomeAssistant, config: dict) -> None:
        self.hass = hass
        self.config = config
        charge_kw, discharge_kw = battery_powers(config)
        # The settings start from the config entry (v0.3.0-v0.5.0 kept them
        # there); the number entities set them from then on.
        self.spec = BatterySpec(
            capacity_kwh=float(config.get(CONF_BATTERY_CAPACITY) or 0),
            max_kw=max(charge_kw, discharge_kw),
            max_charge_kw=charge_kw,
            max_discharge_kw=discharge_kw,
            min_soc=float(
                config.get(CONF_BATTERY_MIN_SOC)
                if config.get(CONF_BATTERY_MIN_SOC) is not None
                else DEFAULT_BATTERY_MIN_SOC
            ),
            max_cycles=max(0.0, float(config.get(CONF_BATTERY_MAX_CYCLES) or 0)),
            min_spread=max(0.0, float(config.get(CONF_BATTERY_MIN_SPREAD) or 0)),
        )
        self.snapshot = PlanSnapshot()
        self.load = LoadProfile(
            average_kw=DEFAULT_HOUSE_LOAD_KW, min_weight=LOAD_AVERAGE_WEIGHT
        )
        self._history: list[dict] = []
        self._hour: _HourAverage | None = None
        self._last_sample: datetime | None = None
        self._planned_now: str | None = None
        self._planned_reason: str | None = None
        self._planned_soc: float | None = None
        self._planned_saving: float | None = None
        # The decision for the hour now when it began (v0.39.0).
        self._hour_plan: dict | None = None
        self._days: list[dict] = []
        # Read until the mode entity says otherwise (shadow plans).
        self.mode = DEFAULT_DEVICE_MODE
        self.main_mode = DEFAULT_MAIN_MODE  # v0.44.0
        self._last_plan: datetime | None = None
        self._price_key: int | None = None
        self._ev_kwh: dict[datetime, float] = {}
        self._sell: dict[datetime, float] = {}
        # Quarter-hour buy and sell prices (v0.65.0), empty with hourly ones.
        self._quarters: dict[datetime, float] = {}
        self._sell_quarters: dict[datetime, float] = {}
        # kWh less house use per hour from heat pump Eco (v0.38.0).
        self._eco_cut: dict[datetime, float] = {}
        self._outdoor_c: float | None = None
        self._temp_forecast: dict[datetime, float] = {}
        # The solar forecast per hour (v0.85.0): the hub's, corrected by
        # what it learnt; None = the forecast as it stands.
        self.solar_source = None
        # The hour's locked decision (v0.56.0, ``hour_lock.py``); after a
        # restart it starts from the kept hour-start plan.
        self._lock: HourLock | None = None
        self._seed_lock = False
        # The average cost per kWh of the energy in the battery (v0.58.0).
        self._cost_avg: float | None = None
        # The inverter's own AI (v0.69.0): the user's profiles and what was
        # learnt from each (``inverter_learning.py``, kept in the history
        # store by the hub).
        self.learning = InverterLearning()

    @property
    def covers_ev(self) -> bool:
        return self.spec.covers_ev

    def set_covers_ev(self, value: bool) -> bool:
        """May the battery cover planned EV charging; True when it changed."""
        value = bool(value)
        if self.spec.covers_ev == value:
            return False
        self.spec = replace(self.spec, covers_ev=value)
        self._last_plan = None
        return True

    def setting(self, key: str) -> float:
        """The current value of a planner setting (see PLANNER_SETTING_KEYS)."""
        return {
            CONF_BATTERY_MIN_SOC: self.spec.min_soc,
            CONF_BATTERY_MAX_CYCLES: self.spec.max_cycles,
            CONF_BATTERY_MIN_SPREAD: self.spec.min_spread,
            CONF_BATTERY_RESERVE_SOC: self.spec.reserve_soc,
            CONF_BATTERY_WEAR_COST: self.spec.wear_cost,
        }[key]

    def set_setting(self, key: str, value: float) -> bool:
        """Change a planner setting; True when it changed (plan again)."""
        if key not in PLANNER_SETTING_KEYS:
            return False
        value = max(0.0, float(value))
        field_name = {
            CONF_BATTERY_MIN_SOC: "min_soc",
            CONF_BATTERY_MAX_CYCLES: "max_cycles",
            CONF_BATTERY_MIN_SPREAD: "min_spread",
            CONF_BATTERY_RESERVE_SOC: "reserve_soc",
            CONF_BATTERY_WEAR_COST: "wear_cost",
        }[key]
        if getattr(self.spec, field_name) == value:
            return False
        self.spec = replace(self.spec, **{field_name: value})
        self._last_plan = None  # plan again on the next update
        return True

    @property
    def strategy(self) -> str:
        return self.spec.strategy

    def set_strategy(self, strategy: str) -> bool:
        """Self-use First / Balanced Energy / Profit Max (v0.43.0); True when
        it changed (plan again). Only the plan changes: the battery is never
        controlled."""
        if strategy not in STRATEGIES or strategy == self.spec.strategy:
            return False
        self.spec = replace(self.spec, strategy=strategy)
        if strategy == STRATEGY_INVERTER:
            self.learning.ensure_default()
        self._last_plan = None
        return True

    @property
    def effective_mode(self) -> str:
        """Always Read with the inverter's own AI (v0.69.0; Shadow since
        v0.44.0)."""
        return battery_mode(self.mode, self.spec.strategy)

    @property
    def learns(self) -> bool:
        """The inverter's own AI runs the battery and PowerPilot learns from
        it in the background (v0.69.0); not in Manual."""
        return self.spec.strategy == STRATEGY_INVERTER and self.main_mode != MAIN_MODE_MANUAL

    @property
    def plan_spec(self) -> BatterySpec:
        """The battery as planned: with the inverter's own AI, with the
        strategy of the user's active inverter profile (v0.69.0)."""
        if self.spec.strategy != STRATEGY_INVERTER:
            return self.spec
        profile = self.learning.active_profile
        return replace(self.spec, strategy=profile["strategy"] if profile else "profit")

    def learning_summary(self, today: str | None = None) -> dict | None:
        """What was learnt from the inverter's AI (v0.69.0), None when there
        is no profile."""
        if not self.learning.profiles:
            return None
        return summarize(self.learning, self.plan_spec, self.learns, today)

    def changed_learning(self) -> None:
        """A profile was added, changed, removed or picked: plan again."""
        self._last_plan = None

    def set_main_mode(self, main_mode: str) -> bool:
        """PowerPilot AI / Manual (v0.44.0); True when it changed. The
        strategy is kept, so it is back when AI is picked again."""
        if main_mode not in MAIN_MODES or main_mode == self.main_mode:
            return False
        self.main_mode = main_mode
        self._last_plan = None
        return True

    def set_mode(self, mode: str) -> bool:
        """Read or shadow; True when it changed (plan again)."""
        if mode not in DEVICE_MODES_OFFERED or mode == self.mode:
            return False
        self.mode = mode
        self._last_plan = None
        return True

    @property
    def cost_avg(self) -> float | None:
        """The average cost per kWh of the energy in the battery (v0.58.0)."""
        return self._cost_avg

    def dump(self) -> dict:
        """What the planner has learnt, for PowerPilot's history file
        (v0.86.0; was only in the plan sensor's restored attributes)."""
        return {
            "load_profile": self.load.as_dict(),
            "history": list(self._history),
            "days": list(self._days),
            "hour_plan": self._hour_plan,
            "battery_cost_per_kwh": (
                None if self._cost_avg is None else round(self._cost_avg, 4)
            ),
        }

    def restore_dump(self, data) -> bool:
        """Back from ``dump``; False when there is nothing usable."""
        if not isinstance(data, dict) or not isinstance(data.get("load_profile"), dict):
            return False
        self.restore(
            None, data.get("history"), data.get("load_profile"), data.get("days"),
            data.get("hour_plan"), data.get("battery_cost_per_kwh"),
        )
        return True

    def restore(
        self, load_kw, history, load_profile=None, days=None, hour_plan=None,
        battery_cost=None,
    ) -> None:
        """Values the plan sensor kept over a restart.

        ``load_kw`` is the single average kept before v0.4.0; it seeds the
        shared average when no profile was kept.
        """
        if isinstance(load_profile, dict):
            self.load = LoadProfile.from_dict(
                load_profile, DEFAULT_HOUSE_LOAD_KW, LOAD_AVERAGE_WEIGHT
            )
        elif isinstance(load_kw, (int, float)) and load_kw > 0:
            self.load.average_kw = float(load_kw)
        if days is not None:
            self._days = clean_days(days)
            self.snapshot.days = list(self._days)
        # Kept over the restart, else from the latest day's charging price
        # (an update from a version without it).
        self._cost_avg = clean_cost(battery_cost)
        if self._cost_avg is None:
            self._cost_avg = seed_from_days(self._days)
        self.snapshot.load_average_kw = round(self.load.average_kw, 2)
        self.snapshot.load_profile = self.load.as_dict()
        if isinstance(history, list):
            self._history = [h for h in history if isinstance(h, dict) and "start" in h]
            self.snapshot.history = list(self._history)
        # A restart in the middle of an hour keeps judging it against the
        # decision from when it began (v0.39.0).
        self._hour_plan = clean_hour_plan(hour_plan)
        self.snapshot.hour_plan = self._hour_plan
        self._seed_lock = True
        self._last_plan = None

    def update(
        self,
        now: datetime,
        house: HouseSnapshot | None,
        prices: dict[datetime, float],
        current_hour: datetime,
        ev_kwh: dict[datetime, float] | None = None,
        ev_w: float | None = None,
        outdoor_c: float | None = None,
        temp_forecast: dict[datetime, float] | None = None,
        eco_cut: dict[datetime, float] | None = None,
        sell: dict[datetime, float] | None = None,
        meter_kwh: dict | None = None,
        quarters: dict[datetime, float] | None = None,
        sell_quarters: dict[datetime, float] | None = None,
    ) -> None:
        """Record the reading; plan again on a new hour, new prices, a new
        charge plan, new heat pump Eco hours or a timer. ``sell`` (v0.40.0):
        what a sold kWh earns per hour. ``quarters`` / ``sell_quarters``
        (v0.65.0): the same per quarter hour, where the price source has
        them."""
        self._sell = dict(sell or {})
        self._quarters = dict(quarters or {})
        self._sell_quarters = dict(sell_quarters or {})
        self._ev_kwh = dict(ev_kwh or {})
        self._eco_cut = dict(eco_cut or {})
        self._outdoor_c = outdoor_c
        self._temp_forecast = dict(temp_forecast or {})
        new_hour = self._sample(now, house, current_hour, prices, ev_w)
        if self._hour is not None and meter_kwh:
            self._hour.add_kwh(meter_kwh, now)
        price_key = hash(
            (
                tuple(sorted(prices.items())),
                tuple(sorted(self._sell.items())),
                tuple(sorted(self._ev_kwh.items())),
                tuple(sorted(self._eco_cut.items())),
                tuple(sorted(self._quarters.items())),
                tuple(sorted(self._sell_quarters.items())),
            )
        )
        due = (
            new_hour
            or price_key != self._price_key
            or self._last_plan is None
            or (now - self._last_plan).total_seconds() >= PLAN_INTERVAL_SECONDS
        )
        if not due:
            return
        self._price_key = price_key
        self._last_plan = now
        self._plan(now, house, prices, current_hour)

    # ---------- the hour's outcome ----------

    def _sample(
        self,
        now: datetime,
        house: HouseSnapshot | None,
        current_hour: datetime,
        prices: dict[datetime, float],
        ev_w: float | None = None,
    ) -> bool:
        new_hour = False
        if self._hour is None:
            self._hour = _HourAverage(current_hour)
        elif self._hour.start != current_hour:
            self._close_hour(self._hour, house, prices)
            self._hour = _HourAverage(current_hour)
            self._last_sample = None
            new_hour = True
        price = prices.get(current_hour)
        if price is not None:
            self._hour.price = price
        sell = self._sell.get(current_hour)
        if sell is not None:
            self._hour.sell = sell
        for k in range(4):
            at = current_hour + timedelta(minutes=15 * k)
            if self._quarters.get(at) is not None:
                self._hour.qbuy[k] = self._quarters[at]
            if self._sell_quarters.get(at) is not None:
                self._hour.qsell[k] = self._sell_quarters[at]
        if house is not None:
            seconds = 0.0
            if self._last_sample is not None:
                seconds = min(
                    _MAX_SAMPLE_SECONDS, (now - self._last_sample).total_seconds()
                )
            # The first reading of an hour counts as one second.
            self._hour.add(house, max(1.0, seconds), ev_w, self._outdoor_c, now)
        self._last_sample = now
        return new_hour

    def _close_hour(
        self,
        hour: _HourAverage,
        house: HouseSnapshot | None,
        prices: dict[datetime, float],
    ) -> None:
        if hour.base_w is not None and hour.seconds >= 600:
            self.load.add(
                _clock_hour(hour.start), max(0.0, hour.base_w / 1000), hour.temp_c
            )
        # The energy meters win over the power where set (v0.52.0).
        energy = hour.metered()
        battery_w, grid_w = hour.battery_w, hour.grid_w
        if energy is not None:
            if energy["battery"] is not None and (
                "charge" in energy["metered"] or "discharge" in energy["metered"]
            ):
                battery_w = energy["battery"] * 3_600_000 / hour.seconds
            if "import" in energy["metered"] or "export" in energy["metered"]:
                net = (energy["import"] or 0.0) - (energy["export"] or 0.0)
                grid_w = net * 3_600_000 / hour.seconds
        actual = classify_actual(battery_w, grid_w)
        # Prices read now may no longer hold the hour (at midnight only the
        # new day comes): the price seen while it ran counts (v0.49.0).
        price = prices.get(hour.start)
        if price is None:
            price = hour.price
        sell = self._sell.get(hour.start)
        if sell is None:
            sell = hour.sell
        grid_kwh = None if grid_w is None else grid_w / 1000
        battery_kwh = None if battery_w is None else battery_w / 1000
        saved = actual_saving(price, grid_kwh, battery_kwh, sell)
        # Judge the hour against the plan as it stood when the hour began
        # (v0.39.0), not the last plan made in it: a plan made again after
        # the battery did something off plan must not turn the hour red.
        start_plan = self._hour_plan
        if not (isinstance(start_plan, dict) and start_plan.get("start") == hour.start.isoformat()):
            start_plan = None
        # The planned saving comes from the same plan (v0.49.0). The last
        # plan made in the hour dropped the cost of charging the battery did
        # off plan (the plan then said rest), while the outcome counted it.
        planned = self._planned_saving
        planned_kwh = None
        if start_plan is not None:
            if isinstance(start_plan.get("saving"), (int, float)):
                planned = start_plan["saving"]
            if isinstance(start_plan.get("battery_kwh"), (int, float)):
                planned_kwh = start_plan["battery_kwh"]
        # The energy the battery gained or lost in the hour, from its level
        # (v0.49.0), and what its charging cost.
        stored_kwh = None
        soc_end = house.battery_soc if house else None
        if hour.soc_start is not None and soc_end is not None and self.spec.capacity_kwh > 0:
            stored_kwh = (float(soc_end) - hour.soc_start) / 100 * self.spec.capacity_kwh
        charge_kwh, charge_cost = charge_split(battery_kwh, grid_kwh, price, sell)
        # Quarter by quarter (v0.71.0, ``quarter_outcome.py``): a short
        # charge inside a discharging hour counts at its own quarter's
        # price, for the saving and the battery's cost.
        quarters = hour.quarters.kwh()
        qprices = [
            (
                hour.qbuy[k] if hour.qbuy[k] is not None else price,
                hour.qsell[k] if hour.qsell[k] is not None else sell,
            )
            for k in range(4)
        ]
        if hour.quarters.full():
            q_saved = quarter_saving(quarters, qprices)
            if q_saved is not None:
                saved = q_saved
            q_charge = quarter_charge(quarters, qprices)
            if q_charge is not None:
                charge_kwh, charge_cost = q_charge
        quarter_fields = history_fields(actual, quarters, hour.quarters.soc)
        # The running average cost of the energy in the battery (v0.58.0,
        # ``battery_cost.py``): the hour's battery energy is worth what it
        # cost, across days.
        stored_value = None
        before = (
            None if hour.soc_start is None else hour.soc_start / 100 * self.spec.capacity_kwh
        )
        avg_before = self._cost_avg
        avg_after = cost_after(avg_before, before, charge_kwh, charge_cost, fallback=price)
        if avg_before is None:
            avg_before = avg_after
        if stored_kwh is not None and before is not None:
            stored_value = hour_value(avg_before, avg_after, before, before + stored_kwh)
        if avg_after is not None:
            self._cost_avg = avg_after
        self._days = add_hour(
            self._days,
            dt_util.as_local(hour.start).date().isoformat(),
            planned,
            saved,
            stored_kwh=stored_kwh,
            stored_kwh_plan=planned_kwh if planned is not None else None,
            charge_kwh=charge_kwh,
            charge_cost=charge_cost,
            price=price,
            stored_value=stored_value,
            cost_avg=avg_after if stored_value is not None else None,
        )
        self._history.append(
            {
                "start": hour.start.isoformat(),
                "price": price,
                "planned": start_plan["action"] if start_plan else self._planned_now,
                "planned_reason": start_plan["reason"] if start_plan else self._planned_reason,
                # The last decision made in the hour, for troubleshooting.
                "planned_last": self._planned_now,
                "actual": actual,
                # Per quarter (v0.71.0): the word per quarter, charged and
                # discharged kWh, moving the other way in the hour, the
                # level at each quarter's end.
                **quarter_fields,
                "battery_w": None if battery_w is None else round(battery_w),
                "soc": house.battery_soc if house else None,
                "planned_soc": start_plan["soc"]
                if start_plan and start_plan.get("soc") is not None
                else self._planned_soc,
                # What the hour-start decision planned and was made on
                # (v0.64.0): the battery's kWh, the level then and the house
                # use and solar it counted on (kept in the day log).
                "planned_kwh": planned_kwh,
                **{
                    f"plan_{name}": start_plan.get(name) if start_plan else None
                    for name in BASIS_KEYS
                },
                "saving_planned": None if planned is None else round(planned, 3),
                "saving_actual": None if saved is None else round(saved, 3),
                # What the day log counted for the battery's energy, so a
                # later correction moves it by the difference (v0.58.0).
                "stored_kwh": None if stored_kwh is None else round(stored_kwh, 3),
                "cost_avg": None if avg_after is None else round(avg_after, 4),
            }
        )
        if self.learns and start_plan is not None:
            self._learn(
                hour, start_plan, prices, price, sell, grid_kwh, battery_kwh, soc_end,
                learning_parts(quarters, qprices) if hour.quarters.full() else None,
            )
        cutoff = hour.start - timedelta(hours=PLAN_HISTORY_HOURS - 1)
        self._history = [
            h for h in self._history if _parse(h.get("start")) and _parse(h["start"]) >= cutoff
        ]

    def _learn(
        self, hour: _HourAverage, start_plan: dict, prices: dict[datetime, float],
        price: float | None, sell: float | None, grid_kwh: float | None,
        battery_kwh: float | None, soc_end, parts: tuple | None = None,
    ) -> None:
        """The finished hour's lesson from the inverter's AI (v0.69.0): what
        it did against PowerPilot's hour-start decision, in kr."""
        if price is None or hour.seconds <= 0:
            return
        house_w = hour.metered_w("house")
        if house_w is None:
            house_w = hour.house_w
        solar_w = hour.metered_w("solar")
        if solar_w is None and "solar" in hour.part_ws:
            solar_w = hour.part_ws["solar"] / hour.seconds
        if house_w is None:
            return
        facts = HourFacts(
            start=hour.start,
            price=float(price),
            sell=float(sell or 0.0),
            house_kwh=max(0.0, house_w / 1000),
            solar_kwh=max(0.0, (solar_w or 0.0) / 1000),
            soc_start=hour.soc_start,
            soc_end=None if soc_end is None else float(soc_end),
            grid_kwh=grid_kwh,
            battery_kwh=battery_kwh,
            action=start_plan.get("action"),
            reason=start_plan.get("reason"),
            planned_kwh=start_plan.get("battery_kwh"),
            quarters=any(
                hour.start + timedelta(minutes=15 * k) in self._quarters for k in range(4)
            ),
            seconds=hour.seconds,
            parts=parts,
        )
        spec = self.plan_spec
        value = stored_value(
            prices, dt_util.as_local(hour.start).date(), dt_util.as_local,
            float(price), spec.efficiency,
        )
        self.learning.add(lesson(facts, spec, value))

    def correct_hour(
        self, start: datetime, grid_kwh: float | None, battery_kwh: float | None
    ) -> dict | None:
        """A finished hour corrected from the long-term statistics (v0.53.0):
        its outcome and measured saving follow the exact grid and battery
        energy, and its day in plan against outcome moves with it. Returns
        the corrected history entry, None when the hour is not kept."""
        entry = next(
            (h for h in self._history if _parse(h.get("start")) == start), None
        )
        if entry is None or grid_kwh is None:
            return None
        # The energy the battery really gained or lost in the hour, from its
        # level at the end of the hour before and of this one (v0.58.0): a
        # restart in the hour measured only part of it.
        true_stored = self.soc_stored_kwh(start)
        battery = battery_kwh
        if battery is None and true_stored is not None:
            battery = battery_from_stored(true_stored, self.spec.efficiency)
        if battery is None and isinstance(entry.get("battery_w"), (int, float)):
            battery = entry["battery_w"] / 1000
        if battery is None:
            return None
        day = dt_util.as_local(start).date().isoformat()
        counted = entry.get("stored_kwh")
        if true_stored is not None and isinstance(counted, (int, float)):
            moved = true_stored - counted
            if abs(moved) >= 0.01:
                avg = entry.get("cost_avg")
                self._days = correct_stored(
                    self._days, day, moved,
                    avg if isinstance(avg, (int, float)) else self._cost_avg,
                )
                entry["stored_kwh"] = round(true_stored, 3)
        sell = self._sell.get(start)
        saved = actual_saving(entry.get("price"), grid_kwh, battery, sell)
        old = entry.get("saving_actual")
        entry["actual"] = classify_actual(battery * 1000, grid_kwh * 1000)
        entry["battery_w"] = round(battery * 1000)
        if saved is not None:
            entry["saving_actual"] = round(saved, 3)
            self._days = correct_actual(
                self._days, day,
                old if isinstance(old, (int, float)) else None, saved,
            )
        if self.snapshot is not None:
            self.snapshot.history = list(self._history)
            self.snapshot.days = list(self._days)
        return dict(entry)

    def wipe(self, categories: set[str], cut: date | None) -> dict[str, int]:
        """Delete the planner's own history (v0.68.0, ``history_wipe.py``):
        plan against outcome and the hour history before ``cut`` (all
        without it), the battery's cost per kWh, the house-use profile.
        Returns how much went per category."""
        out: dict[str, int] = {}
        if "plan" in categories:
            self._days, days = wipe_days(self._days, cut)
            self._history, hours = wipe_timed(
                self._history, cut, "start", dt_util.as_local
            )
            out["plan_days"] = days
            out["plan_hours"] = hours
            out["inverter_lessons"] = self.learning.wipe(cut, dt_util.as_local)
        if "battery_cost" in categories:
            out["battery_cost"] = int(self._cost_avg is not None)
            self._cost_avg = None
        if "load_profile" in categories:
            self.load = LoadProfile(
                average_kw=DEFAULT_HOUSE_LOAD_KW, min_weight=LOAD_AVERAGE_WEIGHT
            )
            out["load_profile"] = 1
        self.snapshot.days = list(self._days)
        self.snapshot.history = list(self._history)
        self.snapshot.load_profile = self.load.as_dict()
        self.snapshot.load_average_kw = round(self.load.average_kw, 2)
        self._last_plan = None
        return out

    def soc_stored_kwh(self, start: datetime) -> float | None:
        """The energy the battery gained (+) or lost (-) in the finished hour
        starting at ``start``, from the level kept at the end of the hour
        before and of this one (v0.58.0); None without both."""
        ends = {_parse(h.get("start")): h.get("soc") for h in self._history}
        return soc_energy(
            ends.get(start - timedelta(hours=1)), ends.get(start), self.spec.capacity_kwh
        )

    def soc_battery_kwh(self, start: datetime) -> float | None:
        """The battery's own energy in the finished hour (+ charged,
        - discharged) from its level (``soc_stored_kwh``), for an hour whose
        battery meters have no statistics (v0.58.0)."""
        return battery_from_stored(self.soc_stored_kwh(start), self.spec.efficiency)

    def _discharged_today(self, current_hour: datetime) -> float:
        """kWh the battery has delivered today (finished hours + this one)."""
        today = dt_util.as_local(current_hour).date()
        total = 0.0
        for h in self._history:
            start = _parse(h.get("start"))
            battery_w = h.get("battery_w")
            if (
                start is not None
                and start < current_hour
                and dt_util.as_local(start).date() == today
                and isinstance(battery_w, (int, float))
                and battery_w < 0
            ):
                total += -battery_w / 1000
        hour = self._hour
        if hour is not None and hour.start == current_hour and "discharge" in hour.meter:
            total += hour.meter["discharge"]  # the discharged meter (v0.52.0)
        elif hour is not None and hour.start == current_hour and hour.battery_s > 0:
            if hour.battery < 0:
                total += -hour.battery / 3_600_000  # W·s to kWh
        return total

    # ---------- the plan ----------

    def _solar_by_hour(self, starts: list[datetime]) -> dict[datetime, float]:
        # v0.85.0: the hub's learnt solar forecast when it has one.
        if self.solar_source is not None:
            return self.solar_source(starts)
        return solar_by_hour(self.hass, self.config, starts)

    def _forecast_kwh(self, key: str) -> float | None:
        return forecast_kwh(self.hass, self.config, key)

    def _plan(
        self,
        now: datetime,
        house: HouseSnapshot | None,
        prices: dict[datetime, float],
        current_hour: datetime,
    ) -> None:
        snap = PlanSnapshot(
            load_kw=round(
                self.load.estimate(_clock_hour(current_hour), self._outdoor_c), 2
            ),
            load_average_kw=round(self.load.average_kw, 2),
            load_profile=self.load.as_dict(),
            history=list(self._history),
            hour_plan=self._hour_plan,
            days=list(self._days),
            updated=now,
            outdoor_c=self._outdoor_c,
            load_slope_kw_per_c=round(self.load.slope_kw_per_c, 3),
        )
        upcoming = sorted((s, p) for s, p in prices.items() if s >= current_hour)
        soc = house.battery_soc if house else None
        # The inverter's own AI (v0.69.0): planned in the background with
        # the active profile's strategy, to learn from; shown only as
        # PowerPilot's suggestion in the price chart (v0.70.0).
        spec = self.plan_spec
        learns = self.learns
        if self.main_mode == MAIN_MODE_MANUAL:
            # Manual (v0.44.0): no battery plan;
            # the house use is still learnt.
            snap.reason = no_plan_reason(self.main_mode, self.spec.strategy)
        elif not learns and self.effective_mode != DEVICE_MODE_SHADOW:
            snap.reason = REASON_READ_MODE
        elif not upcoming:
            snap.reason = REASON_NO_PRICES
        elif soc is None:
            snap.reason = REASON_NO_SOC
        if snap.reason:
            self._planned_now = None
            self._planned_reason = None
            self._planned_soc = None
            self._planned_saving = None
            self.snapshot = snap
            return

        starts = [s for s, _ in upcoming]
        # The hour now counts only for the minutes left of it (v0.56.0):
        # planning it as a full hour from the level reached during it
        # counted part of it twice.
        left = (current_hour + timedelta(hours=1) - now).total_seconds() / 3600
        fraction = max(1 / 60, min(1.0, left)) if starts[0] == current_hour else 1.0
        solar = self._solar_by_hour(starts)
        # The house use follows the outdoor temperature ahead (v0.14.0).
        temps = temps_ahead(starts, self._temp_forecast, self._outdoor_c)
        base = {s: self.load.estimate(_clock_hour(s), temps.get(s)) for s in starts}
        # Heat pump Eco lowers the house use a little during Eco and clearly
        # the hour after (v0.38.0); never below zero.
        hours = [
            PlanHour(
                start=s,
                price=p,
                load_kwh=eco_load(base[s], self._eco_cut.get(s, 0.0)),
                solar_kwh=solar.get(s, 0.0),
                ev_kwh=self._ev_kwh.get(s, 0.0),
                sell_price=self._sell.get(s, 0.0),
                quarters=self._hour_quarters(s),
            )
            for s, p in upcoming
        ]
        discharged = self._discharged_today(current_hour)
        snap.discharged_today_kwh = round(discharged, 2)
        # The planner counts stored energy; the meter sees it after losses.
        eta_out = math.sqrt(max(0.5, min(1.0, self.spec.efficiency)))
        # What is planned: the hour now scaled to what is left of it.
        planned = [remaining_hour(hours[0], fraction)] + hours[1:]
        plan = plan_battery(
            planned, float(soc), spec, discharged_today_kwh=discharged / eta_out,
            first_fraction=fraction,
        )
        plan = self._locked(
            plan, planned, float(soc), discharged / eta_out, fraction,
            current_hour, upcoming[0][1] if starts[0] == current_hour else None,
        )
        values = [p for _, p in upcoming]
        levels = shown_levels(plan, float(soc))
        snap.hours = [
            {
                "start": h.start.isoformat(),
                "price": h.price,
                "sell": h.sell_price,
                # Sold this hour with the plan, and of it from the battery
                # (v0.43.0; only Balanced Energy / Profit Max sell from it).
                "export_kwh": p.export_kwh,
                "battery_export_kwh": p.battery_export_kwh,
                # What the battery gives the house (v0.91.0): an hour that
                # also sells is named for both in the price chart.
                "battery_house_kwh": battery_to_house(p, spec.efficiency),
                "level": price_level(h.price, values),
                "action": p.action,
                "reason": p.reason,
                "soc": shown[1],
                # The level at the start of the hour (v0.19.1): the chart
                # draws each hour from its start to its end level. From the
                # real level while the plan rests (v0.32.0, ``shown_levels``).
                "soc_start": shown[0],
                "solar_kwh": round(h.solar_kwh, 2) if h.solar_kwh else 0.0,
                "load_kwh": round(h.load_kwh, 2),
                "ev_kwh": round(h.ev_kwh, 2),
                "temp": temps.get(h.start),
                # How much of what the house needs from the battery the plan
                # gives (v0.35.0): a heat pump goes to Eco on an expensive
                # hour the battery can not cover.
                # Against the house use before Eco takes its part (v0.38.0),
                # so Eco's own saving does not undo its hours.
                "covered": cover_share(
                    p.battery_kwh, base[h.start] * (fraction if i == 0 else 1.0),
                    h.solar_kwh * (fraction if i == 0 else 1.0), eta_out,
                ),
                "eco_cut_kwh": round(base[h.start] - h.load_kwh, 2),
                # The battery's kWh per quarter (v0.65.0), where the hour
                # was planned on quarter prices.
                **({"quarter_kwh": list(p.quarter_kwh)} if p.quarter_kwh else {}),
            }
            for i, (h, p, shown) in enumerate(zip(hours, plan, levels))
        ]
        self._planned_saving = None
        if plan:
            # The decision now is the quarter's (v0.65.0): an hour that
            # charges only in its cheapest quarter rests in the others.
            quarter = int((now - current_hour).total_seconds() // 900)
            snap.action, snap.reason = quarter_action(plan[0], quarter)
            self._planned_now = plan[0].action
            self._planned_reason = plan[0].reason
            self._planned_soc = plan[0].soc_end
            first = planned[0]
            if plan[0].quarter_kwh:
                self._planned_saving = idle_cost(first) - plan_cost(first, plan[0], spec)
            else:
                self._planned_saving = planned_saving(
                    first.price, first.total_load_kwh, first.solar_kwh, plan[0].grid_kwh,
                    first.sell_price, surplus_export(first), plan[0].export_kwh,
                )
            self._hour_plan = hour_start_plan(
                self._hour_plan, current_hour, plan[0].action, plan[0].reason,
                plan[0].soc_end, round(self._planned_saving, 3), plan[0].battery_kwh,
                # What it was decided on, for the whole hour (v0.64.0).
                basis={
                    "soc_start": float(soc),
                    "load_kwh": hours[0].load_kwh,
                    "solar_kwh": hours[0].solar_kwh,
                    "house_kwh": battery_to_house(plan[0], spec.efficiency),
                    "sold_kwh": plan[0].battery_export_kwh,
                },
            )
            snap.hour_plan = self._hour_plan
        snap.saving = plan_saving(planned, plan, spec)
        snap.solar_kwh = round(sum(solar.values()), 2) if solar else None
        ev_total = sum(h.ev_kwh for h in hours)
        snap.ev_kwh = round(ev_total, 2) if ev_total else None
        if learns:
            # Read to the user (v0.69.0): no decision, so no plan notices and
            # nothing for the battery. The hours stay as PowerPilot's
            # suggestion for the price chart (v0.70.0).
            snap.suggestion = True
            snap.suggestion_action = snap.action
            snap.action, snap.reason = None, REASON_INVERTER
            snap.saving = None
        self.snapshot = snap


    def _hour_quarters(self, start: datetime) -> tuple:
        """The hour's four quarters (buy, sell, share) when every one has a
        buy price (v0.65.0), else ``()`` (planned on the hourly price)."""
        if not self._quarters:
            return ()
        out = []
        for k in range(4):
            at = start + timedelta(minutes=15 * k)
            buy = self._quarters.get(at)
            if buy is None:
                return ()
            sell = self._sell_quarters.get(at, self._sell.get(start, 0.0))
            out.append((buy, sell, 0.25))
        return tuple(out)

    def _settings_key(self):
        """What a changed setting breaks the hour's lock on (v0.56.0)."""
        return (self.effective_mode, self.main_mode, self.plan_spec)

    def _locked(
        self,
        plan: list,
        planned: list[PlanHour],
        soc: float,
        discharged: float,
        fraction: float,
        current_hour: datetime,
        price: float | None,
    ) -> list:
        """The plan with the hour's decision locked (v0.56.0): the first
        decision of an hour stands for the rest of it unless the battery is
        full / empty, a setting or the hour's price changed, or the new
        decision saves clearly more (``hour_lock.py``)."""
        if not plan or price is None:
            return plan
        settings = self._settings_key()
        spec = self.plan_spec
        if self._seed_lock:
            self._seed_lock = False
            kept = self._hour_plan
            if self._lock is None and kept and kept.get("start") == current_hour.isoformat():
                self._lock = HourLock(current_hour, kept["action"], kept.get("reason"), price, settings)
        lock = current_lock(self._lock, current_hour, price, settings)
        if needs_held_plan(lock, plan[0].action, plan[0].reason, soc, spec):
            if lock.action == ACTION_DISCHARGE:
                # v0.57.0: covering the house as it really runs, not a
                # whole level step whose excess vanished from the cost.
                held, held_saving = cover_first_hour(
                    planned, soc, spec, discharged_today_kwh=discharged,
                    first_fraction=fraction,
                )
            else:
                held = plan_battery(
                    planned, soc, spec, discharged_today_kwh=discharged,
                    first_fraction=fraction, first_action=lock.action,
                )
                held_saving = plan_saving(planned, held, spec)
            fresh_saving = plan_saving(planned, plan, spec)
            gain = (
                fresh_saving - held_saving
                if fresh_saving is not None and held_saving is not None
                else None
            )
            if held and keep_locked(lock, held[0].action, gain):
                return held
            if fits_no_step(lock, held, soc, spec):
                # v0.67.0: no whole level step fits in the minutes left (or
                # the level rounds to the top step): the charge stands.
                return [as_locked(held[0], lock)] + held[1:]
            _LOGGER.debug(
                "Battery plan: hour lock %s broken by %s (gain %s)",
                lock.action, plan[0].action, gain,
            )
        if lock is None or lock.action != plan[0].action:
            self._lock = HourLock(current_hour, plan[0].action, plan[0].reason, price, settings)
        return plan


def eco_load(load_kwh: float, cut_kwh: float) -> float:
    """The house use with heat pump Eco's part taken off (a cut below zero,
    the catch-up after Eco, adds; v0.71.0), at least zero."""
    return max(0.0, float(load_kwh) - float(cut_kwh or 0))


def _clock_hour(start: datetime) -> int:
    """The local clock hour (0-23) an hour starts at."""
    return dt_util.as_local(start).hour


def _parse(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


# ---------- the solar forecast (also used without a battery, v0.15.0) ----------


def solar_by_hour(
    hass: HomeAssistant,
    config: dict,
    starts: list[datetime],
    learning=None,
    so_far: tuple[float, datetime] | None = None,
) -> dict[datetime, float]:
    """The solar forecast today / tomorrow spread over the given hours (kWh).

    With ``learning`` (v0.85.0, ``solar_learning.SolarLearning``) the
    forecast is corrected by what was learnt, and today's rest by the day so
    far (``so_far`` = kWh produced today until then)."""
    solar: dict[datetime, float] = {}
    if not starts:
        return solar
    today = dt_util.as_local(starts[0]).date()
    now_day = dt_util.now().date()
    for key, day in (
        (CONF_SOLAR_FORECAST_TODAY, today),
        (CONF_SOLAR_FORECAST_TOMORROW, today + timedelta(days=1)),
    ):
        total = forecast_kwh(hass, config, key)
        if not total:
            continue
        sunrise, sunset = _sun(hass, day)
        day_starts = [s for s in starts if dt_util.as_local(s).date() == day]
        if learning is not None:
            solar.update(learning.spread_day(
                day, total, sunrise, sunset, day_starts, _local_hour, now_day,
                so_far if day == now_day else None,
            ))
        else:
            solar.update(distribute_solar(total, sunrise, sunset, day_starts))
    return solar


def _local_hour(moment: datetime) -> int:
    return dt_util.as_local(moment).hour


def forecast_kwh(hass: HomeAssistant, config: dict, key: str) -> float | None:
    """The sum of the mapped forecast sensors (e.g. one per roof plane).

    Sensors without a value are left out; None when none has one.
    """
    values = []
    for entity_id in entity_list(config.get(key)):
        state = hass.states.get(entity_id)
        if state is None:
            continue
        kwh = energy_to_kwh(_number(state.state), state.attributes.get("unit_of_measurement"))
        if kwh is not None:
            values.append(kwh)
    return sum(values) if values else None


def _sun(hass: HomeAssistant, day: date) -> tuple[datetime | None, datetime | None]:
    try:
        sunrise = get_astral_event_date(hass, SUN_EVENT_SUNRISE, day)
        sunset = get_astral_event_date(hass, SUN_EVENT_SUNSET, day)
    except Exception:  # noqa: BLE001 - no location: no solar in the plan
        _LOGGER.debug("No sunrise / sunset for %s: no solar spread", day, exc_info=True)
        return None, None
    if sunrise is None or sunset is None:
        return None, None
    return dt_util.as_local(sunrise), dt_util.as_local(sunset)
