"""Sensors for PowerPilot (read only)."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN, MANUFACTURER, VERSION
from .hub import PowerPilotHub


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: PowerPilotHub = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = []
    if hub.heat_pump is not None:
        entities += [
            HeatPumpStatusSensor(hub, entry),
            HeatPumpPowerSensor(hub, entry),
            HeatPumpEnergyTodaySensor(hub, entry),
        ]
    async_add_entities(entities)


class PowerPilotEntity(SensorEntity):
    """Base: one PowerPilot device, updated by the hub."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, key: str) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self.entity_id = f"sensor.{DOMAIN}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.add_listener(self._handle_update))
        self._handle_update()

    @callback
    def _handle_update(self) -> None:
        self._update_from_hub()
        self.async_write_ha_state()

    def _update_from_hub(self) -> None:
        raise NotImplementedError


class HeatPumpStatusSensor(PowerPilotEntity):
    """Off, on, eco or unknown, with the readings as attributes."""

    _attr_name = "Heat pump status"
    _attr_icon = "mdi:heat-pump"

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(hub, entry, "heat_pump_status")

    def _update_from_hub(self) -> None:
        snap = self.hub.heat_pump_snapshot
        if snap is None:
            self._attr_native_value = None
            return
        self._attr_native_value = snap.status
        self._attr_extra_state_attributes = {
            "running": snap.running,
            "eco": snap.eco,
            "indoor_temperature": snap.indoor_c,
            "outdoor_temperature": snap.outdoor_c,
            "power_w": snap.power_w,
            "power_source": snap.power_source,
            "energy_kwh": snap.energy_kwh,
        }


class HeatPumpPowerSensor(PowerPilotEntity):
    """Power from the mapped sensor, else derived from the energy meter."""

    _attr_name = "Heat pump power"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(hub, entry, "heat_pump_power")

    def _update_from_hub(self) -> None:
        snap = self.hub.heat_pump_snapshot
        self._attr_native_value = snap.power_w if snap else None
        self._attr_extra_state_attributes = {
            "source": snap.power_source if snap else None
        }


class HeatPumpEnergyTodaySensor(PowerPilotEntity, RestoreEntity):
    """Energy used today, from the meter's reading at the start of the day."""

    _attr_name = "Heat pump energy today"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(hub, entry, "heat_pump_energy_today")
        self._date: str | None = None
        self._baseline: float | None = None

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        if last is not None:
            today = dt_util.now().date().isoformat()
            if last.attributes.get("date") == today:
                baseline = last.attributes.get("baseline_kwh")
                if isinstance(baseline, (int, float)):
                    self._date = today
                    self._baseline = float(baseline)
        await super().async_added_to_hass()

    def _update_from_hub(self) -> None:
        snap = self.hub.heat_pump_snapshot
        meter = snap.energy_kwh if snap else None
        now = dt_util.now()
        today = now.date().isoformat()
        if meter is None:
            self._attr_native_value = None
            return
        if self._date != today or self._baseline is None or meter < self._baseline:
            self._date = today
            self._baseline = meter
        self._attr_native_value = round(meter - self._baseline, 3)
        self._attr_last_reset = _start_of_day(now)
        self._attr_extra_state_attributes = {
            "date": self._date,
            "baseline_kwh": self._baseline,
        }


def _start_of_day(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)
