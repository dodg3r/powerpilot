"""Planner settings as number entities (changed from the dashboard).

These are PowerPilot's own settings, kept over restarts. Changing one makes
the planner plan again at once. Nothing here is sent to any device.
"""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    CONF_BATTERY_MAX_CYCLES,
    CONF_BATTERY_MIN_SOC,
    CONF_BATTERY_MIN_SPREAD,
    DOMAIN,
    MANUFACTURER,
    VERSION,
)
from .hub import PowerPilotHub


@dataclass(frozen=True)
class SettingDef:
    key: str            # entity key (entity id: number.powerpilot_<key>)
    setting: str        # planner setting (PLANNER_SETTING_KEYS)
    name: str
    icon: str
    minimum: float
    maximum: float
    step: float
    unit: str | None = None


SETTINGS = (
    SettingDef(
        "min_battery_level", CONF_BATTERY_MIN_SOC, "Min battery level",
        "mdi:battery-low", 0, 90, 1, "%",
    ),
    SettingDef(
        "max_battery_cycles", CONF_BATTERY_MAX_CYCLES, "Max battery cycles per day",
        "mdi:battery-sync-outline", 0, 10, 0.1,
    ),
    SettingDef(
        "min_price_spread", CONF_BATTERY_MIN_SPREAD, "Min price spread",
        "mdi:cash-sync", 0, 10, 0.01,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: PowerPilotHub = hass.data[DOMAIN][entry.entry_id]
    if hub.planner is None:
        return
    async_add_entities(PlannerSettingNumber(hub, entry, d) for d in SETTINGS)


class PlannerSettingNumber(NumberEntity, RestoreEntity):
    """One planner setting; behaves like an input_number."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, definition: SettingDef) -> None:
        self.hub = hub
        self.definition = definition
        self._attr_unique_id = f"{entry.entry_id}_{definition.key}"
        self.entity_id = f"number.{DOMAIN}_{definition.key}"
        self._attr_name = definition.name
        self._attr_icon = definition.icon
        self._attr_native_min_value = definition.minimum
        self._attr_native_max_value = definition.maximum
        self._attr_native_step = definition.step
        unit = definition.unit
        if definition.setting == CONF_BATTERY_MIN_SPREAD:
            unit = hub.price_unit  # the price's own unit, e.g. SEK/kWh
        self._attr_native_unit_of_measurement = unit
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    @property
    def native_value(self) -> float | None:
        planner = self.hub.planner
        return planner.setting(self.definition.setting) if planner else None

    async def async_set_native_value(self, value: float) -> None:
        value = min(self.native_max_value, max(self.native_min_value, float(value)))
        self.hub.set_planner_setting(self.definition.setting, value)
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            try:
                value = float(last.state)
            except (TypeError, ValueError):
                value = None
            if value is not None and self.native_min_value <= value <= self.native_max_value:
                self.hub.set_planner_setting(self.definition.setting, value)
        # Without a kept value the start value comes from the config entry.
        self.async_write_ha_state()
