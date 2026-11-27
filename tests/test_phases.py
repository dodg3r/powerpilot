"""Per-phase values from a sensor's attributes (v0.29.0)."""
from __future__ import annotations

import pytest

from custom_components.powerpilot.phases import currents_from_powers, phase_attributes


def test_ocpp_style_attributes():
    attrs = {"unit_of_measurement": "kW", "L1": 3.6, "L2": "3.7", "L3": 3.8}
    assert phase_attributes(attrs, 11.1) == [3.6, 3.7, 3.8]


def test_other_names_and_missing_phases():
    assert phase_attributes({"phase_1": 10, "phase_2": 9}) == [10.0, 9.0, None]
    assert phase_attributes({"L1-N": 230.1, "L2-N": 231, "L3-N": 229}) == [230.1, 231.0, 229.0]
    assert phase_attributes({"unit_of_measurement": "W"}) is None
    assert phase_attributes(None) is None
    assert phase_attributes({"L1": "unknown", "L2": "nan"}) is None


def test_stale_attributes_when_the_state_is_zero():
    """Chargers leave the phases at their last value when they stop."""
    assert phase_attributes({"L1": 16, "L2": 16, "L3": 16}, 0.05, zero_below=0.1) == [0.0, 0.0, 0.0]
    assert phase_attributes({"L1": 16, "L2": 16, "L3": 16}, 0.0) == [0.0, 0.0, 0.0]


def test_phases_in_w_beside_a_state_in_kw():
    values = phase_attributes({"L1": 3680, "L2": 3680, "L3": 3680}, 11.04)
    assert values == pytest.approx([3.68, 3.68, 3.68])


def test_currents_from_powers():
    assert currents_from_powers([3680, 2300, 0]) == [16.0, 10.0, 0.0]
    assert currents_from_powers([3680, None, 0]) is None
    assert currents_from_powers(None) is None
