"""The battery planner (pure)."""
from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.powerpilot.planner import (
    ACTION_CHARGE,
    ACTION_DISCHARGE,
    ACTION_IDLE,
    ACTION_SOLAR,
    BatterySpec,
    PlanHour,
    classify_actual,
    distribute_solar,
    plan_battery,
    plan_saving,
)

T0 = datetime(2026, 11, 25, 0)


def _hours(prices, load=1.0, solar=None):
    solar = solar or {}
    return [
        PlanHour(T0 + timedelta(hours=i), p, load, solar.get(i, 0.0))
        for i, p in enumerate(prices)
    ]


def test_charges_cheap_and_discharges_expensive():
    hours = _hours([0.5, 0.5, 3.0, 3.0])
    spec = BatterySpec(capacity_kwh=4, max_kw=4, min_soc=0)
    plan = plan_battery(hours, 0, spec)
    assert [p.action for p in plan[:2]].count(ACTION_CHARGE) >= 1
    assert plan[2].action == ACTION_DISCHARGE
    assert plan[3].action == ACTION_DISCHARGE
    assert plan_saving(hours, plan, spec) > 0


def test_limits_are_kept():
    hours = _hours([0.2, 0.2, 0.2, 5.0, 5.0, 5.0, 0.2, 5.0])
    spec = BatterySpec(capacity_kwh=10, max_kw=2.5, min_soc=20)
    plan = plan_battery(hours, 50, spec)
    for p in plan:
        assert p.soc_end >= 20 - 1e-6
        assert p.soc_end <= 100 + 1e-6
        assert abs(p.battery_kwh) <= 2.5 + 1e-6
    for before, after in zip(plan, plan[1:]):
        assert before.soc_end == after.soc_start


def test_flat_prices_rest():
    plan = plan_battery(_hours([1.0] * 6), 50, BatterySpec(10, 5))
    assert {p.action for p in plan} == {ACTION_IDLE}


def test_solar_surplus_charges_for_free():
    hours = _hours([1.0, 1.0, 1.0, 1.0], load=1.0, solar={1: 4.0})
    plan = plan_battery(hours, 20, BatterySpec(10, 5, min_soc=10))
    assert plan[1].action == ACTION_SOLAR
    assert plan[1].grid_kwh < 0.5  # losses on the last step
    assert plan[1].battery_kwh > 0


def test_mixed_hour_named_after_main_source():
    # Solar 4 kWh over the load, then a dear hour: the plan tops up from the
    # grid too, but the sun gives the most.
    hours = _hours([1.0, 1.0, 1.0, 2.0], load=1.0, solar={1: 4.0})
    plan = plan_battery(hours, 20, BatterySpec(10, 5, min_soc=10))
    assert plan[1].action == ACTION_SOLAR


def test_no_filling_for_after_the_list():
    # Cheap last hours: nothing is bought only to be left at the end.
    hours = _hours([2.0, 2.0, 1.0, 1.0, 1.0])
    plan = plan_battery(hours, 10, BatterySpec(10, 5, min_soc=10))
    assert all(p.action != ACTION_CHARGE for p in plan)


def test_nothing_to_plan():
    assert plan_battery([], 50, BatterySpec(10, 5)) == []
    assert plan_battery(_hours([1.0]), 50, BatterySpec(0, 5)) == []
    assert plan_battery(_hours([1.0]), 50, BatterySpec(10, 0)) == []


def test_distribute_solar():
    sunrise, sunset = T0.replace(hour=8), T0.replace(hour=16)
    starts = [T0 + timedelta(hours=i) for i in range(24)]
    solar = distribute_solar(20, sunrise, sunset, starts)
    assert abs(sum(solar.values()) - 20) < 0.01
    assert all(8 <= start.hour < 16 for start in solar)
    assert solar[T0.replace(hour=11)] > solar[T0.replace(hour=8)]
    # Only the hours left of the day get their share.
    later = distribute_solar(20, sunrise, sunset, starts[12:])
    assert sum(later.values()) < 20
    assert distribute_solar(None, sunrise, sunset, starts) == {}
    assert distribute_solar(20, None, sunset, starts) == {}


def test_classify_actual():
    assert classify_actual(None) is None
    assert classify_actual(50) == ACTION_IDLE
    assert classify_actual(2000, 2500) == ACTION_CHARGE
    assert classify_actual(2000, -300) == ACTION_SOLAR
    assert classify_actual(-1500) == ACTION_DISCHARGE
