"""Pure planning helpers for planned EV charging.

Brought over from EV Smart Charger (v2.56.0) in PowerPilot v0.16.0.

No Home Assistant imports, so the logic can be tested on its own.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
import math


@dataclass
class NightPlan:
    """Result of one planning run."""

    window_start: datetime
    deadline: datetime
    hours: list[datetime]                     # every hour start in the window
    prices: dict[datetime, float]             # known prices in the window
    cheapest: list[datetime] = field(default_factory=list)
    planned: list[datetime] = field(default_factory=list)
    needed_kwh: float | None = None
    needed_hours: int | None = None
    reserve_used: bool = False                # v2.52.0: skipped hours were needed


def window_hours(start: datetime, end: datetime) -> list[datetime]:
    """Return the hour starts of all hours that overlap [start, end)."""
    if end <= start:
        return []
    first = start.replace(minute=0, second=0, microsecond=0)
    hours = []
    current = first
    while current < end:
        hours.append(current)
        current = current + timedelta(hours=1)
    return hours


def pick_cheapest(
    hours: list[datetime],
    prices: dict[datetime, float],
    count: int,
    *,
    required: list[datetime] | None = None,
) -> list[datetime]:
    """Pick ``count`` hours with the lowest price, returned in time order.

    Hours with an unknown price are only used when there are not enough
    priced hours, latest first. Ties are broken by the earlier hour. ``required`` hours
    (e.g. the hour that is already charging) are always included and count
    towards ``count``.
    """
    if count <= 0 and not required:
        return []
    chosen = [hour for hour in (required or []) if hour in hours]
    remaining = max(0, count - len(chosen))
    candidates = [hour for hour in hours if hour not in chosen]
    # Priced hours: cheapest first, ties -> earlier. Unknown hours come last
    # and, among themselves, latest first (v2.25.1): closer to the deadline
    # is normally deeper in the night and leaves time for prices to arrive.
    candidates.sort(
        key=lambda hour: (
            hour not in prices,
            prices[hour] if hour in prices else -hour.timestamp(),
            hour,
        )
    )
    chosen.extend(candidates[:remaining])
    return sorted(chosen)


def energy_needed_kwh(
    soc: float | None,
    target: float,
    capacity_kwh: float,
    efficiency: float,
) -> float | None:
    """Return the energy taken from the grid to reach the target."""
    if soc is None:
        return None
    missing = max(0.0, float(target) - float(soc))
    if missing <= 0:
        return 0.0
    return missing / 100.0 * capacity_kwh / max(efficiency, 0.1)


def hours_needed(kwh: float | None, power_kw: float) -> int | None:
    """Return the number of whole hours needed to charge ``kwh``."""
    if kwh is None:
        return None
    if kwh <= 0:
        return 0
    if power_kw <= 0:
        return None
    return math.ceil(round(kwh / power_kw, 6))


def build_plan(
    *,
    window_start: datetime,
    deadline: datetime,
    prices: dict[datetime, float],
    cheapest_count: int,
    needed_kwh: float | None,
    power_kw: float,
    committed: list[datetime] | None = None,
    earliest: datetime | None = None,
    allowed: set[datetime] | None = None,
    reserve: set[datetime] | None = None,
) -> NightPlan:
    """Build the plan for one night window.

    ``cheapest`` is the ``cheapest_count`` cheapest hours with a known price
    in the window. ``planned`` is filled only when ``needed_kwh`` is known: the
    cheapest hours that cover the need. ``committed`` hours (already started)
    are kept in the plan. Only hours that end after ``earliest`` (usually
    now) can be planned. When ``allowed`` is given, only those hours are
    candidates for both the cheapest hours and the plan. ``reserve`` hours
    (v2.52.0: night hours skipped before a sunny day) are only planned when
    the allowed hours cannot cover the need.
    """
    hours = window_hours(window_start, deadline)
    window_prices = {hour: prices[hour] for hour in hours if hour in prices}
    plan = NightPlan(
        window_start=window_start,
        deadline=deadline,
        hours=hours,
        prices=window_prices,
    )
    committed_set = set(committed or [])
    candidates = [
        hour for hour in hours
        if allowed is None or hour in allowed or hour in committed_set
    ]
    # v2.21.1: only hours with a known price can be "cheapest".
    plan.cheapest = pick_cheapest(
        [hour for hour in candidates if hour in window_prices],
        window_prices,
        cheapest_count,
    )
    plan.needed_kwh = None if needed_kwh is None else round(needed_kwh, 2)
    plan.needed_hours = hours_needed(needed_kwh, power_kw)
    if plan.needed_hours is not None:
        open_hours = [
            hour
            for hour in candidates
            if earliest is None or hour + timedelta(hours=1) > earliest
        ]
        plan.planned = pick_cheapest(
            open_hours,
            window_prices,
            min(plan.needed_hours, len(open_hours)),
            required=committed if plan.needed_hours > 0 else None,
        )
        missing = plan.needed_hours - len(plan.planned)
        if reserve and missing > 0:
            extra = [
                hour
                for hour in hours
                if hour in reserve
                and hour not in plan.planned
                and (earliest is None or hour + timedelta(hours=1) > earliest)
            ]
            picked = pick_cheapest(extra, window_prices, missing)
            if picked:
                plan.planned = sorted(plan.planned + picked)
                plan.reserve_used = True
    return plan


# ---------------------------------------------------------------------------
# Planning per quarter hour (v0.128.0). The cheapest quarters alone would
# start and stop the charger all the time, so each new pass of charging
# counts as if it cost ``PASS_COST``: the plan splits a pass, or pauses it
# over a dear quarter, only when that saves more.
# ---------------------------------------------------------------------------

QUARTER = timedelta(minutes=15)
PASS_COST = 1.0              # in the price's currency (as ``LOCK_MIN_GAIN``)
_UNPRICED_COST = 1e4         # only when the priced quarters are too few
_RESERVE_COST = 1e7          # only when all the others are too few
_TIE = 1e-5


def quarter_of(moment: datetime, hour: datetime) -> datetime:
    """The start of the quarter ``moment`` is in, counted from its hour."""
    passed = int((moment - hour).total_seconds() // 900)
    return hour + QUARTER * max(0, min(3, passed))


def window_quarters(start: datetime, end: datetime) -> list[datetime]:
    """The quarter starts from ``start`` (a quarter) up to ``end``."""
    out = []
    while start < end:
        out.append(start)
        start += QUARTER
    return out


def quarter_prices(
    hours: dict[datetime, float], quarters: dict[datetime, float | None]
) -> dict[datetime, float]:
    """A price for each quarter of the hours with a price: its own, else
    its hour's."""
    out = {}
    for hour, price in hours.items():
        for k in range(4):
            at = hour + QUARTER * k
            own = quarters.get(at)
            out[at] = price if own is None else own
    return out


@lru_cache(maxsize=32)
def _pick_passes(
    costs: tuple[float, ...], count: int, running: bool, forced: bool
) -> tuple[int, ...]:
    """The indexes of the ``count`` slots with the lowest cost, each new
    pass adding ``PASS_COST``. The plan is made again at every reading,
    mostly from the same values: cached."""
    n = len(costs)
    inf = float("inf")
    # best[prev][j]: the lowest cost of j more slots among those from i on,
    # when the slot before i is charging (prev 1) or not (prev 0).
    best = [[0.0] + [inf] * count, [0.0] + [inf] * count]
    choices = []
    for i in range(n - 1, -1, -1):
        cost = costs[i]
        must = forced and i == 0
        after_off, after_on = best
        rows, takes = [], []
        for start in (PASS_COST, 0.0):
            row, take = [0.0], [False]
            for j in range(1, count + 1):
                on = cost + start + after_on[j - 1]
                off = inf if must else after_off[j]
                # Equal cost: the earlier slot.
                use = on < inf and on <= off + _TIE
                row.append(on if use else off)
                take.append(use)
            rows.append(row)
            takes.append(take)
        best = rows
        choices.append(takes)
    choices.reverse()
    picked, left, prev = [], count, 1 if running else 0
    for i in range(n):
        if left <= 0:
            break
        prev = 1 if choices[i][prev][left] else 0
        if prev:
            picked.append(i)
            left -= 1
    return tuple(picked)


def pick_quarters(
    slots: list[datetime],
    prices: dict[datetime, float],
    count: int,
    slot_kwh: float,
    *,
    running: bool = False,
    committed: list[datetime] | None = None,
    reserve: set[datetime] | None = None,
) -> list[datetime]:
    """``count`` of the consecutive quarters ``slots``, the cheapest ones
    held together in passes.

    As in ``build_plan``: quarters without a price only when the priced ones
    are too few, latest first, and ``reserve`` quarters last of all.
    ``running``: the quarter before the first one charged, so going on is no
    new pass. A ``committed`` first quarter has started and stays."""
    count = min(count, len(slots))
    if count <= 0:
        return []
    forced = bool(committed) and slots[0] in committed
    reserve = reserve or set()
    costs = []
    for i, slot in enumerate(slots):
        price = prices.get(slot)
        cost = _UNPRICED_COST + len(slots) - i if price is None else price * slot_kwh
        costs.append(round(cost + (_RESERVE_COST if slot in reserve else 0.0), 6))
    picked = _pick_passes(tuple(costs), count, running or forced, forced)
    return [slots[i] for i in picked]


def build_quarter_plan(
    *,
    slots: list[datetime],
    deadline: datetime,
    prices: dict[datetime, float],
    cheapest_count: int,
    needed_kwh: float | None,
    power_kw: float,
    running: bool = False,
    committed: list[datetime] | None = None,
    reserve: set[datetime] | None = None,
) -> NightPlan:
    """``build_plan`` per quarter hour: ``hours``, ``cheapest`` and
    ``planned`` of the result are quarters."""
    reserve = reserve or set()
    known = {slot: prices[slot] for slot in slots if slot in prices}
    plan = NightPlan(
        window_start=slots[0] if slots else deadline,
        deadline=deadline, hours=slots, prices=known,
    )
    plan.cheapest = pick_cheapest(
        [s for s in slots if s in known and s not in reserve], known, cheapest_count
    )
    plan.needed_kwh = None if needed_kwh is None else round(needed_kwh, 2)
    count = hours_needed(needed_kwh, power_kw / 4)
    if count:
        plan.planned = pick_quarters(
            slots, known, count, power_kw / 4,
            running=running, committed=committed, reserve=reserve,
        )
        plan.reserve_used = any(s in reserve for s in plan.planned)
    return plan
