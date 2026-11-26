"""PowerPilot hub: reads the house and tells the entities when it changes.

Read only. The hub tracks every mapped entity (and re-reads on a timer as a
backstop), builds snapshots and calls its listeners. The battery planner
(shadow mode) hangs off the same hub; later modules (EV) will too.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
import logging

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_PRICE_ADDITION,
    CONF_PRICE_SENSOR,
    CONF_PRICE_VAT,
    DEFAULT_PRICE_ADDITION,
    DEFAULT_PRICE_VAT,
    PRICE_REFRESH_SECONDS,
    CONF_DEVICE_NAME,
    CONF_DEVICE_SLUG,
    CONF_DEVICE_TYPE,
    DEVICE_TYPE_HEAT_PUMP,
    DOMAIN,
    MANUFACTURER,
    VERSION,
    UPDATE_INTERVAL_SECONDS,
    has_planner,
)
from .battery_plan import BatteryPlanner, PlanSnapshot
from .device_reader import DeviceReader, DeviceSnapshot
from .devices import devices_from_config
from .ev_plan import add_charging
from .heat_pump import HeatPumpReader, HeatPumpSnapshot
from .heat_pump_schedule import HeatPumpPlan, ScheduleSettings, plan_heat_pump
from .house import HouseReader, HouseSnapshot
from .price import PriceSnapshot, build_snapshot, total_prices
from .price_source import PRICE_SOURCE_NOT_MAPPED, async_read_prices, hour_start

_LOGGER = logging.getLogger(__name__)

_TYPE_MODELS = {
    "heat_pump": "Heat pump",
    "ev_charger": "EV charger",
    "other": "Device",
}


class Device:
    """One configured device and its latest reading."""

    def __init__(self, hass: HomeAssistant, config: dict) -> None:
        self.config = config
        self.slug: str = config[CONF_DEVICE_SLUG]
        self.name: str = config[CONF_DEVICE_NAME]
        self.type: str = config[CONF_DEVICE_TYPE]
        self.reader: HeatPumpReader = (
            HeatPumpReader(hass, config)
            if self.type == DEVICE_TYPE_HEAT_PUMP
            else DeviceReader(hass, config)
        )
        self.snapshot: HeatPumpSnapshot | DeviceSnapshot | None = None
        # Heat pumps (v0.9.0): own settings and when the pump would run.
        self.settings: ScheduleSettings | None = (
            ScheduleSettings() if self.type == DEVICE_TYPE_HEAT_PUMP else None
        )
        self.plan: HeatPumpPlan | None = None

    def read(self) -> None:
        self.snapshot = self.reader.read()

    def update_plan(self, current_hour: datetime, prices: dict) -> None:
        if self.settings is None:
            return
        outdoor = getattr(self.snapshot, "outdoor_c", None)
        self.plan = plan_heat_pump(self.settings, current_hour, prices, outdoor)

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
        self.config = config
        self.devices: list[Device] = [
            Device(hass, device) for device in devices_from_config(config)
        ]
        self.house = HouseReader(hass, config)
        self.planner: BatteryPlanner | None = (
            BatteryPlanner(hass, config) if has_planner(config) else None
        )
        self.house_snapshot: HouseSnapshot | None = None
        self.price_snapshot = PriceSnapshot()
        self._raw_prices: dict[datetime, float] = {}
        self._price_source = PRICE_SOURCE_NOT_MAPPED
        self._listeners: list[Callable[[], None]] = []
        self._refresh_pending = False
        self._unsubs: list[Callable[[], None]] = []

    @property
    def plan_snapshot(self) -> PlanSnapshot | None:
        return self.planner.snapshot if self.planner else None

    @property
    def heat_pumps(self) -> list[Device]:
        return [d for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP]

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
        for device in self.devices:
            entities += device.reader.entities()
        return entities

    async def async_setup(self) -> None:
        await self.async_refresh_prices()
        self.refresh()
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
        # A new hour moves the chart on.
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._async_interval, minute=0, second=5
            )
        )

    async def async_unload(self) -> None:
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

    async def async_refresh_prices(self) -> None:
        """Re-read the price sensor (the core Nord Pool needs a service call)."""
        if not self.price_entity:
            self._raw_prices, self._price_source = {}, PRICE_SOURCE_NOT_MAPPED
            return
        try:
            prices, source = await async_read_prices(self.hass, self.price_entity)
        except Exception:  # noqa: BLE001 - a broken price sensor must not stop the hub
            _LOGGER.debug("Reading prices failed", exc_info=True)
            return
        self._raw_prices, self._price_source = prices, source

    def _price_unit(self) -> str | None:
        state = self.hass.states.get(self.price_entity) if self.price_entity else None
        if state is None:
            return None
        return state.attributes.get("unit_of_measurement")

    @property
    def battery_mode(self) -> str | None:
        return self.planner.mode if self.planner else None

    @callback
    def set_battery_mode(self, mode: str) -> None:
        """The battery's mode changed (select entity): plan again at once."""
        if self.planner is not None and self.planner.set_mode(mode):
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

    @callback
    def refresh(self) -> None:
        for device in self.devices:
            device.read()
        self.house_snapshot = self.house.read()
        prices = total_prices(
            self._raw_prices,
            float(self.config.get(CONF_PRICE_ADDITION) or DEFAULT_PRICE_ADDITION),
            float(self.config.get(CONF_PRICE_VAT) or DEFAULT_PRICE_VAT),
        )
        now = dt_util.now()
        current_hour = hour_start(now)
        self.price_snapshot = build_snapshot(
            prices, current_hour, self._price_unit(), self._price_source
        )
        for device in self.devices:
            try:
                device.update_plan(current_hour, prices)
            except Exception:  # noqa: BLE001 - a schedule must never stop the hub
                _LOGGER.exception("Heat pump schedule failed")
        if self.planner is not None:
            ev_kwh, ev_w = self._ev_charging()
            try:
                self.planner.update(
                    now, self.house_snapshot, prices, current_hour, ev_kwh, ev_w
                )
            except Exception:  # noqa: BLE001 - the plan must never stop the hub
                _LOGGER.exception("Battery plan failed")
        for listener in list(self._listeners):
            listener()

    def _ev_charging(self) -> tuple[dict[datetime, float], float | None]:
        """Planned EV charging of every charger with a charge plan, and what
        those chargers draw now (W, None when none of them has a power)."""
        planned: dict[datetime, float] = {}
        power: float | None = None
        for device in self.devices:
            snap = device.snapshot
            if getattr(snap, "planned", None) is None:
                continue
            planned = add_charging(planned, snap.planned)
            if snap.power_w is not None:
                power = (power or 0.0) + snap.power_w
        return planned, power

    @callback
    def _async_state_changed(self, event: Event) -> None:
        self.refresh()

    async def _async_price_changed(self, event: Event) -> None:
        await self.async_refresh_prices()
        self.refresh()

    @callback
    def _async_interval(self, now) -> None:
        self.refresh()

    async def _async_price_interval(self, now) -> None:
        await self.async_refresh_prices()
        self.refresh()
