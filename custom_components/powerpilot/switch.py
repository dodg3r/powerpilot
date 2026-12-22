"""PowerPilot's own on / off settings as switches.

A heat pump's "only below outdoor temperature" and the weekdays of its
manual schedule (v0.9.0), and whether the home battery may cover planned EV
charging (v0.10.0), and the debug log to a file (v0.12.0). These are
PowerPilot's own settings, kept over restarts; nothing is sent to any device.
"""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .entity_names import localize_entities
from .const import DOMAIN, MANUFACTURER, VERSION
from .device_settings import DAY_NAMES, DeviceSettingEntity, ev_chargers, heat_pumps
from .device import Device
from .hub import PowerPilotHub
from .notices import EVENTS as NOTIFY_EVENTS
from .live_activity import LIVE_SETTINGS
from .quiet import QUIET_FUSE, QUIET_NIGHTS

NOTIFY_NAMES = {
    "charging": ("Phone notification: charging started / stopped", "mdi:ev-plug-type2"),
    "target_reached": ("Phone notification: car ready", "mdi:car-battery"),
    "target_risk": ("Phone notification: target at risk", "mdi:car-clock"),
    "plug_in": ("Phone notification: plug in the car", "mdi:power-plug-outline"),
    "hard_trip": ("Phone notification: main fuse stop", "mdi:fuse-alert"),
    "prices_missing": ("Phone notification: prices missing", "mdi:currency-usd-off"),
    "battery_plan": ("Phone notification: battery plan changes", "mdi:home-battery-outline"),
    "battery_mismatch": ("Phone notification: battery not following the plan", "mdi:battery-alert-variant-outline"),
    "battery_state": ("Phone notification: battery charging / discharging", "mdi:battery-sync-outline"),
    "heat_pump_eco": ("Phone notification: heat pump Eco not set", "mdi:leaf-off"),
    "heat_pump_power": ("Phone notification: heat pump not turned off", "mdi:power-plug-off-outline"),
    "charger_no_response": ("Phone notification: charger not responding", "mdi:ev-station"),
    "fuse_overload": ("Phone notification: main fuse phase above the limit", "mdi:flash-alert"),
    "monthly_report": ("Phone notification: monthly report", "mdi:calendar-month"),
    "health": ("Phone notification: something is wrong (health)", "mdi:heart-pulse"),
}
# Live activities on the lock screen (v0.101.0).
LIVE_NAMES = {
    "live_charging": ("Live activity: EV charging", "mdi:ev-station"),
    "live_charging_waiting": ("Live activity: also while waiting for the charge plan", "mdi:car-clock"),
    "live_battery": ("Live activity: battery selling or charging from the grid", "mdi:home-battery"),
    "live_heat_pump_eco": ("Live activity: heat pump Eco hours", "mdi:heat-pump"),
    "live_only_home": ("Live activity: only when the phone is home", "mdi:home-account"),
}
# No sound from the phones at night (v0.118.0).
QUIET_NAMES = {
    QUIET_NIGHTS: ("Quiet nights", "mdi:bell-sleep-outline"),
    QUIET_FUSE: ("Quiet nights: main fuse notifications still sound", "mdi:fuse-alert"),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: PowerPilotHub = hass.data[DOMAIN][entry.entry_id]
    entities: list[SwitchEntity] = [DebugLogSwitch(hub, entry), SimpleViewLockSwitch(entry)]
    # One switch per kind of notification, once phones are picked (v0.22.0).
    if hub.notify_services:
        entities += [NotifySwitch(hub, entry, event) for event in NOTIFY_EVENTS]
        entities += [LiveSwitch(hub, entry, key) for key in LIVE_SETTINGS]
        entities += [QuietSwitch(hub, entry, key) for key in QUIET_NAMES]
    if hub.planner is not None:
        entities.append(BatteryCoversEvSwitch(hub, entry))
    # Correct the solar forecast by what was learnt (v0.85.0).
    if hub.has_solar:
        entities.append(SolarLearningSwitch(hub, entry))
    for device in heat_pumps(hub):
        # Auto runs only in hours under the price limit (v0.105.0).
        entities.append(
            DeviceSwitch(hub, entry, device, "price_limit", "price_limit",
                         "Only when price is below", "mdi:cash-clock")
        )
        entities.append(
            DeviceSwitch(hub, entry, device, "outdoor_limit", "outdoor_limit",
                         "Only below outdoor temperature", "mdi:thermometer-low")
        )
        # Eco on expensive hours the home battery can not cover (v0.35.0).
        entities.append(
            DeviceSwitch(hub, entry, device, "eco_expensive", "eco_expensive",
                         "Eco on expensive hours", "mdi:leaf")
        )
        # What Eco gives, learnt from the heat pump's own use (v0.118.0).
        entities.append(
            DeviceSwitch(hub, entry, device, "eco_learn", "eco_learn",
                         "Learn from the heat pump", "mdi:school-outline")
        )
        # Fewer Eco hours when it is cold (v0.85.0, the weather forecast).
        entities.append(
            DeviceSwitch(hub, entry, device, "eco_cold_limit", "eco_cold_limit",
                         "Fewer Eco hours when cold", "mdi:snowflake-thermometer")
        )
        for day, name in DAY_NAMES.items():
            entities.append(
                DeviceSwitch(hub, entry, device, day, f"{day}_enabled", name,
                             "mdi:calendar-today")
            )
    # EV chargers (v0.17.0, like EV Smart Charger): keep weekly charging,
    # Force charging (v0.72.0: the former Boost, its key stays ``boost``),
    # Stop charging and car ready per weekday.
    for device in ev_chargers(hub):
        entities.append(
            DeviceSwitch(hub, entry, device, "keep_weekly", "keep_weekly",
                         "Keep weekly charging", "mdi:calendar-sync")
        )
        for key, name, icon in (
            ("boost", "Force charging", "mdi:flash"),
            ("stop", "Stop charging", "mdi:stop-circle-outline"),
        ):
            switch = DeviceSwitch(hub, entry, device, key, key, name, icon)
            switch._attr_entity_category = None    # controls, not settings
            entities.append(switch)
        # The one-tap charge plan for tomorrow (v0.77.0 a button, v0.79.0
        # a switch: on sets it, off gives the day back).
        entities.append(QuickPlanSwitch(hub, entry, device))
        for day, name in DAY_NAMES.items():
            entities.append(
                DeviceSwitch(hub, entry, device, f"{day}_ready", f"ready_{day}",
                             f"{name} car ready", "mdi:car-clock")
            )
    localize_entities(entities, hass.config.language)
    async_add_entities(entities)


class QuickPlanSwitch(SwitchEntity):
    """"Charge plan for tomorrow" (v0.79.0): on = tomorrow (today before
    04:00) gets car ready, the plan's ready time and target as a one-off
    (``ev_charge.QuickPlan``); it turns itself off once the ready time has
    passed and the day has its own values back. Off gives them back at
    once. Only PowerPilot's own settings change; the state lives in the
    history store, so it is not restored here."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:car-clock"
    _attr_name = "Charge plan for tomorrow"

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        self.hub = hub
        self.device = device
        self._attr_unique_id = f"{entry.entry_id}_{device.slug}_quick_plan"
        self.entity_id = f"switch.{DOMAIN}_{device.slug}_quick_plan"
        self._attr_device_info = device.device_info(entry.entry_id)
        self._shown: tuple | None = None

    @property
    def is_on(self) -> bool:
        return self.device.quick.active

    @property
    def extra_state_attributes(self) -> dict:
        quick = self.device.quick
        settings = self.device.settings
        return {
            "ready_by": quick.deadline.isoformat() if quick.deadline else None,
            "target": quick.set_to.get(f"target_{quick.day}") if quick.active else None,
            "ready_time": settings.quick_time if settings else None,
            "plan_target": settings.quick_target if settings else None,
        }

    def _view(self) -> tuple:
        return self.is_on, tuple(sorted(self.extra_state_attributes.items()))

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.add_listener(self._hub_updated))
        self._shown = self._view()

    def _hub_updated(self) -> None:
        view = self._view()
        if view != self._shown:
            self._shown = view
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs) -> None:
        self.hub.quick_charge_plan(self.device.slug, True)
        self._hub_updated()

    async def async_turn_off(self, **kwargs) -> None:
        self.hub.quick_charge_plan(self.device.slug, False)
        self._hub_updated()


class DeviceSwitch(DeviceSettingEntity, SwitchEntity):
    """One on / off setting of a heat pump."""

    def __init__(
        self,
        hub: PowerPilotHub,
        entry: ConfigEntry,
        device: Device,
        key: str,
        setting: str,
        name: str,
        icon: str,
    ) -> None:
        super().__init__(hub, entry, device, "switch", key, setting, name, icon)

    @property
    def is_on(self) -> bool | None:
        value = self.setting_value
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs) -> None:
        self._store(True)

    async def async_turn_off(self, **kwargs) -> None:
        self._store(False)

    def _parse(self, state: str):
        if state == "on":
            return True
        if state == "off":
            return False
        return None


class BatteryCoversEvSwitch(SwitchEntity, RestoreEntity):
    """May the home battery discharge into the car in planned charging
    hours? Off by default: the battery rests for the car."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Battery covers EV charging"
    _attr_icon = "mdi:home-battery"

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_battery_covers_ev"
        self.entity_id = f"switch.{DOMAIN}_battery_covers_ev"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    @property
    def is_on(self) -> bool | None:
        return self.hub.planner.covers_ev if self.hub.planner else None

    async def async_turn_on(self, **kwargs) -> None:
        self.hub.set_covers_ev(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        self.hub.set_covers_ev(False)
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state == "on":
            self.hub.set_covers_ev(True)
        self.async_write_ha_state()


class SolarLearningSwitch(SwitchEntity):
    """Correct the solar forecast by what the panels gave (v0.85.0,
    ``solar_learning.py``): on by default; it does nothing until enough
    days are learnt. The days are learnt either way. Kept in the history
    store, so it is not restored here."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Correct the solar forecast"
    _attr_icon = "mdi:weather-sunny-alert"

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_solar_learning"
        self.entity_id = f"switch.{DOMAIN}_solar_learning"
        solar = next((d for d in hub.devices if d.type == "solar"), None)
        self._attr_device_info = (
            solar.device_info(entry.entry_id) if solar is not None else DeviceInfo(
                identifiers={(DOMAIN, entry.entry_id)}, name=entry.title,
                manufacturer=MANUFACTURER, model="PowerPilot", sw_version=VERSION,
            )
        )

    @property
    def is_on(self) -> bool:
        return self.hub.solar_learning.enabled

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.add_listener(self._hub_updated))

    def _hub_updated(self) -> None:
        if self.hass is not None and self.is_on != self._shown:
            self._shown = self.is_on
            self.async_write_ha_state()

    _shown: bool | None = None

    async def async_turn_on(self, **kwargs) -> None:
        self.hub.set_solar_learning(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        self.hub.set_solar_learning(False)
        self.async_write_ha_state()


class DebugLogSwitch(SwitchEntity, RestoreEntity):
    """Write PowerPilot's debug log to a file (v0.12.0, like EV Smart
    Charger): <config>/powerpilot_logs/<date>.log (v0.86.0), 14 days kept.
    Off by default."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Debug log to file"
    _attr_icon = "mdi:file-document-outline"

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_debug_log"
        self.entity_id = f"switch.{DOMAIN}_debug_log"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    @property
    def is_on(self) -> bool:
        return self.hub.debug_log_enabled

    @property
    def extra_state_attributes(self) -> dict:
        return {"log_file": self.hub.debug_log_path}

    async def async_turn_on(self, **kwargs) -> None:
        await self.hub.async_set_debug_log(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        await self.hub.async_set_debug_log(False)
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state == "on":
            await self.hub.async_set_debug_log(True)
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        # A reload turns it on again from the kept state.
        await self.hub.async_set_debug_log(False)


class SimpleViewLockSwitch(SwitchEntity, RestoreEntity):
    """Users who are not administrators always see the page's Simple view
    (v0.66.0). Only the page reads it; the view itself (Simple / Advanced)
    is kept per Home Assistant user in the frontend's user data. Off by
    default."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Simple view for non-admin users"
    _attr_icon = "mdi:account-lock-outline"

    def __init__(self, entry: ConfigEntry) -> None:
        self._attr_unique_id = f"{entry.entry_id}_simple_view_lock"
        self.entity_id = f"switch.{DOMAIN}_simple_view_lock"
        self._attr_is_on = False
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    async def async_turn_on(self, **kwargs) -> None:
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._attr_is_on = last is not None and last.state == "on"
        self.async_write_ha_state()


class NotifySwitch(SwitchEntity, RestoreEntity):
    """One kind of notification to the mobile app on or off (v0.22.0, on by
    default except ``EVENTS_OFF_BY_DEFAULT``). Since v0.43.0 it only turns
    off the phones: the notice is still kept in Recent notifications and the
    logbook."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, event: str) -> None:
        self.hub = hub
        self.event = event
        name, icon = NOTIFY_NAMES.get(event, (f"Phone notification: {event}", "mdi:bell-outline"))
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{entry.entry_id}_notify_{event}"
        self.entity_id = f"switch.{DOMAIN}_notify_{event}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    @property
    def is_on(self) -> bool:
        return self.hub.notify_enabled.get(self.event, False)

    async def async_turn_on(self, **kwargs) -> None:
        self.hub.set_notify(self.event, True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        self.hub.set_notify(self.event, False)
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in ("on", "off"):
            self.hub.set_notify(self.event, last.state == "on")
        self.async_write_ha_state()


class LiveSwitch(SwitchEntity, RestoreEntity):
    """One kind of live activity on the phones' lock screens on or off
    (v0.101.0, defaults ``live_activity.LIVE_SETTINGS``), and whether a card
    starts only while the phone is home."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _names = LIVE_NAMES

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, key: str) -> None:
        self.hub = hub
        self.key = key
        name, icon = self._names.get(key, (key, "mdi:cellphone"))
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self.entity_id = f"switch.{DOMAIN}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    @property
    def is_on(self) -> bool:
        return self.hub.live_settings.get(self.key, False)

    def _set(self, on: bool) -> None:
        self.hub.set_live(self.key, on)

    async def async_turn_on(self, **kwargs) -> None:
        self._set(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        self._set(False)
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in ("on", "off"):
            self._set(last.state == "on")
        self.async_write_ha_state()


class QuietSwitch(LiveSwitch):
    """Quiet nights on or off, and whether the main fuse's notices sound
    anyway (v0.118.0, ``quiet.py``; both on by default)."""

    _names = QUIET_NAMES

    @property
    def is_on(self) -> bool:
        return bool(self.hub.quiet.get(self.key))

    def _set(self, on: bool) -> None:
        self.hub.set_quiet(self.key, on)
