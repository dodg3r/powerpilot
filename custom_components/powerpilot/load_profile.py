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

Outdoor temperature (v0.14.0): the house uses more when it is cold, and a
profile learnt in mild weather lags behind a cold snap. With the outdoor
temperature of each measured hour the profile also keeps the temperature
each clock hour was learnt at, and learns one slope: how much more the house
uses per degree colder than that. It is fitted on the surprise of every
hour (measured minus estimated use against measured minus learnt
temperature), with old hours fading out. An estimate for a forecast
temperature is then the hour's value plus slope x (forecast - learnt
temperature). The slope only counts heating (more use when colder) and is
used once enough hours with different temperatures are seen.
"""
from __future__ import annotations

from dataclasses import dataclass, field

HOURS_PER_DAY = 24
# A count above this does not change the weight any more.
_MAX_COUNT = 1000
# Temperature slope: each new hour weighs this much more than the one before
# (old hours fade out over a few weeks), at least this many hours and this
# much spread (°C², summed squared differences) before it is used, and at
# most this many kW per degree.
TEMP_DECAY = 0.995
TEMP_MIN_HOURS = 24
TEMP_MIN_SPREAD = 30.0
TEMP_MAX_SLOPE = 1.0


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
    # The outdoor temperature each clock hour (and the shared average) was
    # learnt at, and the slope fit (v0.14.0).
    temps: list[float | None] = field(default_factory=_empty_hours)
    average_temp: float | None = None
    temp_sxx: float = 0.0
    temp_sxy: float = 0.0
    temp_hours: int = 0

    def add(self, hour_of_day: int, kw: float, temp: float | None = None) -> None:
        """Take in one measured hour (average power in kW, and the hour's
        average outdoor temperature when known)."""
        if not 0 <= hour_of_day < HOURS_PER_DAY or kw < 0:
            return
        current = self.hours[hour_of_day]
        learnt_temp = self.temps[hour_of_day]
        if temp is not None and current is not None and learnt_temp is not None:
            # The surprise of this hour against its temperature difference.
            dx = temp - learnt_temp
            dy = kw - current
            self.temp_sxx = self.temp_sxx * TEMP_DECAY + dx * dx
            self.temp_sxy = self.temp_sxy * TEMP_DECAY + dx * dy
            self.temp_hours = min(_MAX_COUNT, self.temp_hours + 1)
        self.average_kw += self.min_weight * (kw - self.average_kw)
        count = self.counts[hour_of_day]
        weight = 1.0 if current is None else max(self.min_weight, 1 / (count + 1))
        if current is None:
            self.hours[hour_of_day] = kw
        else:
            self.hours[hour_of_day] = current + weight * (kw - current)
        if temp is not None:
            self.temps[hour_of_day] = (
                temp if learnt_temp is None else learnt_temp + weight * (temp - learnt_temp)
            )
            self.average_temp = (
                temp
                if self.average_temp is None
                else self.average_temp + self.min_weight * (temp - self.average_temp)
            )
        self.counts[hour_of_day] = min(_MAX_COUNT, count + 1)

    @property
    def slope_kw_per_c(self) -> float:
        """kW more per degree colder (0 until enough varied hours are seen)."""
        if self.temp_hours < TEMP_MIN_HOURS or self.temp_sxx < TEMP_MIN_SPREAD:
            return 0.0
        # Negative fit = more use when colder; shown as a positive number.
        return max(0.0, min(TEMP_MAX_SLOPE, -self.temp_sxy / self.temp_sxx))

    def estimate(self, hour_of_day: int, temp: float | None = None) -> float:
        """kW for a clock hour; the shared average when it is not measured.
        With a (forecast) outdoor temperature it is moved by the slope."""
        value, learnt = self.average_kw, self.average_temp
        if 0 <= hour_of_day < HOURS_PER_DAY and self.hours[hour_of_day] is not None:
            value, learnt = self.hours[hour_of_day], self.temps[hour_of_day]
        if temp is not None and learnt is not None:
            value -= self.slope_kw_per_c * (temp - learnt)
        return max(0.0, value)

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
            "temps": [None if v is None else round(v, 2) for v in self.temps],
            "average_temp": None if self.average_temp is None else round(self.average_temp, 2),
            "temp_sxx": round(self.temp_sxx, 3),
            "temp_sxy": round(self.temp_sxy, 3),
            "temp_hours": self.temp_hours,
            "slope_kw_per_c": round(self.slope_kw_per_c, 3),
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
        temps = data.get("temps")
        if isinstance(temps, list) and len(temps) == HOURS_PER_DAY:
            for i, value in enumerate(temps):
                if _is_number(value) and profile.hours[i] is not None:
                    profile.temps[i] = float(value)
        if _is_number(data.get("average_temp")):
            profile.average_temp = float(data["average_temp"])
        sxx, sxy, n = data.get("temp_sxx"), data.get("temp_sxy"), data.get("temp_hours")
        if _is_number(sxx) and _is_number(sxy) and _is_number(n) and sxx >= 0 and n >= 0:
            profile.temp_sxx, profile.temp_sxy = float(sxx), float(sxy)
            profile.temp_hours = min(_MAX_COUNT, int(n))
        # A restored value without a count still counts as one measurement.
        for i, value in enumerate(profile.hours):
            if value is not None and profile.counts[i] == 0:
                profile.counts[i] = 1
        return profile


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)

