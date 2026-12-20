"""Small pure readers for values from storage, states and statistics.

Each was copied into many modules before; they live here once.

- ``number``: a stored number (int / float, not bool, finite), else None.
- ``state_number``: a number from an entity state or attribute ("12,5"
  counts; "unknown", "nan" and anything else not a finite number is None).
- ``iso_time``: a datetime from an ISO text (a trailing "Z" is UTC) or a
  datetime itself, else None.
- ``stat_time``: a statistics row's time (datetime, seconds or
  milliseconds since the epoch, or ISO text), always with a time zone (UTC
  when it has none), else None.
- ``parse_time``: minutes after midnight for "HH:MM" (or "HH:MM:SS"),
  else None.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any


def number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def rounded(value: float | None, digits: int = 3) -> float | None:
    return None if value is None else round(value, digits)


def state_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(str(value).strip().replace(",", "."))
    except ValueError:
        return None
    return result if math.isfinite(result) else None


def iso_time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def stat_time(value: Any) -> datetime | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(seconds, timezone.utc)
    when = iso_time(value)
    if when is None:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def parse_time(text: Any) -> int | None:
    if not isinstance(text, str):
        return None
    parts = text.strip().split(":")
    if len(parts) < 2:
        return None
    try:
        hours, minutes = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hours < 24 and 0 <= minutes < 60):
        return None
    return hours * 60 + minutes
