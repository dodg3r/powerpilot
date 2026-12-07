"""Energy meters win over power sensors (pure, v0.52.0).

A power sensor is a snapshot: it may update every few seconds or only now
and then, and integrating it misses everything between its updates (a
solar power sensor with 5-second spikes counted 0.0025 kWh of a day the
production meter put at 0.21 kWh). An energy meter (kWh, increasing) is
exact. So wherever an energy meter is set, its increases count the energy
and the power sensor only gives the live value (and the energy when no
meter is set).

The parts:

- ``import`` / ``export``: the grid's meters (``grid_energy.GridMeters``,
  v0.33.0);
- ``solar``: the solar devices' energy meters (every solar device must
  have one, else the power counts);
- ``charge`` / ``discharge``: the home battery's charged and discharged
  meters (each on its own).

``MeterSet`` turns one part's meters (one per device) into the increase
since the reading before. ``choose`` picks, per part, the meter's kWh where
the meter gave something, else the power's, and works out the battery's net
energy and the house use from them.
"""
from __future__ import annotations

from datetime import date

from .grid_energy import MeterDelta

# The parts an hour or a 5-minute bucket counts.
PARTS = ("solar", "charge", "discharge", "import", "export")


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


class MeterSet:
    """Several meters of one part (the solar devices), summed. The increase
    is None until every meter has a starting reading in this round."""

    def __init__(self) -> None:
        self.meters: dict[str, MeterDelta] = {}

    def step(self, readings: dict[str, float | None], today: date) -> float | None:
        """``readings``: kWh per meter entity. The kWh since the reading
        before, summed; None when no meter gave an increase."""
        total = None
        for entity, value in readings.items():
            meter = self.meters.setdefault(entity, MeterDelta())
            delta = meter.step(value, today, entity)
            if delta is not None:
                total = (total or 0.0) + delta
        # A meter no longer set is forgotten.
        for entity in [e for e in self.meters if e not in readings]:
            del self.meters[entity]
        return total

    def dump(self) -> dict:
        return {e: d for e, m in self.meters.items() if (d := m.dump())}

    def load(self, data, today: date) -> None:
        if not isinstance(data, dict):
            return
        for entity, value in data.items():
            meter = MeterDelta()
            if meter.load(value, today):
                self.meters[entity] = meter


def power_parts(values: dict) -> dict[str, float | None]:
    """W per part from the readings (``solar``, ``battery`` + = charging,
    ``import`` / ``export`` >= 0); None where not measured."""
    battery = _number(values.get("battery"))
    solar = _number(values.get("solar"))
    imported, exported = _number(values.get("import")), _number(values.get("export"))
    return {
        "solar": None if solar is None else max(0.0, solar),
        "charge": None if battery is None else max(0.0, battery),
        "discharge": None if battery is None else max(0.0, -battery),
        "import": None if imported is None else max(0.0, imported),
        "export": None if exported is None else max(0.0, exported),
    }


def choose(power_kwh: dict, meter_kwh: dict) -> dict:
    """The energy per part (kWh): the meter's where it gave something,
    else the power's. Adds ``battery`` (charge - discharge, None when
    neither is known), ``house`` (solar + import + discharge - export -
    charge, never below 0; None without the grid) and ``metered`` (the
    parts taken from a meter)."""
    out: dict = {}
    metered = []
    for part in PARTS:
        meter = _number(meter_kwh.get(part)) if meter_kwh else None
        if meter is not None:
            out[part] = max(0.0, meter)
            metered.append(part)
        else:
            out[part] = _number(power_kwh.get(part)) if power_kwh else None
    charge, discharge = out["charge"], out["discharge"]
    out["battery"] = (
        None if charge is None and discharge is None else (charge or 0.0) - (discharge or 0.0)
    )
    if out["import"] is None and out["export"] is None:
        out["house"] = None
    else:
        out["house"] = max(
            0.0,
            (out["solar"] or 0.0) + (out["import"] or 0.0) + (discharge or 0.0)
            - (out["export"] or 0.0) - (charge or 0.0),
        )
    out["metered"] = metered
    return out
