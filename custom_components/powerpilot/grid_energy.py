"""Bought and sold from the grid's energy meters (pure, v0.33.0).

Without meters PowerPilot integrates the grid power to get bought and sold.
That misses what happens while Home Assistant is down and drifts with the
sampling. With an import and / or export energy meter (kWh,
``total_increasing``, the same meters the Energy dashboard uses) every
reading's increase is the energy bought or sold since the reading before:
exact, and the last reading is kept over a restart, so what was bought
while Home Assistant was down is counted when it is back (same day only).

``MeterDelta`` turns one meter's readings into increases. ``energy_changes``
turns Home Assistant's hourly statistic sums of a meter into kWh per hour
for past days.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from .values import iso_time as _iso_time, number as _number, stat_time as _stat_time

# A drop to below this share of the last reading is a meter reset (a new
# cycle); a smaller drop is noise and ignored.
RESET_SHARE = 0.9
# An increase above this between two readings is not believed (a wrong
# unit, a swapped sensor): the reading becomes the new starting point.
MAX_STEP_KWH = 200.0
# ... nor one no house can use or sell in the time since the meter last
# moved (v0.126.0): this much at once (a coarse meter, a late update) plus
# this power for the time. A fluctuating sensor picked as a meter, or a
# meter flapping between 0 and its value, added up without end.
MAX_BURST_KWH = 5.0
MAX_POWER_KW = 100.0



@dataclass
class MeterDelta:
    """One energy meter: the increase since the reading before (kWh)."""

    last: float | None = None
    day: date | None = None  # the local day of ``last``
    # The meter entity ``last`` was read from (v0.83.0). A reading of
    # another entity (a meter swapped in Configure) is a new starting
    # point, never energy: a lifetime total picked in the place of a small
    # meter would otherwise count as used now.
    entity: str | None = None
    # When it last moved (v0.126.0); None: not known (from an older file).
    at: datetime | None = None

    def _believed(self, kwh: float, now: datetime | None) -> bool:
        """Can this much have gone through since the meter last moved?"""
        limit = MAX_STEP_KWH
        if now is not None and self.at is not None:
            hours = max(0.0, (now - self.at).total_seconds()) / 3600
            limit = min(limit, MAX_BURST_KWH + MAX_POWER_KW * hours)
        return kwh <= limit

    def step(
        self,
        value: float | None,
        today: date,
        entity: str | None = None,
        now: datetime | None = None,
    ) -> float | None:
        """The kWh since the reading before, None when nothing is counted
        (no reading, the first reading, a reset start, a jump or a reading
        of another meter entity)."""
        if entity is not None:
            if self.entity is not None and entity != self.entity:
                self.last = None
            self.entity = entity
        if value is None or value < 0:
            return None
        last, day = self.last, self.day
        self.day = today
        if last is None or day is None:
            self.last, self.at = value, now
            return None
        if value >= last:
            delta = value - last
            believed = self._believed(delta, now)
            self.last = value
            if delta > 0 or self.at is None:
                self.at = now
            return delta if believed else None
        if value < last * RESET_SHARE:
            # The meter started over: what it shows was used since then, if
            # it can have been; else it only fell (no meter, or a glitch).
            believed = self._believed(value, now)
            self.last, self.at = value, now
            return value if believed else None
        # A small drop is noise: keep the higher reading.
        return 0.0

    def dump(self) -> dict | None:
        if self.last is None or self.day is None:
            return None
        out = {"last": round(self.last, 4), "day": self.day.isoformat()}
        if self.entity is not None:
            out["entity"] = self.entity
        if self.at is not None:
            out["at"] = self.at.isoformat()
        return out

    def load(self, data, today: date) -> bool:
        """The last reading back, only from the same day (a reading from an
        earlier day would put yesterday's energy on today)."""
        if not isinstance(data, dict) or data.get("day") != today.isoformat():
            return False
        last = _number(data.get("last"))
        if last is None or last < 0:
            return False
        self.last, self.day = last, today
        entity = data.get("entity")
        self.entity = entity if isinstance(entity, str) and entity else None
        at = _iso_time(data.get("at"))
        self.at = at if at is not None and at.tzinfo is not None else None
        return True


@dataclass
class DayEnergy:
    """A meter's energy today (v0.83.0): the increases since midnight added
    up, so a meter swap, a reset or a jump never counts (``MeterDelta``),
    and today's sum is kept over a restart. Was the meter now less its
    reading at midnight, which put a whole lifetime total on today when a
    bigger meter was picked."""

    day: date | None = None
    kwh: float = 0.0
    meter: MeterDelta | None = None
    # A reading at midnight from before v0.83.0, used once.
    legacy_baseline: float | None = None

    def __post_init__(self) -> None:
        if self.meter is None:
            self.meter = MeterDelta()

    def step(
        self,
        value: float | None,
        today: date,
        entity: str | None = None,
        now: datetime | None = None,
    ) -> float | None:
        """Today's kWh after this reading; None without a reading."""
        if self.day != today:
            self.day, self.kwh = today, 0.0
        if self.legacy_baseline is not None and value is not None:
            gain = value - self.legacy_baseline
            self.legacy_baseline = None
            if 0.0 <= gain <= MAX_STEP_KWH and self.kwh == 0.0:
                self.kwh = gain
                self.meter.last, self.meter.day, self.meter.entity = value, today, entity
                self.meter.at = now
                return round(self.kwh, 3)
        delta = self.meter.step(value, today, entity, now)
        if delta is not None:
            self.kwh += delta
        if value is None and self.meter.last is None:
            return None
        return round(self.kwh, 3)

    def dump(self) -> dict:
        return {
            "date": self.day.isoformat() if self.day else None,
            "today_kwh": round(self.kwh, 4),
            "meter": self.meter.dump(),
        }

    def load(self, attributes, today: date) -> None:
        """Back from the sensor's last attributes, only from today."""
        if not isinstance(attributes, dict) or attributes.get("date") != today.isoformat():
            return
        self.day = today
        kwh = _number(attributes.get("today_kwh"))
        if kwh is not None and kwh >= 0:
            self.kwh = kwh
            self.meter.load(attributes.get("meter"), today)
            return
        baseline = _number(attributes.get("baseline_kwh"))
        if baseline is not None and baseline >= 0:
            self.legacy_baseline = baseline


# A power held longer than this between two readings is not believed
# further (Home Assistant down, a sensor gone quiet): the hub reads every
# minute at least, so a longer gap is time without a reading.
POWER_DAY_MAX_GAP_SECONDS = 180.0


@dataclass
class PowerDay:
    """Energy today from a power (v0.97.0), for a heat pump without an
    energy meter: each reading's power held until the next one, from
    midnight. Kept over a restart like ``DayEnergy`` (same attributes)."""

    day: date | None = None
    kwh: float = 0.0
    _last_at: float | None = None
    _last_w: float = 0.0

    def step(self, power_w: float | None, at: float, today: date) -> float:
        """Today's kWh after a reading of ``power_w`` at ``at`` (seconds,
        monotonic). An unknown power counts as nothing until the next."""
        if self.day != today:
            self.day, self.kwh = today, 0.0
        if self._last_at is not None:
            gap = min(max(0.0, at - self._last_at), POWER_DAY_MAX_GAP_SECONDS)
            self.kwh += self._last_w * gap / 3_600_000
        self._last_at = at
        self._last_w = max(0.0, power_w or 0.0)
        return round(self.kwh, 3)

    def dump(self) -> dict:
        return {
            "date": self.day.isoformat() if self.day else None,
            "today_kwh": round(self.kwh, 4),
            "from_power": True,
        }

    def load(self, attributes, today: date) -> None:
        """Back from the sensor's last attributes, only from today."""
        if not isinstance(attributes, dict) or attributes.get("date") != today.isoformat():
            return
        kwh = _number(attributes.get("today_kwh"))
        if kwh is not None and kwh >= 0:
            self.day, self.kwh = today, kwh


class GridMeters:
    """The grid's import and export meters (either may be missing)."""

    imp: MeterDelta
    exp: MeterDelta

    def __init__(self) -> None:
        self.imp = MeterDelta()
        self.exp = MeterDelta()

    def step(
        self, import_kwh: float | None, export_kwh: float | None, today: date,
        import_entity: str | None = None, export_entity: str | None = None,
        now: datetime | None = None,
    ) -> tuple[float | None, float | None]:
        return (
            self.imp.step(import_kwh, today, import_entity, now),
            self.exp.step(export_kwh, today, export_entity, now),
        )

    def dump(self) -> dict:
        return {k: d for k, d in (("import", self.imp.dump()), ("export", self.exp.dump())) if d}

    def load(self, data, today: date) -> None:
        if not isinstance(data, dict):
            return
        self.imp.load(data.get("import"), today)
        self.exp.load(data.get("export"), today)



def energy_changes(rows) -> dict[datetime, float]:
    """kWh per hour (UTC start) from Home Assistant's hourly statistics of
    an energy meter: each row's ``sum`` is the running total at the end of
    its hour, so an hour's energy is its sum less the hour before's. An
    hour without the hour before is left out; a negative change counts 0."""
    sums: dict[datetime, float] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        when = _stat_time(row.get("start"))
        total = _number(row.get("sum"))
        if when is not None and total is not None:
            sums[when] = total
    out = {}
    for when, total in sums.items():
        before = sums.get(when - timedelta(hours=1))
        if before is None:
            continue
        out[when] = round(max(0.0, total - before), 4)
    return out


def energy_dashboard_grid(prefs) -> tuple[str | None, str | None]:
    """The grid's import and export meters from the Energy dashboard's
    settings (``energy_sources``), the first sensor of each; None where the
    dashboard has none."""
    imp = exp = None
    if not isinstance(prefs, dict):
        return None, None
    for source in prefs.get("energy_sources") or []:
        if not isinstance(source, dict) or source.get("type") != "grid":
            continue
        for flow in source.get("flow_from") or []:
            stat = flow.get("stat_energy_from") if isinstance(flow, dict) else None
            if imp is None and isinstance(stat, str) and stat.startswith("sensor."):
                imp = stat
        for flow in source.get("flow_to") or []:
            stat = flow.get("stat_energy_to") if isinstance(flow, dict) else None
            if exp is None and isinstance(stat, str) and stat.startswith("sensor."):
                exp = stat
    return imp, exp
