"""Per-phase values from a sensor's attributes (v0.29.0). Pure.

Some integrations keep the value of each phase as attributes of one sensor:
OCPP's ``Power Active Import`` and ``Current Import`` carry ``L1`` / ``L2``
/ ``L3`` beside the total. EV Smart Charger (``power_model.
read_charger_phase_currents``) reads them from the charger's current sensor;
PowerPilot reads them from every sensor that can be one phase or the total:
the charger's power and current, the main fuse's phase current and the
home battery's power.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

# Attribute names tried, in order, for each phase (EV Smart Charger's
# ``FUSE_CHARGER_PHASE_ATTRIBUTES`` plus the power names).
PHASE_ATTRIBUTES = (
    ("L1", "l1", "L1-N", "phase_1", "phase1", "current_l1", "power_l1", "phase_a"),
    ("L2", "l2", "L2-N", "phase_2", "phase2", "current_l2", "power_l2", "phase_b"),
    ("L3", "l3", "L3-N", "phase_3", "phase3", "current_l3", "power_l3", "phase_c"),
)

# Three phases at the nominal voltage (V): a phase's power over it is its current.
PHASE_VOLTAGE = 230.0


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip().replace(",", "."))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def phase_attributes(
    attributes: Mapping[str, Any] | None,
    state_value: float | None = None,
    zero_below: float = 0.0,
) -> list[float | None] | None:
    """The three phase values from a sensor's attributes, in the sensor's
    own unit; None when it has none of them.

    ``state_value`` is the sensor's state. When it is (about) zero the
    phases are zero too: chargers often leave the phase attributes at their
    last value when they stop (EV Smart Charger). When the phases add up to
    about a thousand times the state, they are taken as W beside a state in
    kW (or A beside kA) and scaled down.
    """
    if not attributes:
        return None
    values: list[float | None] = []
    for names in PHASE_ATTRIBUTES:
        found = None
        for name in names:
            if name in attributes:
                found = _number(attributes.get(name))
                break
        values.append(found)
    if all(v is None for v in values):
        return None
    if state_value is not None and abs(state_value) <= zero_below:
        return [0.0, 0.0, 0.0]
    total = sum(abs(v) for v in values if v is not None)
    if state_value and total and 500 <= total / abs(state_value) <= 2000:
        values = [None if v is None else v / 1000 for v in values]
    return values


def currents_from_powers(powers_w: list[float | None] | None) -> list[float] | None:
    """Current per phase (A) from the power per phase (W); None when a phase
    is unknown."""
    if not powers_w or any(p is None for p in powers_w):
        return None
    return [round(max(0.0, abs(p)) / PHASE_VOLTAGE, 2) for p in powers_w]
