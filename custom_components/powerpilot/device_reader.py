"""Reader for an EV charger, solar, the home battery or another device
(read only, v0.8.0; solar and battery since v0.13.0).

The user maps a power sensor and / or an energy meter (and, for a charger,
its status sensor). Without a power sensor the power is derived from the
energy meter, the same way as for the heat pump. Nothing is ever sent to
the device.
"""
from __future__ import annotations

from dataclasses import dataclass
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
    CONF_SOLAR_ENERGY_TODAY,
    CONF_SOLAR_POWER,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_SOLAR,
    DEVICE_TYPE_LIST_KEYS,
    FLOW_IDLE_W,
    entity_list,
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
from .cars import car_matches, car_status, match_known
from .devices import (
    battery_extra_phases,
    battery_status,
    charger_status,
    device_status,
    solar_status,
)
from .values import state_number as _number
from .phases import currents_from_powers, phase_attributes
from .entity_fit import AMPS, wrong_unit
from .heat_pump import HeatPumpReader, energy_to_kwh, power_to_w


@dataclass(frozen=True)
class DeviceSnapshot:
    """One reading of an EV charger or another device."""

    status: str
    power_w: float | None
    power_source: str  # "sensor", "energy" or "none"
    energy_kwh: float | None
    charger_status: str | None = None  # the charger's own status text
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
    # v0.122.0: ``matches``, None while its sensors are silent, and whether
    # ``level`` is the last known one, when it was read and what the charger
    # gave since (``car_memory``, set by the hub).
    match_known: bool | None = None
    remembered: bool = False
    level_read: float | None = None
    level_read_at: datetime | None = None
    charged_since_kwh: float | None = None
    # EV charger (v0.17.0): the measured current per phase (A), None
    # without current sensors; since v0.29.0 also from the power per phase.
    phase_currents: list[float] | None = None
    # EV charger (v0.29.0): the power per phase (W) from L2 / L3 sensors or
    # the power sensor's L1 / L2 / L3 attributes, None without.
    phase_power_w: list[float | None] | None = None
    # Solar (v0.86.0): the daily energy sensor's reading (kWh, starts over
    # each day), None without one.
    energy_daily_kwh: float | None = None


# Below this the charger draws nothing: its phase attributes may be stale.
CHARGER_PHASE_ZERO_W = 50.0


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
            energy_to_kwh(_number(state.state), state.attributes.get("unit_of_measurement"))
            for state in (self.hass.states.get(e) for e in entity_list(self.config.get(key)))
            if state is not None
        ]
        values = [v for v in values if v is not None]
        return round(sum(values), 2) if values else None

    def live_power_w(self) -> float | None:
        """The power sensor now (W, a charger's L2 / L3 added), for the
        page's live values (v0.57.0); None for solar, the battery and cars
        (the house view reads those from the house) and without a sensor."""
        if self.device_type in (DEVICE_TYPE_BATTERY, DEVICE_TYPE_SOLAR, DEVICE_TYPE_CAR):
            return None
        power = power_to_w(self._value(CONF_DEVICE_POWER), self._unit(CONF_DEVICE_POWER))
        if self.device_type == DEVICE_TYPE_EV_CHARGER:
            power, _phases = self._charger_power(power)
        return None if power is None else max(0.0, round(power, 1))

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
        phase_power = None
        if self.device_type == DEVICE_TYPE_EV_CHARGER:
            power, phase_power = self._charger_power(power)
            phase_currents = self._phase_currents(phase_power)
        source = "sensor"
        if power is None:
            power, source = self._fallback_power(None, now)
        power = None if power is None else max(0.0, round(power, 1))
        raw = None
        if self.device_type == DEVICE_TYPE_EV_CHARGER:
            state = self._state(CONF_CHARGER_STATUS)
            raw = state.state if state is not None else None
            status = charger_status(
                power, CHARGER_CHARGING_W, raw,
                has_status=bool(self.config.get(CONF_CHARGER_STATUS)),
            )
        else:
            status = device_status(power, DEVICE_ON_W)
        return DeviceSnapshot(
            status=status,
            power_w=power,
            power_source=source,
            energy_kwh=energy,
            charger_status=raw,
            phase_currents=phase_currents,
            phase_power_w=phase_power,
        )

    def _phase_power_w(self, key: str) -> list[float | None] | None:
        """A power sensor's L1 / L2 / L3 attributes in W (v0.29.0), None
        when it has none."""
        state = self._state(key)
        if state is None:
            return None
        unit = state.attributes.get("unit_of_measurement")
        value = power_to_w(_number(state.state), unit)
        phases = phase_attributes(state.attributes, _number(state.state))
        if phases is None:
            return None
        if value is not None and abs(value) < CHARGER_PHASE_ZERO_W:
            return [0.0, 0.0, 0.0]
        return [power_to_w(v, unit) for v in phases]

    def _charger_power(
        self, power: float | None
    ) -> tuple[float | None, list[float | None] | None]:
        """The charger's power (W) and its power per phase. L2 / L3 sensors
        are added to the first one (v0.17.0); without them the first
        sensor's L1 / L2 / L3 attributes give the phases (v0.29.0, OCPP)."""
        extra_keys = [
            k for k in (CONF_CHARGING_POWER_L2, CONF_CHARGING_POWER_L3) if self.config.get(k)
        ]
        if extra_keys:
            extra = [power_to_w(self._value(k), self._unit(k)) for k in extra_keys]
            known = [v for v in extra if v is not None]
            if known:
                power = (power or 0.0) + sum(known)
            phases = [
                power_to_w(self._value(CONF_DEVICE_POWER), self._unit(CONF_DEVICE_POWER)),
                *extra,
            ]
            return power, phases if len(phases) == 3 else None
        return power, self._phase_power_w(CONF_DEVICE_POWER)

    def _phase_currents(self, phase_power: list[float | None] | None = None) -> list[float] | None:
        """The charger's measured current per phase (A).

        In order: current sensors L1-L3 each on its own; one current sensor
        with L1 / L2 / L3 attributes (EV Smart Charger, OCPP current
        import); the power per phase over 230 V (v0.29.0); one current
        sensor counts for every phase (EV Smart Charger v2.39.0). Under
        0.1 A reads 0."""
        mapped = [k for k in CONF_CHARGER_CURRENTS if self.config.get(k)]
        if len(mapped) > 1:
            values = []
            for key in mapped:
                value = self._checked(key)
                if value is None:
                    return None
                values.append(0.0 if abs(value) < 0.1 else abs(value))
            return values
        if mapped:
            state = self._state(mapped[0])
            if wrong_unit(AMPS, self._unit(mapped[0])):
                state = None
            value = _number(state.state) if state is not None else None
            attrs = phase_attributes(
                state.attributes if state is not None else None, value, zero_below=0.1
            )
            if attrs is not None and all(v is not None for v in attrs):
                return [0.0 if abs(v) < 0.1 else abs(v) for v in attrs]
        from_power = currents_from_powers(phase_power)
        if from_power is not None:
            return [0.0 if v < 0.1 else v for v in from_power]
        if mapped:
            value = self._checked(mapped[0])
            if value is None:
                return None
            return [0.0 if abs(value) < 0.1 else abs(value)] * 3
        return None

    def _read_car(self) -> DeviceSnapshot:
        location = self._state(CONF_CAR_LOCATION)
        connection = self._state(CONF_CAR_CONNECTION)
        loc = location.state if location is not None else None
        con = connection.state if connection is not None else None
        has_loc = bool(self.config.get(CONF_CAR_LOCATION))
        has_con = bool(self.config.get(CONF_CAR_CONNECTION))
        level = self._checked(CONF_CAR_SOC)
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
            match_known=match_known(loc, con, has_loc, has_con),
        )

    def _read_battery(self) -> DeviceSnapshot:
        """+ = charging (the sensor's sign flipped when it says so)."""
        power = power_to_w(self._value(CONF_BATTERY_POWER), self._unit(CONF_BATTERY_POWER))
        # L2 / L3 beside the power sensor are added (v0.29.0).
        for entity_id in battery_extra_phases(self.config):
            state = self.hass.states.get(entity_id)
            value = None if state is None else power_to_w(
                _number(state.state), state.attributes.get("unit_of_measurement")
            )
            if value is not None:
                power = (power or 0.0) + value
        if power is not None and self.config.get(CONF_BATTERY_INVERT):
            power = -power
        power = None if power is None else round(power, 1)
        return DeviceSnapshot(
            status=battery_status(power, FLOW_IDLE_W),
            power_w=power,
            power_source="sensor" if power is not None else "none",
            energy_kwh=None,
            level=self._checked(CONF_BATTERY_SOC),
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
            energy_daily_kwh=energy_to_kwh(
                self._value(CONF_SOLAR_ENERGY_TODAY), self._unit(CONF_SOLAR_ENERGY_TODAY)
            ),
        )
