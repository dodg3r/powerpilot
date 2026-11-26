"""House use per clock hour (pure)."""
from __future__ import annotations

import pytest

from custom_components.powerpilot.const import entity_list
from custom_components.powerpilot.load_profile import LoadProfile


def test_unmeasured_hours_use_the_shared_average():
    profile = LoadProfile(average_kw=1.0)
    assert profile.estimate(7) == 1.0
    assert profile.measured_hours == 0


def test_first_measurement_replaces_the_start_value():
    profile = LoadProfile(average_kw=1.0)
    profile.add(18, 3.0)
    assert profile.estimate(18) == 3.0
    # The shared average only moves by the smallest weight.
    assert profile.average_kw == pytest.approx(1.4)
    assert profile.estimate(3) == pytest.approx(1.4)


def test_later_measurements_weigh_less_down_to_the_floor():
    profile = LoadProfile(average_kw=1.0, min_weight=0.2)
    profile.add(8, 2.0)
    profile.add(8, 4.0)          # weight 1/2
    assert profile.estimate(8) == pytest.approx(3.0)
    profile.add(8, 6.0)          # weight 1/3
    assert profile.estimate(8) == pytest.approx(4.0)
    for _ in range(10):
        profile.add(8, 4.0)
    before = profile.estimate(8)
    profile.add(8, 9.0)          # weight is now the floor
    assert profile.estimate(8) == pytest.approx(before + 0.2 * (9.0 - before))


def test_hours_keep_their_own_shape():
    profile = LoadProfile(average_kw=1.0)
    for _ in range(3):
        profile.add(3, 0.4)
        profile.add(18, 3.5)
    assert profile.estimate(3) == pytest.approx(0.4)
    assert profile.estimate(18) == pytest.approx(3.5)
    assert profile.measured_hours == 2


def test_bad_input_is_ignored():
    profile = LoadProfile(average_kw=1.0)
    profile.add(24, 2.0)
    profile.add(-1, 2.0)
    profile.add(5, -1.0)
    assert profile.measured_hours == 0
    assert profile.average_kw == 1.0
    assert profile.estimate(99) == 1.0


def test_round_trip():
    profile = LoadProfile(average_kw=1.0)
    profile.add(6, 2.25)
    profile.add(6, 1.75)
    copy = LoadProfile.from_dict(profile.as_dict(), default_kw=1.0)
    assert copy.estimate(6) == pytest.approx(2.0)
    assert copy.counts[6] == 2
    assert copy.average_kw == pytest.approx(profile.average_kw, abs=1e-3)


def test_from_dict_falls_back_on_bad_data():
    assert LoadProfile.from_dict(None, default_kw=1.2).average_kw == 1.2
    copy = LoadProfile.from_dict(
        {"average_kw": "x", "hours": [1.5] + [None] * 23, "counts": "x"}, default_kw=1.0
    )
    assert copy.average_kw == 1.0
    assert copy.estimate(0) == 1.5
    assert copy.counts[0] == 1
    short = LoadProfile.from_dict({"hours": [2.0, 3.0]}, default_kw=1.0)
    assert short.measured_hours == 0


def test_entity_list():
    assert entity_list(None) == []
    assert entity_list("") == []
    assert entity_list("sensor.a") == ["sensor.a"]
    assert entity_list(["sensor.a", "", None, "sensor.b"]) == ["sensor.a", "sensor.b"]


def _cold_snap_profile():
    """Learnt at 5 °C (1 kW every hour), then hours that use 0.2 kW more per
    degree colder."""
    profile = LoadProfile(average_kw=1.0)
    for hour in range(24):
        profile.add(hour, 1.0, 5.0)
    for day in range(3):
        for hour in range(24):
            temp = 5.0 - 2 * ((hour + day) % 6)       # 5 ... -5 °C
            profile.add(hour, 1.0 + 0.2 * (5.0 - temp), temp)
    return profile


def test_slope_is_learnt_from_colder_hours():
    profile = _cold_snap_profile()
    assert profile.slope_kw_per_c == pytest.approx(0.2, abs=0.05)
    hour = 3
    base = profile.estimate(hour)
    learnt = profile.temps[hour]
    # 10 degrees colder than the hour was learnt at: about 2 kW more.
    assert profile.estimate(hour, learnt - 10) == pytest.approx(base + 10 * profile.slope_kw_per_c)
    # Never below zero when it is much warmer.
    assert profile.estimate(hour, 60) == 0.0
    # Without a temperature: the plain estimate.
    assert profile.estimate(hour, None) == base


def test_no_slope_without_enough_varied_hours():
    profile = LoadProfile(average_kw=1.0)
    for hour in range(24):
        profile.add(hour, 1.0, 5.0)
        profile.add(hour, 1.5, 5.0)      # warmer or colder: no difference seen
    assert profile.slope_kw_per_c == 0.0
    assert profile.estimate(4, -20) == profile.estimate(4)
    # Hours without a temperature leave the fit alone.
    plain = LoadProfile(average_kw=1.0)
    plain.add(2, 2.0)
    assert plain.temps[2] is None and plain.temp_hours == 0


def test_slope_ignores_more_use_when_warmer():
    profile = LoadProfile(average_kw=1.0)
    for hour in range(24):
        profile.add(hour, 1.0, 0.0)
    for day in range(3):
        for hour in range(24):
            temp = 2.0 * ((hour + day) % 6)
            profile.add(hour, 1.0 + 0.3 * temp, temp)   # cooling, not heating
    assert profile.slope_kw_per_c == 0.0


def test_temperature_fit_is_kept():
    profile = _cold_snap_profile()
    again = LoadProfile.from_dict(profile.as_dict(), 1.0)
    assert again.slope_kw_per_c == pytest.approx(profile.slope_kw_per_c, abs=0.01)
    assert again.temps[5] == pytest.approx(profile.temps[5], abs=0.01)
    assert again.average_temp == pytest.approx(profile.average_temp, abs=0.01)
    # A profile kept before v0.14.0 has no temperatures.
    old = LoadProfile.from_dict({"average_kw": 2.0, "hours": [1.0] * 24, "counts": [3] * 24}, 1.0)
    assert old.temps == [None] * 24 and old.slope_kw_per_c == 0.0
