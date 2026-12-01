"""PowerPilot hub: reads the house and tells the entities when it changes.

Read only. The hub tracks every mapped entity (and re-reads on a timer as a
backstop), builds snapshots and calls its listeners. The battery planner
(shadow mode) hangs off the same hub; later modules (EV) will too.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import asyncio
import logging
import time

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_SERVICE_REGISTERED
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.storage import Store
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
    CONF_DEVICE_NAME,
    CONF_DEVICE_SLUG,
    CONF_DEVICE_TYPE,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_HEAT_PUMP,
    DEVICE_TYPE_SOLAR,
    DEVICE_TYPE_EV_CHARGER,
    DEVICE_TYPE_CAR,
    DEVICE_MODE_CONTROL,
    DEVICE_MODE_READ,
    DEVICE_MODE_SHADOW,
    CONF_HP_ECO_CONTROL,
    CONF_HP_POWER_CONTROL,
    GUEST_CAR,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_SWITCH,
    CONF_CHARGER_START_BUTTON,
    CONF_CHARGER_STOP_BUTTON,
    CONF_CHARGER_STATUS,
    CONF_CHARGER_MODEL,
    CONF_CHARGER_PHASES,
    CONF_CHARGER_MIN_A,
    CONF_CHARGER_MAX_A,
    CONF_MAIN_FUSE,
    CONF_FUSE_MARGIN,
    CONF_FUSE_MODE,
    CONF_FUSE_HARD_TRIP,
    DEFAULT_FUSE_HARD_TRIP,
    FUSE_MODES,
    FUSE_MODE_ADJUST,
    FUSE_MODE_NONE,
    FUSE_INCREASE_DELAY_SECONDS,
    FUSE_BATTERY_BALANCE_GRACE_SECONDS,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_POWER,
    CONF_BATTERY_CHARGE_ENERGY,
    CONF_BATTERY_DISCHARGE_ENERGY,
    CONF_DEVICE_ENERGY,
    CONF_BATTERY_SELF_BALANCING,
    CONF_PHASE_CURRENTS,
    DEFAULT_FUSE_MARGIN,
    HP_RUNNING_W,
    DOMAIN,
    MANUFACTURER,
    VERSION,
    UPDATE_INTERVAL_SECONDS,
    REFRESH_MIN_SECONDS,
    has_planner,
)
from .battery_plan import BatteryPlanner, PlanSnapshot, solar_by_hour
from .live import live_values
from .refresh_gate import RefreshGate
from .device_reader import DeviceReader, DeviceSnapshot
from .devices import (
    battery_grid_charge_a,
    battery_phase_keys,
    devices_from_config,
    effective_config,
)
from .ev_plan import add_charging
from .day_history import DAY_LOG_VERSION, DayLog, HourMeter, add_plan
from .lts_backfill import (
    DELAY_MINUTES as LTS_DELAY_MINUTES,
    apply_lts,
    hours_to_check,
    lts_parts,
    missing_parts,
    with_soc_battery,
)
from .energy_flow import day_flows
from .battery_cycles import DAYS_SHOWN, average_cycles, cycle_days
from .history import HISTORY_VERSION, HistoryParts
from .history import dump as dump_history
from .history import load as load_history
from .notices import EVENTS as NOTIFY_EVENTS
from .notices import EVENTS_OFF_BY_DEFAULT as NOTIFY_OFF_BY_DEFAULT
from .notices import BatteryView, ChargerView, HouseView, Notifier, RecentNotices
from .ev_charge import (
    REASON_BOOST,
    REASON_BOOST_DONE,
    REASON_FORCE,
    REASON_NO_CAR,
    REASON_PLANNED,
    REASON_READ_MODE,
    REASON_STOPPED,
    EvCharger,
    EvPlan,
    EvSettings,
    ConnectGrace,
    PROFILE_MANUAL,
    STARTUP_GRACE_S as EV_STARTUP_GRACE_S,
    in_boost_window,
    SunInfo,
    TargetLatch,
    apply_ceiling,
    passed_ready_days,
    plan_ev,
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
)
from .cars import CarAutoSelect, pick_charger, resolve_active
from .fuse_math import FuseLimit, FuseLimiter, PhaseReading, compute_fuse_limit
from .charger_priority import (
    DEFAULT_PRIORITY,
    CarSettings,
    ChargerNeed,
    Ranked,
    gave_way,
    offered_room,
    rank_chargers,
)
from .heat_pump import HeatPumpReader, HeatPumpSnapshot
from .heat_pump_schedule import HeatPumpPlan, ScheduleSettings, plan_heat_pump
from .house import HouseReader, HouseSnapshot
from .debug_log import DEBUG_LOG
from .heat_pump import _number, energy_to_kwh
from .grid_energy import GridMeters
from .energy_meters import MeterSet, power_parts
from .energy_flow import flow_worth
from .weather import forecast_temps, temps_ahead
from .solar_surplus import (
    BatteryDay,
    GridDay,
    HourlyLoad,
    PowerWhileRunning,
    SolarDay,
    effective_prices,
    split_export,
    surplus_ahead,
    surplus_by_hour,
)
from .phases import PHASE_VOLTAGE, phase_attributes
from .price import (
    PriceCache,
    PriceSnapshot,
    build_snapshot,
    keep_known_prices,
    price_read_due,
    price_settings,
)
from .heat_pump_power import (
    PowerControl,
    controls_eco,
    controls_onoff,
    entity_is_off,
    wants_off,
)
from .heat_pump_eco import (
    REASON_READ_MODE as ECO_REASON_READ_MODE,
    RETRIES,
    EcoControl,
    EcoHour,
    EcoPlan,
    add_cuts,
    eco_load_cut,
    entity_is_eco,
    plan_eco,
)
from .price_source import (
    PRICE_SOURCE_NORDPOOL,
    PRICE_SOURCE_NOT_MAPPED,
    async_read_prices,
    hour_start,
)

_LOGGER = logging.getLogger(__name__)
# The name notices carry in Home Assistant's logbook (v0.49.0: the hub has
# no ``name``; asking for it failed every logbook write since v0.27.0).
LOGBOOK_NAME = "PowerPilot"
# The history is written at most once a minute (v0.22.0).
HISTORY_SAVE_DELAY_SECONDS = 60
# v0.41.1: heat pump Control compares and corrects only after this long
# from setup, so synced entities and restored settings are back first.
CONTROL_STARTUP_GRACE_SECONDS = 30.0

# A plan reason that is not solar's: solar charging starts over after it.
_SOLAR_RESET_REASONS = frozenset({
    REASON_READ_MODE, REASON_STOPPED, REASON_NO_CAR, REASON_FORCE,
    REASON_BOOST, REASON_BOOST_DONE, REASON_PLANNED,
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


class Device:
    """One configured device and its latest reading."""

    def __init__(self, hass: HomeAssistant, config: dict) -> None:
        self.hass = hass
        self.config = config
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
        # v0.48.0: the Boost schedule's window used up, the plug edge,
        # PowerPilot drove the charger (profile manual), the fuse ceiling.
        self._boost_window_done: datetime | None = None
        self._was_plugged: bool | None = None
        self.scheduled_boost = False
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

    def read(self) -> None:
        self.snapshot = self.reader.read()
        if self.type == DEVICE_TYPE_HEAT_PUMP and self.snapshot is not None:
            if getattr(self.snapshot, "power_source", None) == "sensor":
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
    ) -> list[str]:
        """Plan the charger; returns the settings the plan turned off
        (passed car-ready days, a finished Boost) for their entities."""
        if not self.is_ev:
            return []
        changed: list[str] = []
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
        changed += self._unplug_edge(connected, now)
        window = (
            in_boost_window(now, self.settings.boost_start, self.settings.boost_end)
            if self.settings.boost_schedule else None
        )
        self.scheduled_boost = window is not None and window != self._boost_window_done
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
        self.committed = {h for h in self.committed if h >= current_hour}
        if not connected:
            self.committed.clear()
        car = self.car
        charger = replace(self.ev, capacity_kwh=car.capacity_kwh if car else 0.0)
        self.ev_plan = plan_ev(
            self.settings, charger, now, current_hour, prices, self.car_soc,
            surplus=surplus, sell=sell, spare_w=self.spare.watts,
            limit=car.limit if car else None, guest=car.guest if car else True,
            connected=connected, sun=self.sun, latch=self.latch,
            solar_a=self.solar_decision.amps,
            committed=self.committed, startup_grace=startup_grace,
            scheduled_boost=self.scheduled_boost,
        )
        plan = self.ev_plan
        if plan.deadline != self._committed_deadline:
            self._committed_deadline = plan.deadline
            self.committed.clear()
        if plan.reason == REASON_PLANNED:
            # A started planned hour stays planned (EV Smart Charger v2.20.0).
            self.committed.add(current_hour)
        if self.ev_plan.reason in _SOLAR_RESET_REASONS:
            # Something else decides: solar starts over afterwards.
            self.solar.reset()
        if self.ev_plan.reason == REASON_BOOST_DONE:
            if self.settings.set("boost", False):
                changed.append("boost")
            if self.scheduled_boost:
                # The scheduled Boost reached its target: done for this window.
                self._boost_window_done = window
                self.scheduled_boost = False
        return changed

    def _unplug_edge(self, connected: bool, now: datetime) -> list[str]:
        """The car was unplugged (v0.48.0, EV Smart Charger): Boost turns
        off and the Boost schedule's window is used up; Force turns off
        with "Force off at unplug". The first reading only records."""
        changed: list[str] = []
        if self._was_plugged and not connected:
            if self.settings.set("boost", False):
                changed.append("boost")
            window = in_boost_window(
                now, self.settings.boost_start, self.settings.boost_end,
            ) if self.settings.boost_schedule else None
            if window is not None:
                self._boost_window_done = window
            if self.settings.force_auto_off and self.settings.set("force", False):
                changed.append("force")
        self._was_plugged = connected
        return changed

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
            boost=bool(self.settings.boost or self.settings.force or self.scheduled_boost),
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
                limit, mono_now, self.charging, current_a=self.setpoint_a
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
        elif self.owned and not self.charging and state.switch_on is not True:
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
            return control_steps(ceiling, state, self.memory, self.ev.model, mono_now)
        return control_steps(
            plan.allowed_a, state, self.memory, self.ev.model, mono_now,
        )

    def device_info(self, entry_id: str) -> DeviceInfo:
        """The device's own Home Assistant device, under PowerPilot's."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_{self.slug}")},
            name=self.name,
            manufacturer=MANUFACTURER,
            model=_TYPE_MODELS.get(self.type, "Device"),
            sw_version=VERSION,
            via_device=(DOMAIN, entry_id),
        )


class PowerPilotHub:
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
        self.house_snapshot: HouseSnapshot | None = None
        self.price_snapshot = PriceSnapshot()
        self._raw_prices: dict[datetime, float] = {}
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
        self._store = Store(hass, HISTORY_VERSION, f"{DOMAIN}.{entry_id}.history")
        self._history_asked: float | None = None
        # Heat pump Control waits a moment after setup (v0.41.1).
        self._started_mono: float | None = None
        self._ev_started_mono: float | None = None
        # Every finished hour per day, ~365 days, to browse back (v0.24.0).
        self.day_log = DayLog()
        self._hour_meter = HourMeter()
        self._day_store = Store(hass, DAY_LOG_VERSION, f"{DOMAIN}.{entry_id}.days")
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
        (v0.38.0): a little during Eco, clearly less the hour after. Uses
        the Eco hours of the round before (they follow from the plan)."""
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
                device.settings.eco_during_kwh, device.settings.eco_after_kwh,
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

    @property
    def heat_pump_snapshot(self) -> HeatPumpSnapshot | None:
        """The first heat pump's reading (the house view draws it)."""
        pumps = self.heat_pumps
        return pumps[0].snapshot if pumps else None

    @property
    def price_unit(self) -> str | None:
        return self.price_snapshot.unit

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

    def _set_raw_prices(self, prices: dict[datetime, float]) -> None:
        self._raw_prices = prices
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
                self._set_raw_prices({})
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
            prices, source = await async_read_prices(self.hass, self.price_entity)
        except Exception:  # noqa: BLE001 - a broken price sensor must not stop the hub
            _LOGGER.debug("Reading prices failed", exc_info=True)
            return
        kept_prices, kept = keep_known_prices(
            self._raw_prices, prices, hour_start(dt_util.now())
        )
        if kept:
            # The sensor is not ready (or briefly gone): keep what we know.
            _LOGGER.debug(
                "No prices from %s (%s); keeping %d known hours",
                self.price_entity, source, len(kept_prices),
            )
            if kept_prices != self._raw_prices:
                self._set_raw_prices(kept_prices)
            return
        self._price_source = source
        if source == PRICE_SOURCE_NORDPOOL:
            self._prices_read_at = now
        if kept_prices != self._raw_prices:
            self._set_raw_prices(kept_prices)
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
            return
        if stored is not None and stored.state.state == "on":
            await self.async_set_debug_log(True)

    async def async_set_debug_log(self, enabled: bool) -> None:
        """Switch the debug file on or off (``switch.powerpilot_debug_log``)."""
        if enabled:
            directory = self.hass.config.path("custom_components", DOMAIN, "logs")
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
        """PowerPilot AI / Manual (v0.44.0)."""
        return self._main_mode

    @callback
    def set_main_mode(self, main_mode: str) -> None:
        """The main mode changed (select entity): plan again at once."""
        from .planner import MAIN_MODES

        if main_mode not in MAIN_MODES:
            return
        changed = main_mode != self._main_mode
        self._main_mode = main_mode
        if self.planner is not None and self.planner.set_main_mode(main_mode):
            changed = True
        if changed:
            self.refresh()

    @property
    def battery_strategy(self) -> str | None:
        return self.planner.strategy if self.planner else None

    @callback
    def set_battery_strategy(self, strategy: str) -> None:
        """The battery strategy changed (select entity, v0.43.0): plan again."""
        if self.planner is not None and self.planner.set_strategy(strategy):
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
        if solars and all(d.config.get(CONF_DEVICE_ENERGY) for d in solars):
            out["solar"] = [d.config[CONF_DEVICE_ENERGY] for d in solars]
        battery = next((d for d in self.devices if d.type == DEVICE_TYPE_BATTERY), None)
        if battery is not None:
            for part, key in (
                ("charge", CONF_BATTERY_CHARGE_ENERGY), ("discharge", CONF_BATTERY_DISCHARGE_ENERGY)
            ):
                if battery.config.get(key):
                    out[part] = [battery.config[key]]
        return out

    @property
    def has_solar_meter(self) -> bool:
        return bool(self.energy_meter_entities()["solar"])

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
        solar = solar_by_hour(self.hass, self.config, starts)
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
            self._prices_version, self.price_settings, self._raw_prices, dt_util.as_local
        )
        now = dt_util.now()
        current_hour = hour_start(now)
        self.price_snapshot = build_snapshot(
            prices, current_hour, self._price_unit(), self._price_source,
            sell=self._sell_prices, spot=self._raw_prices,
        )
        self.price_parts = self.price_settings.parts(dt_util.as_local(current_hour))
        self._log_change(
            "price", (self._price_source, len(self.price_snapshot.hours)),
            "Price snapshot: source %s, %d hours ahead, now %s",
            self._price_source, len(self.price_snapshot.hours), self.price_snapshot.current,
        )
        try:
            self._grid_delta = self._read_grid_meters(now)
        except Exception:  # noqa: BLE001 - the meters must never stop the hub
            self._grid_delta = (None, None)
            _LOGGER.exception("Reading the grid energy meters failed")
        try:
            self._energy_delta = self._read_energy_meters(now)
        except Exception:  # noqa: BLE001 - the meters must never stop the hub
            self._energy_delta = {}
            _LOGGER.exception("Reading the solar / battery energy meters failed")
        try:
            self._update_solar(now, current_hour, prices)
        except Exception:  # noqa: BLE001 - solar must never stop the hub
            _LOGGER.exception("Solar surplus failed")
        for device in self.devices:
            try:
                device.update_plan(current_hour, prices, self.surplus, self._sell_prices)
            except Exception:  # noqa: BLE001 - a schedule must never stop the hub
                _LOGGER.exception("Heat pump schedule failed")
            plan = device.plan
            if plan is not None:
                self._log_change(
                    f"hp_{device.slug}", (plan.state, plan.reason, plan.planned_hours),
                    "Heat pump %s: %s (%s), %.2f h planned until %s",
                    device.slug, plan.state, plan.reason, plan.planned_hours,
                    plan.planned_until,
                )
        try:
            self._update_cars()
        except Exception:  # noqa: BLE001 - car selection must never stop the hub
            _LOGGER.exception("Car selection failed")
        try:
            self._update_ev(now, current_hour, prices)
        except Exception:  # noqa: BLE001 - EV charging must never stop the hub
            _LOGGER.exception("EV charging failed")
        if self.planner is not None:
            ev_kwh, ev_w = self._ev_charging()
            try:
                self.planner.update(
                    now, self.house_snapshot, prices, current_hour, ev_kwh, ev_w,
                    self.outdoor_temp(), self._temp_forecast,
                    eco_cut=self.eco_load_cuts(current_hour),
                    sell=self._sell_prices,
                    meter_kwh=self._meter_parts(),
                )
            except Exception:  # noqa: BLE001 - the plan must never stop the hub
                _LOGGER.exception("Battery plan failed")
            snap = self.planner.snapshot
            if snap is not None:
                self._log_change(
                    "battery", (snap.action, snap.reason, current_hour),
                    "Battery plan %s: %s (%s), %d hours, saving %s, EV %s kWh",
                    current_hour.strftime("%H:%M"), snap.action, snap.reason,
                    len(snap.hours), snap.saving, snap.ev_kwh,
                )
        try:
            self._update_eco(current_hour, prices)
        except Exception:  # noqa: BLE001 - Eco must never stop the hub
            _LOGGER.exception("Heat pump Eco failed")
        try:
            self._update_day_log(now, current_hour, prices)
        except Exception:  # noqa: BLE001 - the day log must never stop the hub
            _LOGGER.exception("Day log failed")
        # Keep what was learnt and counted: at most once a minute (a delayed
        # save restarts its timer on every call, so it is only asked for
        # once a minute) and when Home Assistant stops.
        mono = time.monotonic()
        if self._history_asked is None or mono - self._history_asked >= HISTORY_SAVE_DELAY_SECONDS:
            self._history_asked = mono
            self._store.async_delay_save(self._history_data, 1)
        try:
            self._send_notices(now)
        except Exception:  # noqa: BLE001 - notifications must never stop the hub
            _LOGGER.exception("Notifications failed")
        for listener in list(self._listeners):
            listener()

    # ---------- Heat pump Eco (v0.35.0) ----------

    def _update_eco(self, current_hour: datetime, prices: dict) -> None:
        """Each heat pump's Eco hours (the most expensive hours of each day,
        v0.41.0) and, in Control, switching its Eco entity."""
        pumps = self.heat_pumps
        if not pumps:
            return
        # Today's past hours too, so the day's picks stay put (v0.41.0).
        today = dt_util.as_local(current_hour).date()
        hours = []
        for s, p in sorted(prices.items()):
            day = dt_util.as_local(s).date()
            if day >= today:
                hours.append(EcoHour(s, p, day))
        mono = time.monotonic()
        for device in pumps:
            settings = device.settings
            if settings is None:
                continue
            if settings.mode in (DEVICE_MODE_SHADOW, DEVICE_MODE_CONTROL):
                # v0.39.0: no Eco hours when the control type is on / off only.
                device.eco_plan = plan_eco(
                    hours, current_hour,
                    settings.eco_expensive and controls_eco(settings.control_type),
                    settings.eco_max_hours,
                )
            else:
                device.eco_plan = EcoPlan(frozenset(), ECO_REASON_READ_MODE)
            eco = device.eco_plan
            if device.plan is not None:
                starts = {s.isoformat() for s in eco.hours}
                for row in device.plan.hours:
                    row["eco"] = row.get("start") in starts
            self._log_change(
                f"eco_{device.slug}", (eco.now, eco.reason, len(eco.hours)),
                "Heat pump %s Eco: now %s (%s), %d hour(s) ahead",
                device.slug, eco.now, eco.reason, len(eco.hours),
            )
            self._control_eco(device, mono)
            self._control_power(device, current_hour, prices, mono)

    def _control_eco(self, device: Device, mono: float) -> None:
        entity_id = device.config.get(CONF_HP_ECO_CONTROL)
        if not entity_id or device.eco_busy:
            return
        settings = device.settings
        domain = entity_id.split(".", 1)[0]
        state = self.hass.states.get(entity_id)
        attrs = state.attributes if state is not None else {}
        if domain == "climate":
            current = attrs.get("preset_mode")
            options = attrs.get("preset_modes") or []
        else:
            current = state.state if state is not None else None
            options = attrs.get("options") or []
        is_eco = entity_is_eco(domain, state.state if state else None, current) if state else None
        active = bool(
            settings.mode == DEVICE_MODE_CONTROL
            and settings.eco_expensive
            and controls_eco(settings.control_type)
            and state is not None
        )
        want = bool(device.eco_plan and device.eco_plan.now)
        # v0.41.1: the entity's real Eco state, shown when it differs.
        device.eco_actual = is_eco
        if self._in_startup_grace(mono):
            # Let the entities and PowerPilot's own settings come back first.
            return
        control = device.eco_control
        claimed = control.claimed
        command = control.step(active, want, domain, is_eco, current, list(options), mono)
        name = attrs.get("friendly_name") or entity_id
        if control.failed:
            # The entity did not follow Eco after the retries (v0.37.0).
            _LOGGER.warning("Heat pump %s: %s did not go to Eco", device.slug, entity_id)
            self._deliver([self.notifier.eco_failed(device.name, name, control.tries)], dt_util.now())
        if control.release_failed:
            _LOGGER.warning("Heat pump %s: %s did not leave Eco", device.slug, entity_id)
            self._deliver([self.notifier.eco_back_failed(device.name, name, RETRIES + 1)], dt_util.now())
        if control.claimed != claimed:
            self.schedule_history_save()
        if command is None:
            return
        service_domain, service, data = command
        device.eco_busy = True
        self.hass.async_create_task(
            self._async_eco_call(device, service_domain, service, {**data, "entity_id": entity_id})
        )
        self.schedule_history_save()

    async def _async_eco_call(self, device: Device, domain: str, service: str, data: dict) -> None:
        _LOGGER.info("Heat pump %s Eco control: %s.%s %s", device.slug, domain, service, data)
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception as err:  # noqa: BLE001 - log and go on
            _LOGGER.warning("Heat pump %s: %s.%s failed: %s", device.slug, domain, service, err)
        finally:
            device.eco_busy = False

    def _control_power(
        self, device: Device, current_hour: datetime, prices: dict, mono: float
    ) -> None:
        """On / off by the schedule (v0.39.0): in Control with the control
        type onoff / both, the heat pump is turned off outside its run hours
        and on again when a run hour comes (only when PowerPilot turned it
        off)."""
        settings = device.settings
        plan = device.plan
        device.power_want_off = bool(
            settings is not None
            and controls_onoff(settings.control_type)
            and wants_off(plan.state if plan else None, prices.get(current_hour) is not None)
        )
        entity_id = device.config.get(CONF_HP_POWER_CONTROL)
        if not entity_id or device.power_busy:
            return
        domain = entity_id.split(".", 1)[0]
        state = self.hass.states.get(entity_id)
        attrs = state.attributes if state is not None else {}
        current = state.state if state is not None else None
        options = (attrs.get("hvac_modes") or []) if domain == "climate" else []
        is_off = entity_is_off(domain, current) if state is not None else None
        active = bool(
            settings is not None
            and settings.mode == DEVICE_MODE_CONTROL
            and controls_onoff(settings.control_type)
            and state is not None
        )
        if self._in_startup_grace(mono):
            return
        control = device.power_control
        claimed = control.claimed
        command = control.step(
            active, device.power_want_off, domain, is_off, current, list(options), mono
        )
        name = attrs.get("friendly_name") or entity_id
        if control.failed:
            _LOGGER.warning("Heat pump %s: %s did not turn off", device.slug, entity_id)
            self._deliver([self.notifier.power_failed(device.name, name, control.tries)], dt_util.now())
        if control.release_failed:
            _LOGGER.warning("Heat pump %s: %s did not turn on again", device.slug, entity_id)
            self._deliver([self.notifier.power_back_failed(device.name, name, RETRIES + 1)], dt_util.now())
        if control.claimed != claimed:
            self.schedule_history_save()
        if command is None:
            return
        service_domain, service, data = command
        device.power_busy = True
        self.hass.async_create_task(
            self._async_power_call(device, service_domain, service, {**data, "entity_id": entity_id})
        )
        self.schedule_history_save()

    async def _async_power_call(self, device: Device, domain: str, service: str, data: dict) -> None:
        _LOGGER.info("Heat pump %s on / off control: %s.%s %s", device.slug, domain, service, data)
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception as err:  # noqa: BLE001 - log and go on
            _LOGGER.warning("Heat pump %s: %s.%s failed: %s", device.slug, domain, service, err)
        finally:
            device.power_busy = False

    def _in_startup_grace(self, mono: float) -> bool:
        """The first seconds after setup (v0.41.1): heat pump Control waits
        for the entities (also ones synced from another Home Assistant) and
        PowerPilot's restored settings before it compares and corrects."""
        if self._started_mono is None:
            self._started_mono = mono
        return mono - self._started_mono < CONTROL_STARTUP_GRACE_SECONDS

    def schedule_history_save(self) -> None:
        """Keep the history soon (Eco set by Control must survive a restart)."""
        self._store.async_delay_save(self._history_data, 1)

    # ---------- History over a restart (v0.22.0) ----------

    def _history_parts(self) -> HistoryParts:
        return HistoryParts(
            hourly_load=self._hourly_load,
            days={"solar": self.solar_day, "battery": self.battery_day, "grid": self.grid_day},
            running={d.slug: d.running_power for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP},
            eco={d.slug: d.eco_control for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP},
            power={d.slug: d.power_control for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP},
            latches={d.slug: d.latch for d in self.ev_chargers},
            notices=self.recent_notices,
            meters=self.grid_meters,
            energy_meters=self.energy_meters,
        )

    def _history_data(self) -> dict:
        return dump_history(self._history_parts())

    async def _async_restore_history(self) -> None:
        try:
            data = await self._store.async_load()
        except Exception:  # noqa: BLE001 - a broken file is a fresh start
            _LOGGER.exception("Reading the history failed")
            return
        if data:
            self._hourly_load = load_history(self._history_parts(), data, dt_util.now().date())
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
        done = self._hour_meter.add(
            now, current_hour, values, prices.get(current_hour),
            self._sell_prices.get(current_hour),
            house.battery_soc if house else None,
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
        self.day_log.add(dt_util.as_local(start), add_plan(done, plan_hour))
        self.day_log.prune(dt_util.as_local(now).date())
        self._day_store.async_delay_save(self.day_log.dump, 5)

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

    async def _async_backfill(self, now=None) -> None:
        try:
            await self.async_backfill()
        except Exception:  # noqa: BLE001 - a correction must never stop the hub
            _LOGGER.exception("Correcting hours from the statistics failed")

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
                parts = with_soc_battery(
                    meters, parts, self.planner.soc_battery_kwh(dt_util.as_local(start))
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

    async def _async_restore_day_log(self) -> None:
        try:
            data = await self._day_store.async_load()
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
        return HouseView(
            now=now,
            mono=time.monotonic(),
            chargers=chargers,
            hard_trip=bool(limit and limit.valid and limit.hard_trip),
            hard_limit_a=self.hard_limit_a if limit else None,
            has_price_sensor=bool(self.price_entity),
            tomorrow_prices=any(dt_util.as_local(s).date() == tomorrow for s in self._raw_prices),
            battery=self._battery_view(),
        )

    def _battery_view(self) -> BatteryView | None:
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
        view.action, view.reason = snap.action, snap.reason
        view.price = _number(snap.hours[0].get("price"))
        for hour in snap.hours[1:]:
            if hour.get("action") != snap.action:
                try:
                    view.next_at = dt_util.as_local(datetime.fromisoformat(hour.get("start")))
                except (TypeError, ValueError):
                    break
                view.next_action = hour.get("action")
                break
        return view

    def _send_notices(self, now: datetime) -> None:
        self._deliver(self.notifier.check(self._house_view(now)), now)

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
        except Exception:  # noqa: BLE001 - the logbook must not stop the hub
            _LOGGER.exception("Writing to the logbook failed")

    async def _async_notify(self, service: str, title: str, message: str) -> None:
        if not self.hass.services.has_service("notify", service):
            _LOGGER.warning("Notify service notify.%s is missing", service)
            return
        try:
            await self.hass.services.async_call(
                "notify", service, {"title": title, "message": message}, blocking=False
            )
        except Exception:  # noqa: BLE001 - a failing phone must not stop the hub
            _LOGGER.exception("Sending to notify.%s failed", service)

    # ---------- EV charging and the main fuse (v0.16.0) ----------

    @property
    def ev_chargers(self) -> list[Device]:
        return [d for d in self.devices if d.is_ev]

    @property
    def fuse_a(self) -> float:
        try:
            return max(0.0, float(self.config.get(CONF_MAIN_FUSE) or 0))
        except (TypeError, ValueError):
            return 0.0

    @property
    def fuse_mode(self) -> str:
        """Load balancing (v0.18.0): none / display / adjust."""
        if self.fuse_a <= 0:
            return FUSE_MODE_NONE
        mode = self.config.get(CONF_FUSE_MODE)
        return mode if mode in FUSE_MODES else FUSE_MODE_ADJUST

    @property
    def hard_limit_a(self) -> float:
        """A phase above this stops the chargers at once (fuse + X)."""
        extra = self.config.get(CONF_FUSE_HARD_TRIP)
        try:
            extra = DEFAULT_FUSE_HARD_TRIP if extra is None else max(0.0, float(extra))
        except (TypeError, ValueError):
            extra = DEFAULT_FUSE_HARD_TRIP
        return self.fuse_a + extra

    @property
    def battery_self_balances(self) -> bool:
        """The home battery balances against the fuse itself (v0.18.0):
        the box and the power on every phase, or (v0.27.0) the battery's
        own power sensor, split over three phases."""
        return self.battery_balance_source is not None

    @property
    def battery_balance_source(self) -> str | None:
        """``phases`` (a sensor per phase), ``attributes`` (the power
        sensor's L1 / L2 / L3 attributes, v0.29.0), ``total`` (the battery's
        power sensor split over three phases, v0.27.0) or None."""
        battery = self.battery
        if battery is None or not battery.config.get(CONF_BATTERY_SELF_BALANCING):
            return None
        if battery_phase_keys(battery.config) is not None:
            return "phases"
        if self._battery_attribute_phases() is not None:
            return "attributes"
        if battery.config.get(CONF_BATTERY_POWER):
            return "total"
        return None

    def _battery_attribute_phases(self) -> list[float] | None:
        """The home battery's power per phase (W, + = charging) from its
        power sensor's L1 / L2 / L3 attributes (v0.29.0)."""
        battery = self.battery
        entity = battery.config.get(CONF_BATTERY_POWER) if battery else None
        state = self.hass.states.get(entity) if entity else None
        if state is None:
            return None
        attrs = phase_attributes(state.attributes, _number(state.state))
        if attrs is None or any(v is None for v in attrs):
            return None
        kw = str(state.attributes.get("unit_of_measurement") or "").lower() == "kw"
        sign = -1 if battery.config.get(CONF_BATTERY_INVERT) else 1
        return [sign * v * (1000 if kw else 1) for v in attrs]

    def _battery_flexible_a(self, index: int) -> float | None:
        """Current the self-balancing battery takes from the grid on a phase
        (EV Smart Charger v2.53.0); it will lower that itself."""
        source = self.battery_balance_source
        if source is None or index >= 3:
            return None
        if source == "total":
            house = self.house_snapshot
            return battery_grid_charge_a(
                house.battery_w if house else None, house.grid_w if house else None
            )
        if source == "attributes":
            phases = self._battery_attribute_phases()
            return None if phases is None else max(0.0, phases[index]) / PHASE_VOLTAGE
        config = self.battery.config
        keys, invert_key = battery_phase_keys(config)
        state = self.hass.states.get(config.get(keys[index]))
        power = _number(state.state) if state is not None else None
        if power is None:
            return None
        unit = str(state.attributes.get("unit_of_measurement") or "")
        if unit.lower() == "kw":
            power *= 1000
        if config.get(invert_key):
            power = -power
        return max(0.0, power) / PHASE_VOLTAGE

    def _grid_phase_currents(self) -> list[float | None] | None:
        """The main fuse's current per phase, None without phase sensors.
        One sensor with L1 / L2 / L3 attributes gives all three (v0.29.0);
        else each mapped sensor is one phase."""
        mapped = [self.config[k] for k in CONF_PHASE_CURRENTS if self.config.get(k)]
        if not mapped:
            return None
        states = [self.hass.states.get(e) for e in mapped]
        if len(mapped) == 1 and states[0] is not None:
            attrs = phase_attributes(states[0].attributes, _number(states[0].state))
            if attrs is not None and all(v is not None for v in attrs):
                return attrs
        return [_number(st.state) if st is not None else None for st in states]

    def _fuse_readings(self) -> list[PhaseReading]:
        """One reading per phase: the phase current sensors (else the grid
        power split evenly) and what the chargers draw on each phase."""
        house = self.house_snapshot
        grid = house.grid_w if house else None
        grid_currents = self._grid_phase_currents()
        phases = len(grid_currents) if grid_currents is not None else 3
        charger_a = [0.0] * phases
        for device in self.ev_chargers:
            if not device.balanced:
                # Automation off (v0.28.0): its current is house load.
                continue
            measured = device.fuse_phase_currents
            if measured is not None:
                # The charger's own current sensors (v0.17.0).
                for n in range(min(len(measured), phases)):
                    charger_a[n] += measured[n]
                continue
            if not device.charging:
                continue
            amps = device.ev.current_for(device.charger_power_w)
            for n in range(min(device.ev.phases, phases)):
                charger_a[n] += amps
        readings = []
        for n in range(phases):
            current = grid_currents[n] if grid_currents is not None else None
            share = None if grid is None else grid / phases
            readings.append(
                PhaseReading(
                    grid_current_a=current,
                    import_w=None if share is None else max(0.0, share),
                    export_w=None if share is None else max(0.0, -share),
                    charger_current_a=charger_a[n],
                    flexible_a=self._battery_flexible_a(n),
                )
            )
        return readings

    @property
    def cars(self) -> list[Device]:
        return [d for d in self.devices if d.type == DEVICE_TYPE_CAR]

    @property
    def car_names(self) -> list[str]:
        return [d.name for d in self.cars]

    def active_car_name(self, charger: Device) -> str | None:
        """The car chosen on a charger: a car or the guest (always there)."""
        if charger.settings is None:
            return None
        return resolve_active(charger.settings.get("car"), self.car_names)

    def _update_cars(self) -> None:
        """Automatic car selection and each charger's car (v0.17.0)."""
        cars = self.cars
        chargers = self.ev_chargers
        by_name = {d.name: d for d in cars}
        matches = {
            d.name: bool(getattr(d.snapshot, "matches", False)) for d in cars
        }
        arrived = self._car_select.arrivals(matches) if cars else None
        if arrived and chargers:
            slug = pick_charger(
                arrived, [(c.slug, self.active_car_name(c)) for c in chargers], matches
            )
            charger = self.device(slug) if slug else None
            if charger is not None and charger.settings is not None:
                _LOGGER.info("%s is home and plugged in: the car on %s", arrived, charger.slug)
                charger.settings.set("car", arrived)
        for charger in chargers:
            name = self.active_car_name(charger)
            if name is None:
                charger.car = None
                continue
            car = by_name.get(name) if name is not None else None
            snap = car.snapshot if car is not None else None
            charger.car = CarChoice(
                name=name or GUEST_CAR,
                guest=car is None,
                level=getattr(snap, "level", None),
                limit=getattr(snap, "limit", None),
                capacity_kwh=float(getattr(snap, "capacity_kwh", None) or 0.0),
                priority=(
                    car.settings.get("priority")
                    if car is not None and car.settings is not None
                    else DEFAULT_PRIORITY
                ),
            )

    def _update_ev(self, now: datetime, current_hour: datetime, prices: dict) -> None:
        chargers = self.ev_chargers
        self.fuse_limit = None
        self.charger_order = []
        house = self.house_snapshot
        mode = self.fuse_mode
        balanced = [d for d in chargers if d.balanced]
        if mode != FUSE_MODE_NONE:
            margin = self.config.get(CONF_FUSE_MARGIN)
            margin = DEFAULT_FUSE_MARGIN if margin is None else float(margin)
            commanded = sum(d.setpoint_a or 0.0 for d in balanced) or None
            self.fuse_limit = compute_fuse_limit(
                self._fuse_readings(), self.fuse_a, margin,
                commanded_a=commanded, charger_on=any(d.charging for d in balanced),
                hard_limit_a=self.hard_limit_a,
            )
        if not chargers:
            return
        mono = time.monotonic()
        if self._ev_started_mono is None:
            self._ev_started_mono = mono
        startup_grace = mono - self._ev_started_mono < EV_STARTUP_GRACE_S
        for device in chargers:
            device.sun = self._sun_info(now, device)
            changed = device.update_ev(
                now, current_hour, prices, self.surplus, self._sell_prices, house, mono,
                startup_grace=startup_grace,
            )
            for key in changed:
                _LOGGER.info("EV %s: %s turned off", device.slug, key)
        # v0.28.0: the room goes to the chargers in priority order, so the
        # one with the lowest priority is lowered first (to its lowest
        # current, then paused). Chargers with their automation off take no
        # part. The home battery has already given up its grid charging
        # (credited in the fuse limit) and the heat pumps are not touched.
        self.charger_order = rank_chargers(
            [d.priority_need() for d in chargers], now
        )
        by_slug = {d.slug: d for d in chargers}
        room = None
        if self.fuse_limit is not None and self.fuse_limit.valid:
            room = self.fuse_limit.limit_a
        used = 0.0
        for ranked in self.charger_order:
            device = by_slug[ranked.slug]
            device.set_rank(ranked)
            if ranked.rank is None:
                device.exclude_from_fuse()
            else:
                limit = self.fuse_limit
                offered = offered_room(room, used)
                if offered is not None:
                    limit = replace(limit, limit_a=offered)
                used += device.apply_fuse(
                    limit, mono, adjust=mode == FUSE_MODE_ADJUST
                ) or 0
                device.fuse_offered_a = offered
                want = device.ev_plan.want_a if device.ev_plan is not None else 0
                device.fuse_gave_way = gave_way(room, offered, device.fuse_would_a, want)
            plan = device.ev_plan
            if plan is not None:
                self._log_change(
                    f"ev_{device.slug}",
                    (plan.state, plan.reason, plan.allowed_a, len(plan.planned), ranked.rank),
                    "EV %s: %s (%s), want %s A, allowed %s A, fuse %s, priority %s (%s), %d h planned, need %s kWh",
                    device.slug, plan.state, plan.reason, plan.want_a, plan.allowed_a,
                    device.fuse_state, ranked.rank, ranked.why, len(plan.planned), plan.needed_kwh,
                )
            if device.controls and not device.busy:
                steps = device.control_steps(mono)
                if steps:
                    device.busy = True
                    self.hass.async_create_task(self._async_run_steps(device, steps))

    async def _async_run_steps(self, device: Device, steps: list[tuple]) -> None:
        """Carry out Control's steps for one charger, one round at a time."""
        try:
            for step in steps:
                if step[0] == "sleep":
                    await asyncio.sleep(step[1])
                    continue
                _, domain, service, data = step
                _LOGGER.info("EV %s control: %s.%s %s", device.slug, domain, service, data)
                try:
                    await self.hass.services.async_call(domain, service, data, blocking=True)
                except Exception as err:  # noqa: BLE001 - log and go on
                    _LOGGER.warning("EV %s: %s.%s failed: %s", device.slug, domain, service, err)
        finally:
            device.busy = False

    def _sun_info(self, now: datetime, device: Device) -> SunInfo:
        """Sunset before the deadline and the next sunny day (v0.17.0)."""
        plan = device.ev_plan
        deadline = plan.deadline if plan is not None else None
        try:
            from homeassistant.helpers.sun import get_astral_event_date
        except ImportError:  # pragma: no cover
            return SunInfo()

        def event(name: str, day) -> datetime | None:
            value = get_astral_event_date(self.hass, name, day)
            return dt_util.as_local(value) if value is not None else None

        info = SunInfo()
        try:
            local = dt_util.as_local(now)
            if deadline is not None:
                sset = event("sunset", deadline.date())
                if sset is None or sset >= deadline:
                    sset = event("sunset", deadline.date() - timedelta(days=1))
                info.sunset_before_deadline = sset
            today = local.date()
            rise_today = event("sunrise", today)
            if rise_today is not None and local < rise_today:
                day, which = today, 0
            else:
                day, which = today + timedelta(days=1), 1
            info.sunrise = event("sunrise", day)
            info.sunset_eve = event("sunset", day - timedelta(days=1))
            info.forecast_kwh = self._forecast_kwh(which)
        except Exception:  # noqa: BLE001 - no sun: no reserve, no sunset rule
            return SunInfo()
        return info

    def _forecast_kwh(self, which: int) -> float | None:
        """The solar forecast today (0) or tomorrow (1), kWh, summed."""
        from .const import SOLAR_FORECAST_KEYS, entity_list
        key = SOLAR_FORECAST_KEYS[which] if which < len(SOLAR_FORECAST_KEYS) else None
        if key is None:
            return None
        total, seen = 0.0, False
        for entity_id in entity_list(self.config.get(key)):
            state = self.hass.states.get(entity_id)
            value = _number(state.state) if state is not None else None
            if value is None:
                continue
            unit = str(state.attributes.get("unit_of_measurement") or "")
            if unit == "Wh":
                value /= 1000
            elif unit == "MWh":
                value *= 1000
            total, seen = total + value, True
        return round(total, 2) if seen else None

    def _ev_charging(self) -> tuple[dict[datetime, float], float | None]:
        """Planned EV charging of every charger with PowerPilot's own charge
        plan (Shadow / Control), and what those chargers draw now (W, None
        when none of them has a power)."""
        planned: dict[datetime, float] = {}
        power: float | None = None
        for device in self.devices:
            if device.ev_plan is None or device.ev_plan.state is None:
                continue
            snap = device.snapshot
            planned = add_charging(planned, device.ev_plan.kwh_by_hour())
            if snap is not None and snap.power_w is not None:
                power = (power or 0.0) + snap.power_w
        return planned, power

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
                except Exception:  # noqa: BLE001 - kind not offered, or older HA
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
