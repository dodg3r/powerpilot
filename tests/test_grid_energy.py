"""Bought and sold from the grid's energy meters (pure, v0.33.0)."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from custom_components.powerpilot.day_history import HourMeter, StatIds, stats_hours
from custom_components.powerpilot.price import price_settings

LEGACY = price_settings({"price_addition": 0.48, "price_vat": 25})
from custom_components.powerpilot.grid_energy import (
    DayEnergy,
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


def test_meter_swap_is_a_new_starting_point():
    """v0.83.0: a meter of another entity (picked in Configure) never counts
    its reading's difference from the old meter as energy."""
    meter = MeterDelta()
    meter.step(12.0, TODAY, "sensor.old")
    meter.step(12.5, TODAY, "sensor.old")
    assert meter.step(39190.0, TODAY, "sensor.new") is None   # bigger meter
    assert meter.step(39190.5, TODAY, "sensor.new") == 0.5
    assert meter.step(150.0, TODAY, "sensor.small") is None   # smaller meter
    assert meter.step(151.0, TODAY, "sensor.small") == 1.0
    # The entity is kept over a restart.
    back = MeterDelta()
    back.load(json.loads(json.dumps(meter.dump())), TODAY)
    assert back.step(39200.0, TODAY, "sensor.new") is None
    grid = GridMeters()
    grid.step(100.0, 50.0, TODAY, "sensor.imp", "sensor.exp")
    assert grid.step(180.0, 50.5, TODAY, "sensor.imp2", "sensor.exp") == (None, 0.5)


def test_day_energy_ignores_a_meter_swap():
    day = DayEnergy()
    assert day.step(12.0, TODAY, "sensor.old") == 0.0
    assert day.step(14.5, TODAY, "sensor.old") == 2.5
    assert day.step(39190.0, TODAY, "sensor.new") == 2.5    # was 39178
    assert day.step(39191.0, TODAY, "sensor.new") == 3.5
    data = json.loads(json.dumps(day.dump()))
    back = DayEnergy()
    back.load(data, TODAY)
    assert back.step(39191.5, TODAY, "sensor.new") == 4.0
    # A new day starts from 0; a daily meter's reset counts what it shows.
    tomorrow = TODAY + timedelta(days=1)
    assert back.step(39191.5, tomorrow, "sensor.new") == 0.0
    assert back.step(39192.0, tomorrow, "sensor.new") == 0.5
    other = DayEnergy()
    other.load(data, tomorrow)
    assert other.step(39192.0, tomorrow, "sensor.new") == 0.0
    assert other.step(None, tomorrow, "sensor.new") == 0.0


def test_day_energy_from_the_old_midnight_reading():
    """The sensor's state from before v0.83.0 (a reading at midnight): a
    believable gain is kept, a meter swap's jump starts today over."""
    old = DayEnergy()
    old.load({"date": TODAY.isoformat(), "baseline_kwh": 1000.0}, TODAY)
    assert old.step(1003.0, TODAY, "sensor.m") == 3.0
    assert old.step(1004.0, TODAY, "sensor.m") == 4.0
    swapped = DayEnergy()
    swapped.load({"date": TODAY.isoformat(), "baseline_kwh": 12.0}, TODAY)
    assert swapped.step(39190.0, TODAY, "sensor.new") == 0.0
    assert swapped.step(39190.25, TODAY, "sensor.new") == 0.25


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


def test_no_more_than_a_house_can_use_counts():
    """v0.126.0: a power sensor without a unit, picked as a meter, moves up
    and down all day; its changes are no energy."""
    meter = MeterDelta()
    total, now = 0.0, H10
    for i in range(1000):
        value = 25.0 if i % 2 else 900.0
        total += meter.step(value, TODAY, "sensor.x", now) or 0.0
        now += timedelta(seconds=5)
    assert total == 0.0
    # A meter flapping between 0 and its value.
    meter = MeterDelta()
    total = 0.0
    for i in range(100):
        total += meter.step(0.0 if i % 2 else 150.0, TODAY, "sensor.x", now) or 0.0
        now += timedelta(seconds=30)
    assert total == 0.0


def test_a_real_meter_catches_up_after_a_gap():
    meter = MeterDelta()
    meter.step(100.0, TODAY, "sensor.x", H10)
    # Standing still, then an hour at once: the time since it last moved.
    assert meter.step(100.0, TODAY, "sensor.x", H10 + timedelta(minutes=59)) == 0.0
    assert meter.step(140.0, TODAY, "sensor.x", H10 + timedelta(hours=1)) == 40.0
    # The time is kept over a restart; an older file has none.
    back = MeterDelta()
    back.load(json.loads(json.dumps(meter.dump())), TODAY)
    assert back.at == H10 + timedelta(hours=1)
    assert back.step(180.0, TODAY, "sensor.x", H10 + timedelta(hours=1, minutes=1)) is None
    old = MeterDelta()
    old.load({"last": 140.0, "day": TODAY.isoformat()}, TODAY)
    assert old.step(190.0, TODAY, "sensor.x", H10) == 50.0
    # A daily meter that starts over.
    assert old.step(0.3, TODAY, "sensor.x", H10 + timedelta(minutes=5)) == 0.3
