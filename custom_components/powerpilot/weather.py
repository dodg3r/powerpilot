"""Outdoor temperature ahead from a weather forecast (pure, v0.14.0).

The house use estimate follows the outdoor temperature (``load_profile``).
For the hours ahead it takes the temperature from a weather entity's
forecast: hourly (or every few hours) where the integration offers it, else
daily (the middle of the day's high and low for every hour of that day).
Hours the forecast does not reach use the temperature now.
"""
from __future__ import annotations

from datetime import datetime, timedelta

# An hourly forecast entry is used for up to this long after its time
# (3-hourly forecasts fill the hours between).
_HOURLY_REACH = timedelta(hours=3)


def _when(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _num(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_forecast(entries) -> list[tuple[datetime, float, float | None]]:
    """(time, temperature, low) of every usable entry, by time."""
    points = []
    if not isinstance(entries, (list, tuple)):
        return points
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        when = _when(entry.get("datetime"))
        temp = _num(entry.get("temperature"))
        if when is None or temp is None or when.tzinfo is None:
            continue
        points.append((when, temp, _num(entry.get("templow"))))
    return sorted(points, key=lambda p: p[0])


def is_daily(points) -> bool:
    if len(points) < 2:
        return False
    gaps = sorted((b[0] - a[0]) for a, b in zip(points, points[1:]))
    return gaps[len(gaps) // 2] >= timedelta(hours=12)


def forecast_temps(entries, hours: list[datetime]) -> dict[datetime, float]:
    """Outdoor temperature per hour start, where the forecast reaches."""
    points = parse_forecast(entries)
    if not points:
        return {}
    out: dict[datetime, float] = {}
    if is_daily(points):
        by_day = {}
        for when, temp, low in points:
            value = temp if low is None else (temp + low) / 2
            by_day.setdefault(when.astimezone(hours[0].tzinfo).date() if hours else when.date(), value)
        for start in hours:
            value = by_day.get(start.date())
            if value is not None:
                out[start] = round(value, 1)
        return out
    for start in hours:
        before = [p for p in points if p[0] <= start and start - p[0] < _HOURLY_REACH]
        if before:
            out[start] = round(before[-1][1], 1)
    return out


def temps_ahead(
    hours: list[datetime], forecast: dict[datetime, float], now_c: float | None
) -> dict[datetime, float]:
    """A temperature for every hour: the forecast, else the temperature now.
    The current hour uses the temperature now when it is known."""
    out: dict[datetime, float] = {}
    for i, start in enumerate(hours):
        if i == 0 and now_c is not None:
            out[start] = now_c
        elif start in forecast:
            out[start] = forecast[start]
        elif now_c is not None:
            out[start] = now_c
    return out


def day_means(temps: dict[datetime, float], day_of) -> dict:
    """The mean temperature per day of the given hours (v0.85.0): ``temps``
    as ``temps_ahead`` gives them, ``day_of`` turns an hour start into its
    local date. Used for "fewer Eco hours when it is cold"."""
    sums: dict = {}
    for start, value in temps.items():
        if value is None:
            continue
        day = day_of(start)
        total, count = sums.get(day, (0.0, 0))
        sums[day] = (total + float(value), count + 1)
    return {day: round(total / count, 1) for day, (total, count) in sums.items() if count}


def current_temp(attributes, forecast_now: float | None = None) -> float | None:
    """The temperature now from a weather entity (v0.87.1): its
    ``temperature`` attribute in °C (°F turned into °C), else the
    forecast's value for the hour now. Used when no outdoor temperature
    sensor is picked, so the house view and the plan still have one."""
    attrs = attributes or {}
    value = _num(attrs.get("temperature"))
    if value is not None:
        unit = str(attrs.get("temperature_unit") or "").upper()
        if unit.endswith("F"):
            value = (value - 32) * 5 / 9
        return round(value, 1)
    return forecast_now
