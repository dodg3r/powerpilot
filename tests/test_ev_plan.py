"""Planned EV charging from a charge plan sensor (pure)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.ev_plan import (
    DEFAULT_EV_CHARGE_KW,
    add_charging,
    planned_charging,
)

TZ = timezone(timedelta(hours=1))
T0 = datetime(2026, 11, 26, 1, tzinfo=TZ)


def test_planned_hours_with_power():
    attrs = {"planned": [T0.isoformat(), (T0 + timedelta(hours=1)).isoformat()], "power_kw": 6.9}
    assert planned_charging(attrs) == {T0: 6.9, T0 + timedelta(hours=1): 6.9}


def test_power_missing_uses_the_default():
    attrs = {"planned": [T0.isoformat()], "power_kw": None}
    assert planned_charging(attrs) == {T0: DEFAULT_EV_CHARGE_KW}
    assert planned_charging({"planned": [T0.isoformat()], "power_kw": "7.4"}) == {T0: 7.4}


def test_bad_input():
    assert planned_charging(None) == {}
    assert planned_charging({}) == {}
    assert planned_charging({"planned": "x"}) == {}
    assert planned_charging({"planned": ["not a time", 3], "power_kw": 11}) == {}


def test_minutes_round_down_to_the_hour():
    attrs = {"planned": [(T0 + timedelta(minutes=15)).isoformat()], "power_kw": 11}
    assert planned_charging(attrs) == {T0: 11.0}


def test_two_chargers_add_up():
    assert add_charging({T0: 11.0}, {T0: 7.0, T0 + timedelta(hours=1): 7.0}) == {
        T0: 18.0, T0 + timedelta(hours=1): 7.0,
    }
