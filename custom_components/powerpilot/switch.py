"""A heat pump's own on / off settings as switches (v0.9.0).

"Only below outdoor temperature" and the weekdays of the manual schedule.
These are PowerPilot's own settings, kept over restarts; nothing is sent to
the heat pump.
"""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .device_settings import DAY_NAMES, DeviceSettingEntity, heat_pumps
from .hub import Device, PowerPilotHub


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: PowerPilotHub = hass.data[DOMAIN][entry.entry_id]
    entities: list[SwitchEntity] = []
    for device in heat_pumps(hub):
        entities.append(
            DeviceSwitch(hub, entry, device, "outdoor_limit", "outdoor_limit",
                         "Only below outdoor temperature", "mdi:thermometer-low")
        )
        for day, name in DAY_NAMES.items():
            entities.append(
                DeviceSwitch(hub, entry, device, day, f"{day}_enabled", name,
                             "mdi:calendar-today")
            )
    async_add_entities(entities)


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
