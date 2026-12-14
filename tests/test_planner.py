"""The battery planner (pure)."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from custom_components.powerpilot.planner import (
    ACTION_CHARGE,
    ACTION_DISCHARGE,
    ACTION_IDLE,
    ACTION_SOLAR,
    BatterySpec,
    PlanHour,
    classify_actual,
    REASON_EMPTY,
    REASON_HOLD,
    clean_hour_plan,
    followed_plan,
    hour_start_plan,
    lasted_longer,
    with_followed,
    distribute_solar,
    plan_battery,
    plan_saving,
    shown_levels,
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


def _discharged_per_day(plan):
    days = {}
    for p in plan:
        if p.battery_kwh < 0:
            days[p.start.date()] = days.get(p.start.date(), 0.0) - p.battery_kwh
    return days


def _zigzag(n, start=T0):
    # Cheap and dear hours in turn, so an unlimited battery cycles often.
    return [
        PlanHour(start + timedelta(hours=i), 0.5 if i % 4 < 2 else 3.0, 2.0)
        for i in range(n)
    ]


def test_cycle_limit_caps_discharge_per_day():
    hours = _zigzag(48)
    free = BatterySpec(capacity_kwh=4, max_kw=4, min_soc=0)
    limited = BatterySpec(capacity_kwh=4, max_kw=4, min_soc=0, max_cycles=1)
    unlimited_days = _discharged_per_day(plan_battery(hours, 0, free))
    plan = plan_battery(hours, 0, limited)
    days = _discharged_per_day(plan)
    assert max(unlimited_days.values()) > 4.5
    assert days and all(v <= 4 + 1e-6 for v in days.values())
    # Both days still use their cycle.
    assert all(v >= 4 - 1e-6 for v in days.values())


def test_cycle_limit_counts_what_was_taken_out_today():
    hours = _zigzag(8, start=datetime(2026, 11, 25, 14))
    spec = BatterySpec(capacity_kwh=4, max_kw=4, min_soc=0, max_cycles=1)
    plan = plan_battery(hours, 100, spec, discharged_today_kwh=3)
    assert sum(-p.battery_kwh for p in plan if p.battery_kwh < 0) <= 1 + 1e-6
    assert any(p.reason == "cycle_limit" for p in plan)


def test_cycle_limit_starts_again_at_midnight():
    start = datetime(2026, 11, 25, 22)
    prices = [3.0, 3.0, 3.0, 0.5, 0.5, 0.5, 0.5]
    hours = [PlanHour(start + timedelta(hours=i), p, 2.0) for i, p in enumerate(prices)]
    spec = BatterySpec(capacity_kwh=4, max_kw=4, min_soc=0, max_cycles=1)
    plan = plan_battery(hours, 100, spec, discharged_today_kwh=4)
    assert plan[0].action == ACTION_IDLE
    assert plan[1].action == ACTION_IDLE
    assert plan[2].action == ACTION_DISCHARGE


def test_min_spread_skips_small_gains():
    hours = _hours([1.0, 1.3])
    spec = BatterySpec(capacity_kwh=4, max_kw=4, min_soc=0)
    assert plan_battery(hours, 0, spec)[0].action == ACTION_CHARGE
    picky = BatterySpec(capacity_kwh=4, max_kw=4, min_soc=0, min_spread=0.5)
    plan = plan_battery(hours, 0, picky)
    assert plan[0].action == ACTION_IDLE
    assert plan[1].action == ACTION_IDLE
    # A large enough gap still charges.
    plan = plan_battery(_hours([1.0, 3.0]), 0, picky)
    assert plan[0].action == ACTION_CHARGE


def test_min_spread_leaves_solar_alone():
    hours = _hours([0.2, 0.6], load=1.0, solar={0: 4.0})
    spec = BatterySpec(capacity_kwh=4, max_kw=4, min_soc=0, min_spread=1.0)
    plan = plan_battery(hours, 0, spec)
    assert plan[0].action == ACTION_SOLAR


def test_charge_and_discharge_have_their_own_limits():
    hours = _hours([0.5, 3.0])
    spec = BatterySpec(
        capacity_kwh=10, max_kw=5, min_soc=0, max_charge_kw=2, max_discharge_kw=1
    )
    plan = plan_battery(hours, 0, spec)
    assert plan[0].action == ACTION_CHARGE
    assert plan[0].battery_kwh <= 2 + 1e-6
    assert -plan[1].battery_kwh <= 1 + 1e-6
    assert plan[1].action == ACTION_DISCHARGE


def test_battery_does_not_cover_the_car_by_default():
    # Hour 1 is dear and only the car charges then.
    hours = [
        PlanHour(T0, 1.0, 0.0),
        PlanHour(T0 + timedelta(hours=1), 3.0, 0.0, ev_kwh=5.0),
        PlanHour(T0 + timedelta(hours=2), 1.0, 0.0),
    ]
    spec = BatterySpec(capacity_kwh=10, max_kw=5, min_soc=0)
    plan = plan_battery(hours, 100, spec)
    assert plan[1].action == ACTION_IDLE
    assert plan[1].grid_kwh == 5.0
    covered = plan_battery(hours, 100, BatterySpec(capacity_kwh=10, max_kw=5, min_soc=0, covers_ev=True))
    assert covered[1].action == ACTION_DISCHARGE
    assert covered[1].grid_kwh < 5.0


def test_the_car_takes_solar_surplus_first():
    hours = [PlanHour(T0 + timedelta(hours=12), 1.0, 1.0, solar_kwh=4.0, ev_kwh=2.0)]
    spec = BatterySpec(capacity_kwh=10, max_kw=5, min_soc=0)
    plan = plan_battery(hours, 50, spec)
    # 3 kWh surplus: 2 to the car, about 1 can charge the battery.
    assert plan[0].grid_kwh < 0.1
    assert plan[0].battery_kwh <= 1.0 + 1e-6
    assert hours[0].total_load_kwh == 3.0


def test_saving_counts_the_car_in_the_base():
    hours = [PlanHour(T0, 2.0, 1.0, ev_kwh=4.0)]
    spec = BatterySpec(capacity_kwh=10, max_kw=5, min_soc=0)
    plan = plan_battery(hours, 0, spec)
    # The battery cannot help an empty hour: no saving, even with the car.
    assert plan_saving(hours, plan, spec) == 0


def test_saves_the_battery_for_a_dearer_evening():
    """A morning peak cheaper than the evening peak: the battery waits for
    the evening (backlog check, v0.19.1)."""
    from datetime import datetime, timedelta

    from custom_components.powerpilot.planner import BatterySpec, PlanHour, plan_battery

    start = datetime(2026, 11, 27, 6)
    prices = [1.0, 2.0, 2.2, 2.0, 1.5, 1.2, 1.1, 1.1, 1.2, 1.4, 1.8, 2.5, 3.0, 3.2, 2.8, 1.6]
    hours = [PlanHour(start + timedelta(hours=i), p, 3.0) for i, p in enumerate(prices)]
    spec = BatterySpec(capacity_kwh=10, max_kw=5, min_soc=10, max_cycles=1)
    plan = plan_battery(hours, 100, spec)
    out = {i: -p.battery_kwh for i, p in enumerate(plan) if p.battery_kwh < 0}
    # The dearest hours (17-20, prices 2.5-3.2) get the battery.
    evening = sum(out.get(i, 0) for i in (11, 12, 13, 14))
    morning = sum(out.get(i, 0) for i in (1, 2, 3))
    assert evening > morning


def test_classify_actual_rest_limit_is_100_w():
    # v0.30.0: below 100 W average the battery rested, like the notifications.
    assert classify_actual(99) == ACTION_IDLE
    assert classify_actual(-99) == ACTION_IDLE
    assert classify_actual(150, 1000) == ACTION_CHARGE
    assert classify_actual(-150) == ACTION_DISCHARGE
    # Solar charging still means the grid stayed under 200 W.
    assert classify_actual(1500, 150) == ACTION_SOLAR


def test_followed_plan():
    assert followed_plan(ACTION_CHARGE, ACTION_CHARGE) is True
    assert followed_plan(ACTION_CHARGE, ACTION_SOLAR) is True
    assert followed_plan(ACTION_CHARGE, ACTION_IDLE) is False
    assert followed_plan(ACTION_CHARGE, ACTION_DISCHARGE) is False
    assert followed_plan(ACTION_SOLAR, ACTION_IDLE) is True   # less sun than forecast
    assert followed_plan(ACTION_SOLAR, ACTION_CHARGE) is True
    assert followed_plan(ACTION_SOLAR, ACTION_DISCHARGE) is False
    assert followed_plan(ACTION_DISCHARGE, ACTION_DISCHARGE) is True
    assert followed_plan(ACTION_DISCHARGE, ACTION_CHARGE) is False
    assert followed_plan(ACTION_DISCHARGE, ACTION_IDLE) is False
    assert followed_plan(ACTION_IDLE, ACTION_IDLE) is True
    assert followed_plan(ACTION_IDLE, ACTION_SOLAR) is False
    assert followed_plan(None, ACTION_IDLE) is None
    assert followed_plan(ACTION_IDLE, None) is None
    assert followed_plan("unknown", ACTION_IDLE) is None


def test_with_followed_adds_flag_without_changing_input():
    hours = [
        {"start": "a", "planned": ACTION_DISCHARGE, "actual": ACTION_CHARGE},
        {"start": "b", "planned": ACTION_IDLE, "actual": ACTION_IDLE},
        {"start": "c", "planned": None, "actual": ACTION_IDLE},
        "junk",
    ]
    out = with_followed(hours)
    assert [h["followed"] for h in out] == [False, True, None]
    assert "followed" not in hours[0]
    assert with_followed(None) == []


def test_rest_for_an_empty_battery_is_met_by_covering_the_house():
    # v0.39.0: the plan rested only because it expected the battery to be
    # empty; the battery still covered the house: not a miss.
    assert followed_plan(ACTION_IDLE, ACTION_DISCHARGE, REASON_EMPTY) is True
    assert lasted_longer(ACTION_IDLE, ACTION_DISCHARGE, REASON_EMPTY) is True
    # A rest to save the battery for dearer hours is still a miss.
    assert followed_plan(ACTION_IDLE, ACTION_DISCHARGE, REASON_HOLD) is False
    assert followed_plan(ACTION_IDLE, ACTION_DISCHARGE) is False
    assert lasted_longer(ACTION_IDLE, ACTION_IDLE, REASON_EMPTY) is False
    # Charging from the grid in such an hour is still a miss.
    assert followed_plan(ACTION_IDLE, ACTION_CHARGE, REASON_EMPTY) is False


def test_with_followed_reads_the_planned_reason():
    out = with_followed(
        [
            {"start": "a", "planned": ACTION_IDLE, "planned_reason": REASON_EMPTY,
             "actual": ACTION_DISCHARGE},
            {"start": "b", "planned": ACTION_IDLE, "actual": ACTION_DISCHARGE},
        ]
    )
    assert [h["followed"] for h in out] == [True, False]
    assert [h["lasted_longer"] for h in out] == [True, False]


def test_hour_start_plan_keeps_the_first_decision_of_the_hour():
    # v0.39.0: the case from 2026-11-28. At 18:00 the plan covers the house;
    # later in the hour it plans again, thinks the battery is empty and
    # rests. The hour is judged against the decision from 18:00.
    h18 = T0.replace(hour=18)
    kept = hour_start_plan(None, h18, ACTION_DISCHARGE, "expensive_hour", 20.0)
    assert kept == {"start": h18.isoformat(), "action": ACTION_DISCHARGE,
                    "reason": "expensive_hour", "soc": 20.0,
                    "saving": None, "battery_kwh": None,
                    "soc_start": None, "load_kwh": None, "solar_kwh": None,
                    "house_kwh": None, "sold_kwh": None}
    # What it was decided on (v0.64.0).
    based = hour_start_plan(
        None, h18, ACTION_DISCHARGE, basis={"soc_start": 42, "load_kwh": 1.23456}
    )
    assert based["soc_start"] == 42.0 and based["load_kwh"] == 1.235
    assert clean_hour_plan(based)["load_kwh"] == 1.235
    again = hour_start_plan(kept, h18, ACTION_IDLE, REASON_EMPTY, 10.0)
    assert again is kept
    assert followed_plan(again["action"], ACTION_DISCHARGE, again["reason"]) is True
    # A new hour starts a new decision.
    h19 = h18 + timedelta(hours=1)
    nxt = hour_start_plan(kept, h19, ACTION_IDLE, REASON_EMPTY, 10.0)
    assert nxt["start"] == h19.isoformat() and nxt["action"] == ACTION_IDLE
    # Without a decision nothing is kept yet; the first plan with one counts.
    assert hour_start_plan(kept, h19, None) is None
    assert hour_start_plan(None, h19, ACTION_CHARGE)["action"] == ACTION_CHARGE


def test_clean_hour_plan_after_a_restart():
    h = T0.replace(hour=18).isoformat()
    good = {"start": h, "action": ACTION_DISCHARGE, "reason": "expensive_hour", "soc": 20}
    assert clean_hour_plan(good) == {
        **good, "soc": 20.0, "saving": None, "battery_kwh": None,
        "soc_start": None, "load_kwh": None, "solar_kwh": None,
        "house_kwh": None, "sold_kwh": None,
    }
    assert clean_hour_plan({"start": h, "action": ACTION_IDLE})["reason"] is None
    assert clean_hour_plan({"start": h, "action": "fly"}) is None
    assert clean_hour_plan({"start": "nope", "action": ACTION_IDLE}) is None
    assert clean_hour_plan({"action": ACTION_IDLE}) is None
    assert clean_hour_plan(None) is None
    assert clean_hour_plan("junk") is None


def test_shown_levels_start_from_the_real_level():
    # v0.32.0: a battery below its lowest level rests at the real level in
    # the chart; the first hour that charges starts from it.
    hours = _hours([2.0, 2.0, 0.2, 5.0])
    spec = BatterySpec(capacity_kwh=10, max_kw=5, min_soc=10)
    plan = plan_battery(hours, 4, spec)
    assert plan[0].soc_start == 10  # the planner works from its lowest level
    levels = shown_levels(plan, 4)
    assert levels[0] == (4.0, 4.0)
    first_move = next(i for i, p in enumerate(plan) if p.soc_end != p.soc_start)
    assert all(levels[i] == (4.0, 4.0) for i in range(first_move))
    assert levels[first_move] == (4.0, plan[first_move].soc_end)
    for i in range(first_move + 1, len(plan)):
        assert levels[i] == (plan[i].soc_start, plan[i].soc_end)
    for before, after in zip(levels, levels[1:]):
        assert before[1] == after[0]
    assert shown_levels(plan, None) == [(p.soc_start, p.soc_end) for p in plan]


def test_sell_price_makes_storing_solar_cost_what_it_would_sell_for():
    """v0.40.0: an exported kWh earns the sell price. Solar is stored only
    when a later hour's buy price beats the sell price after losses."""
    spec = BatterySpec(10, 5, min_soc=10)

    def hours(sell, later):
        return [
            PlanHour(T0, 1.0, 1.0, 4.0, sell_price=sell),
            PlanHour(T0 + timedelta(hours=1), later, 1.0, 0.0, sell_price=sell),
        ]

    # Selling earns 1.0, the evening costs 1.05: losses eat the gap, sell.
    plan = plan_battery(hours(1.0, 1.05), 10, spec)
    assert plan[0].action == ACTION_IDLE
    assert plan[0].export_kwh == pytest.approx(3.0)
    # The evening costs 2.0: store it.
    plan = plan_battery(hours(1.0, 2.0), 10, spec)
    assert plan[0].action == ACTION_SOLAR
    # Not valued (the old behaviour): stored even for a small gap.
    plan = plan_battery(hours(0.0, 1.05), 10, spec)
    assert plan[0].action == ACTION_SOLAR


def test_plan_saving_counts_lost_sales():
    spec = BatterySpec(10, 5, min_soc=10, max_soc=20)
    hours = [
        PlanHour(T0, 1.0, 0.0, 1.0, sell_price=0.5),
        PlanHour(T0 + timedelta(hours=1), 3.0, 1.0, 0.0, sell_price=0.5),
    ]
    plan = plan_battery(hours, 10, spec)
    assert plan[0].action == ACTION_SOLAR
    saving = plan_saving(hours, plan, spec)
    without_sales = plan_saving([PlanHour(h.start, h.price, h.load_kwh, h.solar_kwh) for h in hours], plan, spec)
    # Storing the solar gave up selling about 1 kWh at 0.5.
    assert saving == pytest.approx(without_sales - 0.5, abs=0.05)


# ---------- strategies (v0.43.0) ----------

from custom_components.powerpilot.planner import (  # noqa: E402
    ACTION_SELL,
    REASON_SELL,
    STRATEGY_BALANCED,
    STRATEGY_PROFIT,
    STRATEGY_SELF_USE,
)


def _sell_hours(prices, sells, load=1.0):
    return [
        PlanHour(T0 + timedelta(hours=i), p, load, 0.0, sell_price=s)
        for i, (p, s) in enumerate(zip(prices, sells))
    ]


def test_self_use_never_sells():
    hours = _sell_hours([1.0, 1.0, 1.0], [0.2, 5.0, 0.2])
    spec = BatterySpec(capacity_kwh=10, max_kw=5, min_soc=10)
    plan = plan_battery(hours, 100, spec)
    assert all(p.battery_export_kwh == 0 for p in plan)
    assert all(p.action != ACTION_SELL for p in plan)
    assert plan == plan_battery(
        hours, 100, BatterySpec(capacity_kwh=10, max_kw=5, min_soc=10, strategy=STRATEGY_SELF_USE)
    )


def test_profit_max_sells_on_the_dear_hour():
    hours = _sell_hours([1.0, 1.0, 1.0], [0.2, 5.0, 0.2])
    spec = BatterySpec(capacity_kwh=10, max_kw=5, min_soc=10, strategy=STRATEGY_PROFIT)
    plan = plan_battery(hours, 100, spec)
    assert plan[1].action == ACTION_SELL
    assert plan[1].reason == REASON_SELL
    assert plan[1].battery_export_kwh > 3
    assert plan[1].export_kwh >= plan[1].battery_export_kwh
    assert plan_saving(hours, plan, spec) > 10


def test_balanced_keeps_the_reserve():
    hours = _sell_hours([1.0, 1.0, 1.0], [0.2, 5.0, 0.2])
    spec = BatterySpec(
        capacity_kwh=10, max_kw=10, min_soc=10, strategy=STRATEGY_BALANCED, reserve_soc=50
    )
    plan = plan_battery(hours, 100, spec)
    assert plan[1].action == ACTION_SELL
    sold_to = min(p.soc_end for p, h in zip(plan, hours) if p.battery_export_kwh > 0)
    assert sold_to >= 50 - 1e-6


def test_balanced_below_reserve_only_covers_the_house():
    # Buying dearer than selling: no reason to charge from the grid to sell.
    hours = _sell_hours([6.0, 6.0], [5.0, 5.0])
    spec = BatterySpec(
        capacity_kwh=10, max_kw=5, min_soc=10, strategy=STRATEGY_BALANCED, reserve_soc=50
    )
    plan = plan_battery(hours, 40, spec)
    assert all(p.battery_export_kwh == 0 for p in plan)


def test_wear_cost_stops_small_sales():
    # Selling at 1.05 earns less than keeping it for the 1.0 hour after
    # losses once wear is counted.
    hours = _sell_hours([1.0, 1.0], [1.05, 0.0])
    spec = BatterySpec(
        capacity_kwh=10, max_kw=5, min_soc=0, strategy=STRATEGY_PROFIT, wear_cost=0.5
    )
    plan = plan_battery(hours, 20, spec)
    assert all(p.battery_export_kwh == 0 for p in plan)


def test_sell_is_followed_by_discharging():
    assert followed_plan(ACTION_SELL, ACTION_DISCHARGE) is True
    assert followed_plan(ACTION_SELL, ACTION_IDLE) is False


# ---------- main mode and the inverter's own AI (v0.44.0) ----------

from custom_components.powerpilot.planner import (  # noqa: E402
    MAIN_MODE_AI,
    MAIN_MODE_MANUAL,
    REASON_MANUAL,
    STRATEGY_INVERTER,
    battery_mode,
    no_plan_reason,
)


def test_no_plan_reason():
    assert no_plan_reason(MAIN_MODE_AI, STRATEGY_SELF_USE) is None
    assert no_plan_reason(MAIN_MODE_AI, STRATEGY_PROFIT) is None
    # v0.69.0: the inverter's own AI shows no plan (one is made in the
    # background to learn from).
    assert no_plan_reason(MAIN_MODE_AI, STRATEGY_INVERTER) == "inverter_ai"
    assert no_plan_reason(MAIN_MODE_MANUAL, STRATEGY_PROFIT) == REASON_MANUAL
    assert no_plan_reason(MAIN_MODE_MANUAL, STRATEGY_INVERTER) == REASON_MANUAL


def test_inverter_strategy_is_always_read():
    # v0.69.0: Read (Shadow from v0.44.0).
    assert battery_mode("shadow", STRATEGY_INVERTER) == "read"
    assert battery_mode("read", STRATEGY_PROFIT) == "read"
    assert battery_mode("shadow", STRATEGY_SELF_USE) == "shadow"


def test_inverter_strategy_never_sells():
    assert not BatterySpec(capacity_kwh=10, max_kw=5, strategy=STRATEGY_INVERTER).sells


def test_battery_to_house_splits_an_hour_that_also_sells():
    """v0.91.0: a big battery that sells most of an hour still covers the
    house first; battery_to_house says how much went to the house."""
    from custom_components.powerpilot.planner import battery_to_house

    hours = _sell_hours([1.0, 1.0, 1.0], [0.2, 5.0, 0.2])
    spec = BatterySpec(capacity_kwh=20, max_kw=11, min_soc=10, strategy=STRATEGY_PROFIT)
    plan = plan_battery(hours, 100, spec)
    sell = plan[1]
    assert sell.action == ACTION_SELL
    house = battery_to_house(sell, spec.efficiency)
    assert house > 0.5
    delivered = -sell.battery_kwh * spec.efficiency ** 0.5
    assert house + sell.battery_export_kwh == pytest.approx(delivered, abs=0.01)
    # Charging or resting gives the house nothing.
    charging = replace(sell, battery_kwh=2.0, battery_export_kwh=0.0)
    assert battery_to_house(charging, spec.efficiency) == 0.0
