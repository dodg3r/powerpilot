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
    CONF_CAR_BATTERY,
    CONF_CAR_CONNECTION,
    CONF_CAR_LOCATION,
    CONF_CAR_SOC,
    CONF_CAR_SOC_LIMIT,
    DEFAULT_CAR_BATTERY,
    DEVICE_TYPE_CAR,
    CONF_CHARGER_CURRENTS,
    CONF_CHARGING_POWER_L2,
    CONF_CHARGING_POWER_L3,
)
from .cars import car_matches, car_status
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
    # Car (v0.17.0): its charge limit (%), battery size (kWh), where it is
    # and whether it is home and plugged in (automatic selection).
    limit: float | None = None
    capacity_kwh: float | None = None
    location: str | None = None
    connection: str | None = None
    matches: bool = False
    # EV charger (v0.17.0): the measured current per phase (A), None
    # without current sensors.
    phase_currents: list[float] | None = None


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
        if self.device_type == DEVICE_TYPE_CAR:
            return self._read_car()
        energy = energy_to_kwh(
            self._value(CONF_DEVICE_ENERGY), self._unit(CONF_DEVICE_ENERGY)
        )
        self._track_energy(energy, now)
        power = power_to_w(self._value(CONF_DEVICE_POWER), self._unit(CONF_DEVICE_POWER))
        phase_currents = None
        if self.device_type == DEVICE_TYPE_EV_CHARGER:
            # Three-phase chargers may report the power per phase (v0.17.0).
            extra = [
                power_to_w(self._value(k), self._unit(k))
                for k in (CONF_CHARGING_POWER_L2, CONF_CHARGING_POWER_L3)
                if self.config.get(k)
            ]
            extra = [v for v in extra if v is not None]
            if extra:
                power = (power or 0.0) + sum(extra)
            phase_currents = self._phase_currents()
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
            phase_currents=phase_currents,
        )

    def _phase_currents(self) -> list[float] | None:
        """The charger's measured current per phase. One sensor counts for
        every phase (EV Smart Charger v2.39.0); under 0.1 A reads 0."""
        mapped = [k for k in CONF_CHARGER_CURRENTS if self.config.get(k)]
        if not mapped:
            return None
        values = []
        for key in mapped:
            value = self._value(key)
            if value is None:
                return None
            values.append(0.0 if abs(value) < 0.1 else abs(value))
        return values * 3 if len(values) == 1 else values

    def _read_car(self) -> DeviceSnapshot:
        location = self._state(CONF_CAR_LOCATION)
        connection = self._state(CONF_CAR_CONNECTION)
        loc = location.state if location is not None else None
        con = connection.state if connection is not None else None
        has_loc = bool(self.config.get(CONF_CAR_LOCATION))
        has_con = bool(self.config.get(CONF_CAR_CONNECTION))
        level = self._value(CONF_CAR_SOC)
        limit = self._value(CONF_CAR_SOC_LIMIT)
        # A limit in A (a car's charging current limit) is not a level.
        if limit is not None:
            unit = self._unit(CONF_CAR_SOC_LIMIT)
            if (unit and unit != "%") or not 0 < limit <= 100:
                limit = None
        try:
            capacity = float(self.config.get(CONF_CAR_BATTERY) or DEFAULT_CAR_BATTERY)
        except (TypeError, ValueError):
            capacity = DEFAULT_CAR_BATTERY
        return DeviceSnapshot(
            status=car_status(loc, con, has_loc, has_con),
            power_w=None,
            power_source="none",
            energy_kwh=None,
            level=level,
            limit=limit,
            capacity_kwh=capacity,
            location=loc,
            connection=con,
            matches=car_matches(loc, con, has_loc, has_con),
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
