"""Bought and sold from the grid's energy meters (pure, v0.33.0)."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from custom_components.powerpilot.day_history import HourMeter, StatIds, stats_hours
from custom_components.powerpilot.price import price_settings

LEGACY = price_settings({"price_addition": 0.48, "price_vat": 25})
from custom_components.powerpilot.grid_energy import (
    GridMeters,
    MeterDelta,
    energy_changes,
    energy_dashboard_grid,
)
from custom_components.powerpilot.solar_surplus import GridDay

TZ = ZoneInfo("Europe/Stockholm")
TODAY = date(2026, 11, 28)
H10 = datetime(2026, 11, 28, 10, 0, tzinfo=TZ)


def test_meter_delta_counts_increases():
    meter = MeterDelta()
    assert meter.step(1000.0, TODAY) is None          # the first reading
    assert meter.step(1000.5, TODAY) == 0.5
    assert meter.step(None, TODAY) is None            # unavailable: kept
    assert abs(meter.step(1001.25, TODAY) - 0.75) < 1e-9


def test_meter_delta_reset_noise_and_jumps():
    meter = MeterDelta()
    meter.step(1000.0, TODAY)
    assert meter.step(999.99, TODAY) == 0.0           # noise: ignored
    assert meter.last == 1000.0
    assert meter.step(0.4, TODAY) == 0.4              # the meter started over
    assert meter.step(5000.0, TODAY) is None          # not believed
    assert meter.step(5001.0, TODAY) == 1.0


def test_meters_kept_over_a_restart_same_day_only():
    meters = GridMeters()
    meters.step(100.0, 50.0, TODAY)
    data = json.loads(json.dumps(meters.dump()))
    back = GridMeters()
    back.load(data, TODAY)
    # What was bought while Home Assistant was down is counted.
    assert back.step(103.0, 50.5, TODAY) == (3.0, 0.5)
    other = GridMeters()
    other.load(data, TODAY + timedelta(days=1))
    assert other.step(103.0, 50.5, TODAY + timedelta(days=1)) == (None, None)


def test_energy_changes_from_hourly_sums():
    t0 = datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc)
    rows = [
        {"start": t0.isoformat(), "sum": 10.0},
        {"start": (t0 + timedelta(hours=1)).isoformat(), "sum": 11.5},
        {"start": (t0 + timedelta(hours=2)).timestamp(), "sum": 13.0},
    ]
    out = energy_changes(rows)
    assert t0 not in out                              # no hour before it
    assert out[t0 + timedelta(hours=1)] == 1.5
    assert out[t0 + timedelta(hours=2)] == 1.5


def test_energy_dashboard_grid():
    prefs = {"energy_sources": [
        {"type": "solar", "stat_energy_from": "sensor.solar"},
        {"type": "grid",
         "flow_from": [{"stat_energy_from": "sensor.grid_in"}],
         "flow_to": [{"stat_energy_to": "sensor.grid_out"}]},
    ]}
    assert energy_dashboard_grid(prefs) == ("sensor.grid_in", "sensor.grid_out")
    assert energy_dashboard_grid(None) == (None, None)
    assert energy_dashboard_grid({"energy_sources": [{"type": "grid"}]}) == (None, None)


def test_grid_day_from_meters():
    day = GridDay()
    day.source = "meter"
    day.add_kwh(H10, 1.5, 0.25, 2.0, 0.8)
    day.add_kwh(H10 + timedelta(minutes=5), 0.5, None, 2.0, 0.8)
    d = day.as_dict()
    assert d["import_kwh"] == 2.0 and d["import_cost"] == 4.0
    assert d["export_kwh"] == 0.25 and d["export_value"] == 0.2
    assert d["source"] == "meter"
    day.add_kwh(H10 + timedelta(days=1), 0.1, 0.0, 2.0, 0.8)
    assert day.as_dict()["import_kwh"] == 0.1


def test_hour_meter_prefers_the_meters():
    meter = HourMeter()
    vals = {"import": 1000, "export": 0, "solar": None, "house": None, "battery": None}
    for s in range(0, 3600, 60):
        meter.add(H10 + timedelta(seconds=s), H10, vals, 2.0, 1.0)
        meter.add_kwh(1.5 / 60, 0.0)
    done = meter.add(H10 + timedelta(hours=1), H10 + timedelta(hours=1), vals, 2.0, 1.0)
    assert abs(done["import_kwh"] - 1.5) < 0.001       # not the power's 1.0
    assert abs(done["import_cost"] - 3.0) < 0.001
    assert done["export_kwh"] == 0.0
    # The next hour starts without meter readings.
    assert not meter.has_meter


def test_stats_hours_take_the_meters():
    start = H10
    utc = start.astimezone(timezone.utc)
    ids = StatIds(price="sensor.price", grid="sensor.grid")
    rows = {
        "sensor.price": [{"start": utc.isoformat(), "mean": 2.5}],
        "sensor.grid": [{"start": utc.isoformat(), "mean": 1000.0}],
    }
    out = stats_hours([start], rows, ids, LEGACY, {"import": {utc: 1.4}, "export": {utc: 0.2}})
    hour = out[start]
    assert hour["import_kwh"] == 1.4 and hour["export_kwh"] == 0.2
    assert hour["import_cost"] == 3.5
    # Only meters, no power: the hour still exists.
    only = stats_hours([start], {}, StatIds(), LEGACY, {"import": {utc: 0.9}})
    assert only[start]["import_kwh"] == 0.9
