"""A device's own settings as entities (v0.9.0, heat pumps).

Number, select and switch entities share this base: each holds one value of
the device's ``ScheduleSettings``, is kept over restarts and makes the hub
plan again when it changes. These are PowerPilot's own settings; nothing is
sent to the device.
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .device import Device
from .hub import PowerPilotHub

DAY_NAMES = {
    "monday": "Monday",
    "tuesday": "Tuesday",
    "wednesday": "Wednesday",
    "thursday": "Thursday",
    "friday": "Friday",
    "saturday": "Saturday",
    "sunday": "Sunday",
}


class DeviceSettingEntity(RestoreEntity):
    """One setting of one device."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        hub: PowerPilotHub,
        entry: ConfigEntry,
        device: Device,
        platform: str,
        key: str,
        setting: str,
        name: str,
        icon: str,
    ) -> None:
        self.hub = hub
        self.device = device
        self.setting = setting
        self._attr_unique_id = f"{entry.entry_id}_{device.slug}_{key}"
        self.entity_id = f"{platform}.{DOMAIN}_{device.slug}_{key}"
        self._attr_name = name
        self._attr_icon = icon
        self._attr_device_info = device.device_info(entry.entry_id)

    @property
    def setting_value(self):
        return self.device.settings.get(self.setting) if self.device.settings else None

    def _store(self, value) -> None:
        self.hub.set_device_setting(self.device.slug, self.setting, value)
        self._last_written = self._shown()
        self.async_write_ha_state()

    def _parse(self, state: str):
        """A kept state as a setting value, or None (each platform)."""
        raise NotImplementedError

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.add_listener(self._hub_updated))
        last = await self.async_get_last_state()
        if last is not None and last.state not in (None, "unknown", "unavailable"):
            value = self._parse(last.state)
            if value is not None and self.device.settings is not None:
                # Many settings come back at start: plan once, a moment later.
                if self.device.settings.set(self.setting, value):
                    self.hub.schedule_refresh()
        self._last_written = self._shown()
        self.async_write_ha_state()

    def _shown(self):
        """The value the entity shows (the select's option for the car)."""
        return getattr(self, "current_option", self.setting_value)

    def _hub_updated(self) -> None:
        # A setting the hub changed itself (v0.17.0: a passed car-ready day,
        # a finished Boost, automatic car selection).
        value = self._shown()
        if value != getattr(self, "_last_written", None):
            self._last_written = value
            self.async_write_ha_state()


def heat_pumps(hub: PowerPilotHub) -> list[Device]:
    return [
        d for d in hub.devices if d.type == "heat_pump" and d.settings is not None
    ]


def cars(hub: PowerPilotHub) -> list[Device]:
    """Car devices with their own settings (v0.28.0: the priority)."""
    return [d for d in hub.cars if d.settings is not None]


def ev_chargers(hub: PowerPilotHub) -> list[Device]:
    """EV chargers with PowerPilot's own charging (v0.16.0)."""
    return hub.ev_chargers
