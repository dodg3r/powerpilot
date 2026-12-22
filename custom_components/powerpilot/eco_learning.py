"""What a heat pump's Eco gives, learnt from its own use (v0.118.0), pure.

The battery plan and the monthly report count on two numbers: how much
less the heat pump uses in an Eco hour (``eco_during_kwh``) and how much
more it uses in the hours after (``eco_rebound_kwh`` over
``eco_rebound_hours``). They were fixed guesses. Here they are worked out
from the day log's hours: the heat pump's kWh, how much of the hour Eco was
held and the outdoor temperature.

Eco nearly always sits on the same clock hours, so an Eco hour is compared
only with the *same clock hour* on other days (``fit``: each clock hour has
its own level, plus one slope for the outdoor temperature). Hot water makes
odd hours, so an hour far from the rest weighs less (Huber weights), and the
uncertainty is worked out per day, since the hours of a day are alike.

Nothing is used until it is certain enough (``_certain``); then the learnt
values stand until better ones come (a summer without Eco keeps the
winter's). Eco held is only known in Control, so it learns only there.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import math

from .values import number as _number

# The days looked back on.
LEARN_DAYS = 60
# Below this outdoor temperature the house needs heat.
HEAT_BELOW_C = 17.0
# The hours after an Eco period that are looked at.
LAGS = 4
# An hour counts as Eco from half of it (``day_outcome.ECO_HELD``).
ECO_HELD = 0.5
# An hour measured for less than this is left out.
MIN_SECONDS = 3300.0
# What it takes before the values are used.
MIN_ROWS = 150
MIN_DAYS = 21
MIN_ECO_HOURS = 40
MIN_ECO_DAYS = 10
# Largest standard error: kWh, or a share of the value itself.
MAX_ERROR_DURING = 0.1
MAX_ERROR_REBOUND = 0.25
MAX_ERROR_SHARE = 0.35
# The same limits as the settings (``number.py``).
MAX_DURING_KWH = 3.0
MAX_REBOUND_KWH = 10.0
HUBER = 1.345
ROUNDS = 8

# Why nothing is learnt yet (the page's text).
WAIT_CONTROL = "control"          # not in Control with an Eco entity
WAIT_TEMPERATURE = "temperature"  # no outdoor temperature
WAIT_POWER = "power"              # the heat pump's use is not measured
WAIT_DATA = "data"                # still learning


@dataclass(frozen=True)
class Row:
    """One hour that can be compared."""

    day: date
    hour: int            # the local clock hour
    kwh: float
    eco: float           # share of the hour in Eco
    heat: float          # degrees below ``HEAT_BELOW_C``
    after: int = 0       # hours since an Eco period ended (0: not after one)


@dataclass(frozen=True)
class Fit:
    during: float
    rebound: float
    hours: int
    error_during: float
    error_rebound: float


def rows_from_log(hours: dict[datetime, dict], slug: str) -> list[Row]:
    """The comparable hours of one heat pump from the day log's hours. An
    hour is left out when it was not measured in full, Eco or the outdoor
    temperature is not known, the heat pump was turned off in it or in the
    hours before, or the hours before are not known."""
    seen: dict[datetime, tuple] = {}
    for start, record in hours.items():
        entry = ((record or {}).get("devices") or {}).get(slug)
        if not isinstance(entry, dict):
            continue
        eco = _number(entry.get("eco"))
        if eco is None:
            continue
        full = (_number(record.get("seconds")) or 0.0) >= MIN_SECONDS and not record.get("lts")
        seen[start.astimezone(timezone.utc)] = (
            start, eco, bool(entry.get("off")),
            _number(entry.get("kwh")) if full else None, _number(record.get("outdoor_c")),
        )
    rows = []
    for at, (start, eco, off, kwh, temp) in sorted(seen.items()):
        if off or kwh is None or temp is None:
            continue
        after = 0
        known = True
        for back in range(1, LAGS + 1):
            before = seen.get(at - timedelta(hours=back))
            if before is None or before[2]:
                known = False
                break
            if before[1] >= ECO_HELD:
                after = back
                break
        if not known:
            continue
        rows.append(Row(
            start.date(), start.hour, kwh, max(0.0, min(1.0, eco)),
            max(0.0, HEAT_BELOW_C - temp), 0 if eco >= ECO_HELD else after,
        ))
    return rows


def _invert(matrix: list[list[float]]) -> list[list[float]] | None:
    """Gauss-Jordan; None when the columns can not be told apart."""
    n = len(matrix)
    work = [list(row) + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(work[r][col]))
        if abs(work[pivot][col]) < 1e-6:
            return None
        work[col], work[pivot] = work[pivot], work[col]
        scale = work[col][col]
        work[col] = [v / scale for v in work[col]]
        for r in range(n):
            factor = work[r][col]
            if r != col and factor:
                work[r] = [a - factor * b for a, b in zip(work[r], work[col])]
    return [row[n:] for row in work]


def fit(rows: list[Row]) -> Fit | None:
    """Eco's effect: least squares with a level per clock hour, a slope for
    the heating degrees, Eco and each of the hours after. None when it can
    not be told from the hours there are."""
    lags = [k for k in range(1, LAGS + 1) if any(r.after == k for r in rows)]
    # The hours right after must be there, in one piece from the first.
    lags = [k for i, k in enumerate(lags) if k == i + 1]
    if not rows or not lags:
        return None
    raw = [[r.eco, *(1.0 if r.after == k else 0.0 for k in lags), r.heat] for r in rows]
    if len({r.heat for r in rows}) < 2:
        raw = [x[:-1] for x in raw]      # one temperature all along: no slope
    size = len(raw[0])
    weights = [1.0] * len(rows)
    beta: list[float] = []
    inverse = None
    centred: list[tuple[list[float], float]] = []
    for _ in range(ROUNDS):
        # Each clock hour's own mean out of everything (its level).
        total: dict[int, list[float]] = {}
        for r, x, w in zip(rows, raw, weights):
            sums = total.setdefault(r.hour, [0.0] * (size + 2))
            for i, v in enumerate(x):
                sums[i] += w * v
            sums[size] += w * r.kwh
            sums[size + 1] += w
        centred = []
        for r, x in zip(rows, raw):
            sums = total[r.hour]
            centred.append((
                [v - sums[i] / sums[size + 1] for i, v in enumerate(x)],
                r.kwh - sums[size] / sums[size + 1],
            ))
        square = [[0.0] * size for _ in range(size)]
        target = [0.0] * size
        for (x, y), w in zip(centred, weights):
            for i in range(size):
                wx = w * x[i]
                target[i] += wx * y
                for j in range(size):
                    square[i][j] += wx * x[j]
        inverse = _invert(square)
        if inverse is None:
            return None
        beta = [sum(a * b for a, b in zip(row, target)) for row in inverse]
        errors = [y - sum(b * v for b, v in zip(beta, x)) for x, y in centred]
        spread = sorted(abs(e) for e in errors)[len(errors) // 2] / 0.6745
        if spread < 1e-6:
            break
        limit = HUBER * spread
        weights = [1.0 if abs(e) <= limit else limit / abs(e) for e in errors]
    # The uncertainty with each day as one unit.
    scores: dict[date, list[float]] = {}
    for r, (x, y), w in zip(rows, centred, weights):
        error = w * (y - sum(b * v for b, v in zip(beta, x)))
        score = scores.setdefault(r.day, [0.0] * size)
        for i, v in enumerate(x):
            score[i] += error * v
    days = len(scores)
    if days < 2:
        return None

    def deviation(pick: list[float]) -> float:
        """The standard error of a sum of the effects (``pick`` x beta)."""
        row = [sum(p * inverse[i][j] for i, p in enumerate(pick)) for j in range(size)]
        square_sum = sum(sum(a * b for a, b in zip(row, s)) ** 2 for s in scores.values())
        return math.sqrt(square_sum * days / (days - 1))

    def upto(k: int) -> list[float]:
        return [1.0 if 1 <= i <= k else 0.0 for i in range(size)]

    sums = [sum(beta[1:k + 1]) for k in range(1, len(lags) + 1)]
    best = max(range(len(sums)), key=lambda i: sums[i]) + 1
    # The shortest time that gives nearly all of it.
    enough = sums[best - 1] - deviation(upto(best))
    hours = next(k for k in range(1, best + 1) if sums[k - 1] >= enough)
    return Fit(-beta[0], sums[hours - 1], hours, deviation([1.0] + [0.0] * (size - 1)), deviation(upto(hours)))


def _certain(found: Fit) -> bool:
    return (
        found.error_during <= max(MAX_ERROR_DURING, MAX_ERROR_SHARE * abs(found.during))
        and found.error_rebound <= max(MAX_ERROR_REBOUND, MAX_ERROR_SHARE * abs(found.rebound))
    )


class EcoLearning:
    """One heat pump's learnt Eco values, kept over a restart."""

    def __init__(self) -> None:
        self.wipe()

    def wipe(self) -> None:
        self.during: float | None = None
        self.rebound: float | None = None
        self.hours: int = 1
        self.learnt: str | None = None      # the day the values are from
        # What it had to go on at the last look.
        self.days = 0
        self.eco_hours = 0
        # The local day of the last look (not kept: looked again at start).
        self.checked: date | None = None

    @property
    def ready(self) -> bool:
        return self.during is not None and self.rebound is not None

    def learn(self, rows: list[Row], today: date) -> bool:
        """Look at the hours; True when the values were set."""
        eco = [r for r in rows if r.eco >= ECO_HELD]
        self.days = len({r.day for r in rows})
        self.eco_hours = len(eco)
        if (
            len(rows) < MIN_ROWS or self.days < MIN_DAYS or len(eco) < MIN_ECO_HOURS
            or len({r.day for r in eco}) < MIN_ECO_DAYS
        ):
            return False
        found = fit(rows)
        if found is None or not _certain(found):
            return False
        self.during = round(max(0.0, min(MAX_DURING_KWH, found.during)), 2)
        self.rebound = round(max(0.0, min(MAX_REBOUND_KWH, found.rebound)), 2)
        self.hours = found.hours if self.rebound > 0 else 1
        self.learnt = today.isoformat()
        return True

    def dump(self) -> dict | None:
        if not self.ready:
            return None
        return {
            "during": self.during, "rebound": self.rebound, "hours": self.hours,
            "learnt": self.learnt,
        }

    def load(self, data) -> None:
        if not isinstance(data, dict):
            return
        during, rebound = _number(data.get("during")), _number(data.get("rebound"))
        hours = _number(data.get("hours"))
        if during is None or rebound is None or hours is None:
            return
        self.during = max(0.0, min(MAX_DURING_KWH, during))
        self.rebound = max(0.0, min(MAX_REBOUND_KWH, rebound))
        self.hours = int(max(1, min(LAGS, hours)))
        learnt = data.get("learnt")
        self.learnt = learnt if isinstance(learnt, str) else None
