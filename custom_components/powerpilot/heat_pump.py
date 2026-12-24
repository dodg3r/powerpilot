"""Generic heat pump reader (read only).

The user maps whatever entities their heat pump integration offers: a
running indicator, an eco mode, indoor / outdoor temperature, power, a
current sensor (v0.97.0) and an energy meter. This module turns those states into one snapshot. It never
sends a command (Control's Eco switching, v0.35.0, is in the hub and
``heat_pump_eco.py``). Without an eco indicator the Eco entity Control
switches tells whether the heat pump is in Eco.

The classification helpers are pure so they can be tested without Home
Assistant.
"""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any

from homeassistant.core import HomeAssistant

from .const import (
    CONF_HP_CURRENT,
    CONF_HP_ECO,
    CONF_HP_ECO_CONTROL,
    CONF_HP_ENERGY,
    CONF_HP_INDOOR,
    CONF_HP_OUTDOOR,
    CONF_HP_PHASES,
    CONF_HP_POWER,
    CONF_HP_POWER_CONTROL,
    CONF_HP_POWER_FACTOR,
    CONF_HP_RUNNING,
    DEFAULT_HP_PHASES,
    DEFAULT_HP_POWER_FACTOR,
    HP_DERIVED_POWER_TIMEOUT_SECONDS,
    HP_RUNNING_W,
    HP_STATE_ECO,
    HP_STATE_ECO_OFF,
    HP_STATE_OFF,
    HP_STATE_ON,
    HP_STATE_UNKNOWN,
)
from .entity_fit import CURRENT, ENERGY, FIELD_KINDS, POWER, checked, wrong_unit
from .phases import PHASE_VOLTAGE, phase_attributes
from .values import state_number as _number

_MISSING = {"", "unknown", "unavailable", "none"}
_ON = {"on", "true", "yes", "1", "heat", "heating", "running", "active", "run"}
_OFF = {"off", "false", "no", "0", "idle", "standby", "stopped", "inactive"}
_ECO_OFF = {"normal", "comfort", "standard", "auto", "boost"}


def _norm(state: Any) -> str | None:
    if state is None:
        return None
    text = str(state).strip().lower().replace("-", "_").replace(" ", "_")
    return None if text in _MISSING else text



def is_on_state(state: Any) -> bool | None:
    """Classify a running indicator. None = unknown.

    Works for switches and binary sensors (on / off), text states from
    brand integrations (heating, idle, standby ...) and numeric sensors
    (above 0 = running, e.g. a compressor frequency).
    """
    text = _norm(state)
    if text is None:
        return None
    if text in _ON:
        return True
    if text in _OFF:
        return False
    value = _number(text)
    if value is not None:
        return value > 0
    return None


def is_eco_state(state: Any) -> bool | None:
    """Classify an eco indicator: on / off, or a mode name containing eco."""
    text = _norm(state)
    if text is None:
        return None
    if "eco" in text:
        return True
    if text in _ECO_OFF:
        return False
    return is_on_state(text)


def power_to_w(value: float | None, unit: str | None) -> float | None:
    """Normalise a power reading to W (kW and MW are converted). None with
    a unit that is no power (v0.126.0); without a unit it is W."""
    if value is None:
        return None
    if wrong_unit(POWER, unit):
        return None
    unit = (unit or "").strip().lower()
    if unit == "kw":
        return value * 1000
    if unit == "mw":
        return value * 1_000_000
    return value


def energy_to_kwh(value: float | None, unit: str | None) -> float | None:
    """Normalise an energy reading to kWh (Wh and MWh are converted). None
    with a unit that is no energy (v0.126.0: a power sensor picked as a
    meter counted as kWh); without a unit it is kWh."""
    if value is None:
        return None
    if wrong_unit(ENERGY, unit):
        return None
    unit = (unit or "").strip().lower()
    if unit == "wh":
        return value / 1000
    if unit == "mwh":
        return value * 1000
    return value


def current_to_a(value: float | None, unit: str | None) -> float | None:
    """Normalise a current reading to A (mA and kA are converted). None
    with a unit that is no current (v0.126.0)."""
    if value is None:
        return None
    if wrong_unit(CURRENT, unit):
        return None
    unit = (unit or "").strip().lower()
    if unit == "ma":
        return value / 1000
    if unit == "ka":
        return value * 1000
    return value


def power_from_current(
    amps: float | None,
    phases: Any = DEFAULT_HP_PHASES,
    power_factor: Any = DEFAULT_HP_POWER_FACTOR,
    phase_amps: list[float | None] | None = None,
) -> float | None:
    """The power (W) a heat pump draws from its current (v0.97.0):
    current x 230 V x phases x power factor. ``amps`` is the current per
    phase; with the phases' own currents (L1 / L2 / L3 attributes) of a
    three-phase pump they are added up instead. None without a current."""
    pf = _number(power_factor)
    if pf is None or not 0 < pf <= 1:
        pf = DEFAULT_HP_POWER_FACTOR
    count = _number(phases)
    count = 1 if count is not None and count < 2 else 3
    known = [a for a in (phase_amps or []) if a is not None]
    if count == 3 and len(known) >= 2:
        total = sum(max(0.0, a) for a in known)
        return total * PHASE_VOLTAGE * pf
    if amps is None:
        return None
    return max(0.0, amps) * PHASE_VOLTAGE * count * pf


def heat_pump_status(
    running: bool | None, eco: bool | None, power_w: float | None = None
) -> str:
    """Status shown in the house view: off, on, eco (running), eco_off
    (Eco while standing still, v0.37.0) or unknown.

    A measured power of at least ``HP_RUNNING_W`` counts as running, whatever
    the running sensor says (v0.14.1: "Off" next to 1.8 kW).
    """
    if power_w is not None and power_w >= HP_RUNNING_W:
        running = True
    if running is None:
        return HP_STATE_UNKNOWN
    if not running:
        return HP_STATE_ECO_OFF if eco else HP_STATE_OFF
    return HP_STATE_ECO if eco else HP_STATE_ON


@dataclass(frozen=True)
class HeatPumpSnapshot:
    """One reading of the heat pump."""

    status: str
    running: bool | None
    eco: bool | None
    indoor_c: float | None
    outdoor_c: float | None
    power_w: float | None
    power_source: str  # "sensor", "current", "energy", "off" or "none"
    energy_kwh: float | None


# Power sources measured now (not lagging behind an energy meter).
MEASURED_SOURCES = ("sensor", "current")


class HeatPumpReader:
    """Reads the mapped heat pump entities into a snapshot."""

    def __init__(self, hass: HomeAssistant, config: dict) -> None:
        self.hass = hass
        self.config = config
        self._last_energy: tuple[float, float] | None = None  # (time, kWh)
        self._derived_w: float | None = None
        self._derived_at: float | None = None

    def entities(self) -> list[str]:
        """Every mapped entity, for state tracking."""
        keys = (
            CONF_HP_RUNNING,
            CONF_HP_ECO,
            CONF_HP_INDOOR,
            CONF_HP_OUTDOOR,
            CONF_HP_POWER,
            CONF_HP_CURRENT,
            CONF_HP_ENERGY,
            CONF_HP_ECO_CONTROL,
            CONF_HP_POWER_CONTROL,
        )
        return [self.config[key] for key in keys if self.config.get(key)]

    def _state(self, key: str):
        entity_id = self.config.get(key)
        return self.hass.states.get(entity_id) if entity_id else None

    def _value(self, key: str) -> float | None:
        state = self._state(key)
        return _number(state.state) if state is not None else None

    def _checked(self, key: str) -> float | None:
        """A reading taken as it is, None when its unit is wrong (v0.126.0)."""
        return checked(self._value(key), self._unit(key), FIELD_KINDS[key])

    def _unit(self, key: str) -> str | None:
        state = self._state(key)
        if state is None:
            return None
        return state.attributes.get("unit_of_measurement")

    def live_power_w(self) -> float | None:
        """The power sensor now (W), else the power from the current sensor
        (v0.97.0), for the page's live values (v0.57.0). Nothing else is
        read or tracked; None without either."""
        power = power_to_w(self._value(CONF_HP_POWER), self._unit(CONF_HP_POWER))
        if power is None:
            power = self._current_power()
        return None if power is None else max(0.0, round(power, 1))

    def _current_power(self) -> float | None:
        """The power (W) from the current sensor (v0.97.0); None without one."""
        state = self._state(CONF_HP_CURRENT)
        if state is None:
            return None
        unit = state.attributes.get("unit_of_measurement")
        amps = current_to_a(_number(state.state), unit)
        phases = phase_attributes(state.attributes, amps, zero_below=0.05)
        phase_amps = (
            None if phases is None else [current_to_a(v, unit) for v in phases]
        )
        return power_from_current(
            amps,
            self.config.get(CONF_HP_PHASES),
            self.config.get(CONF_HP_POWER_FACTOR),
            phase_amps,
        )

    def read(self, now: float | None = None) -> HeatPumpSnapshot:
        now = time.monotonic() if now is None else now
        running_state = self._state(CONF_HP_RUNNING)
        eco_state = self._state(CONF_HP_ECO)
        running = is_on_state(running_state.state) if running_state else None
        eco = is_eco_state(eco_state.state) if eco_state else None
        if eco_state is None:
            eco = self._eco_from_control()

        energy = energy_to_kwh(self._value(CONF_HP_ENERGY), self._unit(CONF_HP_ENERGY))
        self._track_energy(energy, now)

        power = power_to_w(self._value(CONF_HP_POWER), self._unit(CONF_HP_POWER))
        source = "sensor"
        if power is None:
            # A current sensor (v0.97.0) comes after the power sensor.
            power, source = self._current_power(), "current"
        if power is None:
            power, source = self._fallback_power(running, now)

        return HeatPumpSnapshot(
            # Only a power measured now (sensor or current) overrides the
            # running sensor; a power derived from the energy meter lags.
            status=heat_pump_status(
                running, eco, power if source in MEASURED_SOURCES else None
            ),
            running=running,
            eco=eco,
            indoor_c=self._checked(CONF_HP_INDOOR),
            outdoor_c=self._checked(CONF_HP_OUTDOOR),
            power_w=None if power is None else max(0.0, round(power, 1)),
            power_source=source,
            energy_kwh=energy,
        )

    def _eco_from_control(self) -> bool | None:
        state = self._state(CONF_HP_ECO_CONTROL)
        if state is None:
            return None
        if state.entity_id.startswith("climate."):
            return is_eco_state(state.attributes.get("preset_mode"))
        return is_eco_state(state.state)

    def _track_energy(self, energy: float | None, now: float) -> None:
        """Derive the power from the energy meter's steps."""
        if energy is None:
            return
        if self._last_energy is None:
            self._last_energy = (now, energy)
            return
        last_at, last_kwh = self._last_energy
        if energy < last_kwh:  # meter reset or replaced
            self._last_energy = (now, energy)
            return
        if energy > last_kwh and now > last_at:
            hours = (now - last_at) / 3600
            self._derived_w = (energy - last_kwh) * 1000 / hours
            self._derived_at = now
            self._last_energy = (now, energy)

    def _fallback_power(
        self, running: bool | None, now: float
    ) -> tuple[float | None, str]:
        if running is False:
            return 0.0, "off"
        if self._derived_w is not None and self._derived_at is not None:
            if now - self._derived_at <= HP_DERIVED_POWER_TIMEOUT_SECONDS:
                return self._derived_w, "energy"
            return 0.0, "energy"
        return None, "none"
