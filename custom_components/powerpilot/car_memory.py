"""A car's last known level, for when its sensors drop out (pure, v0.122.0).

A car's own integration can go quiet (its cloud, a sleeping car) while the
car stands on the charger. Its level, and the charge limit set in the car,
are remembered from the last reading, also over a restart (the history
store), and the charge plan goes on from there: what the charger has given
the car since that level was first read is added to it (``CarMemory``).

``ChargeCounter`` counts what a charger gives its car: from the charger's
energy meter when it has one, else from its power. The energy goes to the
car that stood on the charger when it was charged.

A car never read (its sensors were silent already when PowerPilot was
installed or updated) gets its last level from Home Assistant's history
(``last_number``, ``charged_since``; v0.123.0).

A level read again always wins. The remembered level knows nothing of a
drive made while the sensors were silent.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .grid_energy import RESET_SHARE
from .values import iso_time, number as _number, state_number

# A power held longer than this between two readings is not counted.
MAX_GAP_SECONDS = 180.0
# More than this between two meter readings is a wrong or swapped meter.
MAX_STEP_KWH = 200.0


@dataclass
class CarMemory:
    level: float | None = None          # the last level read (%)
    read_at: datetime | None = None     # when it was last read
    limit: float | None = None          # the car's own charge limit (%)
    charged_kwh: float = 0.0            # from the charger since that level

    def note(self, level: float | None, limit: float | None, now: datetime) -> None:
        """A reading; what is missing in it keeps its last value."""
        if limit is not None:
            self.limit = limit
        if level is None:
            return
        if level != self.level:
            self.level, self.charged_kwh = level, 0.0
        self.read_at = now

    def charge(self, kwh: float) -> None:
        if self.level is not None and kwh > 0:
            self.charged_kwh += kwh

    def estimate(self, capacity_kwh: float, efficiency: float) -> float | None:
        """The level now, as far as it is known (%)."""
        if self.level is None:
            return None
        if capacity_kwh <= 0:
            return self.level
        gained = self.charged_kwh * efficiency / capacity_kwh * 100
        return round(max(self.level, min(100.0, self.level + gained)), 1)

    def dump(self) -> dict | None:
        if self.level is None and self.limit is None:
            return None
        return {
            "level": self.level,
            "read_at": self.read_at.isoformat() if self.read_at else None,
            "limit": self.limit,
            "charged_kwh": round(self.charged_kwh, 3),
        }

    def load(self, data) -> None:
        if not isinstance(data, dict):
            return
        level, limit = _number(data.get("level")), _number(data.get("limit"))
        read_at = iso_time(data.get("read_at"))
        if level is not None and read_at is not None:
            self.level, self.read_at = level, read_at
            self.charged_kwh = max(0.0, _number(data.get("charged_kwh")) or 0.0)
        self.limit = limit


@dataclass
class ChargeCounter:
    """What one charger gave since the reading before, and to which car."""

    car: str | None = None              # the car's slug at the last reading
    meter_entity: str | None = None
    meter_kwh: float | None = None
    at: datetime | None = None          # the last power reading (not kept)
    power_w: float | None = None

    def step(
        self,
        now: datetime,
        car: str | None,
        power_w: float | None,
        meter_entity: str | None = None,
        meter_kwh: float | None = None,
    ) -> tuple[str | None, float]:
        """(the car's slug, kWh) since the last reading."""
        owner, self.car = self.car, car
        since, held = self.at, self.power_w
        self.at, self.power_w = now, power_w
        if meter_entity:
            last = self.meter_kwh if meter_entity == self.meter_entity else None
            if meter_kwh is None:
                # Counted up when the meter answers again, for the same car.
                self.car = owner if self.meter_kwh is not None else car
                return owner, 0.0
            self.meter_entity, self.meter_kwh = meter_entity, meter_kwh
            if last is None:
                return owner, 0.0
            kwh = meter_kwh - last
            if kwh < 0:
                # A small drop is noise (the higher reading stays); a large
                # one is a meter that started over.
                if meter_kwh >= last * RESET_SHARE:
                    self.meter_kwh = last
                    return owner, 0.0
                kwh = meter_kwh
            return owner, kwh if kwh <= MAX_STEP_KWH else 0.0
        if since is None or held is None or held <= 0:
            return owner, 0.0
        seconds = (now - since).total_seconds()
        if not 0 < seconds <= MAX_GAP_SECONDS:
            return owner, 0.0
        return owner, held * seconds / 3_600_000

    def dump(self) -> dict | None:
        if self.meter_kwh is None:
            return None
        return {"car": self.car, "entity": self.meter_entity, "kwh": round(self.meter_kwh, 4)}

    def load(self, data) -> None:
        if not isinstance(data, dict):
            return
        kwh, entity = _number(data.get("kwh")), data.get("entity")
        if kwh is not None and isinstance(entity, str):
            self.meter_kwh, self.meter_entity = kwh, entity
            car = data.get("car")
            self.car = car if isinstance(car, str) else None


def last_number(readings: list[tuple[datetime, object]]) -> tuple[datetime, float] | None:
    """The last reading (when, state) that is a number."""
    for at, state in reversed(readings):
        value = state_number(state)
        if value is not None:
            return at, value
    return None


def charged_since(readings: list[tuple[datetime, object]], since: datetime) -> float:
    """kWh a charger's energy meter counted after ``since``."""
    counter, total, before = ChargeCounter(), 0.0, None
    for at, state in readings:
        value = state_number(state)
        if value is None:
            continue
        if at <= since:
            before = value
            continue
        if before is not None:
            counter.step(since, None, None, "meter", before)
            before = None
        total += counter.step(at, None, None, "meter", value)[1]
    return total
