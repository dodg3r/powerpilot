"""v0.56.0: the hour now is planned only for the minutes left of it, and
its first decision is locked for the rest of the hour (``hour_lock.py``)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import CONF_BATTERY_CAPACITY, CONF_BATTERY_MAX_POWER
from custom_components.powerpilot.hour_lock import (
    HourLock,
    as_locked,
    current_lock,
    direction,
    fits_no_step,
    keep_locked,
    needs_held_plan,
)
from custom_components.powerpilot.house import HouseSnapshot
from custom_components.powerpilot.planner import (
    BatterySpec,
    PlanHour,
    PlannedHour,
    plan_battery,
    quarter_windows,
    remaining_hour,
)

T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
SPEC = BatterySpec(capacity_kwh=10.0, max_kw=5.0, min_soc=10.0)


def _hours(prices, load=1.0):
    return [PlanHour(start=T0 + timedelta(hours=i), price=p, load_kwh=load) for i, p in enumerate(prices)]


def test_remaining_hour_scales_energy_not_price():
    hour = PlanHour(start=T0, price=2.0, load_kwh=4.0, solar_kwh=2.0, ev_kwh=1.0, sell_price=1.0)
    part = remaining_hour(hour, 0.25)
    assert (part.load_kwh, part.solar_kwh, part.ev_kwh) == (1.0, 0.5, 0.25)
    assert (part.price, part.sell_price) == (2.0, 1.0)
    assert remaining_hour(hour, 2.0).load_kwh == 4.0


def test_first_fraction_limits_what_the_battery_moves_in_the_hour_now():
    hours = _hours([5.0, 1.0, 1.0], load=4.0)
    full = plan_battery(hours, 80.0, SPEC)
    assert full[0].battery_kwh <= -3.5
    # A quarter of the hour left: at most a quarter of 5 kW.
    part = plan_battery([remaining_hour(hours[0], 0.25)] + hours[1:], 80.0, SPEC, first_fraction=0.25)
    assert -1.25 - 1e-9 <= part[0].battery_kwh < 0


def test_first_action_holds_the_direction_or_rests():
    hours = _hours([2.0, 2.1])
    fresh = plan_battery(hours, 20.0, SPEC)
    assert fresh[0].action == "idle" and fresh[1].action == "discharge"
    held = plan_battery(hours, 20.0, SPEC, first_action="discharge")
    assert held[0].action == "discharge"
    rest = plan_battery(_hours([5.0, 1.0]), 80.0, SPEC, first_action="idle")
    assert rest[0].battery_kwh == 0
    # Charging a full battery is not possible: it rests.
    full = plan_battery(_hours([0.5, 3.0]), 100.0, SPEC, first_action="charge")
    assert full[0].battery_kwh == 0


def test_lock_rules():
    lock = HourLock(T0, "discharge", "expensive_hour", 2.0, ("shadow",))
    assert current_lock(lock, T0, 2.0, ("shadow",)) is lock
    assert current_lock(lock, T0 + timedelta(hours=1), 2.0, ("shadow",)) is None
    assert current_lock(lock, T0, 2.5, ("shadow",)) is None       # price changed
    assert current_lock(lock, T0, 2.0, ("read",)) is None         # setting changed
    assert direction("sell") == direction("discharge") == -1
    assert direction("solar") == direction("charge") == 1
    assert not needs_held_plan(lock, "sell", "sell_hour")         # same direction
    assert needs_held_plan(lock, "idle", "hold")
    assert not needs_held_plan(lock, "idle", "battery_low")      # empty: accept
    assert keep_locked(lock, "discharge", 0.4)
    assert not keep_locked(lock, "discharge", 1.0)                # saves clearly more
    assert not keep_locked(lock, "idle", 0.1)                     # not possible


async def _planner(hass):
    from custom_components.powerpilot.battery_plan import BatteryPlanner

    planner = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 5})
    planner.set_mode("shadow")
    planner.load.average_kw = 1.0
    return planner


async def test_the_hour_keeps_its_decision_on_a_near_tie(hass):
    """The case from 2026-12-01: discharge at 08:00, rest at 08:15 on a
    near tie, then a "not following the plan" notice."""
    planner = await _planner(hass)
    h8 = dt_util.as_local(dt_util.parse_datetime("2026-12-01T08:00:00+01:00"))
    house = HouseSnapshot(grid_w=0, solar_w=0, battery_w=-1000, battery_soc=20, house_w=1000)
    prices = {h8: 2.0, h8 + timedelta(hours=1): 1.9}
    planner._plan(h8 + timedelta(seconds=5), house, prices, h8)
    assert planner.snapshot.action == "discharge"
    # 15 minutes on, the next hour looks a little dearer: a fresh plan would
    # rest now, but it saves far less than 1 kr.
    prices = {h8: 2.0, h8 + timedelta(hours=1): 2.05}
    planner._plan(h8 + timedelta(minutes=15), house, prices, h8)
    assert planner.snapshot.action == "discharge"
    # Much dearer later: switching saves clearly more, the lock gives way.
    prices = {h8: 2.0, h8 + timedelta(hours=1): 9.0}
    planner._plan(h8 + timedelta(minutes=20), house, prices, h8)
    assert planner.snapshot.action == "charge"


async def test_price_or_setting_change_breaks_the_lock(hass):
    planner = await _planner(hass)
    h8 = dt_util.as_local(dt_util.parse_datetime("2026-12-01T08:00:00+01:00"))
    house = HouseSnapshot(grid_w=0, solar_w=0, battery_w=-1000, battery_soc=20, house_w=1000)
    planner._plan(h8, house, {h8: 2.0, h8 + timedelta(hours=1): 1.9}, h8)
    assert planner.snapshot.action == "discharge"
    # The hour's own price changed: the fresh plan wins.
    planner._plan(h8 + timedelta(minutes=10), house, {h8: 1.99, h8 + timedelta(hours=1): 2.05}, h8)
    assert planner.snapshot.action == "idle"
    # Locked to rest now; a changed setting lets a new plan through.
    planner._plan(h8 + timedelta(minutes=15), house, {h8: 1.99, h8 + timedelta(hours=1): 1.9}, h8)
    assert planner.snapshot.action == "idle"
    planner.set_setting("battery_min_soc", 5.0)
    planner._plan(h8 + timedelta(minutes=20), house, {h8: 1.99, h8 + timedelta(hours=1): 1.9}, h8)
    assert planner.snapshot.action == "discharge"


def test_cover_first_hour_takes_only_what_the_house_needs():
    """v0.57.0: a quarter of an hour left, the house uses 0.3 kWh then. The
    held plan gives exactly that, not a whole level step (0.25 kWh steps of
    a 10 kWh battery would round to 0.5)."""
    from custom_components.powerpilot.hour_lock import cover_first_hour

    hours = _hours([3.0, 1.0, 1.0], load=1.2)
    planned = [remaining_hour(hours[0], 0.25)] + hours[1:]
    plan, saving = cover_first_hour(planned, 50.0, SPEC, first_fraction=0.25)
    assert len(plan) == 3
    first = plan[0]
    eta_out = 0.9 ** 0.5
    assert first.action == "discharge"
    assert abs(-first.battery_kwh - 0.3 / eta_out) < 1e-3
    assert first.grid_kwh == 0.0
    assert saving is not None and saving > 0


def test_cover_first_hour_respects_power_level_and_empty():
    from custom_components.powerpilot.hour_lock import cover_first_hour

    hours = _hours([3.0, 1.0], load=40.0)
    plan, _saving = cover_first_hour(hours, 50.0, SPEC, first_fraction=0.5)
    # 5 kW for half an hour.
    assert abs(plan[0].battery_kwh + 2.5) < 1e-3
    plan, _saving = cover_first_hour(hours, 12.0, SPEC)
    # Only down to the 10 % minimum.
    assert abs(plan[0].battery_kwh + 0.2) < 1e-3
    assert cover_first_hour(hours, 10.0, SPEC) == ([], None)
    assert cover_first_hour(_hours([3.0], load=0.0), 50.0, SPEC) == ([], None)


def test_a_step_rounding_is_no_gain_for_breaking_the_lock():
    """The 10:45 case: a fresh plan that rests the last quarter and keeps
    the energy for a later, dearer hour must not look 1 kr better only
    because the held plan wasted a level step."""
    from custom_components.powerpilot.hour_lock import cover_first_hour
    from custom_components.powerpilot.planner import plan_saving

    spec = BatterySpec(capacity_kwh=25.0, max_kw=5.0, min_soc=10.0, max_cycles=1.0)
    hours = _hours([2.0, 1.0, 2.05, 1.0], load=1.2)
    planned = [remaining_hour(hours[0], 0.25)] + hours[1:]
    fresh = plan_battery(planned, 40.0, spec, first_fraction=0.25)
    held_old = plan_battery(planned, 40.0, spec, first_fraction=0.25, first_action="discharge")
    held_new, held_saving = cover_first_hour(planned, 40.0, spec, first_fraction=0.25)
    fresh_saving = plan_saving(planned, fresh, spec)
    old_gain = fresh_saving - plan_saving(planned, held_old, spec)
    new_gain = fresh_saving - held_saving
    assert new_gain < old_gain
    assert new_gain < 1.0


def test_full_and_empty_break_the_lock_only_at_the_real_level():
    """v0.67.0: 98 % rounds to the top step and reads "battery full"; that
    breaks neither a discharge nor a charge lock."""
    charge = HourLock(T0, "charge", "cheap_hour", 1.0, ())
    discharge = HourLock(T0, "discharge", "expensive_hour", 3.0, ())
    assert needs_held_plan(charge, "idle", "battery_full", 98.0, SPEC)
    assert not needs_held_plan(charge, "idle", "battery_full", 99.8, SPEC)
    assert needs_held_plan(discharge, "idle", "battery_full", 98.0, SPEC)
    assert needs_held_plan(discharge, "idle", "battery_full", 100.0, SPEC)  # full: may still discharge
    assert needs_held_plan(discharge, "idle", "battery_low", 13.0, SPEC)
    assert not needs_held_plan(discharge, "idle", "battery_low", 10.2, SPEC)
    assert needs_held_plan(charge, "idle", "battery_low", 10.0, SPEC)       # empty: may still charge


def test_a_charge_with_no_step_left_in_the_hour_stands():
    lock = HourLock(T0, "charge", "cheap_hour", 1.0, ())
    rest = PlannedHour(start=T0, action="idle", reason="hold", soc_start=50, soc_end=50,
                       grid_kwh=0.1, battery_kwh=0.0, quarter_kwh=(0, 0, 0, 0))
    assert fits_no_step(lock, [rest], 50.0, SPEC)
    assert not fits_no_step(lock, [rest], 99.9, SPEC)                       # really full
    assert not fits_no_step(HourLock(T0, "discharge", None, 1.0, ()), [rest], 50.0, SPEC)
    kept = as_locked(rest, lock)
    assert (kept.action, kept.reason, kept.quarter_kwh) == ("charge", "cheap_hour", ())


def test_quarter_windows():
    q = (0.0, 0.0, 0.0, 1.5)
    assert quarter_windows(T0, q) == [(T0 + timedelta(minutes=45), T0 + timedelta(hours=1))]
    assert quarter_windows(T0, (1.5, 0.0, 1.5, 1.5)) == [
        (T0, T0 + timedelta(minutes=15)), (T0 + timedelta(minutes=30), T0 + timedelta(hours=1)),
    ]
    assert quarter_windows(T0, (1.5, 1.5, 1.5, 1.5)) == []                 # the whole hour
    assert quarter_windows(T0, (1.5, 0.0, 1.5, 1.5), 2) == []              # the rest of it
    assert quarter_windows(T0, ()) == []


async def test_the_last_minutes_of_a_charging_hour_keep_charging(hass):
    """The case from 2026-12-02 22:59 and 23:57: the minutes left can not
    fit a level step, the plan said rest between two charging hours."""
    planner = await _planner(hass)
    h22 = dt_util.as_local(dt_util.parse_datetime("2026-12-02T22:00:00+01:00"))
    prices = {h22: 0.9, h22 + timedelta(hours=1): 1.0, h22 + timedelta(hours=2): 5.0}
    house = HouseSnapshot(grid_w=6000, solar_w=0, battery_w=5000, battery_soc=20, house_w=1000)
    planner._plan(h22 + timedelta(seconds=5), house, prices, h22)
    assert planner.snapshot.action == "charge"
    house = HouseSnapshot(grid_w=6000, solar_w=0, battery_w=5000, battery_soc=60, house_w=1000)
    planner._plan(h22 + timedelta(minutes=59, seconds=50), house, prices, h22)
    assert planner.snapshot.action == "charge"


async def test_a_rounded_full_battery_keeps_its_discharge(hass):
    """The case from 2026-12-03 06:52: 98 % rounded to the top step of a
    plan with a cycle limit and read "battery full" in a discharging hour."""
    planner = await _planner(hass)
    planner.set_setting("battery_max_cycles", 2.0)
    h6 = dt_util.as_local(dt_util.parse_datetime("2026-12-03T06:00:00+01:00"))
    prices = {h6: 5.0, h6 + timedelta(hours=1): 5.0, h6 + timedelta(hours=2): 1.0}
    house = HouseSnapshot(grid_w=0, solar_w=0, battery_w=-1000, battery_soc=100, house_w=1000)
    planner._plan(h6 + timedelta(seconds=5), house, prices, h6)
    assert planner.snapshot.action == "discharge"
    house = HouseSnapshot(grid_w=0, solar_w=0, battery_w=-1000, battery_soc=98, house_w=1000)
    planner._plan(h6 + timedelta(minutes=56), house, prices, h6)
    assert planner.snapshot.action == "discharge"
