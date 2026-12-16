"""PowerPilot hub: reads the house and tells the entities when it changes.

Read only. The hub tracks every mapped entity (and re-reads on a timer as a
backstop), builds snapshots and calls its listeners. The battery planner
(shadow mode) hangs off the same hub; later modules (EV) will too.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import logging
import time

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_SERVICE_REGISTERED
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_BATTERY_CAPACITY,
    CONF_GRID_EXPORT_ENERGY,
    CONF_GRID_IMPORT_ENERGY,
    CONF_GRID_POWER,
    CONF_NOTIFY_SERVICES,
    CONF_PRICE_SENSOR,
    CONF_OUTDOOR_TEMP,
    CONF_WEATHER,
    WEATHER_REFRESH_SECONDS,
    PRICE_REFRESH_SECONDS,
    PRICE_RETRY_SECONDS,
    PRICE_RETRY_TRIES,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_HEAT_PUMP,
    DEVICE_TYPE_SOLAR,
    DEVICE_TYPE_CAR,
    DEVICE_MODE_CONTROL,
    DEVICE_MODE_SHADOW,
    DEVICE_TYPE_EV_CHARGER,
    CONF_HP_ECO_CONTROL,
    CONF_CHARGER_STATUS,
    FUSE_BATTERY_BALANCE_GRACE_SECONDS,
    CONF_BATTERY_CHARGE_ENERGY,
    CONF_BATTERY_DISCHARGE_ENERGY,
    CONF_DEVICE_ENERGY,
    CONF_SOLAR_ENERGY_TODAY,
    CONF_PHASE_CURRENTS,
    DOMAIN,
    MANUFACTURER,
    VERSION,
    UPDATE_INTERVAL_SECONDS,
    REFRESH_MIN_SECONDS,
    has_planner,
)
from .battery_plan import BatteryPlanner, PlanSnapshot
from .live import live_values
from .refresh_gate import RefreshGate
from .devices import (
    devices_from_config,
    effective_config,
)
from .data_files import DAYS, HISTORY
from .data_store import async_open, new_store
from .day_history import DayLog, HourMeter, add_plan
from .lts_backfill import (
    DELAY_MINUTES as LTS_DELAY_MINUTES,
    apply_lts,
    hours_to_check,
    lts_parts,
    missing_parts,
    soc_checked,
    with_soc_battery,
)
from .energy_flow import day_flows
from .battery_cycles import DAYS_SHOWN, average_cycles, cycle_days
from .history import HistoryParts
from .history import dump as dump_history
from .history import load as load_history
from .history_wipe import wipe_day_log, wipe_timed
from .notices import EVENTS as NOTIFY_EVENTS
from .notices import EVENTS_OFF_BY_DEFAULT as NOTIFY_OFF_BY_DEFAULT
from .notices import BatteryView, ChargerView, HouseView, Notifier, RecentNotices
from .problems import ProblemLog
from .day_outcome import KIND_EV, KIND_HEAT_PUMP, DeviceHours, summarize as summarize_outcome
from .health import EntityCheck, HealthInput, MeterWatch, check as check_health, tomorrow_known
from .planner import quarter_windows
from .cars import CarAutoSelect
from .fuse_math import FuseLimit
from .charger_priority import (
    Ranked,
)
from .heat_pump import HeatPumpSnapshot
from .house import HouseReader, HouseSnapshot
from .debug_log import DEBUG_LOG, LOG_DIR_NAME, move_logs
from .heat_pump import _number, energy_to_kwh
from .grid_energy import GridMeters
from .energy_meters import MeterSet, power_parts
from .energy_flow import flow_worth
from .weather import forecast_temps, temps_ahead
from .solar_surplus import (
    BatteryDay,
    GridDay,
    HourlyLoad,
    SolarDay,
    split_export,
    surplus_ahead,
    surplus_by_hour,
)
from .price import (
    PriceCache,
    add_quarters,
    PriceSnapshot,
    build_snapshot,
    keep_known_prices,
    price_read_due,
    price_settings,
)
from .heat_pump_power import (
    controls_eco,
)
from .heat_pump_eco import (
    add_cuts,
    eco_load_cut,
)
from .price_source import (
    PRICE_SOURCE_NORDPOOL,
    PRICE_SOURCE_NOT_MAPPED,
    async_read_price_points,
    hour_start,
)

from .device import Device
from .ev_control import EvControlMixin
from .heat_pump_control import HeatPumpControlMixin
from .month_report import SavingsLedger
from .report_control import ReportMixin
from .solar_learning import SolarLearning

_LOGGER = logging.getLogger(__name__)
# The name notices carry in Home Assistant's logbook (v0.49.0: the hub has
# no ``name``; asking for it failed every logbook write since v0.27.0).
LOGBOOK_NAME = "PowerPilot"
# The history is written at most once a minute (v0.22.0).
HISTORY_SAVE_DELAY_SECONDS = 60


class PowerPilotHub(EvControlMixin, HeatPumpControlMixin, ReportMixin):
    """Shared state for one config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str, config: dict) -> None:
        self.hass = hass
        self.entry_id = entry_id
        device_configs = devices_from_config(config)
        # Solar and battery keys come from the devices (v0.13.0).
        config = effective_config(config, device_configs)
        self.config = config
        # Automatic car selection (v0.17.0).
        self._car_select = CarAutoSelect()
        self.devices: list[Device] = [Device(hass, device) for device in device_configs]
        if self.battery_self_balances:
            # The battery's power sensor can lag the meter: a decrease waits
            # for it (EV Smart Charger v2.56.0). A hard trip never waits.
            for device in self.ev_chargers:
                device.decrease_delay_s = FUSE_BATTERY_BALANCE_GRACE_SECONDS
                device.limiter = device._new_limiter()
        self.house = HouseReader(hass, config)
        self.planner: BatteryPlanner | None = (
            BatteryPlanner(hass, config) if has_planner(config) else None
        )
        # The solar forecast learnt from what the panels gave (v0.85.0);
        # the battery plan takes its solar from the hub.
        self.solar_learning = SolarLearning()
        self._solar_learn_check: tuple | None = None
        if self.planner is not None:
            self.planner.solar_source = self.solar_forecast_by_hour
        # Savings per device for the monthly report (v0.85.0): EV charger
        # sessions (slug -> ev_saving.EvSession) and Eco's estimate.
        self.savings = SavingsLedger()
        self.ev_sessions: dict = {}
        self._ev_meter_last: dict[str, float] = {}
        self.house_snapshot: HouseSnapshot | None = None
        self.price_snapshot = PriceSnapshot()
        self._raw_prices: dict[datetime, float] = {}
        # Spot prices per quarter hour (v0.65.0), empty with hourly prices.
        self._raw_quarters: dict[datetime, float] = {}
        # Each new price read gets a number; the buy and sell prices are
        # worked out once per read (v0.55.0).
        self._prices_version = 0
        self._price_cache = PriceCache()
        # When the core Nord Pool service was last asked (v0.55.0).
        self._prices_read_at: datetime | None = None
        # What a sold kWh earns per hour (v0.40.0).
        self._sell_prices: dict[datetime, float] = {}
        self.price_settings = price_settings(self.config)
        self.price_parts: dict = {}
        self._price_source = PRICE_SOURCE_NOT_MAPPED
        self._listeners: list[Callable[[], None]] = []
        self._refresh_pending = False
        # State changes refresh at most every REFRESH_MIN_SECONDS (v0.55.0).
        self._gate = RefreshGate(REFRESH_MIN_SECONDS)
        self._gate_unsub: Callable[[], None] | None = None
        self._unsubs: list[Callable[[], None]] = []
        # Quick re-reads while the price sensor is not ready at start (v0.12.0).
        self._retry_unsubs: list[Callable[[], None]] = []
        self._retry_tries = 0
        self._logged: dict[str, tuple] = {}
        # Outdoor temperature ahead from the weather forecast (v0.14.0).
        self._temp_forecast: dict[datetime, float] = {}
        # What keeps failing (v0.92.0, ``problems.py``): logged once, then
        # once an hour, shown on the Settings tab's health card.
        self.problems = ProblemLog()
        # Energy meters that stand still while the power runs (v0.92.0).
        self.meter_watch = MeterWatch()
        self.started_at = dt_util.now()
        # The mean outdoor temperature per local day ahead (v0.85.0).
        self.day_mean_temps: dict = {}
        # Solar surplus ahead and solar's worth today (v0.15.0). Without a
        # battery planner the hub learns the house use itself.
        self._hourly_load = HourlyLoad()
        self.solar_day = SolarDay()
        # The battery's use at home and sale today (v0.19.0).
        self.battery_day = BatteryDay()
        # Bought and sold today for the whole house (v0.20.0).
        self.grid_day = GridDay()
        # The grid's energy meters (v0.33.0): bought and sold from them when
        # set; this refresh's increases (kWh, None where not counted).
        self.grid_meters = GridMeters()
        self._grid_delta: tuple[float | None, float | None] = (None, None)
        # Solar's and the battery's energy meters (v0.52.0): where set they
        # count the energy everywhere, the power only shows the live value.
        self.energy_meters = {k: MeterSet() for k in ("solar", "charge", "discharge")}
        self._energy_delta: dict[str, float | None] = {}
        # What is learnt and counted, kept over a restart (v0.22.0).
        # Fixed names since v0.86.0 (``data_files``): a new entry adopts
        # what an earlier one left, nothing is deleted on removal.
        self._store = new_store(hass, HISTORY)
        self._history_asked: float | None = None
        # The battery planner came back from the history file (v0.86.0);
        # else the plan sensor restores it from its attributes, as before.
        self.planner_restored = False
        # Heat pump Control waits a moment after setup (v0.41.1).
        self._started_mono: float | None = None
        self._ev_started_mono: float | None = None
        # Every finished hour per day, ~365 days, to browse back (v0.24.0).
        self.day_log = DayLog()
        self._hour_meter = HourMeter()
        # Each charger's and heat pump's hour in progress (v0.92.0).
        self._device_hours = DeviceHours()
        self._day_store = new_store(hass, DAYS)
        # Notifications to the mobile app (v0.22.0); each kind can be off.
        self.notifier = Notifier(getattr(hass.config, "language", "en"))
        self.recent_notices = RecentNotices()
        # PowerPilot AI / Manual (v0.44.0), PowerPilot's own select.
        self._main_mode = "ai"
        self.notify_enabled: dict[str, bool] = {
            e: e not in NOTIFY_OFF_BY_DEFAULT for e in NOTIFY_EVENTS
        }
        self.surplus: dict[datetime, float] = {}
        self.surplus_today: dict = {}
        self.export_price: float | None = None
        # The main fuse's room for the chargers (v0.16.0).
        self.fuse_limit: FuseLimit | None = None
        # The chargers in the order they get the room (v0.28.0).
        self.charger_order: list[Ranked] = []

    @property
    def plan_snapshot(self) -> PlanSnapshot | None:
        return self.planner.snapshot if self.planner else None

    @property
    def heat_pumps(self) -> list[Device]:
        return [d for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP]

    def eco_counts(self, device: Device) -> bool:
        """Does this heat pump's Eco lower the house use in the battery plan
        (v0.38.0)? Only in Control with an Eco entity, where Eco is set."""
        settings = device.settings
        return bool(
            settings is not None
            and settings.mode == DEVICE_MODE_CONTROL
            and settings.eco_expensive
            and controls_eco(settings.control_type)
            and device.config.get(CONF_HP_ECO_CONTROL)
        )

    def eco_load_cuts(self, current_hour: datetime) -> dict[datetime, float]:
        """kWh less house use per hour from the heat pumps' Eco hours
        (v0.38.0): a little less during Eco, more in the hours after
        (v0.71.0, below zero). Uses the Eco hours of the round before (they
        follow from the plan)."""
        cuts = []
        for device in self.heat_pumps:
            eco = device.eco_plan
            if eco is None or not eco.hours or not self.eco_counts(device):
                continue
            hours = set(eco.hours)
            if device.eco_control.state in ("failed", "by_hand"):
                # Not in Eco this hour after all.
                hours.discard(current_hour)
            cuts.append(eco_load_cut(
                (h for h in hours if h >= current_hour),
                device.settings.eco_during_kwh, device.settings.eco_rebound_kwh,
                device.settings.eco_rebound_hours,
            ))
        return {s: v for s, v in add_cuts(*cuts).items() if s >= current_hour}

    @property
    def battery(self) -> Device | None:
        """The home battery device (one at most)."""
        return next((d for d in self.devices if d.type == DEVICE_TYPE_BATTERY), None)

    def battery_device_info(self, entry_id: str) -> DeviceInfo:
        """The battery's settings and plan sit on the battery device."""
        battery = self.battery
        if battery is not None:
            return battery.device_info(entry_id)
        return DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    def device(self, slug: str) -> Device | None:
        return next((d for d in self.devices if d.slug == slug), None)

    @callback
    def set_device_setting(self, slug: str, key: str, value) -> None:
        """A device setting changed (its own entity): plan again at once."""
        device = self.device(slug)
        if device is not None and device.settings is not None:
            if device.settings.set(key, value):
                self.refresh()

    def quick_charge_plan(self, slug: str, on: bool = True) -> None:
        """The charger's one-tap charge plan (v0.77.0, a switch since
        v0.79.0): on sets tomorrow's car ready, ready time and target, given
        back after its ready time; off gives them back at once."""
        device = self.device(slug)
        if device is None or not device.is_ev or device.settings is None:
            return
        if on:
            changed = device.quick.start(dt_util.now(), device.settings)
        else:
            changed = device.quick.finish(device.settings)
        _LOGGER.info("EV %s: one-tap charge plan %s %s %s (%s)", slug, "on" if on else "off",
                     device.quick.day, device.quick.deadline, ", ".join(changed) or "no change")
        self._store.async_delay_save(self._history_data, 1)
        self.refresh()

    @property
    def heat_pump_snapshot(self) -> HeatPumpSnapshot | None:
        """The first heat pump's reading (the house view draws it)."""
        pumps = self.heat_pumps
        return pumps[0].snapshot if pumps else None

    @property
    def price_unit(self) -> str | None:
        return self.price_snapshot.unit

    @property
    def money_unit(self) -> str | None:
        """The price's money without "/kWh" (v0.85.0), e.g. SEK."""
        unit = self.price_unit
        return unit.split("/")[0].strip() or None if unit else None

    @property
    def price_entity(self) -> str | None:
        return self.config.get(CONF_PRICE_SENSOR)

    def tracked_entities(self) -> list[str]:
        entities = self.house.entities()
        entities += [self.config[k] for k in CONF_PHASE_CURRENTS if self.config.get(k)]
        entities += [
            self.config[k]
            for k in (CONF_GRID_IMPORT_ENERGY, CONF_GRID_EXPORT_ENERGY)
            if self.config.get(k)
        ]
        for device in self.devices:
            entities += device.reader.entities()
        return list(dict.fromkeys(entities))

    def live_entities(self) -> list[str]:
        """What the page's live values follow (v0.57.0): the house's meters
        and every device's entities except cars'."""
        entities = list(self.house.entities())
        for device in self.devices:
            if device.type != DEVICE_TYPE_CAR:
                entities += device.reader.entities()
        return list(dict.fromkeys(entities))

    def live_values(self) -> dict:
        """The page's live values now (v0.57.0): the meters read again,
        nothing planned, counted or written. A device without a power
        sensor keeps its power from the last refresh."""
        devices: dict[str, float | None] = {}
        for device in self.devices:
            if device.type == DEVICE_TYPE_CAR:
                continue
            power = device.reader.live_power_w()
            if power is None and device.snapshot is not None:
                power = device.snapshot.power_w
            devices[device.slug] = power
        return live_values(self.house.read(), devices)

    async def async_setup(self) -> None:
        await self._async_restore_debug_log()
        await self._async_restore_history()
        await self._async_restore_day_log()
        _LOGGER.debug(
            "Setup %s: price sensor %s, %d device(s), battery planner %s",
            VERSION, self.price_entity, len(self.devices),
            "on" if self.planner else "off",
        )
        await self.async_refresh_prices(force=True)
        await self.async_refresh_weather()
        self.refresh()
        # Old days for the solar learning from the recorder (v0.85.0).
        self.hass.async_create_task(self._async_backfill_solar())
        # A solar total from only a daily sensor starts from its statistics
        # sum (v0.86.0).
        self.hass.async_create_task(self._async_seed_solar_totals())
        if self.price_entity and not self._raw_prices:
            self._start_price_retry()
        entities = self.tracked_entities()
        if entities:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, entities, self._async_state_changed
                )
            )
        if self.price_entity:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, [self.price_entity], self._async_price_changed
                )
            )
        self._unsubs.append(
            async_track_time_interval(
                self.hass,
                self._async_interval,
                timedelta(seconds=UPDATE_INTERVAL_SECONDS),
            )
        )
        self._unsubs.append(
            async_track_time_interval(
                self.hass,
                self._async_price_interval,
                timedelta(seconds=PRICE_REFRESH_SECONDS),
            )
        )
        if self.config.get(CONF_WEATHER):
            self._unsubs.append(
                async_track_time_interval(
                    self.hass,
                    self._async_weather_interval,
                    timedelta(seconds=WEATHER_REFRESH_SECONDS),
                )
            )
        # A new hour moves the chart on.
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._async_interval, minute=0, second=5
            )
        )
        # Hours lost or short while Home Assistant was down are corrected
        # from the energy meters' long-term statistics (v0.53.0), a little
        # after each hour's statistics are compiled.
        if self.lts_meter_entities():
            self._unsubs.append(
                async_track_time_change(
                    self.hass, self._async_backfill, minute=LTS_DELAY_MINUTES + 2, second=0
                )
            )

    async def async_unload(self) -> None:
        self._stop_price_retry()
        self._cancel_deferred_refresh()
        try:
            await self._store.async_save(self._history_data())
        except Exception:  # noqa: BLE001 - unloading must not fail on it
            _LOGGER.exception("Saving the history failed")
        try:
            # The hour in progress so far; after a restart the rest of the
            # hour is added to it.
            meter = self._hour_meter
            if meter.start is not None and (meter.seconds > 0 or meter.has_meter):
                self.day_log.add(dt_util.as_local(meter.start), meter.finish())
                self._hour_meter = HourMeter()
            await self._day_store.async_save(self.day_log.dump())
        except Exception:  # noqa: BLE001 - unloading must not fail on it
            _LOGGER.exception("Saving the day log failed")
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._listeners.clear()

    @callback
    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    # ---------- Failures (v0.92.0) ----------

    @contextmanager
    def _guard(self, area: str, what: str) -> Iterator[None]:
        """Run one part of a refresh so that its failure never stops the
        hub: the first failure is logged with its traceback, a part that
        keeps failing once an hour with its count (``problems.py``)."""
        try:
            yield
        except Exception as err:  # noqa: BLE001 - one part must never stop the hub
            self._problem(area, what, err)
        else:
            self._solved(area, what)

    def _problem(self, area: str, what: str, err: Exception, quiet: bool = False) -> None:
        """Note a failure; ``quiet`` keeps it at debug level (a failure that
        is common and harmless, such as prices not out yet)."""
        verdict = self.problems.failed(area, err, dt_util.now())
        if verdict == "first" and not quiet:
            _LOGGER.error("%s", what, exc_info=err)
        elif verdict == "repeat" and not quiet:
            problem = self.problems.get(area)
            _LOGGER.warning(
                "%s again (%d times since %s): %s", what, problem.count,
                dt_util.as_local(problem.first).strftime("%Y-%m-%d %H:%M"), problem.error,
            )
        else:
            _LOGGER.debug("%s: %s", what, err, exc_info=verdict == "first")

    def _solved(self, area: str, what: str) -> None:
        problem = self.problems.ok(area)
        if problem is not None and problem.count > 1:
            _LOGGER.info("Works again after %d failures: %s", problem.count, what)

    # ---------- Health (v0.92.0) ----------

    def _watched_meters(self) -> dict[str, list[str]]:
        entities = {
            "import": [self.config[CONF_GRID_IMPORT_ENERGY]] if self.config.get(CONF_GRID_IMPORT_ENERGY) else [],
            "export": [self.config[CONF_GRID_EXPORT_ENERGY]] if self.config.get(CONF_GRID_EXPORT_ENERGY) else [],
        }
        entities.update(self.energy_meter_entities())
        return entities

    def _watch_meters(self, now: datetime) -> None:
        house = self.house_snapshot
        grid = house.grid_w if house else None
        power = power_parts({
            "solar": house.solar_w if house else None,
            "battery": house.battery_w if house else None,
            "import": None if grid is None else max(0.0, grid),
            "export": None if grid is None else max(0.0, -grid),
        })
        d_imp, d_exp = self._grid_delta
        meters = {"import": d_imp, "export": d_exp, **(self._energy_delta or {})}
        self.meter_watch.step(now, power, meters, self._watched_meters())

    def health(self) -> list[dict]:
        """What is wrong now (``health.py``), for the Settings tab."""
        now = dt_util.now()
        owner: dict[str, str] = {}
        for device in self.devices:
            for entity_id in device.reader.entities():
                owner.setdefault(entity_id, device.slug)
        entities = list(self.tracked_entities())
        for key in (CONF_PRICE_SENSOR, CONF_WEATHER, CONF_OUTDOOR_TEMP):
            if self.config.get(key):
                entities.append(self.config[key])
        checks = []
        for entity_id in dict.fromkeys(entities):
            state = self.hass.states.get(entity_id)
            checks.append(EntityCheck(
                entity_id,
                None if state is None else state.state,
                None if state is None else state.last_changed,
                owner.get(entity_id),
                "price" if entity_id == self.price_entity else None,
            ))
        local = dt_util.as_local(now)
        weather = self.config.get(CONF_WEATHER) or None
        return check_health(HealthInput(
            now=local,
            started_at=dt_util.as_local(self.started_at),
            entities=checks,
            price_sensor=bool(self.price_entity),
            has_price_now=hour_start(now) in self._raw_prices,
            has_tomorrow=tomorrow_known(self._raw_prices, local, dt_util.as_local),
            weather=weather,
            weather_hours=len(self._temp_forecast),
            notify_missing=[
                s for s in self.notify_services if not self.hass.services.has_service("notify", s)
            ],
            stalled=self.meter_watch.stalled(self._watched_meters()),
            problems=self.problems.active(),
        ))

    def _set_raw_prices(
        self, prices: dict[datetime, float], quarters: dict[datetime, float] | None = None
    ) -> None:
        self._raw_prices = prices
        if quarters is not None:
            self._raw_quarters = quarters
        self._prices_version += 1

    async def async_refresh_prices(self, force: bool = False) -> None:
        """Re-read the price sensor (the core Nord Pool needs a service call).

        A sensor with price lists in its attributes is read every time (a
        local read). The core Nord Pool service is only asked when a price
        is missing, on a new day or for tomorrow's prices from 12:45
        (v0.55.0, ``price_read_due``), unless ``force``.
        """
        if not self.price_entity:
            self._price_source = PRICE_SOURCE_NOT_MAPPED
            if self._raw_prices:
                self._set_raw_prices({}, {})
            return
        now = dt_util.now()
        if (
            not force
            and self._price_source == PRICE_SOURCE_NORDPOOL
            and not price_read_due(
                self._prices_read_at, self._raw_prices, now, PRICE_REFRESH_SECONDS
            )
        ):
            return
        if self._price_source == PRICE_SOURCE_NORDPOOL:
            # The time of the attempt: a failed read is not tried again at once.
            self._prices_read_at = now
        try:
            prices, quarters, source = await async_read_price_points(
                self.hass, self.price_entity
            )
        except Exception as err:  # noqa: BLE001 - a broken price sensor must not stop the hub
            # Common before the price integration has started: debug level,
            # but on the health card while it lasts (v0.92.0).
            self._problem("prices", "Reading prices failed", err, quiet=True)
            return
        self._solved("prices", "Reading prices failed")
        kept_prices, kept = keep_known_prices(
            self._raw_prices, prices, hour_start(dt_util.now())
        )
        kept_quarters, _kept = keep_known_prices(
            self._raw_quarters, quarters, hour_start(dt_util.now())
        )
        if kept:
            # The sensor is not ready (or briefly gone): keep what we know.
            _LOGGER.debug(
                "No prices from %s (%s); keeping %d known hours",
                self.price_entity, source, len(kept_prices),
            )
            if kept_prices != self._raw_prices or kept_quarters != self._raw_quarters:
                self._set_raw_prices(kept_prices, kept_quarters)
            return
        self._price_source = source
        if source == PRICE_SOURCE_NORDPOOL:
            self._prices_read_at = now
        if kept_prices != self._raw_prices or kept_quarters != self._raw_quarters:
            self._set_raw_prices(kept_prices, kept_quarters)
        if prices:
            _LOGGER.debug(
                "Prices from %s (%s): %d hours, %s to %s",
                self.price_entity, source, len(prices),
                min(prices).isoformat(), max(prices).isoformat(),
            )
            self._stop_price_retry()
        else:
            _LOGGER.debug("No prices from %s (%s)", self.price_entity, source)

    @callback
    def _start_price_retry(self) -> None:
        """Re-read prices quickly until the price sensor answers: when Home
        Assistant has started, when the Nord Pool service is registered and
        every ``PRICE_RETRY_SECONDS`` for a few minutes."""
        if self._retry_unsubs:
            return
        self._retry_tries = 0
        _LOGGER.debug("No prices at start; retrying every %d s", PRICE_RETRY_SECONDS)

        async def retry(reason: str) -> None:
            if not self._retry_unsubs:
                return
            _LOGGER.debug("Price retry (%s)", reason)
            await self.async_refresh_prices(force=True)
            self.refresh()

        async def on_interval(now) -> None:
            self._retry_tries += 1
            if self._retry_tries >= PRICE_RETRY_TRIES:
                _LOGGER.debug("Still no prices; back to the %d min re-read",
                              PRICE_REFRESH_SECONDS // 60)
                self._stop_price_retry()
            await retry("timer")

        async def on_started(event: Event) -> None:
            await retry("Home Assistant started")

        async def on_service(event: Event) -> None:
            if event.data.get("domain") == "nordpool":
                await retry(f"service nordpool.{event.data.get('service')}")

        self._retry_unsubs.append(
            async_track_time_interval(
                self.hass, on_interval, timedelta(seconds=PRICE_RETRY_SECONDS)
            )
        )
        self._retry_unsubs.append(
            self.hass.bus.async_listen(EVENT_SERVICE_REGISTERED, on_service)
        )
        if self.hass.state != CoreState.running:
            self._retry_unsubs.append(
                self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STARTED, on_started)
            )

    @callback
    def _stop_price_retry(self) -> None:
        unsubs, self._retry_unsubs = self._retry_unsubs, []
        for unsub in unsubs:
            unsub()

    def _log_change(self, key: str, value: tuple, message: str, *args) -> None:
        """Log only when ``value`` changed since the last time (debug file)."""
        if self._logged.get(key) != value:
            self._logged[key] = value
            _LOGGER.debug(message, *args)

    @property
    def debug_log_enabled(self) -> bool:
        return DEBUG_LOG.enabled

    @property
    def debug_log_path(self) -> str | None:
        return DEBUG_LOG.path

    async def _async_restore_debug_log(self) -> None:
        """Turn the debug file on before the first price read when the switch
        was on before the restart, so the start is in the file too (the
        switch itself is set up later)."""
        try:
            from homeassistant.helpers.restore_state import RestoreStateData

            data = await RestoreStateData.async_get_instance(self.hass)
            stored = data.last_states.get(f"switch.{DOMAIN}_debug_log")
        except Exception:  # noqa: BLE001 - best effort
            _LOGGER.debug("The debug log switch's last state was not read", exc_info=True)
            return
        if stored is not None and stored.state.state == "on":
            await self.async_set_debug_log(True)

    async def async_set_debug_log(self, enabled: bool) -> None:
        """Switch the debug file on or off (``switch.powerpilot_debug_log``)."""
        if enabled:
            # In the config folder since v0.86.0, so an update through HACS
            # (which replaces the integration's folder) keeps the files.
            directory = self.hass.config.path(LOG_DIR_NAME)
            await self.hass.async_add_executor_job(
                move_logs, self.hass.config.path("custom_components", DOMAIN, "logs"), directory
            )
            if DEBUG_LOG.enable(directory):
                _LOGGER.info("Debug log on: %s", DEBUG_LOG.path)
                self._logged.clear()
        elif DEBUG_LOG.enabled:
            _LOGGER.info("Debug log off")
            await self.hass.async_add_executor_job(DEBUG_LOG.disable)

    def _price_unit(self) -> str | None:
        state = self.hass.states.get(self.price_entity) if self.price_entity else None
        if state is None:
            return None
        return state.attributes.get("unit_of_measurement")

    @property
    def battery_capacity_kwh(self) -> float | None:
        """The home battery size set in PowerPilot (v0.36.0), None without one."""
        if self.planner is None:
            # No plan (no price sensor): the size is still the device's
            # (v0.51.0, battery cycles).
            size = _number(self.config.get(CONF_BATTERY_CAPACITY))
            return size if size and size > 0 else None
        return self.planner.spec.capacity_kwh or None

    @property
    def battery_min_soc(self) -> float | None:
        """The lowest level the battery plan keeps (v0.36.0)."""
        return self.planner.spec.min_soc if self.planner else None

    @property
    def battery_mode(self) -> str | None:
        # Shadow in effect with the inverter's own AI (v0.44.0).
        return self.planner.effective_mode if self.planner else None

    @callback
    def set_battery_mode(self, mode: str) -> None:
        """The battery's mode changed (select entity): plan again at once."""
        if self.planner is not None and self.planner.set_mode(mode):
            self.refresh()

    @property
    def main_mode(self) -> str:
        """Always PowerPilot AI since v0.73.0 (the main mode AI / Manual of
        v0.44.0 is gone); the planner keeps its Manual for its tests."""
        return self._main_mode

    @property
    def battery_strategy(self) -> str | None:
        return self.planner.strategy if self.planner else None

    @callback
    def set_battery_strategy(self, strategy: str) -> None:
        """The battery strategy changed (select entity, v0.43.0): plan again."""
        if self.planner is not None and self.planner.set_strategy(strategy):
            self.refresh()

    # ---------- Inverter profiles (v0.69.0) ----------

    def inverter_profiles(self, action: str, profile_id: str | None = None,
                          name: str | None = None, strategy: str | None = None) -> dict:
        """Add / change / remove / pick an inverter profile (the page's
        websocket ``powerpilot/inverter_profiles``). Raises ValueError with
        a code when the request is not valid."""
        if self.planner is None:
            raise ValueError("no_battery")
        learning = self.planner.learning
        if action == "add":
            profile = learning.add_profile(name, strategy or "profit")
        elif action == "update":
            profile = learning.update_profile(profile_id, name=name, strategy=strategy)
        elif action == "remove":
            learning.remove_profile(profile_id)
            profile = None
        elif action == "select":
            if learning.profile(profile_id) is None:
                raise ValueError("not_found")
            learning.select(profile_id)
            profile = learning.profile(profile_id)
        else:
            raise ValueError("action")
        self.changed_inverter_profiles()
        return {"profile": profile, "profiles": learning.profiles, "active": learning.active}

    @callback
    def select_inverter_profile(self, name: str) -> None:
        """The inverter profile select entity picked a profile by name."""
        if self.planner is not None and self.planner.learning.select_name(name):
            self.changed_inverter_profiles()

    def changed_inverter_profiles(self) -> None:
        if self.planner is None:
            return
        self.planner.changed_learning()
        self._store.async_delay_save(self._history_data, 1)
        self.refresh()

    @callback
    def set_covers_ev(self, value: bool) -> None:
        """The battery may / may not cover EV charging: plan again at once."""
        if self.planner is not None and self.planner.set_covers_ev(value):
            self.refresh()

    @callback
    def set_planner_setting(self, key: str, value: float) -> None:
        """A planner setting changed (number entity): plan again at once."""
        if self.planner is not None and self.planner.set_setting(key, value):
            self.refresh()

    @callback
    def schedule_refresh(self) -> None:
        """Refresh once soon (many restored settings at start)."""
        if self._refresh_pending:
            return
        self._refresh_pending = True

        @callback
        def run() -> None:
            self._refresh_pending = False
            self.refresh()

        self.hass.loop.call_soon(run)

    @property
    def energy_split(self):
        """Solar and battery power split into home use and export (v0.19.0)."""
        house = self.house_snapshot
        if house is None or house.grid_w is None:
            return None
        return split_export(house.grid_w, house.solar_w, house.battery_w, house.house_w)

    @property
    def has_import_meter(self) -> bool:
        return bool(self.config.get(CONF_GRID_IMPORT_ENERGY))

    @property
    def has_export_meter(self) -> bool:
        return bool(self.config.get(CONF_GRID_EXPORT_ENERGY))

    @property
    def has_grid_meter(self) -> bool:
        """A grid power sensor or a grid energy meter (v0.33.0)."""
        return bool(
            self.config.get(CONF_GRID_POWER) or self.has_import_meter or self.has_export_meter
        )

    def _meter_kwh(self, key: str) -> float | None:
        entity = self.config.get(key)
        state = self.hass.states.get(entity) if entity else None
        if state is None:
            return None
        return energy_to_kwh(
            _number(state.state), state.attributes.get("unit_of_measurement")
        )

    def _entity_kwh(self, entity: str | None) -> float | None:
        state = self.hass.states.get(entity) if entity else None
        if state is None:
            return None
        return energy_to_kwh(
            _number(state.state), state.attributes.get("unit_of_measurement")
        )

    def energy_meter_entities(self) -> dict[str, list[str]]:
        """The energy meters per part (v0.52.0): solar only when every solar
        device has one (else the power counts for all of them); the
        battery's charged and discharged meters each on their own."""
        out: dict[str, list[str]] = {"solar": [], "charge": [], "discharge": []}
        solars = [d for d in self.devices if d.type == DEVICE_TYPE_SOLAR]
        # A solar device's lifetime total, else its daily sensor (v0.86.0;
        # a drop at the start of the day is a reset in ``MeterDelta``).
        found = [
            d.config.get(CONF_DEVICE_ENERGY) or d.config.get(CONF_SOLAR_ENERGY_TODAY)
            for d in solars
        ]
        if solars and all(found):
            out["solar"] = found
        battery = next((d for d in self.devices if d.type == DEVICE_TYPE_BATTERY), None)
        if battery is not None:
            for part, key in (
                ("charge", CONF_BATTERY_CHARGE_ENERGY), ("discharge", CONF_BATTERY_DISCHARGE_ENERGY)
            ):
                if battery.config.get(key):
                    out[part] = [battery.config[key]]
        return out

    @property
    def battery_metered(self) -> bool:
        meters = self.energy_meter_entities()
        return bool(meters["charge"] or meters["discharge"])

    def _read_energy_meters(self, now: datetime) -> dict[str, float | None]:
        """Solar's and the battery's meters' increases since the last
        refresh (kWh, None where not counted)."""
        today = dt_util.as_local(now).date()
        out = {}
        for part, entities in self.energy_meter_entities().items():
            out[part] = self.energy_meters[part].step(
                {e: self._entity_kwh(e) for e in entities}, today
            )
        return out

    def _meter_parts(self) -> dict[str, float]:
        """This refresh's energy meter increases per part (kWh, v0.52.0)."""
        d_imp, d_exp = self._grid_delta
        parts = {"import": d_imp, "export": d_exp, **(self._energy_delta or {})}
        return {k: v for k, v in parts.items() if v is not None}

    def _read_grid_meters(self, now: datetime) -> tuple[float | None, float | None]:
        """The energy meters' increases since the last refresh (kWh)."""
        if not (self.has_import_meter or self.has_export_meter):
            return None, None
        return self.grid_meters.step(
            self._meter_kwh(CONF_GRID_IMPORT_ENERGY),
            self._meter_kwh(CONF_GRID_EXPORT_ENERGY),
            dt_util.as_local(now).date(),
            self.config.get(CONF_GRID_IMPORT_ENERGY),
            self.config.get(CONF_GRID_EXPORT_ENERGY),
        )

    @property
    def has_solar(self) -> bool:
        return any(d.type == DEVICE_TYPE_SOLAR for d in self.devices)

    def _update_solar(
        self, now: datetime, current_hour: datetime, prices: dict[datetime, float]
    ) -> None:
        """Solar surplus per hour ahead (forecast minus house use) and the
        worth of the solar used at home and sold today (v0.15.0)."""
        house = self.house_snapshot
        outdoor = self.outdoor_temp()
        # The sell price (spot + grid benefit, v0.40.0) is what sold power earns.
        self.export_price = self._sell_prices.get(current_hour)
        if self.planner is None and house is not None:
            self._hourly_load.add(
                now, current_hour, house.house_w, outdoor,
                parts_w=power_parts({
                    "solar": house.solar_w,
                    "battery": house.battery_w,
                    "import": None if house.grid_w is None else max(0.0, house.grid_w),
                    "export": None if house.grid_w is None else max(0.0, -house.grid_w),
                }),
                meter_kwh=self._meter_parts(),
            )
        # Bought and sold: from the energy meters where set (v0.33.0), else
        # from the grid power.
        meter_imp, meter_exp = self.has_import_meter, self.has_export_meter
        self.grid_day.source = (
            "meter" if meter_imp and meter_exp else "mixed" if meter_imp or meter_exp else "power"
        )
        if house is not None and house.grid_w is not None and not (meter_imp and meter_exp):
            self.grid_day.add(
                now,
                0.0 if meter_imp else max(0.0, house.grid_w),
                0.0 if meter_exp else max(0.0, -house.grid_w),
                prices.get(current_hour), self.export_price,
            )
        d_imp, d_exp = self._grid_delta
        if d_imp is not None or d_exp is not None:
            self.grid_day.add_kwh(
                now, d_imp, d_exp, prices.get(current_hour), self.export_price
            )
        # Export is solar only up to what the solar has left after the
        # house; the rest is the battery's (v0.19.0).
        split = self.energy_split
        if split is not None and split.battery_export_w is not None:
            self.battery_day.add(
                now, split.battery_home_w, split.battery_export_w,
                prices.get(current_hour), self.export_price,
            )
        if not self.has_solar:
            self.surplus, self.surplus_today = {}, {}
            return
        if split is not None and split.solar_export_w is not None:
            self.solar_day.add(
                now, split.solar_self_use_w, split.solar_export_w,
                prices.get(current_hour), self.export_price,
            )
        starts = sorted(s for s in prices if s >= current_hour)
        if not starts:
            starts = [current_hour + timedelta(hours=i) for i in range(24)]
        with self._guard("solar_learning", "Solar learning failed"):
            self._update_solar_learning(now)
        solar = self.solar_forecast_by_hour(starts)
        profile = self.planner.load if self.planner is not None else self._hourly_load.profile
        temps = temps_ahead(starts, self._temp_forecast, outdoor)
        load = {
            s: profile.estimate(dt_util.as_local(s).hour, temps.get(s)) for s in starts
        }
        self.surplus = surplus_by_hour(solar, load)
        self.surplus_today = surplus_ahead(
            self.surplus, prices, self._sell_prices, dt_util.as_local(current_hour).date()
        )

    @callback
    def refresh(self) -> None:
        # Whatever asked for it, this refresh reads the latest states: a
        # refresh waiting for the gate is not needed any more.
        self._gate.ran(time.monotonic())
        self._cancel_deferred_refresh()
        for device in self.devices:
            device.read()
        self.house_snapshot = self.house.read()
        # Buy and sell prices from their parts (v0.40.0): the buy price for
        # what is bought (plans, costs), the sell price for what is sold.
        prices, self._sell_prices = self._price_cache.get(
            self._prices_version, self.price_settings, self._raw_prices, dt_util.as_local,
            spot_quarters=self._raw_quarters,
        )
        now = dt_util.now()
        current_hour = hour_start(now)
        self.price_snapshot = add_quarters(
            build_snapshot(
                prices, current_hour, self._price_unit(), self._price_source,
                sell=self._sell_prices, spot=self._raw_prices,
            ),
            self._price_cache.buy_quarters, self._price_cache.sell_quarters,
            dt_util.as_local(now),
        )
        self.price_parts = self.price_settings.parts(dt_util.as_local(current_hour))
        self._log_change(
            "price", (self._price_source, len(self.price_snapshot.hours)),
            "Price snapshot: source %s, %d hours ahead, now %s",
            self._price_source, len(self.price_snapshot.hours), self.price_snapshot.current,
        )
        self._grid_delta = (None, None)
        with self._guard("grid_meters", "Reading the grid energy meters failed"):
            self._grid_delta = self._read_grid_meters(now)
        self._energy_delta = {}
        with self._guard("energy_meters", "Reading the solar / battery energy meters failed"):
            self._energy_delta = self._read_energy_meters(now)
        with self._guard("meter_watch", "Watching the energy meters failed"):
            self._watch_meters(now)
        with self._guard("solar", "Solar surplus failed"):
            self._update_solar(now, current_hour, prices)
        for device in self.devices:
            with self._guard(f"schedule:{device.slug}", "Heat pump schedule failed"):
                device.update_plan(current_hour, prices, self.surplus, self._sell_prices)
            plan = device.plan
            if plan is not None:
                self._log_change(
                    f"hp_{device.slug}", (plan.state, plan.reason, plan.planned_hours),
                    "Heat pump %s: %s (%s), %.2f h planned until %s",
                    device.slug, plan.state, plan.reason, plan.planned_hours,
                    plan.planned_until,
                )
        with self._guard("cars", "Car selection failed"):
            self._update_cars()
        with self._guard("ev", "EV charging failed"):
            self._update_ev(now, current_hour, prices)
        with self._guard("ev_sessions", "EV sessions failed"):
            self._update_ev_sessions(now)
        if self.planner is not None:
            ev_kwh, ev_w = self._ev_charging()
            with self._guard("battery_plan", "Battery plan failed"):
                self.planner.update(
                    now, self.house_snapshot, prices, current_hour, ev_kwh, ev_w,
                    self.outdoor_temp(), self._temp_forecast,
                    eco_cut=self.eco_load_cuts(current_hour),
                    sell=self._sell_prices,
                    meter_kwh=self._meter_parts(),
                    quarters=self._price_cache.buy_quarters,
                    sell_quarters=self._price_cache.sell_quarters,
                )
            snap = self.planner.snapshot
            if snap is not None:
                self._log_change(
                    "battery", (snap.action, snap.reason, current_hour),
                    "Battery plan %s: %s (%s), %d hours, saving %s, EV %s kWh",
                    current_hour.strftime("%H:%M"), snap.action, snap.reason,
                    len(snap.hours), snap.saving, snap.ev_kwh,
                )
        with self._guard("eco", "Heat pump Eco failed"):
            self._update_eco(current_hour, prices)
        with self._guard("eco_estimate", "Eco estimate failed"):
            self._note_eco_hours(current_hour)
        with self._guard("day_log", "Day log failed"):
            self._update_day_log(now, current_hour, prices)
        # Keep what was learnt and counted: at most once a minute (a delayed
        # save restarts its timer on every call, so it is only asked for
        # once a minute) and when Home Assistant stops.
        mono = time.monotonic()
        if self._history_asked is None or mono - self._history_asked >= HISTORY_SAVE_DELAY_SECONDS:
            self._history_asked = mono
            self._store.async_delay_save(self._history_data, 1)
        with self._guard("notices", "Notifications failed"):
            self._send_notices(now)
        for listener in list(self._listeners):
            listener()

    # ---------- History over a restart (v0.22.0) ----------

    def _history_parts(self) -> HistoryParts:
        return HistoryParts(
            hourly_load=self._hourly_load,
            days={"solar": self.solar_day, "battery": self.battery_day, "grid": self.grid_day},
            running={d.slug: d.running_power for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP},
            eco={d.slug: d.eco_control for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP},
            power={d.slug: d.power_control for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP},
            latches={d.slug: d.latch for d in self.ev_chargers},
            quick={d.slug: d.quick for d in self.ev_chargers},
            notices=self.recent_notices,
            meters=self.grid_meters,
            energy_meters=self.energy_meters,
            inverter=self.planner.learning if self.planner is not None else None,
            solar_learning=self.solar_learning,
            savings=self.savings,
            sessions=self.ev_sessions,
        )

    def export_history(self) -> dict:
        """The history file's data as it would be saved now (v0.87.0)."""
        return self._history_data()

    def export_days(self) -> dict:
        """The day log's data (v0.87.0)."""
        return self.day_log.dump()

    def _history_data(self) -> dict:
        data = dump_history(self._history_parts())
        # The battery planner's learning (v0.86.0): load profile, plan
        # history, days and battery cost, kept in the file rather than only
        # in the plan sensor's restored state.
        if self.planner is not None:
            data["planner"] = self.planner.dump()
        data["solar_meters"] = {
            d.slug: d.solar_meter.dump() for d in self.devices if d.solar_meter is not None
        }
        return data

    async def _async_restore_history(self) -> None:
        try:
            data = await async_open(self._store, self.entry_id)
        except Exception:  # noqa: BLE001 - a broken file is a fresh start
            _LOGGER.exception("Reading the history failed")
            return
        if data:
            today = dt_util.now().date()
            self._hourly_load = load_history(self._history_parts(), data, today)
            if self.planner is not None:
                self.planner_restored = self.planner.restore_dump(data.get("planner"))
            for device in self.devices:
                if device.solar_meter is not None:
                    device.solar_meter.load((data.get("solar_meters") or {}).get(device.slug), today)
            _LOGGER.debug("History restored: %s", sorted(data))

    # ---------- History per day (v0.24.0) ----------

    def _update_day_log(
        self, now: datetime, current_hour: datetime, prices: dict[datetime, float]
    ) -> None:
        """Measure the hour in progress; a finished hour goes into the day
        log with what the battery planner planned and did in it."""
        house = self.house_snapshot
        grid = house.grid_w if house else None
        values = {
            "import": max(0.0, grid) if grid is not None else None,
            "export": max(0.0, -grid) if grid is not None else None,
            "solar": house.solar_w if house else None,
            "house": house.house_w if house else None,
            "battery": house.battery_w if house else None,
        }
        start = self._hour_meter.start
        devices_done = self._device_hours.add(now, current_hour, self._device_readings(current_hour))
        # Energy bought / sold costs / earns the quarter's price (v0.65.0).
        local = dt_util.as_local(now)
        quarter = local.replace(minute=local.minute - local.minute % 15, second=0, microsecond=0)
        done = self._hour_meter.add(
            now, current_hour, values, prices.get(current_hour),
            self._sell_prices.get(current_hour),
            house.battery_soc if house else None,
            price_now=self._price_cache.buy_quarters.get(quarter),
            spot_now=self._price_cache.sell_quarters.get(quarter),
        )
        # The energy meters' increases go to the hour now (v0.33.0) and,
        # since v0.52.0, to its 5-minute split too, with solar's and the
        # battery's meters: a meter wins over the power wherever it is set.
        d_imp, d_exp = self._grid_delta
        others = {k: v for k, v in (self._energy_delta or {}).items() if v is not None}
        if d_imp is not None or d_exp is not None or others:
            self._hour_meter.add_kwh(d_imp, d_exp, others, at=now)
        if done is None or start is None:
            return
        plan_hour = None
        if self.planner is not None:
            for h in list(getattr(self.planner, "_history", None) or []):
                try:
                    if datetime.fromisoformat(h.get("start")) == start:
                        plan_hour = h
                except (TypeError, ValueError):
                    continue
        if devices_done is not None and devices_done[0] == start and devices_done[1]:
            done = {**done, "devices": devices_done[1]}
        self.day_log.add(dt_util.as_local(start), add_plan(done, plan_hour))
        self.day_log.prune(dt_util.as_local(now).date())
        with self._guard("savings", "Booking the hour's savings failed"):
            self._book_hour_savings(start, done)
        self._day_store.async_delay_save(self.day_log.dump, 5)

    def _device_readings(self, current_hour: datetime) -> dict[str, dict]:
        """What each EV charger and heat pump does now and was planned to
        do this hour, for plan against outcome (v0.92.0)."""
        out: dict[str, dict] = {}
        for device in self.devices:
            snap = device.snapshot
            power = getattr(snap, "power_w", None) if snap is not None else None
            if device.type == DEVICE_TYPE_EV_CHARGER:
                plan = device.ev_plan
                planned = None
                if plan is not None and plan.state is not None:
                    planned = plan.kwh_by_hour().get(current_hour, 0.0)
                out[device.slug] = {"kind": KIND_EV, "power_w": power, "plan_kwh": planned}
            elif device.type == DEVICE_TYPE_HEAT_PUMP:
                settings = device.settings
                mode = settings.mode if settings is not None else None
                eco = device.eco_plan
                out[device.slug] = {
                    "kind": KIND_HEAT_PUMP, "power_w": power,
                    "plan_eco": bool(eco.now) if eco is not None and mode in (DEVICE_MODE_SHADOW, DEVICE_MODE_CONTROL) else None,
                    # Eco held is only known where PowerPilot sends it.
                    "eco": device.eco_actual if mode == DEVICE_MODE_CONTROL else None,
                }
        return out

    def day_outcome(self, day: date) -> dict:
        """Plan against outcome for the whole house on ``day`` (v0.92.0,
        ``day_outcome.summarize``): its finished hours."""
        names = {d.slug: d.name for d in self.devices}
        result = summarize_outcome(self.day_log.hours(day), names)
        result.update({"date": day.isoformat(), "today": day == dt_util.now().date(), "unit": self.money_unit})
        return result

    def _today_records(self) -> list[dict]:
        """Today's day log hours and the hour in progress."""
        today = dt_util.now().date()
        records = list(self.day_log.hours(today).values())
        meter = self._hour_meter
        if meter.start is not None and dt_util.as_local(meter.start).date() == today:
            records.append(meter.finish())
        return records

    @property
    def worth_today(self) -> dict | None:
        """Solar and battery used at home and sold today from the flows
        (v0.52.0), so they follow the energy meters where set; None
        without the grid's amounts (then the power counters stand)."""
        return flow_worth(self._today_records())

    @property
    def flows_today(self) -> dict | None:
        """Where today's energy went (v0.46.0): the day log's hours of today
        and the hour in progress, split per 5 minutes."""
        return day_flows(self._today_records())

    @property
    def battery_cycles(self) -> dict | None:
        """Home battery cycles per day (v0.51.0): energy taken out of the
        battery over its size, today (with the hour in progress) and the
        last 30 days from the day log. None without a home battery."""
        if not any(d.type == "battery" for d in self.devices):
            return None
        capacity = self.battery_capacity_kwh
        today = dt_util.now().date()
        today_hours = list(self.day_log.hours(today).values())
        meter = self._hour_meter
        if meter.start is not None and dt_util.as_local(meter.start).date() == today:
            today_hours.append(meter.finish())
        days = {}
        for back in range(1, DAYS_SHOWN):
            day = today - timedelta(days=back)
            hours = self.day_log.hours(day)
            if hours:
                days[day] = list(hours.values())
        entries = cycle_days(days, today, today_hours, capacity)
        now = entries[-1] if entries and entries[-1]["date"] == today.isoformat() else None
        return {
            "capacity_kwh": capacity,
            "today": now["cycles"] if now else None,
            "discharged_today_kwh": now["discharged_kwh"] if now else None,
            "average": average_cycles(entries, today),
            "days": entries,
        }

    # ---------- Hours from the long-term statistics (v0.53.0) ----------

    def lts_meter_entities(self) -> dict[str, list[str]]:
        """The configured energy meters per part (``energy_meters.PARTS``)
        whose hourly sums can correct the day log."""
        meters = self.energy_meter_entities()
        out = {
            "import": [self.config[CONF_GRID_IMPORT_ENERGY]] if self.config.get(CONF_GRID_IMPORT_ENERGY) else [],
            "export": [self.config[CONF_GRID_EXPORT_ENERGY]] if self.config.get(CONF_GRID_EXPORT_ENERGY) else [],
            "solar": list(meters["solar"]),
            "charge": list(meters["charge"]),
            "discharge": list(meters["discharge"]),
        }
        return {k: v for k, v in out.items() if v}

    async def _async_seed_solar_totals(self) -> None:
        """Seed each solar device's own lifetime count (daily sensor only,
        ``solar_meters``) once from the daily sensor's long-term statistics
        sum. Best effort: without the recorder or a sum it counts from now."""
        wanted = [
            d for d in self.devices
            if d.solar_meter is not None and not d.solar_meter.seeded
            and d.config.get(CONF_SOLAR_ENERGY_TODAY) and not d.config.get(CONF_DEVICE_ENERGY)
        ]
        if not wanted or "recorder" not in self.hass.config.components:
            return
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import get_last_statistics
        except ImportError:  # pragma: no cover - no recorder
            return
        for device in wanted:
            entity_id = device.config[CONF_SOLAR_ENERGY_TODAY]
            try:
                stats = await get_instance(self.hass).async_add_executor_job(
                    get_last_statistics, self.hass, 1, entity_id, True, {"sum"}
                )
            except Exception:  # noqa: BLE001 - the seed is a bonus
                _LOGGER.debug("No statistics sum for %s", entity_id)
                continue
            rows = (stats or {}).get(entity_id) or []
            total = _number(rows[0].get("sum")) if rows else None
            if device.solar_meter.seed(total):
                _LOGGER.debug("Solar total of %s seeded with %.1f kWh", device.slug, total)
                self.schedule_history_save()

    async def _async_backfill_solar(self) -> None:
        with self._guard("solar_history", "Solar learning from the history failed"):
            await self.async_backfill_solar_learning()

    async def _async_backfill(self, now=None) -> None:
        with self._guard("backfill", "Correcting hours from the statistics failed"):
            await self.async_backfill()

    async def async_backfill(self) -> int:
        """Correct the recent hours that are missing or short in the day log
        with the energy meters' hourly sums; returns how many changed."""
        meters = self.lts_meter_entities()
        if not meters:
            return 0
        now = dt_util.utcnow()
        today = dt_util.as_local(now).date()
        log_hours: dict[datetime, dict] = {}
        for day in (today - timedelta(days=1), today):
            log_hours.update(
                {s.astimezone(timezone.utc): r for s, r in self.day_log.hours(day).items()}
            )
        current = self._hour_meter.start
        starts = hours_to_check(
            now, log_hours, current.astimezone(timezone.utc) if current else None
        )
        if not starts:
            return 0
        from .day_view import async_energy_sums
        from .grid_energy import energy_changes

        ids = sorted({e for entities in meters.values() for e in entities})
        sums = await async_energy_sums(
            self.hass, ids, starts[0] - timedelta(hours=1), starts[-1] + timedelta(hours=1)
        )
        energy: dict[str, dict] = {}
        for part, entities in meters.items():
            if not all(sums.get(e) for e in entities):
                continue
            total: dict = {}
            seen: dict = {}
            for entity in entities:
                for when, kwh in energy_changes(sums[entity]).items():
                    total[when] = total.get(when, 0.0) + kwh
                    seen[when] = seen.get(when, 0) + 1
            # An hour counts only where every meter of the part has it.
            energy[part] = {w: v for w, v in total.items() if seen[w] == len(entities)}
        prices, _sell = self._price_cache.get(
            self._prices_version, self.price_settings, self._raw_prices, dt_util.as_local
        )
        changed = 0
        for start in starts:
            record = log_hours.get(start)
            parts = lts_parts(start, energy)
            # A battery meter without statistics for the hour: its energy
            # from the battery's level (v0.58.0).
            if self.planner is not None:
                soc_kwh = self.planner.soc_battery_kwh(dt_util.as_local(start))
                parts = with_soc_battery(meters, parts, soc_kwh)
                # Battery sums that contradict the level (v0.65.0): the
                # level wins, so battery and house are not booked as ~0.
                parts, contradicted = soc_checked(meters, parts, soc_kwh)
                if contradicted:
                    _LOGGER.debug(
                        "Hour %s: battery statistics (charge %s, discharge %s) contradict the level (%s kWh); using the level",
                        dt_util.as_local(start).strftime("%Y-%m-%d %H:%M"),
                        lts_parts(start, energy).get("charge"),
                        lts_parts(start, energy).get("discharge"), round(soc_kwh, 2),
                    )
            # Correct an hour only when every meter has its statistics
            # (v0.58.0): else try again next hour.
            missing = missing_parts(meters, parts)
            if missing:
                _LOGGER.debug(
                    "Hour %s not corrected yet: no statistics for %s (%s)",
                    dt_util.as_local(start).strftime("%Y-%m-%d %H:%M"),
                    ", ".join(missing),
                    ", ".join(e for p in missing for e in meters.get(p, [])),
                )
                continue
            fixed = apply_lts(
                record, parts, prices.get(start), self._sell_prices.get(start)
            )
            if fixed is None:
                continue
            if self.planner is not None and fixed.get("import_kwh") is not None:
                grid = (fixed.get("import_kwh") or 0.0) - (fixed.get("export_kwh") or 0.0)
                entry = self.planner.correct_hour(
                    dt_util.as_local(start), grid, fixed.get("battery_kwh")
                )
                if entry is not None:
                    for key in ("actual", "saving_actual"):
                        if entry.get(key) is not None:
                            fixed[key] = entry[key]
            local = dt_util.as_local(start)
            self.day_log.days.setdefault(local.date().isoformat(), {})[local.isoformat()] = fixed
            changed += 1
            _LOGGER.debug(
                "Hour %s corrected from the statistics (%s): %s",
                local.strftime("%Y-%m-%d %H:00"), "short" if record else "missing",
                {p: fixed.get(f"{p}_kwh") for p in ("import", "export", "solar", "house", "battery")},
            )
        if changed:
            self._day_store.async_delay_save(self.day_log.dump, 5)
            self.refresh()
        return changed

    # ---------- Delete history (v0.68.0) ----------

    def delete_history(self, categories: set[str], cut: date | None) -> dict[str, int]:
        """Delete PowerPilot's own history (``history_wipe.py``): the
        categories asked for, before the local day ``cut`` (all without it).
        Settings, devices and Home Assistant's statistics stay. Returns how
        much went per part."""
        out: dict[str, int] = {}
        if categories & {"plan", "measured"}:
            self.day_log.days, out["day_log_hours"] = wipe_day_log(
                self.day_log.days, cut,
                measured="measured" in categories, plan="plan" in categories,
            )
            self._day_store.async_delay_save(self.day_log.dump, 1)
        if self.planner is not None:
            out.update(self.planner.wipe(categories, cut))
        if "load_profile" in categories:
            # The profile learnt without a battery planner; the hour in
            # progress starts over too.
            self._hourly_load = HourlyLoad()
            out["load_profile"] = 1
        if "measured" in categories:
            # The savings per device (v0.85.0) and the solar learning
            # follow the measured hours.
            out["savings_days"] = self.savings.wipe(cut)
            if cut is None:
                out["solar_days"] = len(self.solar_learning.days)
                self.solar_learning.wipe()
        if "notices" in categories:
            self.recent_notices.items, out["notices"] = wipe_timed(
                self.recent_notices.items, cut, "time", dt_util.as_local
            )
        self._store.async_delay_save(self._history_data, 1)
        _LOGGER.info(
            "History deleted (%s, before %s): %s",
            ", ".join(sorted(categories)), cut.isoformat() if cut else "all", out,
        )
        self.refresh()
        return out

    async def _async_restore_day_log(self) -> None:
        try:
            data = await async_open(self._day_store, self.entry_id)
        except Exception:  # noqa: BLE001 - a broken file is a fresh start
            _LOGGER.exception("Reading the day log failed")
            return
        self.day_log = DayLog.load(data, dt_util.now().date())

    # ---------- Notifications to the mobile app (v0.22.0) ----------

    @property
    def notify_services(self) -> list[str]:
        services = self.config.get(CONF_NOTIFY_SERVICES) or []
        if isinstance(services, str):
            services = [services]
        return [str(s).removeprefix("notify.") for s in services if s]

    def set_notify(self, event: str, on: bool) -> None:
        if event in self.notify_enabled:
            self.notify_enabled[event] = bool(on)

    def _house_view(self, now: datetime) -> HouseView:
        chargers = []
        for device in self.ev_chargers:
            plan = device.ev_plan
            deadline = plan.deadline if plan else None
            today_state = self.hass.states.get(f"sensor.{DOMAIN}_{device.slug}_charged_today")
            chargers.append(ChargerView(
                slug=device.slug,
                name=device.name,
                charging=device.charging,
                power_w=device.charger_power_w,
                charged_today_kwh=_number(today_state.state) if today_state else None,
                car=device.car.name if device.car else None,
                target=plan.target_soc if plan else None,
                deadline=dt_util.as_local(deadline) if deadline else None,
                reached=deadline is not None and device.latch.deadline == deadline,
                needed_kwh=plan.needed_kwh if plan else None,
                planned_kwh=sum(plan.kwh_by_hour().values()) if plan and plan.planned else (0.0 if plan else None),
                connected=device.connected,
                has_status=bool(device.config.get(CONF_CHARGER_STATUS)),
            ))
        tomorrow = (now + timedelta(days=1)).date()
        limit = self.fuse_limit
        trip = self.fuse_trip()
        return HouseView(
            now=now,
            mono=time.monotonic(),
            chargers=chargers,
            hard_trip=bool(limit and limit.valid and limit.hard_trip),
            hard_limit_a=self.hard_limit_a if limit else None,
            trip_phase=trip.get("phase"),
            trip_current_a=trip.get("current_a"),
            trip_stopped=bool(trip.get("stopped")),
            trip_charging=bool(trip.get("charging")),
            has_price_sensor=bool(self.price_entity),
            tomorrow_prices=any(dt_util.as_local(s).date() == tomorrow for s in self._raw_prices),
            battery=self._battery_view(now),
        )

    def _battery_view(self, now: datetime | None = None) -> BatteryView | None:
        """The home battery for the notifications (v0.26.0)."""
        if self.battery is None:
            return None
        house = self.house_snapshot
        view = BatteryView(
            power_w=house.battery_w if house else None,
            soc=house.battery_soc if house else None,
        )
        snap = self.planner.snapshot if self.planner is not None else None
        if snap is None or not snap.action or not snap.hours:
            return view
        first = snap.hours[0]
        # v0.67.0: the notices follow the hour's decision; an hour planned on
        # quarter prices names the quarters it moves in, and resting in the
        # others is not "not following the plan".
        view.action = first.get("action") or snap.action
        view.reason = first.get("reason") or snap.reason
        view.quarter_action = snap.action
        view.price = _number(first.get("price"))
        try:
            start = dt_util.as_local(datetime.fromisoformat(first.get("start")))
        except (TypeError, ValueError):
            start = None
        if start is not None:
            now = now or dt_util.now()
            view.windows = quarter_windows(
                start, first.get("quarter_kwh"),
                int(max(0.0, (now - start).total_seconds()) // 900),
            )
        for hour in snap.hours[1:]:
            if hour.get("action") != view.action:
                try:
                    view.next_at = dt_util.as_local(datetime.fromisoformat(hour.get("start")))
                except (TypeError, ValueError):
                    break
                view.next_action = hour.get("action")
                break
        return view

    def _send_notices(self, now: datetime) -> None:
        self._deliver(self.notifier.check(self._house_view(now)), now)
        with self._guard("month_notice", "Monthly report notice failed"):
            self._send_month_notice(now)

    def _deliver(self, notices: list, now: datetime) -> None:
        services = self.notify_services
        added = False
        for notice in notices:
            # The switch per kind only turns off the phones (v0.43.0): every
            # notice is kept for the page and the logbook.
            phone = self.notify_enabled.get(notice.event, False)
            self.recent_notices.add(
                dt_util.as_local(now), notice, phone and bool(services), phone_off=not phone
            )
            added = True
            self._log_notice(notice)
            _LOGGER.info("Notice %s: %s", notice.event, notice.title)
            if not phone:
                continue
            for service in services:
                self.hass.async_create_task(self._async_notify(service, notice.title, notice.message))
        if added:
            self._store.async_delay_save(self._history_data, 1)

    def _log_notice(self, notice) -> None:
        """Write the notice to Home Assistant's logbook, when it runs."""
        if not self.hass.services.has_service("logbook", "log"):
            return
        self.hass.async_create_task(self._async_logbook(f"{notice.title} – {notice.message}"))

    async def _async_logbook(self, message: str) -> None:
        try:
            await self.hass.services.async_call(
                "logbook", "log", {"name": LOGBOOK_NAME, "message": message, "domain": DOMAIN},
                blocking=False,
            )
        except Exception as err:  # noqa: BLE001 - the logbook must not stop the hub
            self._problem("logbook", "Writing to the logbook failed", err)
        else:
            self._solved("logbook", "Writing to the logbook failed")

    async def _async_notify(self, service: str, title: str, message: str) -> None:
        if not self.hass.services.has_service("notify", service):
            # Shown on the health card too (``health.py``).
            _LOGGER.warning("Notify service notify.%s is missing", service)
            return
        what = f"Sending to notify.{service} failed"
        try:
            await self.hass.services.async_call(
                "notify", service, {"title": title, "message": message}, blocking=False
            )
        except Exception as err:  # noqa: BLE001 - a failing phone must not stop the hub
            self._problem(f"notify:{service}", what, err)
        else:
            self._solved(f"notify:{service}", what)

    @callback
    def _async_state_changed(self, event: Event) -> None:
        if self._follow_every_change():
            self.refresh()
            return
        delay = self._gate.delay(time.monotonic())
        if delay <= 0:
            self.refresh()
        elif self._gate_unsub is None:
            self._gate_unsub = async_call_later(self.hass, delay, self._async_deferred_refresh)

    def _follow_every_change(self) -> bool:
        """An EV charger in Control that charges or wants to: every change
        counts (the main fuse, solar charging), as before v0.55.0."""
        for device in self.ev_chargers:
            if not device.controls:
                continue
            plan = device.ev_plan
            if device.charging or (plan is not None and plan.want_a > 0):
                return True
        return False

    @callback
    def _async_deferred_refresh(self, _now) -> None:
        self._gate_unsub = None
        self.refresh()

    @callback
    def _cancel_deferred_refresh(self) -> None:
        unsub, self._gate_unsub = self._gate_unsub, None
        if unsub is not None:
            unsub()

    async def _async_price_changed(self, event: Event) -> None:
        await self.async_refresh_prices()
        self.refresh()

    @callback
    def _async_interval(self, now) -> None:
        self.refresh()

    async def _async_weather_interval(self, now) -> None:
        await self.async_refresh_weather()

    async def async_refresh_weather(self) -> None:
        """The outdoor temperature ahead from the weather entity's forecast:
        its ``forecast`` attribute (older Home Assistant) or the
        ``weather.get_forecasts`` service (newer), hourly before daily."""
        entity_id = self.config.get(CONF_WEATHER)
        if not entity_id:
            self._temp_forecast = {}
            return
        state = self.hass.states.get(entity_id)
        entries = state.attributes.get("forecast") if state is not None else None
        if not entries and self.hass.services.has_service("weather", "get_forecasts"):
            for kind in ("hourly", "daily"):
                try:
                    response = await self.hass.services.async_call(
                        "weather",
                        "get_forecasts",
                        {"entity_id": entity_id, "type": kind},
                        blocking=True,
                        return_response=True,
                    )
                except Exception as err:  # noqa: BLE001 - kind not offered, or older HA
                    _LOGGER.debug("Weather %s: no %s forecast (%s)", entity_id, kind, err)
                    continue
                entries = ((response or {}).get(entity_id) or {}).get("forecast")
                if entries:
                    break
        start = hour_start(dt_util.now())
        hours = [start + timedelta(hours=i) for i in range(48)]
        self._temp_forecast = forecast_temps(entries, hours)
        _LOGGER.debug(
            "Weather %s: %d forecast hours", entity_id, len(self._temp_forecast)
        )

    def temps_by_hour(self, hours: list[dict]) -> list:
        """The outdoor temperature per hour of the price snapshot's
        ``hours`` (v0.85.0): the forecast, else the temperature now."""
        now_c = self.outdoor_temp()
        if now_c is None and not self._temp_forecast:
            return []
        starts = []
        for hour in hours or []:
            try:
                starts.append(datetime.fromisoformat(hour["start"]))
            except (KeyError, TypeError, ValueError):
                continue
        temps = temps_ahead(starts, self._temp_forecast, now_c)
        return [[s.isoformat(), t] for s, t in temps.items()]

    def outdoor_temp(self) -> float | None:
        """The outdoor temperature now: the mapped sensor, else the first
        heat pump's outdoor sensor."""
        entity_id = self.config.get(CONF_OUTDOOR_TEMP)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is not None:
            value = _number(state.state)
            if value is not None:
                return value
        for device in self.heat_pumps:
            value = getattr(device.snapshot, "outdoor_c", None)
            if value is not None:
                return value
        return None

    async def _async_price_interval(self, now) -> None:
        if self.config.get(CONF_WEATHER) and not self._temp_forecast:
            # Not there at start (weather still loading): try again sooner.
            await self.async_refresh_weather()
        await self.async_refresh_prices()
        self.refresh()
