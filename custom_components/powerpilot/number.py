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

from .entity_names import localize_entities
from .const import (
    CONF_BATTERY_MAX_CYCLES,
    CONF_BATTERY_MIN_SOC,
    CONF_BATTERY_MIN_SPREAD,
    CONF_BATTERY_RESERVE_SOC,
    CONF_BATTERY_WEAR_COST,
    DOMAIN,
    MANUFACTURER,
    VERSION,
)
from .device_settings import DAY_NAMES, DeviceSettingEntity, ev_chargers, heat_pumps
from .device import Device
from .hub import PowerPilotHub


# The price charts' ceiling (v0.88.0), in the price sensor's unit.
PRICE_CEILING_DEFAULT = 3.0
PRICE_CEILING_MIN = 0.5
PRICE_CEILING_MAX = 1000.0
# v0.90.0: a green line across every price chart at this price (0 = none).
PRICE_LINE_DEFAULT = 0.0
PRICE_LINE_MIN = 0.0
PRICE_LINE_MAX = 1000.0
# v0.94.0: the same two for the spot price chart (spot is a lot lower).
SPOT_CEILING_DEFAULT = 1.5
SPOT_CEILING_MIN = 0.25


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
    # Strategy settings (v0.43.0).
    SettingDef(
        "battery_reserve_level", CONF_BATTERY_RESERVE_SOC, "Reserve for own use",
        "mdi:battery-lock", 0, 100, 5, "%",
    ),
    SettingDef(
        "battery_wear_cost", CONF_BATTERY_WEAR_COST, "Battery wear cost",
        "mdi:battery-minus-outline", 0, 5, 0.01,
    ),
)


# A heat pump's own numbers (v0.9.0); key = entity key, setting = the
# ScheduleSettings field.
HEAT_PUMP_SETTINGS = (
    SettingDef(
        "run_hours", "run_hours", "Run hours per day", "mdi:timer-outline",
        0, 24, 1, "h",
    ),
    # Auto's price limit (v0.105.0, with the switch "Only when price is
    # below"), in the price's own unit.
    SettingDef(
        "max_price", "max_price", "Run price limit", "mdi:cash-clock",
        0, 1000, 0.05,
    ),
    SettingDef(
        "max_outdoor_temp", "max_outdoor_c", "Max outdoor temperature",
        "mdi:thermometer-chevron-up", -30, 30, 0.5, "°C",
    ),
    # Eco hours per day at most (v0.35.0).
    SettingDef(
        "eco_max_hours", "eco_max_hours", "Max Eco hours per day", "mdi:leaf",
        0, 24, 1, "h",
    ),
    # Less house use in the battery plan during Eco (v0.38.0); more after it
    # (v0.71.0: the heat pump catches up; replaces "Less use the hour after").
    SettingDef(
        "eco_during_kwh", "eco_during_kwh", "Less use during Eco", "mdi:leaf",
        0, 3, 0.1, "kWh",
    ),
    SettingDef(
        "eco_rebound_kwh", "eco_rebound_kwh", "Extra use after Eco", "mdi:leaf",
        0, 10, 0.1, "kWh",
    ),
    SettingDef(
        "eco_rebound_hours", "eco_rebound_hours", "Hours the extra use spreads over",
        "mdi:leaf", 1, 6, 1, "h",
    ),
    # No Eco at this day mean outdoor temperature and colder (v0.85.0, with
    # the switch "Fewer Eco hours when cold").
    SettingDef(
        "eco_min_outdoor", "eco_min_outdoor_c", "No Eco below outdoor temperature",
        "mdi:snowflake-thermometer", -30, -1, 1, "°C",
    ),
)


# An EV charger's own numbers (v0.17.0, like EV Smart Charger): the night
# current, the solar forecast that makes the night before a reserve, Force
# charging's current and target (the former Boost's keys), and the target level per weekday.
EV_SETTINGS = (
    SettingDef("night_amps", "night_amps", "Charge plan max current",
               "mdi:current-ac", 6, 32, 1, "A"),
    SettingDef("solar_skip_kwh", "solar_skip_kwh", "Skip night before sunny day",
               "mdi:weather-sunny", 0, 100, 1, "kWh"),
    SettingDef("boost_amps", "boost_amps", "Force charging current",
               "mdi:lightning-bolt", 6, 32, 1, "A"),
    SettingDef("boost_target", "boost_target", "Force charging target",
               "mdi:battery-arrow-up", 0, 100, 5, "%"),
    # The one-tap charge plan's target (v0.77.0).
    SettingDef("quick_target", "quick_target", "Tomorrow plan target",
               "mdi:battery-charging-80", 0, 100, 5, "%"),
) + tuple(
    SettingDef(f"{day}_target", f"target_{day}", f"{name} target",
               "mdi:battery-charging-80", 0, 100, 5, "%")
    for day, name in DAY_NAMES.items()
) + (
    # Solar surplus like EV Smart Charger (v0.18.0): the start offset.
    SettingDef("solar_start_offset", "solar_offset", "Solar start threshold",
               "mdi:tune-vertical", -4, 4, 0.5, "A"),
    # v0.48.0 (EV Smart Charger): solar charging's ceiling, drop delay and
    # the fast response to a sudden house load.
    SettingDef("solar_max_amps", "solar_max_amps", "Solar max current",
               "mdi:current-ac", 6, 32, 1, "A"),
    SettingDef("solar_drop_delay", "solar_drop_delay", "Solar drop delay",
               "mdi:timer-sand", 5, 600, 5, "s"),
    SettingDef("spike_delay", "spike_delay", "Fast response to sudden load",
               "mdi:flash-alert", 0, 120, 5, "s"),
    SettingDef("import_threshold", "import_threshold", "Grid import threshold",
               "mdi:transmission-tower-import", 0, 2000, 50, "W"),
)
# "Home battery first up to" (v0.18.0), only with a home battery.
EV_BATTERY_SETTINGS = (
    SettingDef("battery_first", "battery_first", "Home battery first up to",
               "mdi:home-battery-outline", 0, 100, 5, "%"),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: PowerPilotHub = hass.data[DOMAIN][entry.entry_id]
    entities: list[NumberEntity] = [
        PriceCeilingNumber(hub, entry), PriceLineNumber(hub, entry),
        SpotCeilingNumber(hub, entry), SpotLineNumber(hub, entry),
    ]
    if hub.planner is not None:
        entities += [PlannerSettingNumber(hub, entry, d) for d in SETTINGS]
    for device in heat_pumps(hub):
        entities += [
            (DevicePriceNumber if d.setting == "max_price" else DeviceNumber)(
                hub, entry, device, d
            )
            for d in HEAT_PUMP_SETTINGS
        ]
    for device in ev_chargers(hub):
        entities += [DeviceNumber(hub, entry, device, d) for d in EV_SETTINGS]
        if hub.battery is not None:
            entities += [DeviceNumber(hub, entry, device, d) for d in EV_BATTERY_SETTINGS]
    localize_entities(entities, hass.config.language)
    async_add_entities(entities)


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
        if definition.setting in (CONF_BATTERY_MIN_SPREAD, CONF_BATTERY_WEAR_COST):
            unit = hub.price_unit  # the price's own unit, e.g. SEK/kWh
        self._attr_native_unit_of_measurement = unit
        # On the home battery's own device (v0.13.0).
        self._attr_device_info = hub.battery_device_info(entry.entry_id)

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


class DeviceNumber(DeviceSettingEntity, NumberEntity):
    """A heat pump's run hours per day (Auto) or its outdoor limit."""

    _attr_mode = NumberMode.BOX

    def __init__(
        self, hub: PowerPilotHub, entry: ConfigEntry, device: Device, definition: SettingDef
    ) -> None:
        super().__init__(
            hub, entry, device, "number", definition.key, definition.setting,
            definition.name, definition.icon,
        )
        self._attr_native_min_value = definition.minimum
        self._attr_native_max_value = definition.maximum
        self._attr_native_step = definition.step
        self._attr_native_unit_of_measurement = definition.unit

    @property
    def native_value(self) -> float | None:
        return self.setting_value

    async def async_set_native_value(self, value: float) -> None:
        self._store(min(self.native_max_value, max(self.native_min_value, float(value))))

    def _parse(self, state: str):
        try:
            value = float(state)
        except (TypeError, ValueError):
            return None
        if self.native_min_value <= value <= self.native_max_value:
            return value
        return None


class DevicePriceNumber(DeviceNumber):
    """A device's price setting (v0.105.0), in the price's own unit."""

    @property
    def native_unit_of_measurement(self) -> str | None:
        return self.hub.price_unit  # e.g. SEK/kWh, known once prices are read

    def _shown(self):
        # The unit too: it is written once the first prices bring it.
        return self.setting_value, self.hub.price_unit


class PriceCeilingNumber(NumberEntity, RestoreEntity):
    """The price charts' ceiling (v0.88.0): every price chart on the page
    and the dashboard cards is drawn from 0 to this price, raised only by a
    higher price. Only the page reads it; nothing else changes."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Price chart ceiling"
    _attr_icon = "mdi:chart-bar"
    _attr_native_min_value = PRICE_CEILING_MIN
    _attr_native_max_value = PRICE_CEILING_MAX
    _attr_native_step = 0.5
    _key = "price_chart_ceiling"
    _default = PRICE_CEILING_DEFAULT

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_{self._key}"
        self.entity_id = f"number.{DOMAIN}_{self._key}"
        self._attr_native_value = self._default
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    @property
    def native_unit_of_measurement(self) -> str | None:
        return self.hub.price_unit  # the price's own unit, e.g. SEK/kWh

    async def async_set_native_value(self, value: float) -> None:
        self._attr_native_value = min(
            self.native_max_value, max(self.native_min_value, float(value))
        )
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
                self._attr_native_value = value
        self.async_write_ha_state()


class PriceLineNumber(PriceCeilingNumber):
    """A green line across every price chart at this price (v0.90.0), so the
    family sees at a glance whether the electricity is under it. 0 = no
    line. Only the page reads it; nothing else changes."""

    _attr_name = "Price chart green line"
    _attr_icon = "mdi:minus"
    _attr_native_min_value = PRICE_LINE_MIN
    _attr_native_max_value = PRICE_LINE_MAX
    _attr_native_step = 0.25
    _key = "price_chart_green_line"
    _default = PRICE_LINE_DEFAULT


class SpotCeilingNumber(PriceCeilingNumber):
    """The price charts' ceiling when they show the spot price (v0.94.0,
    ``select.powerpilot_price_chart_basis``). Only the page reads it."""

    _attr_name = "Price chart spot ceiling"
    _attr_native_min_value = SPOT_CEILING_MIN
    _attr_native_step = 0.25
    _key = "price_chart_spot_ceiling"
    _default = SPOT_CEILING_DEFAULT


class SpotLineNumber(PriceLineNumber):
    """The green line when the price charts show the spot price (v0.94.0),
    0 = no line. Only the page reads it."""

    _attr_name = "Price chart spot green line"
    _attr_native_step = 0.05
    _key = "price_chart_spot_green_line"
