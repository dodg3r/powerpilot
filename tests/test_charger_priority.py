"""Tests for the charger priority at the main fuse (charger_priority.py, v0.28.0).

Pure Python: no Home Assistant fixtures are needed.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from custom_components.powerpilot.charger_priority import (
    PRIORITY_AUTO,
    PRIORITY_HIGH,
    PRIORITY_NORMAL,
    WHY_BOOST,
    WHY_DEADLINE,
    WHY_EXCLUDED,
    WHY_HIGH,
    WHY_NORMAL,
    CarSettings,
    ChargerNeed,
    gave_way,
    offered_room,
    rank_chargers,
)
from custom_components.powerpilot.fuse_math import (
    FuseLimiter,
    PhaseReading,
    compute_fuse_limit,
)

NOW = datetime(2026, 11, 27, 20, 0)
LEVELS = [6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]


def _order(needs):
    return [r.slug for r in rank_chargers(needs, NOW)]


def test_high_before_normal_whatever_the_list_order():
    needs = [
        ChargerNeed("a", PRIORITY_NORMAL),
        ChargerNeed("b", PRIORITY_HIGH),
    ]
    ranked = rank_chargers(needs, NOW)
    assert [r.slug for r in ranked] == ["b", "a"]
    assert [r.rank for r in ranked] == [1, 2]
    assert ranked[0].why == WHY_HIGH
    assert ranked[1].why == WHY_NORMAL


def test_equal_priority_keeps_the_list_order():
    needs = [ChargerNeed("a", PRIORITY_NORMAL), ChargerNeed("b", PRIORITY_NORMAL)]
    assert _order(needs) == ["a", "b"]


def test_auto_least_time_left_first():
    needs = [
        ChargerNeed("late", PRIORITY_AUTO, deadline=NOW + timedelta(hours=10), needed_kwh=20),
        ChargerNeed("soon", PRIORITY_AUTO, deadline=NOW + timedelta(hours=3), needed_kwh=5),
    ]
    ranked = rank_chargers(needs, NOW)
    assert [r.slug for r in ranked] == ["soon", "late"]
    assert ranked[0].why == WHY_DEADLINE
    assert ranked[0].hours_left == 3.0


def test_auto_with_a_deadline_ahead_of_normal_behind_high():
    needs = [
        ChargerNeed("normal", PRIORITY_NORMAL),
        ChargerNeed("auto", PRIORITY_AUTO, deadline=NOW + timedelta(hours=8), needed_kwh=10),
        ChargerNeed("high", PRIORITY_HIGH),
    ]
    assert _order(needs) == ["high", "auto", "normal"]


def test_auto_without_need_or_deadline_ranks_as_normal():
    needs = [
        ChargerNeed("no_deadline", PRIORITY_AUTO),
        ChargerNeed("done", PRIORITY_AUTO, deadline=NOW + timedelta(hours=2), needed_kwh=0),
        ChargerNeed("normal", PRIORITY_NORMAL),
    ]
    ranked = rank_chargers(needs, NOW)
    assert [r.slug for r in ranked] == ["no_deadline", "done", "normal"]
    assert all(r.why == WHY_NORMAL for r in ranked)


def test_boost_or_force_counts_as_high():
    needs = [
        ChargerNeed("high", PRIORITY_HIGH),
        ChargerNeed("boost", PRIORITY_NORMAL, boost=True),
    ]
    ranked = rank_chargers(needs, NOW)
    assert [r.slug for r in ranked] == ["high", "boost"]
    assert ranked[1].why == WHY_BOOST
    # Ahead of an urgent auto car.
    needs.insert(0, ChargerNeed("auto", PRIORITY_AUTO, deadline=NOW, needed_kwh=30))
    assert _order(needs) == ["high", "boost", "auto"]


def test_automation_off_is_excluded_and_last():
    needs = [
        ChargerNeed("off", PRIORITY_HIGH, included=False),
        ChargerNeed("on", PRIORITY_NORMAL),
    ]
    ranked = rank_chargers(needs, NOW)
    assert [(r.slug, r.rank, r.why) for r in ranked] == [
        ("on", 1, WHY_NORMAL),
        ("off", None, WHY_EXCLUDED),
    ]


def test_unknown_priority_falls_back_to_auto():
    needs = [
        ChargerNeed("odd", "urgent", deadline=NOW + timedelta(hours=1), needed_kwh=4),
        ChargerNeed("normal", PRIORITY_NORMAL),
    ]
    ranked = rank_chargers(needs, NOW)
    assert ranked[0].slug == "odd"
    assert ranked[0].why == WHY_DEADLINE


def test_past_deadline_counts_as_no_time_left():
    needs = [
        ChargerNeed("a", PRIORITY_AUTO, deadline=NOW + timedelta(hours=1), needed_kwh=4),
        ChargerNeed("late", PRIORITY_AUTO, deadline=NOW - timedelta(hours=1), needed_kwh=4),
    ]
    ranked = rank_chargers(needs, NOW)
    assert ranked[0].slug == "late"
    assert ranked[0].hours_left == 0.0


def test_car_settings():
    settings = CarSettings()
    assert settings.get("priority") == PRIORITY_AUTO
    assert settings.set("priority", PRIORITY_HIGH) is True
    assert settings.set("priority", PRIORITY_HIGH) is False
    assert settings.set("priority", "bogus") is False
    assert settings.set("other", PRIORITY_NORMAL) is False
    assert settings.get("priority") == PRIORITY_HIGH
    assert settings.get("other") is None


def test_offered_room():
    assert offered_room(None, 5) is None
    assert offered_room(20, 16) == 4
    assert offered_room(10, 16) == 0
    assert offered_room(10, -3) == 10


def test_gave_way():
    # Room 20, the charger ranked above took 16: 4 offered, wants 16, gets 0.
    assert gave_way(20, 4, 0, 16) is True
    # First in line: offered the whole room, the fuse itself holds it back.
    assert gave_way(10, 10, 10, 16) is False
    # Gets what it wants.
    assert gave_way(20, 10, 10, 10) is False
    # Wants nothing.
    assert gave_way(20, 0, 0, 0) is False
    assert gave_way(None, None, None, 16) is False


def _share(order, wants, readings, hard_limit_a=None):
    """The hub's loop in miniature: the room under a 25 A fuse (1 A margin)
    goes to the chargers in priority order; both charged 16 A before."""
    limit = compute_fuse_limit(
        readings, 25, 1, charger_on=True, hard_limit_a=hard_limit_a
    )
    used = 0.0
    result = {}
    for slug in order:
        limiter = FuseLimiter(LEVELS, 16)
        limiter.allowed_a = 16
        offered = offered_room(limit.limit_a, used)
        decision = limiter.update(replace(limit, limit_a=offered), 0.0, charging=True)
        allowed = min(wants[slug], decision.allowed_a)
        result[slug] = allowed
        used += allowed
    return limit, result


def _both_16(grid_a):
    return [PhaseReading(grid_current_a=grid_a, charger_current_a=32.0)]


def test_lowest_priority_is_lowered_first_then_paused():
    wants = {"high": 16, "low": 16}
    # House 5 A + 2 x 16 A: room 19 A for both, 3 A left after the first.
    limit, got = _share(["high", "low"], wants, _both_16(37.0))
    assert limit.limit_a == 19
    assert got == {"high": 16, "low": 0}
    # House 1 A: room 23 A, the low priority car goes down to 7 A.
    limit, got = _share(["high", "low"], wants, _both_16(33.0))
    assert limit.limit_a == 23
    assert got == {"high": 16, "low": 7}
    # House 3 A: room 21 A, 5 A left is below the lowest 6 A: paused.
    _, got = _share(["high", "low"], wants, _both_16(35.0))
    assert got == {"high": 16, "low": 0}
    # Less than one car's worth: the high priority car is lowered too.
    _, got = _share(["high", "low"], wants, _both_16(46.0))
    assert got == {"high": 10, "low": 0}


def test_swapped_priority_lowers_the_other_car():
    order = _order([ChargerNeed("a", PRIORITY_NORMAL), ChargerNeed("b", PRIORITY_HIGH)])
    _, got = _share(order, {"a": 16, "b": 16}, _both_16(33.0))
    assert got == {"b": 16, "a": 7}


def test_a_car_wanting_less_leaves_the_rest_to_the_next():
    _, got = _share(["high", "low"], {"high": 8, "low": 16}, _both_16(33.0))
    assert got == {"high": 8, "low": 15}


def test_hard_trip_still_stops_everyone():
    # 36 A on a 25 A fuse with a hard limit of 25 + 10 A.
    _, got = _share(["high", "low"], {"high": 16, "low": 16}, _both_16(36.0), 35)
    assert got == {"high": 0, "low": 0}
