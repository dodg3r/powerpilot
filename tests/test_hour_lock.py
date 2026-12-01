"""v0.56.0: the hour now is planned only for the minutes left of it, and
its first decision is locked for the rest of the hour (``hour_lock.py``)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import CONF_BATTERY_CAPACITY, CONF_BATTERY_MAX_POWER
from custom_components.powerpilot.hour_lock import (
    HourLock,
    current_lock,
    direction,
    keep_locked,
    needs_held_plan,
)
from custom_components.powerpilot.house import HouseSnapshot
from custom_components.powerpilot.planner import (
    BatterySpec,
    PlanHour,
    plan_battery,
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
