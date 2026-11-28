"""Energy in the home battery in kWh (v0.36.0).

Pure functions, no Home Assistant imports. The battery integrations report a
level in percent; with the battery size set in PowerPilot (the planner's
capacity) that gives the energy stored, and above the plan's lowest level
the energy the house can still use.
"""
from __future__ import annotations

from typing import Any


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def stored_kwh(level: Any, capacity_kwh: Any) -> float | None:
    """kWh in the battery at ``level`` percent, or None when not known.

    The level is clamped to 0-100 %; no size (0 or unset) gives None.
    """
    soc = _number(level)
    capacity = _number(capacity_kwh)
    if soc is None or capacity is None or capacity <= 0:
        return None
    soc = max(0.0, min(100.0, soc))
    return round(soc / 100.0 * capacity, 2)


def usable_kwh(level: Any, capacity_kwh: Any, min_level: Any) -> float | None:
    """kWh above the lowest level the plan keeps, never below 0."""
    stored = stored_kwh(level, capacity_kwh)
    if stored is None:
        return None
    floor = stored_kwh(_number(min_level) or 0.0, capacity_kwh) or 0.0
    return round(max(0.0, stored - floor), 2)


def with_energy(rows: list[dict] | None, capacity_kwh: Any) -> list[dict]:
    """Copies of plan or history hours with ``soc_kwh`` from their ``soc``.

    Rows without a level, or without a battery size, get ``soc_kwh`` None.
    """
    return [
        {**row, "soc_kwh": stored_kwh(row.get("soc"), capacity_kwh)}
        for row in (rows or [])
        if isinstance(row, dict)
    ]
