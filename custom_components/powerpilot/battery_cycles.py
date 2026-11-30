"""Home battery cycles per day (pure, v0.51.0).

A cycle is one battery size of energy taken out of the battery (an
equivalent full cycle): a 10 kWh battery that delivers 5 kWh in a day has
done 0.5 cycles, one that delivers 25 kWh 2.5 cycles. The energy out comes
from the day log: the 5-minute split of each hour (``flow_battery_load`` +
``flow_battery_grid``, v0.46.0) where the hour has it, so charging and
discharging in the same hour do not cancel out; else the hour's net
battery energy when it was taken out (``battery_kwh`` below zero).
"""
from __future__ import annotations

from datetime import date, timedelta

DAYS_SHOWN = 30
OUT_KEYS = ("flow_battery_load", "flow_battery_grid")


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def hour_discharge_kwh(hour) -> float | None:
    """kWh taken out of the battery in one day log hour, None when unknown."""
    if not isinstance(hour, dict):
        return None
    parts = [_number(hour.get(k)) for k in OUT_KEYS]
    if any(p is not None for p in parts):
        return sum(max(0.0, p) for p in parts if p is not None)
    net = _number(hour.get("battery_kwh"))
    if net is None:
        return None
    return max(0.0, -net)


def day_discharge_kwh(hours) -> float | None:
    """kWh taken out over a day's hours, None when no hour knows it."""
    total = None
    for hour in hours or ():
        kwh = hour_discharge_kwh(hour)
        if kwh is not None:
            total = (total or 0.0) + kwh
    return total


def cycles(discharged_kwh: float | None, capacity_kwh: float | None) -> float | None:
    """Equivalent full cycles, None without a battery size or energy."""
    if discharged_kwh is None or not capacity_kwh or capacity_kwh <= 0:
        return None
    return discharged_kwh / capacity_kwh


def cycle_days(
    days: dict, today: date, today_hours, capacity_kwh: float | None,
    shown: int = DAYS_SHOWN,
) -> list[dict]:
    """The last ``shown`` days, oldest first, today last.

    ``days`` maps a day (``date``) to its finished hours; ``today_hours`` are
    today's finished hours plus the hour in progress. Days without any
    battery reading are left out (before PowerPilot measured).
    """
    out = []
    for back in range(shown - 1, -1, -1):
        day = today - timedelta(days=back)
        hours = today_hours if back == 0 else days.get(day, ())
        kwh = day_discharge_kwh(hours)
        if kwh is None:
            continue
        n = cycles(kwh, capacity_kwh)
        out.append({
            "date": day.isoformat(),
            "discharged_kwh": round(kwh, 2),
            "cycles": None if n is None else round(n, 2),
        })
    return out


def average_cycles(entries: list[dict], today: date) -> float | None:
    """The mean cycles of the finished days (today is still running)."""
    values = [
        e["cycles"] for e in entries
        if e.get("date") != today.isoformat() and _number(e.get("cycles")) is not None
    ]
    if not values:
        return None
    return round(sum(values) / len(values), 2)
