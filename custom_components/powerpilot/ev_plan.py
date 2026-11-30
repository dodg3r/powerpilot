"""EV charging in the battery plan (pure, v0.10.0).

Since v0.55.0 only PowerPilot's own charge plans count (the link to EV
Smart Charger's charge plan sensor is gone with that integration).
"""
from __future__ import annotations

from datetime import datetime


def add_charging(total: dict[datetime, float], more: dict[datetime, float]) -> dict[datetime, float]:
    """Two chargers' plans added up per hour."""
    result = dict(total)
    for start, kwh in more.items():
        result[start] = result.get(start, 0.0) + kwh
    return result
