"""One PowerPilot device: its reader, settings, plans and, for an EV
charger, its charging state (v0.8.0; EV charging v0.16.0). Moved out of
``hub.py`` in v0.61.0, unchanged."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
import logging
import math
import time

import inspect

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEVICE_NAME,
    CONF_DEVICE_SLUG,
    CONF_DEVICE_TYPE,
    DEVICE_TYPE_HEAT_PUMP,
    DEVICE_TYPE_EV_CHARGER,
    DEVICE_TYPE_CAR,
    DEVICE_TYPE_SOLAR,
    CONF_DEVICE_ENERGY,
    CONF_SOLAR_ENERGY_TODAY,
    DEVICE_MODE_CONTROL,
    DEVICE_MODE_READ,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_SWITCH,
    CONF_CHARGER_START_BUTTON,
    CONF_CHARGER_STOP_BUTTON,
    CONF_CHARGER_STATUS,
    CONF_CHARGER_MODEL,
    CHARGER_MODEL_TUYA,
    CONF_CHARGER_PHASES,
    CONF_CHARGER_MIN_A,
    CONF_CHARGER_MAX_A,
    FUSE_INCREASE_DELAY_SECONDS,
    HP_RUNNING_W,
    DOMAIN,
    MANUFACTURER,
    VERSION,
)
from .device_reader import DeviceReader, DeviceSnapshot
from .solar_meters import SolarMeter
from .car_full import ForceTarget, FullWatch
from .car_memory import CarMemory, ChargeCounter
from .cars import GuestPick
from .charge_planner import QUARTER, quarter_of
from .ev_basis import PlanBasis
from .ev_charge import (
    DAYS,
    REASON_BOOST,
    REASON_BOOST_DONE,
    REASON_FULL,
    REASON_NO_CAR,
    REASON_PLANNED,
    REASON_READ_MODE,
    REASON_STOPPED,
    EvCharger,
    EvPlan,
    EvSettings,
    ConnectGrace,
    PROFILE_MANUAL,
    SunInfo,
    QuickPlan,
    TargetLatch,
    apply_ceiling,
    next_deadline,
    passed_ready_days,
    plan_ev,
    plans_quarters,
)
from .solar_charge import (
    RECONNECT_BLOCK_S,
    RESTART_BLOCK_S,
    SolarCharge,
    SolarDecision,
    Spare,
    spare_power,
)
from .charger import (
    ChargerMemory,
    ChargerState,
    car_connected,
    charger_current_counts,
    control_steps,
    is_active_charging,
    is_evse_paused,
    is_session_open,
    level_at_or_below,
    set_current_call,
)
from .fuse_math import FuseLimit, FuseLimiter
from .charger_priority import (
    DEFAULT_PRIORITY,
    CarSettings,
    ChargerNeed,
    Ranked,
)
from .heat_pump import MEASURED_SOURCES, HeatPumpReader, HeatPumpSnapshot
from .heat_pump_schedule import HeatPumpPlan, ScheduleSettings, plan_heat_pump
from .house import HouseSnapshot
from .values import state_number as _number
from .solar_surplus import (
    PowerWhileRunning,
    effective_prices,
)
from .heat_pump_power import (
    PowerControl,
)
from .eco_learning import EcoLearning
from .heat_pump_eco import (
    EcoControl,
    EcoPlan,
)


_LOGGER = logging.getLogger(__name__)

# A plan reason that is not solar's: solar charging starts over after it.
_SOLAR_RESET_REASONS = frozenset({
    REASON_READ_MODE, REASON_STOPPED, REASON_NO_CAR,
    REASON_BOOST, REASON_FULL, REASON_PLANNED,
})

_TYPE_MODELS = {
    "heat_pump": "Heat pump",
    "ev_charger": "EV charger",
    "solar": "Solar",
    "battery": "Home battery",
    "other": "Device",
}


@dataclass(frozen=True)
class CarChoice:
    """The car chosen on a charger (v0.17.0): its name and readings."""

    name: str
    guest: bool
    level: float | None = None
    limit: float | None = None
    capacity_kwh: float = 0.0
    priority: str = DEFAULT_PRIORITY     # v0.28.0
    # v0.122.0: ``level`` is the last known one (the car's sensors are
    # silent): what was read, when, and the kWh charged since.
    remembered: bool = False
    level_read: float | None = None
    level_read_at: datetime | None = None
    charged_since_kwh: float | None = None



# Home Assistant 2026.9 deprecates `via_device` (identifiers) for
# `via_device_id` (the registry id); older versions only know `via_device`.
VIA_DEVICE_ID_SUPPORTED = "via_device_id" in inspect.signature(
    dr.DeviceRegistry.async_get_or_create
).parameters


def via_link(
    entry_id: str, parent_id: str | None, supported: bool | None = None
) -> dict:
    """The device info key that hangs a device under PowerPilot's own."""
    if supported is None:
        supported = VIA_DEVICE_ID_SUPPORTED
    if supported and parent_id:
        return {"via_device_id": parent_id}
    if supported:
        return {}
    return {"via_device": (DOMAIN, entry_id)}


class Device:
    """One configured device and its latest reading."""

    def __init__(self, hass: HomeAssistant, config: dict) -> None:
        self.hass = hass
        self.config = config
        # PowerPilot's own device id in the registry, set at setup (the
        # devices hang under it, `via_device_id`).
        self.parent_id: str | None = None
        self.slug: str = config[CONF_DEVICE_SLUG]
        self.name: str = config[CONF_DEVICE_NAME]
        self.type: str = config[CONF_DEVICE_TYPE]
        # The device's colour on the page (v0.50.0), heat pumps and chargers.
        self.color: str | None = config.get("color")
        self.reader: HeatPumpReader = (
            HeatPumpReader(hass, config)
            if self.type == DEVICE_TYPE_HEAT_PUMP
            else DeviceReader(hass, config)
        )
        self.snapshot: HeatPumpSnapshot | DeviceSnapshot | None = None
        # Heat pumps (v0.9.0): own settings and when the pump would run.
        self.settings: ScheduleSettings | EvSettings | None = (
            ScheduleSettings() if self.type == DEVICE_TYPE_HEAT_PUMP else None
        )
        self.plan: HeatPumpPlan | None = None
        # Eco on the day's most expensive hours (v0.35.0, v0.41.0).
        self.eco_plan: EcoPlan | None = None
        self.eco_control = EcoControl()
        self.eco_busy = False
        # Eco hours per local day when "fewer Eco hours when cold" holds
        # (v0.85.0), else empty.
        self.eco_day_counts: dict = {}
        # The hours that were Eco while they were the hour now (v0.85.0),
        # for the monthly report's Eco estimate.
        self.eco_seen: set = set()
        # What Eco gives, learnt from the heat pump's own use (v0.118.0).
        self.eco_learning = EcoLearning()
        # The Eco entity's real state (v0.41.1): True / False / None.
        self.eco_actual: bool | None = None
        # On / off by the schedule (v0.39.0, control type onoff / both).
        self.power_control = PowerControl()
        self.power_busy = False
        self.power_want_off = False
        # EV chargers (v0.16.0): own settings, the plan and the fuse limiter.
        self.ev: EvCharger | None = None
        self.ev_plan: EvPlan | None = None
        self.limiter: FuseLimiter | None = None
        self.fuse_state: str | None = None
        self.fuse_would_a: int | None = None   # the ceiling, also in "display"
        # A lower ceiling waits this long (the self-balancing battery).
        self.decrease_delay_s: float | None = None
        # The charger's place when the fuse runs short (v0.28.0).
        self.priority: str | None = None
        self.priority_rank: int | None = None
        self.priority_why: str | None = None
        self.priority_hours_left: float | None = None
        self.fuse_offered_a: float | None = None
        self.fuse_gave_way = False
        self.fuse_excluded = False
        # The car chosen on this charger (v0.17.0), set by the hub: one of
        # the cars or the guest.
        self.car: CarChoice | None = None
        # Control (v0.17.0): what was sent, the target latch, the last round.
        self.memory = ChargerMemory()
        self.latch = TargetLatch()
        # v0.122.0: a car's last known level; what a charger gave its car.
        self.car_memory = CarMemory()
        self.charge_counter = ChargeCounter()
        # v0.123.0: is the car on the charger full; Force charging's reached
        # target; the guest picked by itself.
        self.full_watch = FullWatch()
        self.force_target = ForceTarget()
        self.plan_basis = PlanBasis()
        self.guest_pick = GuestPick()
        self.quick = QuickPlan()            # the one-tap charge plan (v0.77.0)
        self.sun = SunInfo()
        self.last_round: datetime | None = None
        self.busy = False                       # Control steps running
        # Solar surplus like EV Smart Charger (v0.18.0).
        self.solar = SolarCharge()
        self.solar_decision: SolarDecision | None = None
        self.spare: Spare | None = None
        # v0.47.0 (EV Smart Charger): a status blink is not an unplug, a
        # started planned hour stays planned, solar waits for the charger.
        self.connect_grace = ConnectGrace()
        self.committed: set[datetime] = set()
        self._committed_deadline: datetime | None = None
        self._seen_active: bool | None = None
        self._seen_connected: bool | None = None
        # v0.48.0: PowerPilot drove the charger (profile manual), the fuse
        # ceiling.
        self.owned = False
        self.hands_off = False
        self.fuse_ceiling_a: int | None = None
        if self.type == DEVICE_TYPE_EV_CHARGER:
            self.settings = EvSettings()
            self.ev = EvCharger.from_values(
                config.get(CONF_CHARGER_PHASES), config.get(CONF_CHARGER_MIN_A),
                config.get(CONF_CHARGER_MAX_A), 0.0, config.get(CONF_CHARGER_MODEL),
            )
            self.limiter = self._new_limiter()
        elif self.type == DEVICE_TYPE_CAR:
            # A car's own settings (v0.28.0): its priority at the fuse.
            self.settings = CarSettings()
        # The heat pump's power when it runs, for the solar surplus (v0.15.0).
        self.running_power = PowerWhileRunning()
        # Solar (v0.86.0): produced today and in all from the daily and / or
        # lifetime energy sensor, the missing one worked out.
        self.solar_meter = SolarMeter() if self.type == DEVICE_TYPE_SOLAR else None
        self.produced_today_kwh: float | None = None
        self.produced_total_kwh: float | None = None

    def read(self) -> None:
        self.snapshot = self.reader.read()
        if self.solar_meter is not None and self.snapshot is not None:
            self.produced_today_kwh, self.produced_total_kwh = self.solar_meter.read(
                self.snapshot.energy_daily_kwh, self.snapshot.energy_kwh,
                dt_util.now().date(),
                self.config.get(CONF_SOLAR_ENERGY_TODAY) or None,
                self.config.get(CONF_DEVICE_ENERGY) or None,
                dt_util.now(),
            )
        if self.type == DEVICE_TYPE_HEAT_PUMP and self.snapshot is not None:
            # Power measured now: a power sensor or a current (v0.97.0).
            if getattr(self.snapshot, "power_source", None) in MEASURED_SOURCES:
                self.running_power.add(self.snapshot.power_w, HP_RUNNING_W)

    def update_plan(
        self,
        current_hour: datetime,
        prices: dict,
        surplus: dict | None = None,
        sell: dict | None = None,
    ) -> None:
        if self.type != DEVICE_TYPE_HEAT_PUMP or self.settings is None:
            return
        outdoor = getattr(self.snapshot, "outdoor_c", None)
        effective = (
            effective_prices(prices, sell or {}, surplus, self.running_power.kw)
            if surplus else None
        )
        self.plan = plan_heat_pump(
            self.settings, current_hour, prices, outdoor, effective, surplus
        )

    @property
    def eco_effect(self) -> tuple[float, float, float]:
        """What a heat pump's Eco gives (v0.118.0): kWh less per Eco hour,
        kWh more after it and over how many hours; learnt from its own use
        when that is on and certain, else the settings."""
        if self.settings.eco_learn and self.eco_learning.ready:
            learnt = self.eco_learning
            return learnt.during, learnt.rebound, learnt.hours
        s = self.settings
        return s.eco_during_kwh, s.eco_rebound_kwh, s.eco_rebound_hours

    # ---------- EV charging (v0.16.0) ----------

    @property
    def is_ev(self) -> bool:
        return self.type == DEVICE_TYPE_EV_CHARGER and self.ev is not None

    def _state_number(self, key: str) -> float | None:
        entity_id = self.config.get(key)
        state = self.hass.states.get(entity_id) if entity_id else None
        return _number(state.state) if state is not None else None

    @property
    def car_soc(self) -> float | None:
        """The active car's level (v0.17.0: the car devices hold it)."""
        return self.car.level if self.car is not None else None

    @property
    def car_remembered(self) -> bool:
        """``car_soc`` is the last known level (v0.122.0)."""
        return bool(self.car is not None and self.car.remembered)

    @property
    def charger_power_w(self) -> float | None:
        return getattr(self.snapshot, "power_w", None)

    @property
    def charging(self) -> bool:
        return (self.charger_power_w or 0.0) > 100.0

    @property
    def status_text(self) -> str | None:
        return getattr(self.snapshot, "charger_status", None)

    @property
    def connected(self) -> bool:
        """A car is plugged in (the charger's status; none mapped = yes)."""
        return car_connected(self.status_text, bool(self.config.get(CONF_CHARGER_STATUS)))

    @property
    def setpoint_a(self) -> float | None:
        """The charger's current setting now (its own entity)."""
        value = self._state_number(CONF_CHARGER_CURRENT)
        if value is None and self.memory.sent_a is not None:
            return float(self.memory.sent_a)
        return value

    @property
    def phase_currents(self) -> list[float] | None:
        return getattr(self.snapshot, "phase_currents", None)

    @property
    def switch_on(self) -> bool | None:
        """The charger switch's state (None: no switch or no state)."""
        switch_id = self.config.get(CONF_CHARGER_SWITCH)
        switch = self.hass.states.get(switch_id) if switch_id else None
        return None if switch is None else switch.state == "on"

    @property
    def fuse_phase_currents(self) -> list[float] | None:
        """The measured current as the main fuse counts it (v0.47.0): a
        frozen OCPP current after a session counts as 0."""
        return charger_current_counts(
            self.phase_currents, self.charger_power_w, self.switch_on
        )

    def _note_status(self, connected: bool, mono: float) -> None:
        """Solar charging waits for the charger (v0.47.0, EV Smart Charger
        v2.40.0): a status change to or from charging settles 60 s, a stop
        of the charging blocks a start 120 s, a plug-in 30 s. The first
        reading only records."""
        active = is_active_charging(self.status_text)
        if self._seen_active is not None and active != self._seen_active:
            self.solar.settle(mono)
            if not active:
                self.solar.block_start(mono, RESTART_BLOCK_S)
        if self._seen_connected is False and connected:
            self.solar.block_start(mono, RECONNECT_BLOCK_S)
        self._seen_active, self._seen_connected = active, connected

    def charger_state(self) -> ChargerState:
        switch_id = self.config.get(CONF_CHARGER_SWITCH)
        switch = self.hass.states.get(switch_id) if switch_id else None
        return ChargerState(
            switch=switch_id,
            start_button=self.config.get(CONF_CHARGER_START_BUTTON),
            stop_button=self.config.get(CONF_CHARGER_STOP_BUTTON),
            current=self.config.get(CONF_CHARGER_CURRENT),
            switch_on=None if switch is None else switch.state == "on",
            current_a=self._state_number(CONF_CHARGER_CURRENT),
            status=self.status_text,
            power_w=self.charger_power_w,
        )

    def update_ev(
        self,
        now: datetime,
        current_hour: datetime,
        prices: dict,
        surplus: dict,
        sell: dict,
        house: HouseSnapshot | None,
        mono_now: float | None = None,
        startup_grace: bool = False,
        quarters: dict | None = None,
        sell_quarters: dict | None = None,
    ) -> list[str]:
        """Plan the charger; returns the settings the plan turned off
        (passed car-ready days, Force charging at unplug) for their entities."""
        if not self.is_ev:
            return []
        changed: list[str] = self.quick.update(now, self.settings)
        if not self.settings.keep_weekly:
            for day in passed_ready_days(self.last_round, now, self.settings):
                if self.settings.set(f"ready_{day}", False):
                    changed.append(f"ready_{day}")
        self.last_round = now
        mono = time.monotonic() if mono_now is None else mono_now
        raw_connected = self.connected
        self._note_status(raw_connected, mono)
        was_active = self.charging or bool(self.ev_plan and self.ev_plan.allowed_a > 0)
        connected = self.connect_grace.update(raw_connected, was_active, mono)
        changed += self._watch_car(mono)
        # What the car may take of the solar (v0.18.0, EV Smart Charger):
        # what is sold, what the car takes and what the battery charges,
        # unless the battery comes first.
        self.spare = spare_power(
            house.grid_w if house else None,
            self.charger_power_w if self.charging else 0.0,
            house.battery_w if house else None,
            house.battery_soc if house else None,
            self.settings.battery_first,
        )
        self.solar_decision = self.solar.update(
            self.spare.watts, self.ev.levels, self.ev.phases, mono,
            self.settings.solar_offset, hold=is_evse_paused(self.status_text),
            max_a=self.settings.solar_max_amps,
            drop_delay_s=self.settings.solar_drop_delay,
            grid_w=house.grid_w if house else None,
            solar_w=house.solar_w if house else None,
            spike_delay_s=self.settings.spike_delay,
            import_threshold_w=self.settings.import_threshold,
        )
        # What the plan counts in now: the hour, or the quarter (v0.128.0),
        # where the one before is kept too (is a pass going on?).
        quarter = quarter_of(now, current_hour)
        by_quarter = plans_quarters(self.settings, quarters, current_hour)
        slot = quarter if by_quarter else current_hour
        oldest = quarter - QUARTER if by_quarter else current_hour
        self.committed = {h for h in self.committed if h >= oldest}
        if not connected:
            self.committed.clear()
        car = self.car
        charger = replace(self.ev, capacity_kwh=car.capacity_kwh if car else 0.0)
        watch = self.full_watch
        deadline = next_deadline(now, self.settings)[0]
        self.ev_plan = plan_ev(
            self.settings, charger, now, current_hour, prices, self.car_soc,
            surplus=surplus, sell=sell, spare_w=self.spare.watts,
            limit=car.limit if car else None, guest=car.guest if car else True,
            connected=connected, sun=self.sun, latch=self.latch,
            solar_a=self.solar_decision.amps,
            committed=self.committed, startup_grace=startup_grace,
            remembered=self.car_remembered,
            full=watch.full,
            hours_used=(
                watch.quarters_before(slot, deadline) if by_quarter
                else watch.hours_before(slot, deadline)
            ),
            force=self.force_target,
            quarters=quarters, sell_quarters=sell_quarters,
        )
        plan = self.ev_plan
        watch.note_quarter(quarter, plan.deadline)
        self.plan_basis.update(
            plan, current_hour,
            plugged=connected if watch.plugged is None else watch.plugged,
            target=self.settings.target.get(plan.ready_day),
            car=car.name if car is not None else None,
            level_known=self.car_soc is not None,
        )
        self._show_full()
        if plan.deadline != self._committed_deadline:
            self._committed_deadline = plan.deadline
            self.committed.clear()
        if plan.reason == REASON_PLANNED:
            # A started planned hour stays planned (EV Smart Charger v2.20.0).
            self.committed.add(slot)
        if self.ev_plan.reason in _SOLAR_RESET_REASONS:
            # Something else decides: solar starts over afterwards.
            self.solar.reset()
        if plan.reason == REASON_BOOST_DONE and not self.config.get(CONF_CHARGER_STATUS):
            # Nothing tells when the car is unplugged: off at the target.
            if self.settings.set("boost", False):
                changed.append("boost")
        return changed

    def _wanted_level(self) -> float:
        """The level the car charges to now (%), by its own limit at most."""
        settings, plan, car = self.settings, self.ev_plan, self.car
        if settings.boost and self.force_target.target is None:
            wanted = settings.boost_target
        elif plan is not None and plan.target_soc is not None:
            wanted = plan.target_soc
        else:
            wanted = 100.0
        limit = car.limit if car is not None else None
        return min(wanted, limit) if limit else wanted

    def shown_target(self, weekday: int) -> tuple[float | None, bool]:
        """The level the car on this charger is to reach (v0.124.0) and
        whether that is reached and holds: Force charging's own while it
        works towards it, the charge plan's, else (no car-ready day) the
        weekly planner's for today."""
        settings, plan = self.settings, self.ev_plan
        if settings is None:
            return None, False
        if settings.boost and self.force_target.target is None:
            return settings.boost_target, False
        if plan is not None and plan.target_soc is not None:
            return plan.target_soc, self.latch.deadline == plan.deadline
        if settings.boost:
            return settings.boost_target, True
        return settings.target[DAYS[weekday]], False

    def _watch_car(self, mono: float) -> list[str]:
        """Is the car full (``car_full``, v0.123.0)? When it is unplugged,
        Force charging (the ``boost`` setting) turns off, and until it is
        plugged in again only its level now says whether the target is
        reached."""
        plan, was_full = self.ev_plan, self.full_watch.full
        level = self.car_soc
        unplugged = self.full_watch.update(
            mono, self.status_text, self.charger_power_w, self.phase_currents,
            allowed=(
                not self.controls or self.hands_off
                or (plan is not None and plan.allowed_a > 0)
            ),
            controlled=self.controls and not self.hands_off,
            level=None if self.car_remembered else level,
            wanted=self._wanted_level(),
        )
        if self.full_watch.full != was_full:
            _LOGGER.info(
                "EV %s: the car is %s (charger status %s, level %s)", self.slug,
                "full" if self.full_watch.full else "not full any more",
                self.status_text, level,
            )
        if self.full_watch.plugged is False:
            # The target reached holds for a plugged-in car only: one that has
            # driven misses energy again, also for the same ready time (v0.128.2).
            self.latch.clear()
        if not unplugged:
            return []
        return ["boost"] if self.settings.set("boost", False) else []

    def _show_full(self) -> None:
        """A full car reads "complete" also when its charger says something
        else now (v0.123.0)."""
        snap = self.snapshot
        full = self.full_watch.full or self.ev_plan.reason == REASON_FULL
        if full and snap is not None and snap.status == "connected":
            self.snapshot = replace(snap, status="complete")

    def force_again(self) -> None:
        """The user turned Force charging on (v0.123.0): a car counted as
        full gets a new try."""
        self.full_watch.restart()
        self.force_target.target = None

    def _new_limiter(self) -> FuseLimiter:
        return FuseLimiter(
            self.ev.levels, self.ev.max_a,
            increase_delay_s=FUSE_INCREASE_DELAY_SECONDS,
            decrease_delay_s=self.decrease_delay_s,
        )

    @property
    def balanced(self) -> bool:
        """Takes part in load balancing (v0.28.0): its automation is on
        (Shadow or Control). A charger in Read is left alone entirely."""
        return bool(self.is_ev and self.settings.mode != DEVICE_MODE_READ)

    def priority_need(self) -> ChargerNeed:
        plan = self.ev_plan
        car = self.car
        return ChargerNeed(
            slug=self.slug,
            priority=car.priority if car is not None else DEFAULT_PRIORITY,
            included=self.balanced,
            boost=bool(self.settings.boost and not self.full_watch.full),
            deadline=plan.deadline if plan is not None else None,
            needed_kwh=float(plan.needed_kwh or 0.0) if plan is not None else 0.0,
        )

    def set_rank(self, ranked: Ranked) -> None:
        self.priority = self.car.priority if self.car is not None else DEFAULT_PRIORITY
        self.priority_rank = ranked.rank
        self.priority_why = ranked.why
        self.priority_hours_left = ranked.hours_left

    def exclude_from_fuse(self) -> None:
        """Automation off (v0.28.0): no share of the room, no ceiling; the
        limiter starts over when it comes back."""
        self.fuse_excluded = True
        self.fuse_ceiling_a = None
        self.fuse_offered_a = None
        self.fuse_gave_way = False
        self.fuse_would_a = None
        self.fuse_state = None
        self.limiter = self._new_limiter()
        if self.ev_plan is not None:
            apply_ceiling(self.ev_plan, None, self.ev)

    def apply_fuse(
        self, limit: FuseLimit | None, mono_now: float, adjust: bool = True,
        lower_now: bool = False, reported_at: float | None = None,
    ) -> int | None:
        """The main fuse's ceiling for this charger; returns the current it
        uses of the room (A). ``adjust`` False (load balancing "display",
        v0.18.0): the ceiling is worked out and shown (``fuse_would_a``) but
        the charger is not limited."""
        self.fuse_excluded = False
        if self.ev_plan is None or self.ev is None:
            return None
        ceiling = None
        self.fuse_would_a = None
        if limit is not None and self.limiter is not None:
            decision = self.limiter.update(
                limit, mono_now, self.charging, current_a=self.setpoint_a,
                lower_now=lower_now, reported_at=reported_at,
            )
            ceiling = decision.allowed_a
            self.fuse_state = decision.state
            self.fuse_would_a = ceiling
        else:
            self.fuse_state = None
        apply_ceiling(self.ev_plan, ceiling if adjust else None, self.ev)
        self.fuse_ceiling_a = ceiling if adjust else None
        if not adjust:
            return min(self.ev_plan.allowed_a, ceiling) if ceiling is not None else self.ev_plan.allowed_a
        if self.ev_plan.reason == REASON_FULL:
            # A full car keeps no room from the other chargers.
            return math.ceil(self.ev.current_for(self.charger_power_w))
        return self.ev_plan.allowed_a

    @property
    def controls(self) -> bool:
        return bool(self.is_ev and self.settings.mode == DEVICE_MODE_CONTROL)

    def control_steps(self, mono_now: float) -> list[tuple]:
        """The steps Control takes now (``charger.control_steps``). Nothing
        is sent outside Control."""
        if not self.controls or self.ev_plan is None:
            self.hands_off = False
            return []
        plan = self.ev_plan
        state = self.charger_state()
        if plan.want_a > 0:
            self.owned = True
        elif (
            self.owned and not self.charging and state.switch_on is not True
            and not (state.uses_buttons and is_session_open(state.status))
        ):
            self.owned = False          # what PowerPilot started has stopped
        # Profile manual (v0.48.0, like EV Smart Charger): a charge started
        # by hand is left alone; only the main fuse still lowers or stops
        # it. What PowerPilot started itself it still stops.
        self.hands_off = (
            self.settings.profile == PROFILE_MANUAL
            and plan.want_a == 0
            and not self.owned
            and plan.reason != REASON_STOPPED
        )
        if self.hands_off:
            ceiling = self.fuse_ceiling_a
            on = self.charging or state.switch_on is True
            setpoint = self.setpoint_a
            if ceiling is None or not on:
                return []
            if ceiling > 0 and (setpoint is None or setpoint <= ceiling):
                return []
            return control_steps(
                ceiling, state, self.memory, self.ev.model, mono_now,
                min_a=self.ev.levels[0], fuse_stop=ceiling == 0,
            )
        return control_steps(
            plan.allowed_a, state, self.memory, self.ev.model, mono_now,
            min_a=self.ev.levels[0], fuse_stop=self.fuse_ceiling_a == 0,
            no_start=plan.reason == REASON_FULL or self.full_watch.holds(mono_now),
        )

    def shutdown_steps(self, mono_now: float) -> list[tuple]:
        """Home Assistant stops (v0.113.0): nobody watches the main fuse for
        a while, so a running charger goes to its lowest current."""
        state = self.charger_state()
        lowest = self.ev.levels[0] if self.ev is not None else None
        if (
            not self.controls or lowest is None or state.current is None
            or not self.charging
            or (state.current_a is not None and state.current_a <= lowest)
        ):
            return []
        if self.ev.model == CHARGER_MODEL_TUYA and state.switch_on:
            return control_steps(lowest, state, self.memory, self.ev.model, mono_now)
        return [set_current_call(state.current, lowest)]    # never a start

    def restore_after_shutdown(self, amps: float) -> list[tuple] | None:
        """A charge started by hand gets back the current it had before Home
        Assistant stopped, within the main fuse (v0.113.0); PowerPilot sets
        its own charges anyway. None: wait for the readings; empty: nothing
        to give back."""
        plan = self.ev_plan
        if plan is None or not self.controls or plan.want_a > 0:
            return []
        if self.charger_power_w is None or self.setpoint_a is None:
            return None
        if not self.hands_off or not self.charging:
            return []
        state = self.charger_state()
        ceiling = self.fuse_ceiling_a
        target = int(amps if ceiling is None else min(amps, ceiling))
        target = level_at_or_below(target, self.ev.levels)
        if target <= self.setpoint_a:
            # The fuse has no room yet: wait (the hub gives up in time).
            return None if self.setpoint_a < amps else []
        return [set_current_call(state.current, target)]

    def device_info(self, entry_id: str) -> DeviceInfo:
        """The device's own Home Assistant device, under PowerPilot's."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_{self.slug}")},
            name=self.name,
            manufacturer=MANUFACTURER,
            model=_TYPE_MODELS.get(self.type, "Device"),
            sw_version=VERSION,
            **via_link(entry_id, self.parent_id),
        )
