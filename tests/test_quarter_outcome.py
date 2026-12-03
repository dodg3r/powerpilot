"""What the battery did per quarter of an hour (v0.71.0)."""
from datetime import datetime, timedelta, timezone

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.day_history import add_plan, clean_hour
from custom_components.powerpilot.house import HouseSnapshot
from custom_components.powerpilot.inverter_learning import HourFacts, lesson, quarter_costs
from custom_components.powerpilot.planner import BatterySpec
from custom_components.powerpilot.quarter_outcome import (
    QuarterMeter,
    also_moved,
    history_fields,
    learning_parts,
    quarter_actions,
    quarter_charge,
    quarter_saving,
    totals,
)
from custom_components.powerpilot.savings import actual_saving

H17 = datetime(2026, 12, 3, 16, 0, tzinfo=timezone.utc)

DISCHARGE = {"solar": 0.0, "charge": 0.0, "discharge": 2400.0, "import": 0.0, "export": 0.0}
CHARGE = {"solar": 0.0, "charge": 6000.0, "discharge": 0.0, "import": 8400.0, "export": 0.0}


def _short_charge_hour() -> QuarterMeter:
    """The case from 2026-12-03: the battery covered the house all hour but
    charged 17:35-17:45 (local)."""
    meter = QuarterMeter(H17)
    for minute in range(1, 61):
        parts = CHARGE if 35 <= minute - 1 < 45 else DISCHARGE
        meter.add_power(H17 + timedelta(minutes=minute), 60.0, parts, soc=50.0 + minute / 10)
    return meter


def test_a_short_charge_shows_in_its_quarter():
    meter = _short_charge_hour()
    assert meter.full()
    quarters = meter.kwh()
    actions = quarter_actions(quarters)
    assert actions == ["discharge", "discharge", "charge", "discharge"]
    charged, discharged = totals(quarters)
    assert charged == 1.0  # 10 minutes at 6 kW
    assert discharged == 2.0  # 50 minutes at 2.4 kW
    also = also_moved("discharge", actions, quarters)
    assert also == {"action": "charge", "kwh": 1.0, "quarters": [2]}
    fields = history_fields("discharge", quarters, meter.soc)
    assert fields["actual_q"] == actions and fields["also"] == also
    assert fields["soc_q"][0] == 51.5 and fields["soc_q"][3] == 56.0


def test_the_meters_win_per_quarter():
    meter = QuarterMeter(H17)
    for minute in range(1, 61):
        meter.add_power(H17 + timedelta(minutes=minute), 60.0, DISCHARGE)
    # The charge meter saw 0.8 kWh in the third quarter; the power said 0.
    meter.add_kwh(H17 + timedelta(minutes=40), {"charge": 0.8})
    quarters = meter.kwh()
    assert [q["charge"] for q in quarters] == [0.0, 0.0, 0.8, 0.0]
    # 0.8 in, 0.6 out and nothing bought: charged from solar's side.
    assert quarter_actions(quarters) == ["discharge", "discharge", "solar", "discharge"]


def test_no_also_without_the_other_way():
    quarters = _short_charge_hour().kwh()
    assert also_moved("discharge", ["discharge"] * 4, quarters) is None
    assert also_moved(None, ["charge"] * 4, quarters) is None
    up = also_moved("charge", ["charge", "discharge", "charge", "charge"], quarters)
    assert up["action"] == "discharge" and up["quarters"] == [1]


def test_saving_and_charge_cost_per_quarter():
    quarters = _short_charge_hour().kwh()
    # The charge quarter is cheap, the others dear.
    prices = [(3.0, 1.0), (3.0, 1.0), (1.0, 0.5), (3.0, 1.0)]
    saved = quarter_saving(quarters, prices)
    # Each discharging quarter (0.6 kWh) saves 0.6 * 3.0; the third quarter
    # discharged 0.2 kWh, charged 1.0 and bought 1.4 at 1.0.
    expected = 3 * 0.6 * 3.0 + actual_saving(1.0, 1.4, 0.8, 0.5)
    assert abs(saved - expected) < 0.01
    kwh, cost = quarter_charge(quarters, prices)
    assert abs(kwh - 1.0) < 1e-6 and abs(cost - 1.0) < 1e-6
    # A quarter or a price missing: None (the hour's net is used then).
    assert quarter_saving([None] + quarters[1:], prices) is None
    assert quarter_charge(quarters, [(None, None)] + prices[1:]) is None


def test_learning_costs_the_ai_on_its_own_quarters():
    quarters = _short_charge_hour().kwh()
    prices = [(3.0, 1.0), (3.0, 1.0), (1.0, 0.5), (3.0, 1.0)]
    parts = learning_parts(quarters, prices)
    assert len(parts) == 4 and abs(parts[2][2] - 1.4) < 1e-6
    ai, pp = quarter_costs(parts, "discharge", -2.0, 1.0, False)
    # The AI bought 1.4 kWh in the cheap quarter; PowerPilot's 2 kWh
    # discharge spread by need (0.5 of 0.6 each) leaves 0.1 per quarter.
    assert abs(ai - 1.4) < 1e-6
    assert abs(pp - (0.1 * 3 + 0.1 * 3 + 0.1 * 1 + 0.1 * 3)) < 1e-6
    spec = BatterySpec(capacity_kwh=10, max_kw=6, efficiency=1.0)
    facts = HourFacts(
        start=H17, price=2.5, sell=0.9, house_kwh=2.4, solar_kwh=0.0, soc_start=50.0,
        soc_end=40.0, grid_kwh=1.4, battery_kwh=-1.0, action="discharge", parts=parts,
    )
    out = lesson(facts, spec, 2.0)
    assert out["ai_cost"] == 1.4


def test_the_day_log_keeps_the_quarters():
    record = add_plan({"actual": "discharge"}, {
        "actual": "discharge", "actual_q": ["discharge", "discharge", "charge", "discharge"],
        "charged_kwh": 1.0, "discharged_kwh": 2.0,
        "also": {"action": "charge", "kwh": 1.0, "quarters": [2]},
    })
    cleaned = clean_hour(record)
    assert cleaned["actual_q"][2] == "charge"
    assert cleaned["also"] == {"action": "charge", "kwh": 1.0, "quarters": [2]}
    assert cleaned["charged_kwh"] == 1.0
    assert clean_hour({"also": "x", "actual_q": 3})["also"] is None


async def test_the_planner_keeps_a_short_charge(hass):
    from custom_components.powerpilot.battery_plan import BatteryPlanner
    from custom_components.powerpilot.const import CONF_BATTERY_CAPACITY, CONF_BATTERY_MAX_POWER

    planner = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 6})
    h17 = dt_util.as_local(H17)
    h18 = h17 + timedelta(hours=1)
    cover = HouseSnapshot(grid_w=0, solar_w=0, battery_w=-2400, battery_soc=50, house_w=2400)
    charge = HouseSnapshot(grid_w=8400, solar_w=0, battery_w=6000, battery_soc=55, house_w=2400)
    planner._quarters = {h17 + timedelta(minutes=15 * k): p for k, p in enumerate((3.0, 3.0, 1.0, 3.0))}
    for minute in range(0, 60):
        snap = charge if 35 <= minute < 45 else cover
        planner._sample(h17 + timedelta(minutes=minute, seconds=59), snap, h17, {h17: 2.5})
    planner._sample(h18 + timedelta(seconds=5), cover, h18, {h18: 2.5})
    last = planner._history[-1]
    assert last["actual"] == "discharge"
    assert last["actual_q"] == ["discharge", "discharge", "charge", "discharge"]
    assert last["also"]["action"] == "charge"
    assert abs(last["charged_kwh"] - 1.0) < 0.05
    day = next(d for d in planner._days if d["date"] == h17.date().isoformat())
    # The charge counted at its own quarter's price (1.0), not the hour's.
    assert abs(day["charge_cost"] - 1.0) < 0.05
