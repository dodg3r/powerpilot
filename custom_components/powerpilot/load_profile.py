"""House use per hour of the day (pure, no Home Assistant).

The battery planner needs to know what the house will use in each hour
ahead. A single average misses the shape of a day (low at night, peaks in
the morning and evening), so the estimate is kept per clock hour (0-23).

- Every measured hour updates the value for its own clock hour. The first
  measurement replaces the start value, later ones weigh 1/2, 1/3 ... down
  to ``min_weight``, so the profile is useful after a few days and then
  follows slow changes.
- A shared average over all hours is kept too. Clock hours that have not
  been measured yet use it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

HOURS_PER_DAY = 24
# A count above this does not change the weight any more.
_MAX_COUNT = 1000


def _empty_hours() -> list[float | None]:
    return [None] * HOURS_PER_DAY


def _zero_counts() -> list[int]:
    return [0] * HOURS_PER_DAY


@dataclass
class LoadProfile:
    """Estimated house use in kW per clock hour."""

    average_kw: float
    min_weight: float = 0.2
    hours: list[float | None] = field(default_factory=_empty_hours)
    counts: list[int] = field(default_factory=_zero_counts)

    def add(self, hour_of_day: int, kw: float) -> None:
        """Take in one measured hour (average power in kW)."""
        if not 0 <= hour_of_day < HOURS_PER_DAY or kw < 0:
            return
        self.average_kw += self.min_weight * (kw - self.average_kw)
        count = self.counts[hour_of_day]
        current = self.hours[hour_of_day]
        if current is None:
            self.hours[hour_of_day] = kw
        else:
            weight = max(self.min_weight, 1 / (count + 1))
            self.hours[hour_of_day] = current + weight * (kw - current)
        self.counts[hour_of_day] = min(_MAX_COUNT, count + 1)

    def estimate(self, hour_of_day: int) -> float:
        """kW for a clock hour; the shared average when it is not measured."""
        if 0 <= hour_of_day < HOURS_PER_DAY:
            value = self.hours[hour_of_day]
            if value is not None:
                return value
        return self.average_kw

    @property
    def measured_hours(self) -> int:
        """How many clock hours have at least one measurement."""
        return sum(1 for v in self.hours if v is not None)

    def as_dict(self) -> dict:
        """For a sensor attribute (and back with ``from_dict``)."""
        return {
            "average_kw": round(self.average_kw, 3),
            "hours": [None if v is None else round(v, 3) for v in self.hours],
            "counts": list(self.counts),
        }

    @classmethod
    def from_dict(
        cls, data, default_kw: float, min_weight: float = 0.2
    ) -> LoadProfile:
        """A profile from ``as_dict`` output; bad parts fall back to defaults."""
        profile = cls(average_kw=default_kw, min_weight=min_weight)
        if not isinstance(data, dict):
            return profile
        average = data.get("average_kw")
        if _is_number(average) and average > 0:
            profile.average_kw = float(average)
        hours = data.get("hours")
        counts = data.get("counts")
        if isinstance(hours, list) and len(hours) == HOURS_PER_DAY:
            for i, value in enumerate(hours):
                if _is_number(value) and value >= 0:
                    profile.hours[i] = float(value)
        if isinstance(counts, list) and len(counts) == HOURS_PER_DAY:
            for i, value in enumerate(counts):
                if _is_number(value) and value >= 0 and profile.hours[i] is not None:
                    profile.counts[i] = min(_MAX_COUNT, int(value))
        # A restored value without a count still counts as one measurement.
        for i, value in enumerate(profile.hours):
            if value is not None and profile.counts[i] == 0:
                profile.counts[i] = 1
        return profile


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)

