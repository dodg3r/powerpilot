"""History per day (pure, v0.24.0)."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from custom_components.powerpilot.price import PriceSettings, price_settings
from custom_components.powerpilot.day_history import (
    DayLog,
    HourMeter,
    StatIds,
    add_plan,
    clean_hour,
    build_day,
    day_starts,
    stats_hours,
)

TZ = ZoneInfo("Europe/Stockholm")
H10 = datetime(2026, 11, 27, 10, 0, tzinfo=TZ)
H11 = H10 + timedelta(hours=1)


def _feed(meter, start, minutes, values, price=2.0, spot=1.0, step=60):
    done = None
    for s in range(0, minutes * 60, step):
        out = meter.add(start + timedelta(seconds=s), start, values, price, spot)
        done = done or out
    return done


def test_meter_counts_an_hour_and_closes_it():
    meter = HourMeter()
    vals = {"import": 2000, "export": 0, "solar": 0, "house": 2000, "battery": None}
    assert _feed(meter, H10, 60, vals) is None
    done = meter.add(H11, H11, vals, 3.0, 1.5)
    # 2 kW all hour (the last minute is split at the hour's end).
    assert abs(done["import_kwh"] - 2.0) < 0.01
    assert abs(done["import_cost"] - 4.0) < 0.02
    assert done["export_kwh"] == 0
    assert done["house_kwh"] == done["import_kwh"]
    assert done["battery_kwh"] is None and done["actual"] is None
    assert done["price"] == 2.0 and done["spot"] == 1.0
    assert done["seconds"] >= 3590
    assert meter.start == H11 and meter.price == 3.0


def test_meter_export_and_battery_outcome():
    meter = HourMeter()
    vals = {"import": 0, "export": 3000, "solar": 5000, "house": 1000, "battery": 1000}
    _feed(meter, H10, 60, vals)
    done = meter.add(H11, H11, vals, 2.0, 1.0)
    assert abs(done["export_kwh"] - 3.0) < 0.01
    assert abs(done["export_value"] - 3.0) < 0.02
    assert abs(done["solar_kwh"] - 5.0) < 0.01
    # Charging while selling: charged from the sun.
    assert done["actual"] == "solar"


def test_meter_gap_is_capped():
    meter = HourMeter()
    vals = {"import": 3600, "export": 0}
    meter.add(H10, H10, vals, 1.0, 0.5)
    meter.add(H10 + timedelta(minutes=30), H10, vals, 1.0, 0.5)
    done = meter.add(H11 + timedelta(minutes=1), H11, vals, 1.0, 0.5)
    # Only 120 s of the 30 min gap and 120 s of the gap to the hour's end.
    assert abs(done["import_kwh"] - 3.6 * 240 / 3600) < 0.001


def test_add_plan_keeps_the_planned_reason():
    # v0.39.0: the reason lets the day view tell a battery that lasted
    # longer than planned from one that did not follow the plan.
    record = {"planned": None, "planned_reason": None, "actual": "discharge"}
    out = add_plan(record, {"planned": "idle", "planned_reason": "battery_low"})
    assert out["planned"] == "idle" and out["planned_reason"] == "battery_low"
    assert clean_hour({"planned_reason": "battery_low"})["planned_reason"] == "battery_low"
    assert clean_hour({"planned_reason": 3})["planned_reason"] is None


def test_add_plan_takes_the_planners_view():
    record = {"planned": None, "actual": "idle", "soc": None, "saving_planned": None}
    out = add_plan(record, {"planned": "charge", "actual": "charge", "soc": 55, "saving_planned": 0.4})
    assert out["planned"] == "charge" and out["actual"] == "charge"
    assert out["soc"] == 55 and out["saving_planned"] == 0.4
    assert add_plan(record, None) is record


def test_day_log_keeps_365_days_and_survives_json():
    log = DayLog()
    for back in range(400):
        start = H10 - timedelta(days=back)
        log.add(start, {"price": 1.0, "import_kwh": 1.0, "seconds": 3600})
    log.prune(H10.date())
    assert len(log.days) == 365
    data = json.loads(json.dumps(log.dump()))
    again = DayLog.load(data, H10.date())
    assert again.days.keys() == log.days.keys()
    hours = again.hours(H10.date())
    assert list(hours) == [H10]
    assert hours[H10]["import_kwh"] == 1.0
    assert again.first_day == (H10.date() - timedelta(days=364)).isoformat()


def test_day_log_load_drops_bad_data():
    assert DayLog.load(None, H10.date()).days == {}
    assert DayLog.load({"days": {"nope": {}, "2026-11-27": {"x": 5}}}, H10.date()).days == {}
    log = DayLog.load({"days": {"2026-11-27": {H10.isoformat(): {"price": "x", "planned": 3}}}}, H10.date())
    hour = log.hours(H10.date())[H10]
    assert hour["price"] is None and hour["planned"] is None


def test_day_starts_handles_clock_changes():
    assert len(day_starts(date(2026, 11, 27), TZ)) == 24
    assert len(day_starts(date(2026, 3, 29), TZ)) == 23
    assert len(day_starts(date(2026, 10, 25), TZ)) == 25
    starts = day_starts(date(2026, 11, 27), TZ)
    assert starts[0] == datetime(2026, 11, 27, 0, 0, tzinfo=TZ)


def _utc(dt):
    return dt.astimezone(timezone.utc)


def test_stats_hours_from_means():
    ids = StatIds(price="sensor.price", house="sensor.house", grid="sensor.grid",
                  solar=["sensor.s1", "sensor.s2"], battery="sensor.bat", battery_invert=True)
    rows = {
        "sensor.price": [{"start": _utc(H10), "mean": 2.5}],
        "sensor.grid": [{"start": _utc(H10).timestamp(), "mean": -1500.0}],
        "sensor.s1": [{"start": _utc(H10), "mean": 1000.0}],
        "sensor.s2": [{"start": _utc(H10).isoformat(), "mean": 2000.0}],
        "sensor.house": [{"start": _utc(H10), "mean": 1000.0}],
        "sensor.bat": [{"start": _utc(H10), "mean": -500.0}],
    }
    hours = stats_hours([H10, H11], rows, ids, price_settings({"price_addition": 0.5, "price_vat": 25}))
    assert list(hours) == [H10]
    h = hours[H10]
    assert h["price"] == 2.5 and h["spot"] == 1.5
    assert h["import_kwh"] == 0 and h["export_kwh"] == 1.5
    assert h["export_value"] == 2.25 and h["import_cost"] == 0
    assert h["solar_kwh"] == 3.0 and h["house_kwh"] == 1.0
    # Inverted: the sensor's -500 W is +500 W charging, while selling: solar.
    assert h["battery_kwh"] == 0.5 and h["actual"] == "solar"


def test_stats_hours_with_an_export_sensor_and_price_only():
    ids = StatIds(price="sensor.price", grid="sensor.grid", grid_export="sensor.exp")
    rows = {
        "sensor.price": [{"start": _utc(H10), "mean": 2.0}, {"start": _utc(H11), "mean": 1.0}],
        "sensor.grid": [{"start": _utc(H10), "mean": 2000.0}],
        "sensor.exp": [{"start": _utc(H10), "mean": 500.0}],
    }
    hours = stats_hours([H10, H11], rows, ids, PriceSettings())
    assert hours[H10]["import_kwh"] == 1.5 and hours[H10]["import_cost"] == 3.0
    assert hours[H11]["price"] == 1.0 and hours[H11]["import_kwh"] is None


def test_build_day_prefers_a_full_log_hour():
    starts = day_starts(date(2026, 11, 27), TZ)
    log = {
        H10: {"price": 2.0, "import_kwh": 1.0, "import_cost": 2.0, "planned": "charge",
              "actual": "charge", "seconds": 3600, "solar_kwh": None},
        H11: {"price": 3.0, "import_kwh": 0.2, "planned": "idle", "seconds": 600},
    }
    stats = {
        H10: {"price": 2.1, "import_kwh": 1.1, "solar_kwh": 0.4},
        H11: {"price": 3.0, "import_kwh": 1.0, "import_cost": 3.0, "planned": None},
    }
    day = build_day(date(2026, 11, 27), starts, log, stats)
    assert len(day["hours"]) == 24
    h10 = day["hours"][10]
    assert h10["source"] == "log" and h10["import_kwh"] == 1.0
    # What the log did not measure comes from the statistics.
    assert h10["solar_kwh"] == 0.4
    h11 = day["hours"][11]
    assert h11["source"] == "stats" and h11["import_kwh"] == 1.0
    assert h11["planned"] == "idle"
    assert day["hours"][0]["price"] is None and day["hours"][0]["source"] is None
    assert day["source"] == "mixed"
    totals = day["totals"]
    assert totals["import_kwh"] == 2.0 and totals["import_cost"] == 5.0
    assert totals["price_min"] == 2.0 and totals["price_max"] == 3.0
    assert totals["price_paid"] == 2.5
    assert "seconds" not in h10


def test_build_day_empty():
    day = build_day(date(2026, 11, 27), day_starts(date(2026, 11, 27), TZ), {}, {})
    assert day["source"] is None
    assert day["totals"]["import_kwh"] is None and day["totals"]["price_avg"] is None


def test_build_day_levels():
    starts = [H10, H11, H11 + timedelta(hours=1)]
    stats = {s: {"price": p} for s, p in zip(starts, (1.0, 2.0, 3.0))}
    day = build_day(H10.date(), starts, {}, stats)
    assert [h["level"] for h in day["hours"]] == ["low", "normal", "high"]


def test_a_restart_in_the_hour_adds_up():
    log = DayLog()
    log.add(H10, {"import_kwh": 0.5, "import_cost": 1.0, "seconds": 1800, "price": 2.0, "actual": None})
    log.add(H10, {"import_kwh": 0.7, "import_cost": 1.4, "seconds": 1700, "price": 2.0, "actual": "idle"})
    hour = log.hours(H10.date())[H10]
    assert hour["import_kwh"] == 1.2 and hour["import_cost"] == 2.4
    assert hour["seconds"] == 3500 and hour["actual"] == "idle"


def test_day_log_keeps_what_the_decision_was_made_on():
    """v0.64.0: the hour-start decision's planned kWh, level and forecasts."""
    from custom_components.powerpilot.day_history import add_plan, clean_hour

    record = add_plan(
        {"price": 1.0},
        {"planned": "charge", "planned_kwh": 2.5, "plan_soc_start": 40.0,
         "plan_load_kwh": 1.1, "plan_solar_kwh": None},
    )
    kept = clean_hour(record)
    assert kept["planned_kwh"] == 2.5 and kept["plan_soc_start"] == 40.0
    assert kept["plan_load_kwh"] == 1.1 and kept["plan_solar_kwh"] is None
