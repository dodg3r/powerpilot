"""The health card on the Settings tab (v0.92.0), pure.

What is wrong now, so it shows before it turns into odd numbers:

- ``entity_missing``: a picked entity that Home Assistant does not have
  (renamed or removed), ``entity_unavailable``: one that has been
  unavailable for ``UNAVAILABLE_MINUTES`` (unknown for ``UNKNOWN_MINUTES``),
- ``no_price_sensor`` / ``prices_missing``: no price for the hour now,
  ``tomorrow_missing``: no prices for tomorrow from ``TOMORROW_FROM``,
- ``weather_no_forecast``: a weather entity without a forecast,
- ``notify_missing``: a picked phone whose notify service is gone,
- ``meter_stalled``: an energy meter that has not moved while the power
  says ``STALL_KWH`` went through it (``MeterWatch``),
- ``phase_frozen``: a main fuse reading that stands still
  (``fuse_watch.PhaseWatch``),
- ``no_power_entity`` / ``no_eco_entity``: a heat pump in Control without
  the entity its control type switches,
- ``wrong_unit``: a picked entity whose unit its field can not read
  (``entity_fit.wrong_picks``); it is not counted,
- ``failing``: a part of PowerPilot that keeps failing (``problems.py``).

Nothing is checked in the first ``STARTUP_GRACE_MINUTES`` after a start for
entities and prices, while other integrations are still starting.
Read only: nothing here changes a setting or a device.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from .const import CONF_CAR_SOC_LIMIT

UNAVAILABLE_MINUTES = 15
UNKNOWN_MINUTES = 60
STARTUP_GRACE_MINUTES = 5
WEATHER_GRACE_MINUTES = 10
# Nord Pool's day-ahead prices are out around 13:00; from 14:30 they are late.
TOMORROW_FROM = time(14, 30)
# A meter that stood still while its power said this many kWh went through.
STALL_KWH = 1.0
# The longest gap between two refreshes that counts (a restart is no energy).
MAX_STEP_SECONDS = 300

LEVEL_ERROR = "error"
LEVEL_WARNING = "warning"


@dataclass
class EntityCheck:
    """One picked entity: ``state`` None when Home Assistant lacks it."""

    entity_id: str
    state: str | None
    since: datetime | None = None
    device: str | None = None
    role: str | None = None


@dataclass
class HealthInput:
    now: datetime                    # local time
    started_at: datetime
    entities: list[EntityCheck] = field(default_factory=list)
    price_sensor: bool = True
    has_price_now: bool = True
    has_tomorrow: bool = True
    weather: str | None = None       # the weather entity, when picked
    weather_hours: int = 0           # forecast hours read from it
    notify_missing: list[str] = field(default_factory=list)
    stalled: list[dict] = field(default_factory=list)
    problems: list[dict] = field(default_factory=list)
    frozen_phases: list[int] = field(default_factory=list)  # fuse_watch
    # (code, device slug): a heat pump in Control without its entity
    unpicked: list[tuple[str, str]] = field(default_factory=list)
    wrong_units: list[dict] = field(default_factory=list)   # entity_fit


def _minutes(now: datetime, since: datetime | None) -> float:
    if since is None:
        return 0.0
    return (now - since).total_seconds() / 60


def check(data: HealthInput) -> list[dict]:
    """The findings, errors first. Each has ``code`` and ``level`` and the
    details its text needs (``entity``, ``device``, ``since``, ...)."""
    out: list[dict] = []
    now = data.now
    uptime = _minutes(now, data.started_at)
    settled = uptime >= STARTUP_GRACE_MINUTES
    if settled:
        seen: set[str] = set()
        for item in data.entities:
            if not item.entity_id or item.entity_id in seen:
                continue
            seen.add(item.entity_id)
            base = {"entity": item.entity_id}
            if item.device:
                base["device"] = item.device
            if item.role:
                base["role"] = item.role
            if item.state is None:
                out.append({"code": "entity_missing", "level": LEVEL_ERROR, **base})
                continue
            # Counted from the start at the latest: a state from before a
            # restart is not held against it.
            since = max(item.since or data.started_at, data.started_at)
            minutes = _minutes(now, since)
            if item.state == "unavailable" and minutes >= UNAVAILABLE_MINUTES or (
                item.state == "unknown" and minutes >= UNKNOWN_MINUTES
            ):
                level = LEVEL_ERROR if item.role == "price" else LEVEL_WARNING
                out.append({
                    "code": "entity_unavailable", "level": level, "state": item.state,
                    "since": since.isoformat(), **base,
                })
        if not data.price_sensor:
            out.append({"code": "no_price_sensor", "level": LEVEL_WARNING})
        elif not data.has_price_now:
            out.append({"code": "prices_missing", "level": LEVEL_ERROR})
        elif not data.has_tomorrow and now.time() >= TOMORROW_FROM:
            out.append({"code": "tomorrow_missing", "level": LEVEL_WARNING})
    if data.weather and data.weather_hours == 0 and uptime >= WEATHER_GRACE_MINUTES:
        out.append({"code": "weather_no_forecast", "level": LEVEL_WARNING, "entity": data.weather})
    for service in data.notify_missing:
        out.append({"code": "notify_missing", "level": LEVEL_WARNING, "service": f"notify.{service}"})
    if data.frozen_phases:
        out.append({
            "code": "phase_frozen", "level": LEVEL_ERROR,
            "phases": [f"L{n}" for n in data.frozen_phases],
        })
    for code, slug in data.unpicked:
        out.append({"code": code, "level": LEVEL_ERROR, "device": slug})
    for item in data.wrong_units:
        # A car's charge limit in A is only left out, as before.
        level = LEVEL_WARNING if item.get("key") == CONF_CAR_SOC_LIMIT else LEVEL_ERROR
        out.append({"code": "wrong_unit", "level": level, **item})
    for item in data.stalled:
        out.append({"code": "meter_stalled", "level": LEVEL_WARNING, **item})
    for problem in data.problems:
        out.append({"code": "failing", "level": LEVEL_ERROR, **problem})
    out.sort(key=lambda f: 0 if f["level"] == LEVEL_ERROR else 1)
    return out


class MeterWatch:
    """Energy meters that stand still while their power says otherwise.

    Each refresh gives each metered part's power (W) and its meters'
    increase (kWh, None when not read). A part whose meters did not move
    while the power added up to ``STALL_KWH`` is stalled; any increase
    starts the count again."""

    def __init__(self) -> None:
        self._kwh: dict[str, float] = {}
        self._since: dict[str, datetime] = {}
        self._last: datetime | None = None

    def step(
        self,
        now: datetime,
        power_w: dict[str, float | None],
        meter_kwh: dict[str, float | None],
        entities: dict[str, list[str]],
    ) -> None:
        seconds = 0.0 if self._last is None else (now - self._last).total_seconds()
        self._last = now
        seconds = max(0.0, min(seconds, MAX_STEP_SECONDS))
        for part in list(self._kwh):
            if not entities.get(part):
                self._kwh.pop(part, None)
                self._since.pop(part, None)
        for part, meters in entities.items():
            if not meters:
                continue
            self._since.setdefault(part, now)
            self._kwh.setdefault(part, 0.0)
            moved = meter_kwh.get(part)
            if moved is None:
                continue
            if moved > 0.0005:
                self._kwh[part] = 0.0
                self._since[part] = now
                continue
            power = power_w.get(part)
            if power is not None and power > 0:
                self._kwh[part] += power * seconds / 3_600_000

    def stalled(self, entities: dict[str, list[str]]) -> list[dict]:
        return [
            {
                "part": part,
                "entities": list(entities.get(part) or []),
                "kwh": round(kwh, 1),
                "since": self._since[part].isoformat(),
            }
            for part, kwh in sorted(self._kwh.items())
            if kwh >= STALL_KWH and entities.get(part)
        ]


# A fault must hold this long before the phones are told, and be away this
# long before it counts as gone (v0.118.0).
TELL_AFTER_SECONDS = 120.0
GONE_AFTER_SECONDS = 600.0
# After a restart a fault can take this long to show again (an entity that is
# unknown for ``UNKNOWN_MINUTES``): until then what was told is not forgotten.
RETURN_MINUTES = UNKNOWN_MINUTES + 5


def finding_key(finding: dict) -> str:
    """The same fault, also when its count or times change."""
    parts = [finding.get(k) for k in ("code", "entity", "device", "area")]
    return "|".join("" if p is None else str(p) for p in parts)


class HealthWatch:
    """Which red findings the phones should be told of (v0.118.0): each fault
    once, again only when it was gone and came back; also over a restart."""

    def __init__(self) -> None:
        self._since: dict[str, float] = {}
        # Told, with the time it was last seen (None: from before a restart).
        self._told: dict[str, float | None] = {}

    def step(self, findings: list[dict], mono: float, uptime_minutes: float) -> list[dict]:
        """The findings to tell now. Call it about once a minute."""
        if uptime_minutes < STARTUP_GRACE_MINUTES:
            return []
        errors = {finding_key(f): f for f in findings if f.get("level") == LEVEL_ERROR}
        for key, seen in list(self._told.items()):
            if key in errors:
                self._told[key] = mono
            elif seen is None:
                if uptime_minutes >= RETURN_MINUTES:
                    del self._told[key]
            elif mono - seen >= GONE_AFTER_SECONDS:
                del self._told[key]
        self._since = {k: self._since.get(k, mono) for k in errors}
        new = [
            k for k in errors
            if k not in self._told and mono - self._since[k] >= TELL_AFTER_SECONDS
        ]
        for key in new:
            self._told[key] = mono
        return [errors[k] for k in new]

    def dump(self) -> list[str]:
        return sorted(self._told)

    def load(self, data) -> None:
        if isinstance(data, list):
            self._told = {k: None for k in data if isinstance(k, str)}


def tomorrow_known(starts, now: datetime, as_local) -> bool:
    """Whether any price hour lies on tomorrow's local date."""
    tomorrow = (now + timedelta(days=1)).date()
    return any(as_local(s).date() == tomorrow for s in starts)
