"""Mode per device as select entities (changed from the dashboard).

Read: PowerPilot only reads and shows the device. Shadow: it also plans and
shows the plan. Control is not offered: nothing is ever sent to a device.
The mode is PowerPilot's own setting, kept over restarts.
"""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DEVICE_MODES_OFFERED, DOMAIN, MANUFACTURER, VERSION
from .hub import PowerPilotHub


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: PowerPilotHub = hass.data[DOMAIN][entry.entry_id]
    if hub.planner is None:
        return
    async_add_entities([BatteryModeSelect(hub, entry)])


class BatteryModeSelect(SelectEntity, RestoreEntity):
    """Read or shadow for the home battery."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Battery mode"
    _attr_icon = "mdi:home-battery-outline"
    _attr_options = list(DEVICE_MODES_OFFERED)

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_battery_mode"
        self.entity_id = f"select.{DOMAIN}_battery_mode"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    @property
    def current_option(self) -> str | None:
        return self.hub.battery_mode

    async def async_select_option(self, option: str) -> None:
        if option not in DEVICE_MODES_OFFERED:
            return
        self.hub.set_battery_mode(option)
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in DEVICE_MODES_OFFERED:
            self.hub.set_battery_mode(last.state)
        self.async_write_ha_state()
