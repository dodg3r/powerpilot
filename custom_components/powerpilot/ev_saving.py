"""What a charging session saved against charging at once (pure, v0.85.0).

For the monthly report. A session runs from plug-in to unplug
(``EvSession``); the charger's kWh are counted per hour. When it ends, the
session is costed twice (``session_saving``):

- As it was: each hour's kWh at that hour's prices.
- At once: the same kWh charged from the plug-in at the charger's full
  power, hour after hour.

Both count the sun the same way: a kWh the solar surplus could give costs
what it would have been sold for, the rest the buy price. The surplus an
hour had for the car is the same in both: what was exported plus what the
car took (the car's draw would otherwise have gone out), never more than
the solar produced that hour. So moving charging from the sun to the night
grid shows as a loss, not a saving.

A charger whose charge plan is per quarter hour (v0.128.0) picks quarters
within an hour, so what it charged counts at the quarters' own prices
(``EvSession.paid``); charging at once keeps the hours' mean prices.

A session without prices or day log hours for every hour it touches is not
costed (None).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from .values import number as _number

# The longest gap between two readings that counts (Home Assistant down).
MAX_GAP_SECONDS = 120.0
# Sessions longer than this are cut (a car left on the charger for weeks).
MAX_SESSION_HOURS = 24 * 7
# Below this a session saved nothing worth telling.
MIN_SESSION_KWH = 0.2



def hour_of(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


@dataclass
class HourFacts:
    """One hour of the day log, as the costing needs it."""

    price: float | None            # buy
    sell: float | None             # what a sold kWh earned
    export_kwh: float | None
    solar_kwh: float | None


def surplus_for_car(facts: HourFacts, car_kwh: float) -> float:
    """The solar surplus the hour had for a car (kWh)."""
    export = max(0.0, facts.export_kwh or 0.0)
    solar = max(0.0, facts.solar_kwh or 0.0)
    return max(0.0, min(solar, export + max(0.0, car_kwh)))


def hour_cost(kwh: float, surplus: float, facts: HourFacts) -> float | None:
    if kwh <= 0:
        return 0.0
    if facts.price is None:
        return None
    from_sun = min(kwh, surplus)
    sell = facts.sell if facts.sell is not None else 0.0
    return from_sun * sell + (kwh - from_sun) * facts.price


def at_once(start: datetime, total_kwh: float, max_kw: float) -> dict[datetime, float]:
    """``total_kwh`` charged from ``start`` at ``max_kw``, per hour start."""
    out: dict[datetime, float] = {}
    if total_kwh <= 0 or max_kw <= 0:
        return out
    left = total_kwh
    moment = start
    for _ in range(MAX_SESSION_HOURS):
        hour = hour_of(moment)
        room = max_kw * (hour + timedelta(hours=1) - moment).total_seconds() / 3600
        take = min(left, room)
        if take > 0:
            out[hour] = out.get(hour, 0.0) + take
        left -= take
        if left <= 1e-9:
            break
        moment = hour + timedelta(hours=1)
    return out


def session_saving(
    start: datetime,
    charged: dict[datetime, float],
    facts: dict[datetime, HourFacts],
    max_kw: float,
    paid: dict[datetime, float] | None = None,
) -> dict | None:
    """``charged``: kWh per hour start as it was, ``paid``: the mean buy
    price of the kWh in an hour where known per quarter. Returns ``{"kwh", "cost",
    "at_once", "saving"}`` or None when an hour's facts are missing."""
    total = sum(max(0.0, v) for v in charged.values())
    if total < MIN_SESSION_KWH:
        return None
    base = at_once(start, total, max(max_kw, max(charged.values()) if charged else 0.0))
    cost = 0.0
    for hour, kwh in charged.items():
        f = facts.get(hour)
        if f is None:
            return None
        if paid and hour in paid:
            f = replace(f, price=paid[hour])
        part = hour_cost(kwh, surplus_for_car(f, kwh), f)
        if part is None:
            return None
        cost += part
    once = 0.0
    for hour, kwh in base.items():
        f = facts.get(hour)
        if f is None:
            return None
        # The surplus the hour had for a car: what went out plus what the
        # car really took that hour.
        part = hour_cost(kwh, surplus_for_car(f, charged.get(hour, 0.0)), f)
        if part is None:
            return None
        once += part
    return {
        "kwh": round(total, 3),
        "cost": round(cost, 2),
        "at_once": round(once, 2),
        "saving": round(once - cost, 2),
    }


@dataclass
class EvSession:
    """One charger's session in progress: from plug-in, kWh per hour."""

    start: datetime | None = None
    hours: dict[str, float] = field(default_factory=dict)
    controlled: bool = False        # the charger was in Control during it
    # hour -> [kWh, cost] of what was charged at a known quarter price.
    paid: dict[str, list[float]] = field(default_factory=dict)
    _last: datetime | None = None

    @property
    def active(self) -> bool:
        return self.start is not None

    def begin(self, now: datetime) -> None:
        self.start = now
        self.hours = {}
        self.paid = {}
        self.controlled = False
        self._last = now

    def _book(self, key: str, kwh: float, price: float | None) -> None:
        self.hours[key] = round(self.hours.get(key, 0.0) + kwh, 4)
        if price is not None:
            was = self.paid.get(key, [0.0, 0.0])
            self.paid[key] = [round(was[0] + kwh, 4), round(was[1] + kwh * price, 5)]

    def add(
        self, now: datetime, power_w: float | None, controlled: bool,
        price: float | None = None,
    ) -> None:
        """The charger's power since the last reading; ``price``: the
        quarter's, when the charge plan is per quarter."""
        if self.start is None:
            return
        if controlled:
            self.controlled = True
        if self._last is not None and power_w is not None and power_w > 0:
            seconds = min(MAX_GAP_SECONDS, max(0.0, (now - self._last).total_seconds()))
            if seconds:
                key = hour_of(self._last).isoformat()
                self._book(key, power_w * seconds / 3_600_000, price)
        self._last = now

    def add_kwh(
        self, now: datetime, kwh: float | None, controlled: bool,
        price: float | None = None,
    ) -> None:
        """The charger's energy meter's increase since the last reading."""
        if self.start is None:
            return
        if controlled:
            self.controlled = True
        kwh = _number(kwh)
        if kwh is not None and 0 < kwh < 50:
            key = hour_of(now).isoformat()
            self._book(key, kwh, price)
        self._last = now

    def charged(self) -> dict[datetime, float]:
        out = {}
        for key, kwh in self.hours.items():
            try:
                out[datetime.fromisoformat(key)] = kwh
            except (TypeError, ValueError):
                continue
        return out

    def paid_prices(self) -> dict[datetime, float]:
        """The mean price per hour whose every kWh has a quarter price."""
        return {
            hour: self.paid[hour.isoformat()][1] / self.paid[hour.isoformat()][0]
            for hour, kwh in self.charged().items()
            if kwh > 0.01 and abs(kwh - self.paid.get(hour.isoformat(), [0.0])[0]) < 0.01
        }

    def end(self) -> tuple[datetime | None, dict[datetime, float], bool]:
        out = (self.start, self.charged(), self.controlled)
        self.start = None
        self.hours = {}
        self.paid = {}
        self.controlled = False
        self._last = None
        return out

    def dump(self) -> dict | None:
        if self.start is None:
            return None
        return {
            "start": self.start.isoformat(), "hours": dict(self.hours),
            "controlled": self.controlled,
            **({"paid": dict(self.paid)} if self.paid else {}),
        }

    def load(self, data) -> None:
        if not isinstance(data, dict):
            return
        try:
            start = datetime.fromisoformat(data.get("start"))
        except (TypeError, ValueError):
            return
        self.start = start
        self.hours = {
            k: float(v) for k, v in (data.get("hours") or {}).items()
            if isinstance(k, str) and _number(v) is not None
        }
        paid = data.get("paid")
        self.paid = {
            k: [float(v[0]), float(v[1])]
            for k, v in (paid.items() if isinstance(paid, dict) else ())
            if k in self.hours and isinstance(v, list) and len(v) == 2
            and _number(v[0]) is not None and _number(v[1]) is not None
        }
        self.controlled = bool(data.get("controlled"))
        self._last = None
