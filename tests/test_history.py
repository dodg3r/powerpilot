"""History kept over a restart (pure, v0.22.0)."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from custom_components.powerpilot.ev_charge import TargetLatch
from custom_components.powerpilot.history import HistoryParts, dump, load
from custom_components.powerpilot.solar_surplus import (
    BatteryDay,
    GridDay,
    HourlyLoad,
    PowerWhileRunning,
    SolarDay,
)

T0 = datetime(2026, 11, 27, 10, 0)


def _parts():
    return HistoryParts(
        hourly_load=HourlyLoad(),
        days={"solar": SolarDay(), "battery": BatteryDay(), "grid": GridDay()},
        running={"hp": PowerWhileRunning()},
        latches={"garage": TargetLatch()},
    )


def test_round_trip_same_day():
    parts = _parts()
    for i in range(3):
        parts.days["grid"].add(T0 + timedelta(seconds=60 * i), 2000, 0, 2.0, 0.5)
    for h in range(3):
        for m in range(0, 60, 1):
            parts.hourly_load.add(T0 + timedelta(hours=h, minutes=m), T0 + timedelta(hours=h), 1500, 3.0)
    parts.running["hp"].add(1800, 300)
    parts.latches["garage"].deadline = datetime(2026, 11, 28, 7, 0)
    parts.latches["garage"].target = 80.0
    data = json.loads(json.dumps(dump(parts)))   # what the storage keeps

    fresh = _parts()
    load_ = load(fresh, data, date(2026, 11, 27))
    assert round(fresh.days["grid"].self_use_kwh, 3) == round(parts.days["grid"].self_use_kwh, 3)
    assert fresh.days["solar"].day is None                     # never counted: stays fresh
    assert load_.profile.hours[11] is not None
    assert load_.profile.hours[11] == parts.hourly_load.profile.hours[11]
    assert load_._hour == parts.hourly_load._hour and load_._seconds > 0
    assert fresh.running["hp"].seen and fresh.running["hp"].kw == 1.8
    assert fresh.latches["garage"].target == 80.0


def test_counters_start_over_on_a_new_day():
    parts = _parts()
    parts.days["grid"].add(T0, 2000, 0, 2.0, 0.5)
    parts.days["grid"].add(T0 + timedelta(seconds=60), 2000, 0, 2.0, 0.5)
    data = dump(parts)
    fresh = _parts()
    load(fresh, data, date(2026, 11, 28))
    assert fresh.days["grid"].day is None and fresh.days["grid"].self_use_kwh == 0.0


def test_broken_data_is_a_fresh_start():
    fresh = _parts()
    learner = load(fresh, {"days": {"grid": {"day": "2026-11-27", "self_use_kwh": "x"}},
                           "hourly_load": "nonsense", "running": {"hp": {"kw": -1, "seen": True}}},
                   date(2026, 11, 27))
    assert fresh.days["grid"].day is None
    assert learner.profile.measured_hours == 0
    assert not fresh.running["hp"].seen
    assert load(_parts(), None, date(2026, 11, 27)).profile.measured_hours == 0


def test_notices_round_trip():
    """v0.27.0: the latest notices are kept over a restart."""
    from custom_components.powerpilot.notices import Notice, RecentNotices

    parts = _parts()
    parts.notices = RecentNotices()
    parts.notices.add(T0, Notice("battery_plan", "Battery: rest", "Text"), True)
    data = json.loads(json.dumps(dump(parts)))
    fresh = _parts()
    fresh.notices = RecentNotices()
    load(fresh, data, T0.date())
    assert fresh.notices.items == parts.notices.items
    # Stored before v0.27.0: no notices, nothing breaks.
    data.pop("notices")
    other = _parts()
    other.notices = RecentNotices()
    load(other, data, T0.date())
    assert other.notices.items == []


def test_cars_last_level_is_kept_over_a_new_day():
    """v0.122.0."""
    from custom_components.powerpilot.car_memory import CarMemory, ChargeCounter
    from custom_components.powerpilot.car_full import ForceTarget, FullWatch
    from custom_components.powerpilot.cars import CarAutoSelect, GuestPick

    def parts():
        out = _parts()
        out.cars, out.chargers = {"volvo": CarMemory()}, {"garage": ChargeCounter()}
        out.car_select = CarAutoSelect()
        out.full, out.force = {"garage": FullWatch()}, {"garage": ForceTarget()}
        out.guests = {"garage": GuestPick()}
        return out

    old = parts()
    old.cars["volvo"].note(40, 90, T0)
    old.cars["volvo"].charge(3)
    old.chargers["garage"].step(T0, "volvo", None, "sensor.ev_energy", 100.0)
    old.car_select.arrivals({"Volvo": True})
    old.latches["garage"].update(datetime(2026, 11, 28, 7, 0), 80.0, 81, estimated=True)
    old.full["garage"].update(0, "charging", 7000.0)
    old.full["garage"].full = True
    old.force["garage"].update(True, 80.0, 81.0)
    old.guests["garage"].before, old.guests["garage"].plugged = "Volvo", True
    fresh = parts()
    load(fresh, json.loads(json.dumps(dump(old))), date(2026, 11, 28))
    assert fresh.cars == old.cars
    assert fresh.chargers["garage"].car == "volvo" and fresh.chargers["garage"].meter_kwh == 100
    assert fresh.car_select.matched == {"Volvo": True}
    assert fresh.latches["garage"].estimated
    assert fresh.full["garage"].full and fresh.full["garage"].charged
    assert fresh.force["garage"].target == 80 and fresh.guests["garage"].before == "Volvo"
    # A file from before has none of it.
    load(parts(), {}, date(2026, 11, 28))
