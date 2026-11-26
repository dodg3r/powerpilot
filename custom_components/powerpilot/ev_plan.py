"""Planned EV charging from a charge plan sensor (pure, v0.10.0).

EV Smart Charger publishes its charge plan as a sensor
(``sensor.*evsc_night_charge_plan``) with the attributes ``planned`` (ISO
start of every planned hour) and ``power_kw`` (the charging power). The
battery plan counts those hours as an extra load. Nothing is sent to the
charger: PowerPilot only reads the plan.
"""
from __future__ import annotations

from datetime import datetime

# Used when the plan does not say how fast it charges.
DEFAULT_EV_CHARGE_KW = 11.0


def _start(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        start = datetime.fromisoformat(value)
    except ValueError:
        return None
    return start.replace(minute=0, second=0, microsecond=0)


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return None
    return float(value)


def planned_charging(attributes, default_kw: float = DEFAULT_EV_CHARGE_KW) -> dict[datetime, float]:
    """kWh per planned hour start, from the plan sensor's attributes."""
    if not isinstance(attributes, dict):
        return {}
    planned = attributes.get("planned")
    if not isinstance(planned, (list, tuple)):
        return {}
    power = _number(attributes.get("power_kw"))
    kw = power if power is not None and power > 0 else default_kw
    hours: dict[datetime, float] = {}
    for value in planned:
        start = _start(value)
        if start is not None:
            hours[start] = kw
    return hours


def add_charging(total: dict[datetime, float], more: dict[datetime, float]) -> dict[datetime, float]:
    """Two chargers' plans added up per hour."""
    result = dict(total)
    for start, kwh in more.items():
        result[start] = result.get(start, 0.0) + kwh
    return result
