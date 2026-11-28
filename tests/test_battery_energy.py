"""Tests for the home battery energy in kWh (v0.36.0)."""
from custom_components.powerpilot.battery_energy import (
    stored_kwh,
    usable_kwh,
    with_energy,
)


def test_stored_from_level_and_size():
    assert stored_kwh(65, 10) == 6.5
    assert stored_kwh("50", "13.5") == 6.75
    assert stored_kwh(0, 10) == 0.0


def test_stored_clamps_level():
    assert stored_kwh(120, 10) == 10.0
    assert stored_kwh(-5, 10) == 0.0


def test_stored_unknown():
    assert stored_kwh(None, 10) is None
    assert stored_kwh("unavailable", 10) is None
    assert stored_kwh(50, 0) is None
    assert stored_kwh(50, None) is None
    assert stored_kwh(float("nan"), 10) is None


def test_usable_above_min_level():
    assert usable_kwh(65, 10, 10) == 5.5
    assert usable_kwh(8, 10, 10) == 0.0
    assert usable_kwh(65, 10, None) == 6.5
    assert usable_kwh(None, 10, 10) is None
    assert usable_kwh(65, 0, 10) is None


def test_with_energy_adds_kwh():
    rows = [{"start": "a", "soc": 40}, {"start": "b"}, "junk"]
    out = with_energy(rows, 10)
    assert out == [
        {"start": "a", "soc": 40, "soc_kwh": 4.0},
        {"start": "b", "soc_kwh": None},
    ]
    assert "soc_kwh" not in rows[0]
    assert with_energy(None, 10) == []
    assert with_energy([{"soc": 40}], 0) == [{"soc": 40, "soc_kwh": None}]
