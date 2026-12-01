"""v0.58.0: what the energy in the home battery cost, a running average
across days, values its energy in plan against outcome; hours corrected from
the statistics only when every meter has them, the battery from its level."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.battery_cost import (
    battery_from_stored,
    clean_cost,
    cost_after,
    hour_value,
    seed_from_days,
    soc_energy,
)
from custom_components.powerpilot.const import CONF_BATTERY_CAPACITY, CONF_BATTERY_MAX_POWER
from custom_components.powerpilot.house import HouseSnapshot
from custom_components.powerpilot.lts_backfill import missing_parts, with_soc_battery
from custom_components.powerpilot.savings import add_hour, clean_days, correct_stored


# ---------- the running average ----------


def test_charging_mixes_into_the_average():
    # 5 kWh at 2.0 in the battery, 5 kWh more bought for 5.0 (1.0 each).
    assert cost_after(2.0, 5.0, 5.0, 5.0) == 1.5
    # Discharging (nothing charged) keeps the average.
    assert cost_after(1.5, 10.0, 0.0, 0.0) == 1.5
    # Not known yet: the first charge sets it, else the fallback.
    assert cost_after(None, 3.0, 2.0, 3.0) == 1.5
    assert cost_after(None, 3.0, 0.0, 0.0, fallback=2.7) == 2.7
    assert cost_after(None, 3.0, 0.0, 0.0) is None
    # An empty battery takes the charge's own price.
    assert cost_after(9.0, 0.0, 4.0, 4.0) == 1.0


def test_hour_value():
    # Discharged 2 kWh of energy that cost 1.5: worth -3.0.
    assert hour_value(1.5, 1.5, 10.0, 8.0) == -3.0
    # Charged 5 kWh for 5.0 on top of 5 kWh at 2.0: about the charge's cost.
    assert hour_value(2.0, 1.5, 5.0, 10.0) == 5.0
    assert hour_value(None, 1.5, 5.0, 10.0) is None


def test_helpers():
    assert clean_cost(1.2) == 1.2
    assert clean_cost(-1) is None and clean_cost("x") is None and clean_cost(True) is None
    assert seed_from_days([{"date": "a", "carry_price": 1.4}, {"date": "b"}]) == 1.4
    assert seed_from_days([]) is None
    assert soc_energy(63, 53, 15.2) == -1.52
    assert soc_energy(None, 53, 15.2) is None
    assert soc_energy(50, 60, 0) is None
    # Round trip 0.81: 0.9 each way.
    assert round(battery_from_stored(-0.9, 0.81), 3) == -0.81
    assert round(battery_from_stored(0.9, 0.81), 3) == 1.0
    assert battery_from_stored(None, 0.9) is None


# ---------- the day ----------


def test_monday_uses_sundays_cheap_energy():
    """The case from 2026-11-30: charged Sunday night at about 1.53, used on
    Monday when prices were about 3.6. Monday's saving was 39.83 and the
    battery lost 9.56 kWh; before v0.58.0 that counted at Monday's average
    price (3.63) and left 5.08."""
    days = add_hour(
        [], "2026-11-29", -19.43, -19.43,
        stored_kwh=12.7, stored_kwh_plan=12.7, charge_kwh=12.7, charge_cost=19.43,
        price=1.53, stored_value=19.43, cost_avg=1.53,
    )
    sunday = days[0]
    assert round(sunday["actual"] + sunday["stored_value"], 2) == 0.0
    assert sunday["carry_price"] == 1.53 and sunday["cost_basis"] == 1
    days = add_hour(
        days, "2026-11-30", 39.83, 39.83,
        stored_kwh=-9.56, stored_kwh_plan=-9.56, price=3.63,
        stored_value=hour_value(1.53, 1.53, 9.56, 0.0), cost_avg=1.53,
    )
    monday = days[1]
    assert round(monday["actual"] + monday["stored_value"], 2) == round(39.83 - 9.56 * 1.53, 2)
    assert round(monday["planned"] + monday["stored_value_plan"], 2) == round(39.83 - 9.56 * 1.53, 2)
    # Kept over a restart.
    assert clean_days(days)[1]["cost_basis"] == 1


def test_plan_side_counts_the_planned_energy_at_the_average():
    # The plan wanted 4 kWh out, the battery gave 6: at 1.5 the plan's
    # stored value is 2 x 1.5 above the outcome's.
    days = add_hour(
        [], "2026-12-01", 8.0, 12.0, stored_kwh=-6.0, stored_kwh_plan=-4.0,
        price=3.0, stored_value=-9.0, cost_avg=1.5,
    )
    assert days[0]["stored_value"] == -9.0
    assert days[0]["stored_value_plan"] == -6.0


def test_a_day_begun_by_an_older_version_goes_on():
    old = add_hour([], "2026-12-01", 1.0, 1.0, stored_kwh=2.0, stored_kwh_plan=2.0,
                   charge_kwh=2.0, charge_cost=4.0, price=2.0)
    assert old[0]["stored_value"] == 4.0
    new = add_hour(old, "2026-12-01", 3.0, 3.0, stored_kwh=-1.0, stored_kwh_plan=-1.0,
                   price=3.0, stored_value=-2.0, cost_avg=2.0)
    assert new[0]["stored_value"] == 2.0
    assert new[0]["stored_value_plan"] == 2.0


def test_correct_stored_moves_only_the_outcome():
    days = add_hour([], "2026-11-30", 5.0, 0.5, stored_kwh=-0.2, stored_kwh_plan=-1.5,
                    price=4.0, stored_value=-0.3, cost_avg=1.5)
    plan_before = days[0]["stored_value_plan"]
    days = correct_stored(days, "2026-11-30", -1.32, 1.5)
    assert days[0]["stored_kwh"] == -1.52
    assert days[0]["stored_value"] == round(-0.3 - 1.32 * 1.5, 3)
    assert days[0]["stored_value_plan"] == plan_before
    # Nothing to move, no average or no such day: unchanged.
    assert correct_stored(days, "2026-11-30", 0.0, 1.5) is days
    assert correct_stored(days, "2026-11-30", 1.0, None) is days
    assert correct_stored(days, "2026-12-24", 1.0, 1.5) == days


# ---------- the planner ----------


async def test_planner_keeps_the_average_across_days(hass):
    from custom_components.powerpilot.battery_plan import BatteryPlanner

    planner = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 5})
    # The last hour of a local day and the first of the next.
    midnight = dt_util.start_of_local_day(dt_util.parse_datetime("2026-11-30T12:00:00+00:00"))
    h23 = midnight - timedelta(hours=1)
    h00 = midnight
    h01 = h00 + timedelta(hours=1)
    # Sunday 23-24: 4 kWh bought at 1.5 into an empty battery.
    charging = HouseSnapshot(grid_w=5000, solar_w=0, battery_w=4000, battery_soc=0, house_w=1000)
    planner._sample(h23, charging, h23, {h23: 1.5})
    planner._sample(h23 + timedelta(minutes=59, seconds=59), charging, h23, {h23: 1.5})
    # Monday 00-01: the battery covers the house, 2 kWh out; price 3.5.
    full = HouseSnapshot(grid_w=0, solar_w=0, battery_w=-2000, battery_soc=40, house_w=2000)
    planner._sample(h00, full, h00, {h00: 3.5})
    planner._sample(h00 + timedelta(minutes=59, seconds=59), full, h00, {h00: 3.5})
    later = HouseSnapshot(grid_w=2000, solar_w=0, battery_w=0, battery_soc=20, house_w=2000)
    planner._sample(h01, later, h01, {h01: 3.5})

    assert planner.cost_avg == 1.5
    sunday = next(d for d in planner._days if d["date"] == h23.date().isoformat())
    monday = next(d for d in planner._days if d["date"] == h00.date().isoformat())
    assert round(sunday["actual"] + sunday["stored_value"], 2) == 0.0
    # 2 kWh out of the house at 3.5 saved 7.0; the energy cost 2 x 1.5.
    assert round(monday["actual"], 2) == 7.0
    assert round(monday["stored_value"], 2) == -3.0
    assert planner._history[-1]["stored_kwh"] == -2.0
    assert planner._history[-1]["cost_avg"] == 1.5

    # Kept over a restart; without it the latest day's price seeds it.
    other = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 5})
    other.restore(None, [], None, planner._days, None, 1.5)
    assert other.cost_avg == 1.5
    other.restore(None, [], None, planner._days, None, None)
    assert other.cost_avg == 1.5


async def test_planner_corrects_a_restart_hour_from_the_level(hass):
    """The case from 2026-11-30 13-14: two restarts in the hour, 0.13 kWh
    measured while the level fell from 63 % to 53 % of 15.2 kWh."""
    from custom_components.powerpilot.battery_plan import BatteryPlanner

    planner = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 15.2, CONF_BATTERY_MAX_POWER: 10})
    h12 = dt_util.as_local(dt_util.parse_datetime("2026-11-30T12:00:00+01:00"))
    h13 = h12 + timedelta(hours=1)
    planner._cost_avg = 1.5
    planner._history = [
        {"start": h12.isoformat(), "price": 3.9, "soc": 63.0, "battery_w": 0,
         "saving_actual": 0.0, "stored_kwh": 0.0, "cost_avg": 1.5},
        {"start": h13.isoformat(), "price": 4.0, "soc": 53.0, "battery_w": -131,
         "saving_actual": 0.524, "stored_kwh": -0.2, "cost_avg": 1.5},
    ]
    planner._days = add_hour([], h13.date().isoformat(), 5.0, 0.524, stored_kwh=-0.2, stored_kwh_plan=-1.5,
                             price=4.0, stored_value=-0.3, cost_avg=1.5)
    assert round(planner.soc_stored_kwh(h13), 3) == -1.52
    battery = planner.soc_battery_kwh(h13)
    assert battery is not None and -1.52 < battery < -1.3
    # No battery statistics: the level gives the battery's energy.
    entry = planner.correct_hour(h13, 0.6, None)
    assert entry["battery_w"] == round(battery * 1000)
    assert entry["saving_actual"] > 5.0
    assert entry["stored_kwh"] == -1.52
    day = planner._days[0]
    assert day["stored_kwh"] == -1.52
    assert day["stored_value"] == round(-0.3 - 1.32 * 1.5, 3)


# ---------- the statistics ----------


def test_an_hour_waits_for_every_meter():
    configured = {"import": ["a"], "export": ["b"], "charge": ["c"], "discharge": ["d"], "solar": ["e"]}
    lts = {"solar": 0.05, "import": None, "export": None, "charge": None, "discharge": None}
    assert missing_parts(configured, lts) == ["charge", "discharge", "import", "export"]
    full = {"solar": 0.05, "import": 0.6, "export": 0.0, "charge": 0.0, "discharge": 1.4}
    assert missing_parts(configured, full) == []
    # Only configured meters count.
    assert missing_parts({"import": ["a"]}, {"import": 1.0}) == []


def test_battery_from_its_level_when_its_meters_have_nothing():
    configured = {"import": ["a"], "charge": ["c"], "discharge": ["d"]}
    lts = {"import": 0.6, "charge": None, "discharge": None}
    out = with_soc_battery(configured, lts, -1.44)
    assert out["charge"] == 0.0 and out["discharge"] == 1.44
    assert missing_parts(configured, out) == []
    # Statistics win; no level, or no battery meters: unchanged.
    assert with_soc_battery(configured, {**lts, "discharge": 1.0}, -1.44)["discharge"] == 1.0
    assert with_soc_battery(configured, lts, None) == lts
    assert with_soc_battery({"import": ["a"]}, {"import": 0.6}, -1.44) == {"import": 0.6}


async def test_hub_waits_until_every_meter_has_statistics(hass):
    from unittest.mock import patch

    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.powerpilot.const import (
        CONF_GRID_EXPORT_ENERGY,
        CONF_GRID_IMPORT_ENERGY,
        CONF_GRID_POWER,
        DOMAIN,
    )

    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.imp", "100.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.exp", "10.0", {"unit_of_measurement": "kWh"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid",
        CONF_GRID_IMPORT_ENERGY: "sensor.imp", CONF_GRID_EXPORT_ENERGY: "sensor.exp",
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    top = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    lost = top - timedelta(hours=3)
    local = dt_util.as_local(lost)

    def rows(base, add):
        return [
            {"start": (lost - timedelta(hours=1)).timestamp(), "sum": base},
            {"start": lost.timestamp(), "sum": base + add},
        ]

    async def import_only(_hass, ids, start, end):
        return {"sensor.imp": rows(100.0, 2.5)}

    async def both(_hass, ids, start, end):
        return {"sensor.imp": rows(100.0, 2.5), "sensor.exp": rows(10.0, 0.0)}

    with patch("custom_components.powerpilot.day_view.async_energy_sums", import_only):
        await hub.async_backfill()
    record = hub.day_log.days.get(local.date().isoformat(), {}).get(local.isoformat())
    assert record is None or not record.get("lts")
    # Next hour the export meter has its statistics too.
    with patch("custom_components.powerpilot.day_view.async_energy_sums", both):
        assert await hub.async_backfill() >= 1
    record = hub.day_log.days[local.date().isoformat()][local.isoformat()]
    assert record["lts"] == 1.0 and record["import_kwh"] == 2.5
