"""Reader for an EV charger, solar, the home battery or another device
(read only, v0.8.0; solar and battery since v0.13.0).

The user maps a power sensor and / or an energy meter (and, for a charger,
its status sensor). Without a power sensor the power is derived from the
energy meter, the same way as for the heat pump. Nothing is ever sent to
the device.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import time

from homeassistant.core import HomeAssistant

from .const import (
    CHARGER_CHARGING_W,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_SOLAR_FORECAST_TODAY,
    CONF_SOLAR_FORECAST_TOMORROW,
    CONF_SOLAR_POWER,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_SOLAR,
    DEVICE_TYPE_LIST_KEYS,
    FLOW_IDLE_W,
    entity_list,
    CONF_CHARGE_PLAN,
    CONF_CHARGER_STATUS,
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_POWER,
    CONF_DEVICE_TYPE,
    DEVICE_ON_W,
    DEVICE_TYPE_EV_CHARGER,
    DEVICE_TYPE_KEYS,
)
from .devices import battery_status, charger_status, device_status, solar_status
from .heat_pump import _number
from .ev_plan import planned_charging
from .heat_pump import HeatPumpReader, energy_to_kwh, power_to_w


@dataclass(frozen=True)
class DeviceSnapshot:
    """One reading of an EV charger or another device."""

    status: str
    power_w: float | None
    power_source: str  # "sensor", "energy" or "none"
    energy_kwh: float | None
    charger_status: str | None = None  # the charger's own status text
    # kWh per planned hour from a linked charge plan (v0.10.0), None without.
    planned: dict[datetime, float] | None = field(default=None, compare=False)
    # Battery: its level in %. Solar: the forecast for today / tomorrow (kWh).
    level: float | None = None
    forecast_today_kwh: float | None = None
    forecast_tomorrow_kwh: float | None = None


class DeviceReader(HeatPumpReader):
    """Reads a device's mapped entities into a snapshot."""

    def __init__(self, hass: HomeAssistant, config: dict) -> None:
        super().__init__(hass, config)
        self.device_type = config.get(CONF_DEVICE_TYPE)

    def entities(self) -> list[str]:
        keys = DEVICE_TYPE_KEYS.get(self.device_type, ())
        found = [self.config[key] for key in keys if self.config.get(key)]
        for key in DEVICE_TYPE_LIST_KEYS.get(self.device_type, ()):
            found += entity_list(self.config.get(key))
        return found

    def _forecast(self, key: str) -> float | None:
        values = [
            _number(state.state)
            for state in (self.hass.states.get(e) for e in entity_list(self.config.get(key)))
            if state is not None
        ]
        values = [v for v in values if v is not None]
        return round(sum(values), 2) if values else None

    def read(self, now: float | None = None) -> DeviceSnapshot:
        now = time.monotonic() if now is None else now
        if self.device_type == DEVICE_TYPE_BATTERY:
            return self._read_battery()
        if self.device_type == DEVICE_TYPE_SOLAR:
            return self._read_solar(now)
        energy = energy_to_kwh(
            self._value(CONF_DEVICE_ENERGY), self._unit(CONF_DEVICE_ENERGY)
        )
        self._track_energy(energy, now)
        power = power_to_w(self._value(CONF_DEVICE_POWER), self._unit(CONF_DEVICE_POWER))
        source = "sensor"
        if power is None:
            power, source = self._fallback_power(None, now)
        power = None if power is None else max(0.0, round(power, 1))
        raw = None
        planned = None
        if self.device_type == DEVICE_TYPE_EV_CHARGER:
            state = self._state(CONF_CHARGER_STATUS)
            raw = state.state if state is not None else None
            status = charger_status(power, CHARGER_CHARGING_W)
            if self.config.get(CONF_CHARGE_PLAN):
                plan = self._state(CONF_CHARGE_PLAN)
                planned = planned_charging(dict(plan.attributes)) if plan else {}
        else:
            status = device_status(power, DEVICE_ON_W)
        return DeviceSnapshot(
            status=status,
            power_w=power,
            power_source=source,
            energy_kwh=energy,
            charger_status=raw,
            planned=planned,
        )

    def _read_battery(self) -> DeviceSnapshot:
        """+ = charging (the sensor's sign flipped when it says so)."""
        power = power_to_w(self._value(CONF_BATTERY_POWER), self._unit(CONF_BATTERY_POWER))
        if power is not None and self.config.get(CONF_BATTERY_INVERT):
            power = -power
        power = None if power is None else round(power, 1)
        return DeviceSnapshot(
            status=battery_status(power, FLOW_IDLE_W),
            power_w=power,
            power_source="sensor" if power is not None else "none",
            energy_kwh=None,
            level=self._value(CONF_BATTERY_SOC),
        )

    def _read_solar(self, now: float) -> DeviceSnapshot:
        energy = energy_to_kwh(
            self._value(CONF_DEVICE_ENERGY), self._unit(CONF_DEVICE_ENERGY)
        )
        self._track_energy(energy, now)
        power = power_to_w(self._value(CONF_SOLAR_POWER), self._unit(CONF_SOLAR_POWER))
        source = "sensor"
        if power is None:
            power, source = self._fallback_power(None, now)
        power = None if power is None else max(0.0, round(power, 1))
        return DeviceSnapshot(
            status=solar_status(power, FLOW_IDLE_W),
            power_w=power,
            power_source=source,
            energy_kwh=energy,
            forecast_today_kwh=self._forecast(CONF_SOLAR_FORECAST_TODAY),
            forecast_tomorrow_kwh=self._forecast(CONF_SOLAR_FORECAST_TOMORROW),
        )
