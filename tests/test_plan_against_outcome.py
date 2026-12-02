"""v0.49.0: the hour 23-24 keeps its price at midnight, plan against outcome
compares with the plan each hour began with and values the energy left in
the battery, and notices reach the logbook."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import CONF_BATTERY_CAPACITY, CONF_BATTERY_MAX_POWER
from custom_components.powerpilot.house import HouseSnapshot
from custom_components.powerpilot.planner import clean_hour_plan, hour_start_plan
from custom_components.powerpilot.savings import (
    add_hour,
    carry_price,
    charge_split,
    clean_days,
)


def test_charge_split_grid_and_solar():
    # 3 kWh into the battery, 2 of them bought: 2 x 2.0 + 1 x 0.8.
    assert charge_split(3.0, 2.0, 2.0, 0.8) == (3.0, 4.8)
    # Exporting while charging: all from solar.
    assert charge_split(1.0, -0.5, 2.0, 0.8) == (1.0, 0.8)
    # Discharging or no price: nothing charged.
    assert charge_split(-1.0, 1.0, 2.0, 0.8) == (0.0, 0.0)
    assert charge_split(1.0, 1.0, None, 0.8) == (0.0, 0.0)


def test_charging_for_tomorrow_does_not_make_the_day_dear():
    # Sunday 22-24: 2 x 5 kWh bought at 2.2 into the battery (9 kWh stored
    # after losses). Bare outcome -22.0; the stored 9 kWh count at 2.2.
    days = []
    for _ in range(2):
        days = add_hour(
            days, "2026-11-29", -11.0, -11.0,
            stored_kwh=4.5, stored_kwh_plan=4.5, charge_kwh=5.0, charge_cost=11.0, price=2.2,
        )
    day = days[0]
    assert day["actual"] == -22.0
    assert day["carry_price"] == 2.2
    assert day["stored_value"] == 19.8
    # What is left is the charging loss.
    assert round(day["actual"] + day["stored_value"], 2) == -2.2
    assert day["stored_value_plan"] == 19.8


def test_a_day_that_empties_the_battery_pays_for_it():
    # No charging: the day's average price values the 6 kWh taken out.
    days = add_hour([], "2026-11-30", 5.0, 6.0, stored_kwh=-3.0, stored_kwh_plan=-2.0, price=2.5)
    days = add_hour(days, "2026-11-30", 5.0, 6.0, stored_kwh=-3.0, stored_kwh_plan=-2.0, price=2.7)
    day = days[0]
    assert day["carry_price"] == 2.6
    assert day["stored_value"] == round(-6.0 * 2.6, 3)
    assert day["stored_value_plan"] == round(-4.0 * 2.6, 3)


def test_hour_without_plan_follows_the_outcome_and_old_calls_still_work():
    days = add_hour([], "2026-11-30", None, 1.0, stored_kwh=2.0, stored_kwh_plan=None, price=2.0)
    assert days[0]["stored_kwh_plan"] == 2.0
    # Called as before v0.49.0: no carry fields.
    plain = add_hour([], "2026-11-30", 1.0, 0.5)
    assert "stored_value" not in plain[0]
    assert carry_price(plain[0]) is None


def test_clean_days_keeps_the_carry():
    days = add_hour([], "2026-11-30", 1.0, 1.0, stored_kwh=1.0, stored_kwh_plan=1.0,
                    charge_kwh=1.0, charge_cost=2.0, price=2.0)
    cleaned = clean_days(days)
    assert cleaned[0]["stored_value"] == days[0]["stored_value"]
    assert cleaned[0]["charge_cost"] == 2.0
    assert "stored_value" not in clean_days([{"date": "2026-11-01", "planned": 1}])[0]


def test_hour_start_plan_keeps_its_saving():
    start = dt_util.parse_datetime("2026-11-29T22:00:00+01:00")
    kept = hour_start_plan(None, start, "charge", "cheap_hour", 60.0, -4.4, 2.0)
    assert kept["saving"] == -4.4 and kept["battery_kwh"] == 2.0
    # Planned again mid-hour (rest): the first plan stays.
    assert hour_start_plan(kept, start, "idle", "hold", 40.0, 0.0, 0.0) is kept
    assert clean_hour_plan(kept)["saving"] == -4.4
    assert clean_hour_plan({**kept, "saving": "x"})["saving"] is None


async def test_hour_23_keeps_its_price_and_its_start_plan(hass):
    """The case from 2026-11-29: at midnight the price read only holds the
    new day, and the plan had changed to rest while the battery charged."""
    from custom_components.powerpilot.battery_plan import BatteryPlanner

    planner = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 5})
    h23 = dt_util.as_local(dt_util.parse_datetime("2026-11-29T23:00:00+01:00"))
    h00 = h23 + timedelta(hours=1)
    planner._sell = {h23: 1.0}
    charging = HouseSnapshot(grid_w=3000, solar_w=0, battery_w=2000, battery_soc=40, house_w=1000)
    planner._sample(h23 + timedelta(minutes=1), charging, h23, {h23: 2.2})
    planner._sample(h23 + timedelta(minutes=50), charging, h23, {h23: 2.2})
    planner._hour_plan = hour_start_plan(
        None, h23, "charge", "cheap_hour", 60.0, -4.4, 2.0,
        basis={"soc_start": 40.0, "load_kwh": 1.1, "solar_kwh": 0.0},
    )
    planner._planned_saving = 0.0  # the last plan in the hour said rest

    # Midnight: only Monday's prices.
    planner._sell = {h00: 0.9}
    full = HouseSnapshot(grid_w=1000, solar_w=0, battery_w=0, battery_soc=60, house_w=1000)
    planner._sample(h00 + timedelta(seconds=5), full, h00, {h00: 2.0})

    last = planner._history[-1]
    assert last["start"] == h23.isoformat()
    assert last["price"] == 2.2
    assert last["saving_planned"] == -4.4
    assert last["saving_actual"] == -4.4
    # What the decision planned and was made on (v0.64.0, for the day log).
    assert last["planned_kwh"] == 2.0 and last["plan_soc_start"] == 40.0
    assert last["plan_load_kwh"] == 1.1 and last["plan_solar_kwh"] == 0.0
    day = next(d for d in planner._days if d["date"] == "2026-11-29")
    assert day["planned"] == -4.4
    assert day["actual"] == -4.4
    assert day["stored_kwh"] == 2.0
    assert day["carry_price"] == 2.2
    # The charge for tomorrow nets out on both sides.
    assert round(day["actual"] + day["stored_value"], 2) == 0.0
    assert round(day["planned"] + day["stored_value_plan"], 2) == 0.0


def test_logbook_name_is_a_constant():
    from custom_components.powerpilot import hub

    assert hub.LOGBOOK_NAME == "PowerPilot"
    assert not hasattr(hub.PowerPilotHub, "name")
