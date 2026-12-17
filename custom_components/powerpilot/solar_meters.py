"""Produced today and produced in all for one solar device (v0.86.0).

A solar device can have two optional energy sensors: a daily one that
starts over each day (``solar_energy_today``) and a lifetime total
(``device_energy``). The daily sensor gives "Produced today" at once; a
total built from the Energy dashboard's statistics only moves once an hour,
which is why the daily one was added. With only one of them the other is
worked out:

- only the total: today is its increases since midnight
  (``grid_energy.DayEnergy``);
- only the daily sensor: the total is PowerPilot's own count of its
  increases (a drop to near zero is its new start), seeded once from the
  sensor's long-term statistics sum where Home Assistant has one.

Pure: only the standard library, so it is tested without Home Assistant.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .grid_energy import MAX_STEP_KWH, RESET_SHARE, DayEnergy
from .values import number as _number


@dataclass
class SolarMeter:
    """One solar device's day and lifetime production."""

    # Today from the lifetime total (only the total set).
    day_energy: DayEnergy = field(default_factory=DayEnergy)
    # The lifetime count from the daily sensor (only the daily set).
    total_kwh: float | None = None
    last_daily: float | None = None
    day: date | None = None
    entity: str | None = None
    seeded: bool = False

    def read(
        self,
        daily: float | None,
        total: float | None,
        today: date,
        daily_entity: str | None = None,
        total_entity: str | None = None,
    ) -> tuple[float | None, float | None]:
        """(produced today, produced in all) in kWh after this reading,
        each None where it cannot be told."""
        from_total = (
            self.day_energy.step(total, today, total_entity) if total_entity else None
        )
        if daily_entity:
            self._count(daily, today, daily_entity)
        if daily_entity and daily is not None and daily >= 0:
            made_today = round(daily, 3)
        else:
            made_today = from_total
        if total_entity and total is not None:
            made_total = round(total, 3)
        elif daily_entity and not total_entity and self.total_kwh is not None:
            made_total = round(self.total_kwh, 3)
        else:
            made_total = None
        return made_today, made_total

    def _count(self, value: float | None, today: date, entity: str) -> None:
        if entity != self.entity:
            # Another sensor picked: a new starting point, never energy.
            self.entity, self.last_daily, self.day = entity, None, None
        if value is None or value < 0:
            return
        if self.total_kwh is None:
            self.total_kwh = 0.0
        last, day = self.last_daily, self.day
        self.last_daily, self.day = value, today
        if last is None or day is None:
            return
        # Reading to reading, whatever the day: a sensor that starts over
        # late (at sunrise) is only counted from its drop.
        if value >= last:
            delta = value - last
            if delta > MAX_STEP_KWH:
                delta = 0.0
        elif value < last * RESET_SHARE:
            # Started over: what it shows was made since.
            delta = value if value <= MAX_STEP_KWH else 0.0
        else:
            # A small drop is noise: keep the higher reading.
            self.last_daily = last
            delta = 0.0
        self.total_kwh += max(0.0, delta)

    def seed(self, lifetime_kwh: float | None) -> bool:
        """The daily sensor's statistics sum, once: the total is never
        lowered by it."""
        if self.seeded or lifetime_kwh is None or lifetime_kwh < 0:
            return False
        self.total_kwh = max(self.total_kwh or 0.0, float(lifetime_kwh))
        self.seeded = True
        return True

    def dump(self) -> dict:
        return {
            "day_energy": self.day_energy.dump(),
            "total_kwh": None if self.total_kwh is None else round(self.total_kwh, 4),
            "last_daily": None if self.last_daily is None else round(self.last_daily, 4),
            "day": self.day.isoformat() if self.day else None,
            "entity": self.entity,
            "seeded": self.seeded,
        }

    def load(self, data, today: date) -> None:
        """Back from ``dump``. The lifetime count is kept from any day; the
        last daily reading too, since a new day counts the sensor's value
        anew."""
        if not isinstance(data, dict):
            return
        self.day_energy.load(data.get("day_energy"), today)
        total = _number(data.get("total_kwh"))
        self.total_kwh = total if total is not None and total >= 0 else None
        last = _number(data.get("last_daily"))
        try:
            day = date.fromisoformat(data["day"]) if data.get("day") else None
        except (TypeError, ValueError):
            day = None
        if last is not None and last >= 0 and day is not None and day <= today:
            self.last_daily, self.day = last, day
        entity = data.get("entity")
        self.entity = entity if isinstance(entity, str) and entity else None
        self.seeded = data.get("seeded") is True
