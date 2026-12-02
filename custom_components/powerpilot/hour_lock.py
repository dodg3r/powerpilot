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

Since v0.57.0 a locked "cover the house" is compared as it really runs: in
the minutes left the battery delivers exactly what the house needs then
(``cover_first_hour``), not a whole level step of the planner (a 40th or a
20th of the battery), whose part beyond the house's need vanished from the
cost and made breaking the lock look like a gain (1.29 kr at 10:45 on
1 December 2026 for a quarter of an hour).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Hashable

import math

from .planner import (
    BatterySpec,
    PlanHour,
    PlannedHour,
    hour_flows,
    _leftover_price,
    plan_battery,
    plan_saving,
    ACTION_CHARGE,
    ACTION_DISCHARGE,
    ACTION_IDLE,
    ACTION_SELL,
    ACTION_SOLAR,
    REASON_EMPTY,
    REASON_EXPENSIVE,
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


def cover_need_kwh(hour: PlanHour, covers_ev: bool = False) -> float:
    """What the battery can give the house in ``hour`` (kWh delivered): its
    use less solar, the car's grid part too with ``covers_ev``."""
    surplus = max(0.0, hour.solar_kwh - hour.load_kwh)
    ev_grid = max(0.0, hour.ev_kwh) - min(surplus, max(0.0, hour.ev_kwh))
    return max(0.0, hour.load_kwh - hour.solar_kwh) + (ev_grid if covers_ev else 0.0)


def cover_first_hour(
    hours: list[PlanHour],
    soc_pct: float,
    spec: BatterySpec,
    discharged_today_kwh: float = 0.0,
    first_fraction: float = 1.0,
) -> tuple[list[PlannedHour], float | None]:
    """The plan held to covering the house in the hour now (v0.57.0) and
    what it saves.

    ``hours[0]`` is what is left of the hour now (``remaining_hour``). In it
    the battery delivers exactly the house's need, as far as its power in
    the minutes left, its level above the minimum and the day's cycles allow;
    the rest of the hours are planned from the level that leaves. The
    level is exact here while the planner starts from its nearest step: the
    difference counts at the price the planner gives energy left at the end,
    so it is neither a gain nor a loss. ``([], None)`` when the battery can
    not cover anything (empty, no power): the lock does not hold then.
    """
    if not hours or spec.capacity_kwh <= 0:
        return [], None
    cap = spec.capacity_kwh
    eta = max(0.5, min(1.0, spec.efficiency))
    eta_in = eta_out = math.sqrt(eta)
    frac = max(0.0, min(1.0, float(first_fraction)))
    first = hours[0]
    stored = max(0.0, min(100.0, float(soc_pct))) / 100 * cap
    room = max(0.0, stored - spec.min_soc / 100 * cap)
    take = min(cover_need_kwh(first, spec.covers_ev) / eta_out, spec.discharge_kw * frac, room)
    if spec.max_cycles > 0:
        take = min(take, max(0.0, spec.max_cycles * cap - discharged_today_kwh))
    if take <= 1e-9:
        return [], None
    grid, _from_grid, export, _sold, _cost, split = hour_flows(
        first, -take, eta_in, eta_out, spec.covers_ev,
        charge_kw=spec.charge_kw, discharge_kw=spec.discharge_kw,
    )
    after = stored - take
    held = PlannedHour(
        start=first.start,
        action=ACTION_DISCHARGE,
        reason=REASON_EXPENSIVE,
        soc_start=round(stored / cap * 100, 3),
        soc_end=round(after / cap * 100, 3),
        grid_kwh=round(grid, 3),
        battery_kwh=round(-take, 3),
        export_kwh=round(export, 3),
        quarter_kwh=tuple(round(v, 3) for v in split),
    )
    # The rest from the level that leaves, over the same hours (the first
    # emptied and resting), so energy left at the end counts at the same
    # price as in the fresh plan.
    rest: list[PlannedHour] = []
    if len(hours) > 1:
        empty = replace(first, load_kwh=0.0, solar_kwh=0.0, ev_kwh=0.0)
        full = plan_battery(
            [empty] + hours[1:], after / cap * 100, spec,
            discharged_today_kwh=discharged_today_kwh + take,
            first_fraction=frac, first_action=ACTION_IDLE,
        )
        if len(full) != len(hours):
            return [], None
        rest = full[1:]
    plan = [held] + rest
    saving = plan_saving(hours, plan, spec)
    if saving is not None and rest:
        # The rest starts from the planner's nearest step, not the exact level.
        gap = (rest[0].soc_start / 100 * cap) - after
        saving = round(saving - gap * eta_out * _leftover_price(hours), 2)
    return plan, saving
