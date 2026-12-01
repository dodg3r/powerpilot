"""The hour's locked battery decision (v0.56.0, pure).

The battery plan is made again every 5 minutes and on new prices. Before
v0.56.0 its decision for the hour now could flip in the middle of the hour
(discharge at 08:00, rest at 08:15) on a near tie, and the "not following
the plan" notice then judged the battery against the new decision while
plan against outcome judged it against the first one.

Now the first decision of an hour is locked for the rest of the hour. A new
plan may only change it when

- the battery is full or empty (the new plan says so, or the locked
  direction is no longer possible),
- the battery mode, the main mode, the strategy or a planner setting
  changed (``settings`` differs),
- the price of the hour now changed, or
- the new decision saves clearly more than keeping the locked one
  (``LOCK_MIN_GAIN``, in the price's currency).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Hashable

from .planner import (
    ACTION_CHARGE,
    ACTION_DISCHARGE,
    ACTION_IDLE,
    ACTION_SELL,
    ACTION_SOLAR,
    REASON_EMPTY,
    REASON_FULL,
)

# What a new decision must save over the locked one to replace it (kr).
LOCK_MIN_GAIN = 1.0

_BREAK_REASONS = (REASON_FULL, REASON_EMPTY)


@dataclass(frozen=True)
class HourLock:
    start: datetime
    action: str
    reason: str | None
    price: float | None
    settings: Hashable


def direction(action: str | None) -> int | None:
    """+1 charging (grid or solar), -1 discharging (house or grid), 0 resting."""
    if action in (ACTION_CHARGE, ACTION_SOLAR):
        return 1
    if action in (ACTION_DISCHARGE, ACTION_SELL):
        return -1
    if action == ACTION_IDLE:
        return 0
    return None


def _same_price(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 1e-6


def current_lock(
    lock: HourLock | None,
    hour_start: datetime,
    price: float | None,
    settings: Hashable,
) -> HourLock | None:
    """``lock`` while it still holds for this hour, price and settings."""
    if lock is None or lock.start != hour_start:
        return None
    if lock.settings != settings or not _same_price(lock.price, price):
        return None
    return lock


def needs_held_plan(lock: HourLock | None, fresh_action: str | None, fresh_reason: str | None) -> bool:
    """Does the new plan leave the locked direction, so a plan held to it is
    needed to compare?"""
    if lock is None or fresh_action is None:
        return False
    if fresh_reason in _BREAK_REASONS:
        return False
    return direction(fresh_action) != direction(lock.action)


def keep_locked(
    lock: HourLock,
    held_action: str | None,
    gain: float | None,
    min_gain: float = LOCK_MIN_GAIN,
) -> bool:
    """Keep the plan held to the locked decision? ``held_action`` is that
    plan's first decision (it rests where the direction is not possible:
    full or empty), ``gain`` what the new plan saves over it."""
    if held_action is None or direction(held_action) != direction(lock.action):
        return False
    if gain is None:
        return True
    return gain < min_gain
