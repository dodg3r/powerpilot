"""Which EV charger gives way first when the main fuse runs short (v0.28.0).

Pure Python, no Home Assistant imports.

When the room under the main fuse does not cover everything, PowerPilot
lowers in this order (the maintainer's decision):

1. The house itself is never lowered (PowerPilot does not control it).
2. The home battery first lets go of its grid charging (it balances against
   the fuse itself; ``fuse_math`` credits it back, with a short grace).
3. Heat pumps keep their power (they are not controlled).
4. EV chargers: the one with the lowest priority is lowered first, down to
   its lowest current, then paused; then the next one.

The priority belongs to the car on the charger (``CarSettings``): high,
normal or auto. Boost and Force count as high: the user asked for that car
right now. Auto ranks the cars with the least time left to their ready time
first (ahead of normal cars); an auto car without a ready time, or one that
needs nothing more, ranks with the normal cars. Ties keep the device list
order.

A charger whose automation is off (mode Read, the switch on the Overview)
takes no part in load balancing at all: its current counts as house load
and it gets no share of the room.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

PRIORITY_HIGH = "high"
PRIORITY_NORMAL = "normal"
PRIORITY_AUTO = "auto"
PRIORITIES = (PRIORITY_HIGH, PRIORITY_NORMAL, PRIORITY_AUTO)
DEFAULT_PRIORITY = PRIORITY_AUTO

# Why a charger has its place.
WHY_HIGH = "high"
WHY_BOOST = "boost"            # Boost or Force on
WHY_DEADLINE = "deadline"      # auto, ranked by time left
WHY_NORMAL = "normal"
WHY_EXCLUDED = "excluded"      # automation off


@dataclass
class CarSettings:
    """A car's own settings (its own entities). Only the priority so far."""

    priority: str = DEFAULT_PRIORITY

    def get(self, key: str):
        return self.priority if key == "priority" else None

    def set(self, key: str, value) -> bool:
        """Change one setting; True when it changed."""
        if key != "priority" or value not in PRIORITIES or value == self.priority:
            return False
        self.priority = value
        return True


@dataclass(frozen=True)
class ChargerNeed:
    """What the ranking needs to know about one charger."""

    slug: str
    priority: str = DEFAULT_PRIORITY
    included: bool = True        # automation on (not Read)
    boost: bool = False          # Boost or Force on
    deadline: datetime | None = None
    needed_kwh: float = 0.0


@dataclass(frozen=True)
class Ranked:
    """One charger's place in the order (``rank`` from 1, None = excluded)."""

    slug: str
    rank: int | None
    why: str
    hours_left: float | None = None


def _priority(value: str | None) -> str:
    return value if value in PRIORITIES else DEFAULT_PRIORITY


def rank_chargers(needs: list[ChargerNeed], now: datetime) -> list[Ranked]:
    """The order in which chargers get the room under the fuse: the first
    keeps its current longest, the last is lowered first. Excluded chargers
    come after the ranked ones, without a rank."""
    keyed: list[tuple[tuple, Ranked]] = []
    excluded: list[Ranked] = []
    for index, need in enumerate(needs):
        if not need.included:
            excluded.append(Ranked(need.slug, None, WHY_EXCLUDED))
            continue
        priority = _priority(need.priority)
        hours_left = None
        if need.deadline is not None:
            hours_left = max(0.0, (need.deadline - now).total_seconds() / 3600.0)
        if need.boost:
            tier, urgency, why = 0, math.inf, WHY_BOOST
        elif priority == PRIORITY_HIGH:
            tier, urgency, why = 0, math.inf, WHY_HIGH
        elif (
            priority == PRIORITY_AUTO
            and hours_left is not None
            and need.needed_kwh > 0.05
        ):
            tier, urgency, why = 1, hours_left, WHY_DEADLINE
        else:
            tier, urgency, why = 2, math.inf, WHY_NORMAL
        keyed.append(((tier, urgency, index), Ranked(need.slug, None, why, hours_left)))
    keyed.sort(key=lambda item: item[0])
    ranked = [
        Ranked(r.slug, n, r.why, r.hours_left)
        for n, (_, r) in enumerate(keyed, start=1)
    ]
    return ranked + excluded


def offered_room(room_a: float | None, used_a: float) -> float | None:
    """The room left for the next charger after those ranked above it took
    ``used_a`` (never below zero)."""
    if room_a is None:
        return None
    return max(0.0, room_a - max(0.0, used_a))


def gave_way(
    room_a: float | None, offered_a: float | None, ceiling_a: int | None, want_a: float
) -> bool:
    """True when a charger is held below what it wants because chargers
    ranked above it took the room (it would have had more on its own)."""
    if room_a is None or offered_a is None or ceiling_a is None:
        return False
    if want_a <= 0 or ceiling_a >= want_a:
        return False
    return offered_a + 1e-6 < min(room_a, want_a)
