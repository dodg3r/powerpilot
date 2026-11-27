"""PowerPilot hub: reads the house and tells the entities when it changes.

Read only. The hub tracks every mapped entity (and re-reads on a timer as a
backstop), builds snapshots and calls its listeners. The battery planner
(shadow mode) hangs off the same hub; later modules (EV) will too.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
import logging

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_SERVICE_REGISTERED
from homeassistant.core import CoreState, Event, HomeAssistant, callback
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
    CONF_OUTDOOR_TEMP,
    CONF_PRICE_VAT,
    CONF_WEATHER,
    WEATHER_REFRESH_SECONDS,
    DEFAULT_PRICE_ADDITION,
    DEFAULT_PRICE_VAT,
    PRICE_REFRESH_SECONDS,
    PRICE_RETRY_SECONDS,
    PRICE_RETRY_TRIES,
    CONF_DEVICE_NAME,
    CONF_DEVICE_SLUG,
    CONF_DEVICE_TYPE,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_HEAT_PUMP,
    DEVICE_TYPE_SOLAR,
    HP_RUNNING_W,
    DOMAIN,
    MANUFACTURER,
    VERSION,
    UPDATE_INTERVAL_SECONDS,
    has_planner,
)
from .battery_plan import BatteryPlanner, PlanSnapshot, solar_by_hour
from .device_reader import DeviceReader, DeviceSnapshot
from .devices import devices_from_config, effective_config
from .ev_plan import add_charging
from .heat_pump import HeatPumpReader, HeatPumpSnapshot
from .heat_pump_schedule import HeatPumpPlan, ScheduleSettings, plan_heat_pump
from .house import HouseReader, HouseSnapshot
from .debug_log import DEBUG_LOG
from .heat_pump import _number
from .weather import forecast_temps, temps_ahead
from .solar_surplus import (
    HourlyLoad,
    PowerWhileRunning,
    SolarDay,
    effective_prices,
    surplus_ahead,
    surplus_by_hour,
)
from .price import PriceSnapshot, build_snapshot, keep_known_prices, total_prices
from .price_source import PRICE_SOURCE_NOT_MAPPED, async_read_prices, hour_start

_LOGGER = logging.getLogger(__name__)

_TYPE_MODELS = {
    "heat_pump": "Heat pump",
    "ev_charger": "EV charger",
    "solar": "Solar",
    "battery": "Home battery",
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
        if self.settings is None:
            return
        outdoor = getattr(self.snapshot, "outdoor_c", None)
        effective = (
            effective_prices(prices, sell or {}, surplus, self.running_power.kw)
            if surplus else None
        )
        self.plan = plan_heat_pump(
            self.settings, current_hour, prices, outdoor, effective, surplus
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
        self.devices: list[Device] = [Device(hass, device) for device in device_configs]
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
        self.surplus: dict[datetime, float] = {}
        self.surplus_today: dict = {}
        self.export_price: float | None = None

    @property
    def plan_snapshot(self) -> PlanSnapshot | None:
        return self.planner.snapshot if self.planner else None

    @property
    def heat_pumps(self) -> list[Device]:
        return [d for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP]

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
        for device in self.devices:
            entities += device.reader.entities()
        return list(dict.fromkeys(entities))

    async def async_setup(self) -> None:
        await self._async_restore_debug_log()
        _LOGGER.debug(
            "Setup %s: price sensor %s, %d device(s), battery planner %s",
            VERSION, self.price_entity, len(self.devices),
            "on" if self.planner else "off",
        )
        await self.async_refresh_prices()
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

    async def async_unload(self) -> None:
        self._stop_price_retry()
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
        kept_prices, kept = keep_known_prices(
            self._raw_prices, prices, hour_start(dt_util.now())
        )
        if kept:
            # The sensor is not ready (or briefly gone): keep what we know.
            _LOGGER.debug(
                "No prices from %s (%s); keeping %d known hours",
                self.price_entity, source, len(kept_prices),
            )
            self._raw_prices = kept_prices
            return
        self._raw_prices, self._price_source = kept_prices, source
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
            await self.async_refresh_prices()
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
        # The spot price is what sold solar earns.
        self.export_price = self._raw_prices.get(current_hour)
        if self.planner is None and house is not None:
            self._hourly_load.add(now, current_hour, house.house_w, outdoor)
        if not self.has_solar:
            self.surplus, self.surplus_today = {}, {}
            return
        if house is not None and house.solar_w is not None and house.grid_w is not None:
            export = max(0.0, -house.grid_w)
            self.solar_day.add(
                now, max(0.0, house.solar_w - export), export,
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
            self.surplus, prices, self._raw_prices, dt_util.as_local(current_hour).date()
        )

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
        self._log_change(
            "price", (self._price_source, len(self.price_snapshot.hours)),
            "Price snapshot: source %s, %d hours ahead, now %s",
            self._price_source, len(self.price_snapshot.hours), self.price_snapshot.current,
        )
        try:
            self._update_solar(now, current_hour, prices)
        except Exception:  # noqa: BLE001 - solar must never stop the hub
            _LOGGER.exception("Solar surplus failed")
        for device in self.devices:
            try:
                device.update_plan(current_hour, prices, self.surplus, self._raw_prices)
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
        if self.planner is not None:
            ev_kwh, ev_w = self._ev_charging()
            try:
                self.planner.update(
                    now, self.house_snapshot, prices, current_hour, ev_kwh, ev_w,
                    self.outdoor_temp(), self._temp_forecast,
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
