"""EV Smart Charger's charge planner (``charge_planner.py``), tested on its
own (v0.55.0)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.charge_planner import (
    build_plan,
    energy_needed_kwh,
    hours_needed,
    pick_cheapest,
    window_hours,
)

T0 = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)


def _h(n: int) -> datetime:
    return T0 + timedelta(hours=n)


def test_window_hours_cover_partial_hours():
    assert window_hours(_h(0) + timedelta(minutes=30), _h(3)) == [_h(0), _h(1), _h(2)]
    assert window_hours(_h(3), _h(3)) == []


def test_pick_cheapest_in_time_order_ties_earlier():
    hours = [_h(i) for i in range(4)]
    prices = {_h(0): 3.0, _h(1): 1.0, _h(2): 1.0, _h(3): 2.0}
    assert pick_cheapest(hours, prices, 2) == [_h(1), _h(2)]
    assert pick_cheapest(hours, prices, 0) == []


def test_unknown_prices_last_and_latest_first():
    hours = [_h(i) for i in range(4)]
    prices = {_h(0): 5.0}
    assert pick_cheapest(hours, prices, 2) == [_h(0), _h(3)]


def test_required_hours_count_towards_the_need():
    hours = [_h(i) for i in range(4)]
    prices = {_h(0): 5.0, _h(1): 1.0, _h(2): 2.0, _h(3): 3.0}
    assert pick_cheapest(hours, prices, 2, required=[_h(0)]) == [_h(0), _h(1)]


def test_energy_and_hours_needed():
    assert energy_needed_kwh(None, 80, 60, 0.9) is None
    assert energy_needed_kwh(85, 80, 60, 0.9) == 0.0
    assert round(energy_needed_kwh(50, 80, 60, 1.0), 2) == 18.0
    assert hours_needed(None, 11) is None
    assert hours_needed(0, 11) == 0
    assert hours_needed(12, 0) is None
    assert hours_needed(22, 11) == 2
    assert hours_needed(22.1, 11) == 3


def test_build_plan_cheapest_hours_before_the_deadline():
    prices = {_h(i): p for i, p in enumerate([3.0, 1.0, 2.0, 0.5, 4.0])}
    plan = build_plan(
        window_start=_h(0), deadline=_h(4), prices=prices,
        cheapest_count=2, needed_kwh=15.0, power_kw=11.0,
    )
    assert plan.hours == [_h(i) for i in range(4)]
    assert plan.cheapest == [_h(1), _h(3)]
    assert plan.needed_hours == 2
    assert plan.planned == [_h(1), _h(3)]
    assert plan.reserve_used is False


def test_build_plan_uses_the_reserve_only_when_needed():
    prices = {_h(i): 1.0 for i in range(4)}
    plan = build_plan(
        window_start=_h(0), deadline=_h(4), prices=prices,
        cheapest_count=1, needed_kwh=30.0, power_kw=11.0,
        allowed={_h(0), _h(1)}, reserve={_h(2), _h(3)},
    )
    assert plan.needed_hours == 3
    assert plan.planned == [_h(0), _h(1), _h(2)]
    assert plan.reserve_used is True


def test_build_plan_skips_past_hours():
    prices = {_h(i): p for i, p in enumerate([0.1, 2.0, 3.0])}
    plan = build_plan(
        window_start=_h(0), deadline=_h(3), prices=prices,
        cheapest_count=1, needed_kwh=5.0, power_kw=11.0, earliest=_h(1),
    )
    assert plan.planned == [_h(1)]
