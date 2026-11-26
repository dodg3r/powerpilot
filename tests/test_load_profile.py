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
