"""Notifications to the Home Assistant mobile app (pure, v0.22.0).

(Not called notify.py: that name is a notify platform to Home Assistant.)

Like EV Smart Charger's notifications, for what is worth knowing when away
from the page. Each kind can be turned off
(``switch.powerpilot_notify_<event>``); the phones are picked under
Configure -> Notifications. ``Notifier.check`` looks at what the hub saw
this round and returns the notices to send; it remembers what it already
said, so nothing is sent twice and nothing is sent for the state found at
start.

- ``charging``: an EV charger started or stopped charging (held for 60 s,
  at most every 10 min per charger).
- ``target_reached``: the car reached its target before its ready time.
- ``target_risk``: the planned hours before the ready time can not give the
  car what it misses (at least 1 kWh short), once per ready time.
- ``plug_in``: from 20:00, the car is needed by a ready time within a day,
  misses energy and is not plugged in (chargers with a status sensor),
  once per day.
- ``hard_trip``: a phase went above the hard limit and the chargers were
  stopped (at most every 10 min).
- ``prices_missing``: from 15:00 tomorrow's prices are still missing, once
  per day.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

EVENT_CHARGING = "charging"
EVENT_TARGET_REACHED = "target_reached"
EVENT_TARGET_RISK = "target_risk"
EVENT_PLUG_IN = "plug_in"
EVENT_HARD_TRIP = "hard_trip"
EVENT_PRICES_MISSING = "prices_missing"
EVENTS = (
    EVENT_CHARGING, EVENT_TARGET_REACHED, EVENT_TARGET_RISK,
    EVENT_PLUG_IN, EVENT_HARD_TRIP, EVENT_PRICES_MISSING,
)

CHARGING_HOLD_S = 60.0
CHARGING_GAP_S = 600.0
HARD_TRIP_GAP_S = 600.0
RISK_MIN_KWH = 1.0
PLUG_IN_HOUR = 20
PRICES_HOUR = 15

TEXTS = {
    "en": {
        "started": ("{name}: charging", "Charging started at {kw} kW."),
        "stopped": ("{name}: charging stopped", "Charged {kwh} kWh today."),
        EVENT_TARGET_REACHED: ("{name}: car ready", "{car} reached {target} % before {ready}."),
        EVENT_TARGET_RISK: ("{name}: target at risk",
                            "{car} may not reach {target} % by {ready}: about {short} kWh short."),
        EVENT_PLUG_IN: ("{name}: plug in the car", "{car} needs {kwh} kWh by {ready} and is not plugged in."),
        EVENT_HARD_TRIP: ("Main fuse: chargers stopped",
                          "A phase went above the hard limit ({amps} A). The chargers were stopped."),
        EVENT_PRICES_MISSING: ("Prices missing", "Tomorrow's electricity prices have not arrived yet."),
    },
    "sv": {
        "started": ("{name}: laddar", "Laddningen startade med {kw} kW."),
        "stopped": ("{name}: laddningen slutade", "Laddat {kwh} kWh i dag."),
        EVENT_TARGET_REACHED: ("{name}: bilen är klar", "{car} nådde {target} % före {ready}."),
        EVENT_TARGET_RISK: ("{name}: målet hinns kanske inte",
                            "{car} når kanske inte {target} % till {ready}: ungefär {short} kWh fattas."),
        EVENT_PLUG_IN: ("{name}: koppla in bilen", "{car} behöver {kwh} kWh till {ready} och är inte inkopplad."),
        EVENT_HARD_TRIP: ("Huvudsäkring: laddarna stoppade",
                          "En fas gick över hårdgränsen ({amps} A). Laddarna stoppades."),
        EVENT_PRICES_MISSING: ("Priser saknas", "Morgondagens elpriser har inte kommit än."),
    },
}


@dataclass
class ChargerView:
    """What the hub saw for one charger this round."""

    slug: str
    name: str
    charging: bool
    power_w: float | None = None
    charged_today_kwh: float | None = None
    car: str | None = None
    target: float | None = None
    deadline: datetime | None = None       # the ready time, local
    reached: bool = False                  # target reached for this deadline
    needed_kwh: float | None = None
    planned_kwh: float | None = None       # what the planned hours give
    connected: bool = True
    has_status: bool = False               # connected is only known then


@dataclass
class HouseView:
    """What the hub saw this round."""

    now: datetime                          # local
    mono: float                            # monotonic seconds
    chargers: list[ChargerView] = field(default_factory=list)
    hard_trip: bool = False
    hard_limit_a: float | None = None
    has_price_sensor: bool = False
    tomorrow_prices: bool = True


@dataclass
class Notice:
    event: str
    title: str
    message: str


def _fmt(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "–"
    return f"{value:.{digits}f}"


@dataclass
class _ChargerMemory:
    said: bool | None = None               # the charging state last told (or found)
    pending: bool | None = None
    pending_since: float | None = None
    last_sent: float | None = None
    reached_for: datetime | None = None
    risk_for: datetime | None = None
    plug_in_day: date | None = None
    seen: bool = False                     # past the first round


class Notifier:
    def __init__(self, language: str | None = "en") -> None:
        self.texts = TEXTS["sv" if (language or "").lower().startswith("sv") else "en"]
        self._chargers: dict[str, _ChargerMemory] = {}
        self._trip = False
        self._trip_sent: float | None = None
        self._prices_day: date | None = None

    def _notice(self, event: str, key: str, **values) -> Notice:
        title, message = self.texts[key]
        return Notice(event, title.format(**values), message.format(**values))

    def check(self, view: HouseView) -> list[Notice]:
        out: list[Notice] = []
        for charger in view.chargers:
            out += self._charger(charger, view)
        # The hard limit: on the step up, not while it lasts.
        if view.hard_trip and not self._trip and (
            self._trip_sent is None or view.mono - self._trip_sent >= HARD_TRIP_GAP_S
        ):
            out.append(self._notice(EVENT_HARD_TRIP, EVENT_HARD_TRIP, amps=_fmt(view.hard_limit_a, 0)))
            self._trip_sent = view.mono
        self._trip = view.hard_trip
        # Tomorrow's prices, once a day from 15:00.
        today = view.now.date()
        if (
            view.has_price_sensor and not view.tomorrow_prices
            and view.now.hour >= PRICES_HOUR and self._prices_day != today
        ):
            out.append(self._notice(EVENT_PRICES_MISSING, EVENT_PRICES_MISSING))
            self._prices_day = today
        return out

    def _charger(self, c: ChargerView, view: HouseView) -> list[Notice]:
        m = self._chargers.setdefault(c.slug, _ChargerMemory())
        out: list[Notice] = []
        ready = c.deadline.strftime("%H:%M") if c.deadline else "–"
        car = c.car or c.name
        target = _fmt(c.target, 0)
        # Started / stopped: held for a minute, the first state found is not told.
        if m.said is None:
            m.said = c.charging
        elif c.charging != m.said:
            if m.pending != c.charging:
                m.pending, m.pending_since = c.charging, view.mono
            elif view.mono - (m.pending_since or view.mono) >= CHARGING_HOLD_S:
                m.said, m.pending, m.pending_since = c.charging, None, None
                if m.last_sent is None or view.mono - m.last_sent >= CHARGING_GAP_S:
                    m.last_sent = view.mono
                    if c.charging:
                        out.append(self._notice(EVENT_CHARGING, "started", name=c.name,
                                                kw=_fmt((c.power_w or 0) / 1000)))
                    else:
                        out.append(self._notice(EVENT_CHARGING, "stopped", name=c.name,
                                                kwh=_fmt(c.charged_today_kwh)))
        else:
            m.pending, m.pending_since = None, None
        if c.deadline is None:
            return out
        # Target reached: once per ready time (the state found at start counts as told).
        first = not m.seen
        m.seen = True
        if c.reached and m.reached_for != c.deadline:
            m.reached_for = c.deadline
            if not first:
                out.append(self._notice(EVENT_TARGET_REACHED, EVENT_TARGET_REACHED,
                                        name=c.name, car=car, target=target, ready=ready))
        # Target at risk: once per ready time.
        short = None
        if c.needed_kwh is not None and c.planned_kwh is not None:
            short = c.needed_kwh - c.planned_kwh
        if (
            not c.reached and short is not None and short >= RISK_MIN_KWH
            and m.risk_for != c.deadline
        ):
            m.risk_for = c.deadline
            out.append(self._notice(EVENT_TARGET_RISK, EVENT_TARGET_RISK, name=c.name, car=car,
                                    target=target, ready=ready, short=_fmt(short)))
        # Plug in: from 20:00 when the car is needed within a day.
        today = view.now.date()
        hours_left = (c.deadline - view.now).total_seconds() / 3600
        if (
            c.has_status and not c.connected and (c.needed_kwh or 0) > 0
            and 0 < hours_left <= 24 and view.now.hour >= PLUG_IN_HOUR
            and m.plug_in_day != today
        ):
            m.plug_in_day = today
            out.append(self._notice(EVENT_PLUG_IN, EVENT_PLUG_IN, name=c.name, car=car,
                                    kwh=_fmt(c.needed_kwh), ready=ready))
        return out
