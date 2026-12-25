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

from .entity_names import localize_entities
from .inverter_learning import DEFAULT_PROFILE_NAME
from .const import (
    DEVICE_MODES_OFFERED,
    DOMAIN,
    EV_MODES_OFFERED,
    HP_MODES_OFFERED,
    HOUSE_STYLE_NEON,
    HOUSE_STYLES,
    PRICE_BASES,
    PRICE_BASIS_BUY,
    PRICE_RESOLUTION_HOUR,
    PRICE_RESOLUTIONS,
    MANUFACTURER,
    VERSION,
)
from .device_settings import DAY_NAMES, DeviceSettingEntity, cars, ev_chargers, heat_pumps
from .heat_pump_schedule import SCHEDULE_MODES, TIME_OPTIONS
from .device import Device
from .hub import PowerPilotHub
from .cars import car_options
from .ev_charge import PLAN_STEPS, PROFILES
from .heat_pump_power import CONTROL_TYPES
from .charger_priority import PRIORITIES
from .planner import STRATEGIES
from .quiet import DEFAULT_START, DEFAULT_STOP, QUIET_END, QUIET_START


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: PowerPilotHub = hass.data[DOMAIN][entry.entry_id]
    entities: list[SelectEntity] = [
        HouseStyleSelect(entry), HousePriceBasisSelect(entry),
        PriceResolutionSelect(entry), PriceBasisSelect(entry),
    ]
    # No sound from the phones at night (v0.118.0), once phones are picked.
    if hub.notify_services:
        entities += [QuietStartSelect(hub, entry), QuietEndSelect(hub, entry)]
    if hub.planner is not None:
        entities.append(BatteryModeSelect(hub, entry))
        entities.append(BatteryStrategySelect(hub, entry))
        entities.append(InverterProfileSelect(hub, entry))
    # Heat pumps: Read / Shadow / Control (v0.35.0: Control switches Eco).
    for device in heat_pumps(hub):
        entities += [
            DeviceSelect(hub, entry, device, "mode", "mode", "Mode",
                         "mdi:eye-outline", list(HP_MODES_OFFERED)),
            DeviceSelect(hub, entry, device, "schedule_mode", "schedule_mode",
                         "Schedule mode", "mdi:calendar-sync", list(SCHEDULE_MODES)),
            # What Control controls (v0.39.0): Eco / on-off / both.
            DeviceSelect(hub, entry, device, "control_type", "control_type",
                         "Control type", "mdi:tune-variant", list(CONTROL_TYPES)),
        ]
        for day, name in DAY_NAMES.items():
            for part, label, icon in (
                ("start", "start", "mdi:clock-start"),
                ("stop", "stop", "mdi:clock-end"),
            ):
                entities.append(
                    DeviceSelect(hub, entry, device, f"{day}_{part}", f"{day}_{part}",
                                 f"{name} {label}", icon, list(TIME_OPTIONS))
                )
    # EV chargers: Read / Shadow / Control (v0.16.0); the charging profile,
    # the car on the charger and the ready time per weekday (v0.17.0).
    for device in ev_chargers(hub):
        entities += [
            DeviceSelect(hub, entry, device, "mode", "mode", "Mode",
                         "mdi:ev-station", list(EV_MODES_OFFERED)),
            DeviceSelect(hub, entry, device, "profile", "profile", "Charging profile",
                         "mdi:solar-power-variant", list(PROFILES)),
            # The charge plan per hour or quarter hour (v0.128.0).
            DeviceSelect(hub, entry, device, "plan_step", "plan_step", "Plan charging per",
                         "mdi:clock-time-three-outline", list(PLAN_STEPS)),
            CarSelect(hub, entry, device),
            # The one-tap charge plan's ready time (v0.77.0).
            DeviceSelect(hub, entry, device, "quick_time", "quick_time",
                         "Tomorrow plan ready time", "mdi:clock-check-outline",
                         list(TIME_OPTIONS)),
        ]
        for day, name in DAY_NAMES.items():
            entities.append(
                DeviceSelect(hub, entry, device, f"{day}_ready_time", f"time_{day}",
                             f"{name} ready time", "mdi:clock-check-outline",
                             list(TIME_OPTIONS))
            )
    # A car's priority when the main fuse runs short (v0.28.0).
    for device in cars(hub):
        entities.append(
            DeviceSelect(hub, entry, device, "priority", "priority", "Priority",
                         "mdi:sort-numeric-ascending", list(PRIORITIES))
        )
    localize_entities(entities, hass.config.language)
    async_add_entities(entities)


# Selects whose options are translated (``entity.select.<key>.state``).
_TRANSLATED = ("mode", "schedule_mode", "control_type", "profile", "plan_step", "priority")


class HouseStyleSelect(SelectEntity, RestoreEntity):
    """The house picture on the PowerPilot page (v0.21.0). Only the page
    reads it; nothing else changes."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "House picture"
    _attr_translation_key = "house_style"
    _attr_icon = "mdi:home-variant-outline"
    _attr_options = list(HOUSE_STYLES)
    _key = "house_style"
    _default = HOUSE_STYLE_NEON

    def __init__(self, entry: ConfigEntry) -> None:
        self._attr_unique_id = f"{entry.entry_id}_{self._key}"
        self.entity_id = f"select.{DOMAIN}_{self._key}"
        self._attr_current_option = self._default
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    async def async_select_option(self, option: str) -> None:
        if option not in self._attr_options:
            return
        self._attr_current_option = option
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in self._attr_options:
            self._attr_current_option = last.state
        self.async_write_ha_state()


class PriceResolutionSelect(HouseStyleSelect):
    """The price chart's resolution (v0.65.0): hourly or quarter-hour
    prices. Only the page reads it; the battery plan uses quarter prices
    whenever the price sensor has them."""

    _attr_name = "Price chart resolution"
    _attr_translation_key = "price_resolution"
    _attr_icon = "mdi:chart-timeline-variant"
    _attr_options = list(PRICE_RESOLUTIONS)
    _key = "price_resolution"
    _default = PRICE_RESOLUTION_HOUR


class PriceBasisSelect(HouseStyleSelect):
    """What the price charts show (v0.94.0): the buy price (spot with VAT,
    markup, grid fee and energy tax) or the plain spot price. Only the page
    and the dashboard cards read it; plans and costs keep the buy price."""

    _attr_name = "Price chart price"
    _attr_translation_key = "price_chart_basis"
    _attr_icon = "mdi:cash-multiple"
    _attr_options = list(PRICE_BASES)
    _key = "price_chart_basis"
    _default = PRICE_BASIS_BUY


class HousePriceBasisSelect(PriceBasisSelect):
    """What the house picture's heading shows (v0.127.0): the buy price with
    the sell price under it, or the plain spot price alone. Its own choice,
    apart from the price charts'; only the page and the house card read it."""

    _attr_name = "House picture price"
    _attr_translation_key = "house_price_basis"
    _attr_icon = "mdi:home-lightning-bolt-outline"
    _key = "house_price_basis"


class QuietStartSelect(HouseStyleSelect):
    """When Quiet nights begins (v0.118.0, ``quiet.py``)."""

    _attr_name = "Quiet nights from"
    _attr_translation_key = None
    _attr_icon = "mdi:bell-sleep-outline"
    _attr_options = list(TIME_OPTIONS)
    _key = QUIET_START
    _default = DEFAULT_START

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(entry)
        self.hub = hub

    async def async_select_option(self, option: str) -> None:
        await super().async_select_option(option)
        self.hub.set_quiet(self._key, self._attr_current_option)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.hub.set_quiet(self._key, self._attr_current_option)


class QuietEndSelect(QuietStartSelect):
    """When Quiet nights ends."""

    _attr_name = "Quiet nights until"
    _key = QUIET_END
    _default = DEFAULT_STOP


class BatteryModeSelect(SelectEntity, RestoreEntity):
    """Read or shadow for the home battery."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Battery mode"
    _attr_translation_key = "mode"
    _attr_icon = "mdi:home-battery-outline"
    _attr_options = list(DEVICE_MODES_OFFERED)

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_battery_mode"
        self.entity_id = f"select.{DOMAIN}_battery_mode"
        # On the home battery's own device (v0.13.0).
        self._attr_device_info = hub.battery_device_info(entry.entry_id)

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
        # The mode in effect follows the strategy (Shadow with the
        # inverter's own AI, v0.93.5).
        self.async_on_remove(self.hub.add_listener(self.async_write_ha_state))
        self.async_write_ha_state()


class BatteryStrategySelect(SelectEntity, RestoreEntity):
    """The home battery's strategy (v0.43.0): Self-use First (default) /
    Balanced Energy / Profit Max. Changes only the plan; the battery is never
    controlled."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Battery strategy"
    _attr_translation_key = "battery_strategy"
    _attr_icon = "mdi:strategy"
    _attr_options = list(STRATEGIES)

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_battery_strategy"
        self.entity_id = f"select.{DOMAIN}_battery_strategy"
        self._attr_device_info = hub.battery_device_info(entry.entry_id)

    @property
    def current_option(self) -> str | None:
        return self.hub.battery_strategy

    async def async_select_option(self, option: str) -> None:
        if option not in STRATEGIES:
            return
        self.hub.set_battery_strategy(option)
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in STRATEGIES:
            self.hub.set_battery_strategy(last.state)
        self.async_write_ha_state()


class InverterProfileSelect(SelectEntity):
    """The inverter profile in use (v0.69.0): which mode the inverter's own
    AI runs, by the name the user gave it (inverters name their modes
    differently). Its options are the user's profiles; PowerPilot learns
    per profile. Kept in the history store, not restored from the state."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Inverter profile"
    _attr_icon = "mdi:solar-power-variant"

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_inverter_profile"
        self.entity_id = f"select.{DOMAIN}_inverter_profile"
        self._attr_device_info = hub.battery_device_info(entry.entry_id)

    @property
    def options(self) -> list[str]:
        planner = self.hub.planner
        names = planner.learning.names if planner is not None else []
        return names or [DEFAULT_PROFILE_NAME]

    @property
    def current_option(self) -> str | None:
        planner = self.hub.planner
        profile = planner.learning.active_profile if planner is not None else None
        return profile["name"] if profile else None

    async def async_select_option(self, option: str) -> None:
        self.hub.select_inverter_profile(option)
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.add_listener(self.async_write_ha_state))


class DeviceSelect(DeviceSettingEntity, SelectEntity):
    """A device's mode (heat pump: Read / Shadow / Control since v0.35.0), its
    schedule mode (Auto / Manual) or a start / stop time of a weekday."""

    def __init__(
        self,
        hub: PowerPilotHub,
        entry: ConfigEntry,
        device: Device,
        key: str,
        setting: str,
        name: str,
        icon: str,
        options: list[str],
    ) -> None:
        super().__init__(hub, entry, device, "select", key, setting, name, icon)
        self._attr_options = options
        # v0.28.0: the options in Home Assistant's language.
        if key in _TRANSLATED:
            self._attr_translation_key = key

    @property
    def current_option(self) -> str | None:
        return self.setting_value

    async def async_select_option(self, option: str) -> None:
        if option in self.options:
            self._store(option)

    def _parse(self, state: str):
        return state if state in self.options else None


class CarSelect(DeviceSelect):
    """The car on an EV charger (v0.17.0): the guest or one of the cars.
    Automatic selection changes it when a car comes home and is plugged in."""

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        super().__init__(hub, entry, device, "car", "car", "Car", "mdi:car",
                         car_options(hub.car_names))

    @property
    def current_option(self) -> str | None:
        return self.hub.active_car_name(self.device)
