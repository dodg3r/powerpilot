"""Energy flow split (pure, v0.46.0)."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from custom_components.powerpilot.day_history import HourMeter, build_day, day_starts
from custom_components.powerpilot.energy_flow import (
    FLOW_KEYS,
    FlowMeter,
    day_flows,
    hour_flows,
    split,
)

TZ = ZoneInfo("Europe/Stockholm")
H10 = datetime(2026, 11, 27, 10, 0, tzinfo=TZ)


def _close(a, b, tol=1e-6):
    return abs(a - b) < tol


def test_split_house_takes_solar_then_battery_then_grid():
    # Solar 1, battery 2, house 5: bought 2.
    out = split(solar=1, charge=0, discharge=2, imported=2, exported=0)
    assert out["solar_load"] == 1
    assert out["battery_load"] == 2
    assert out["grid_load"] == 2
    assert sum(out.values()) == 5


def test_split_solar_surplus_charges_then_sells():
    # Solar 6, house 1, battery charges 3, sold 2.
    out = split(solar=6, charge=3, discharge=0, imported=0, exported=2)
    assert out["solar_load"] == 1
    assert out["solar_battery"] == 3
    assert out["solar_grid"] == 2
    assert out["grid_battery"] == 0


def test_split_grid_charging_and_battery_selling():
    out = split(solar=0, charge=4, discharge=0, imported=5, exported=0)
    assert out["grid_load"] == 1 and out["grid_battery"] == 4
    out = split(solar=0, charge=0, discharge=5, imported=0, exported=3)
    assert out["battery_load"] == 2 and out["battery_grid"] == 3


def test_split_without_solar_or_battery_is_all_grid():
    out = split(0, 0, 0, 3, 0)
    assert out["grid_load"] == 3
    assert all(out[k] == 0 for k in FLOW_KEYS if k != "grid_load")


def test_split_never_negative_on_bad_readings():
    # Sold more than there is: the house use is 0, nothing goes negative.
    out = split(solar=1, charge=0, discharge=0, imported=0, exported=3)
    assert all(v >= 0 for v in out.values())
    assert out["solar_grid"] == 1


def test_flow_meter_splits_per_bucket_not_per_hour():
    meter = FlowMeter()
    # 5 minutes solar 6 kW selling 5 kW, then 5 minutes buying 5 kW.
    start = datetime(2026, 11, 27, 9, 0, tzinfo=TZ)
    meter.count(start, 300, {"solar": 6000, "battery": 0, "import": 0, "export": 5000})
    meter.count(start + timedelta(minutes=5), 300,
                {"solar": 0, "battery": 0, "import": 1000, "export": 0})
    total = meter.total()
    # Per bucket: sold solar 5 kW for 5 min, house 1 kW all 10 min.
    assert _close(total["solar_grid"], 5 * 300 / 3600)
    assert _close(total["solar_load"], 1 * 300 / 3600)
    assert _close(total["grid_load"], 1 * 300 / 3600)


def test_flow_meter_splits_a_reading_across_a_bucket_edge():
    meter = FlowMeter()
    at = datetime(2026, 11, 27, 9, 4, tzinfo=TZ)
    meter.count(at, 120, {"solar": 0, "battery": -2000, "import": 0, "export": 0})
    assert _close(meter.total()["battery_load"], 2 * 120 / 3600)


def test_flow_meter_needs_the_grid():
    meter = FlowMeter()
    meter.count(H10, 60, {"solar": 1000, "battery": None, "import": None, "export": None})
    assert meter.total() is None


def test_hour_meter_keeps_the_flows():
    meter = HourMeter()
    vals = {"import": 1000, "export": 0, "solar": 500, "house": 1500, "battery": 0}
    for s in range(0, 3600, 60):
        meter.add(H10 + timedelta(seconds=s), H10, vals, 2.0, 1.0)
    done = meter.add(H10 + timedelta(hours=1), H10 + timedelta(hours=1), vals, 2.0, 1.0)
    assert abs(done["flow_grid_load"] - 1.0) < 0.01
    assert abs(done["flow_solar_load"] - 0.5) < 0.01
    flows, kind = hour_flows(done)
    assert kind == "5min" and abs(flows["solar_load"] - 0.5) < 0.01


def test_hour_without_own_flows_is_split_on_its_amounts():
    flows, kind = hour_flows(
        {"import_kwh": 2.0, "export_kwh": 0.0, "solar_kwh": 1.0, "battery_kwh": -0.5}
    )
    assert kind == "hour"
    assert flows["solar_load"] == 1.0 and flows["battery_load"] == 0.5
    assert flows["grid_load"] == 2.0
    assert hour_flows({"solar_kwh": 1.0}) == (None, None)


def test_day_flows_sum_and_say_the_data():
    a = {f"flow_{k}": 0.0 for k in FLOW_KEYS} | {"flow_grid_load": 1.0}
    b = {"import_kwh": 2.0, "export_kwh": 0.0}
    out = day_flows([a, b])
    assert out["flows"]["grid_load"] == 3.0
    assert out["data"] == "mixed"
    assert day_flows([a])["data"] == "5min"
    assert day_flows([{"price": 1.0}]) is None


def test_build_day_has_the_flows():
    day = H10.date()
    starts = day_starts(day, TZ)
    log = {starts[10]: {"price": 1.0, "import_kwh": 1.5, "export_kwh": 0.0, "seconds": 3600}}
    out = build_day(day, starts, log, {})
    assert out["flows"]["flows"]["grid_load"] == 1.5
    assert out["flows"]["data"] == "hour"
