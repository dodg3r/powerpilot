"""The rest of EV Smart Charger's charging logic, v0.48.0 (pure)."""
from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.powerpilot.ev_charge import (
    REASON_BOOST,
    EvCharger,
    EvSettings,
    in_boost_window,
    plan_ev,
)
from custom_components.powerpilot.solar_charge import (
    PENDING_DECREASE,
    PENDING_SPIKE,
    SolarCharge,
)

LEVELS = [6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 20, 24, 32]
A = 3 * 230
NOW = datetime(2026, 11, 27, 20, 10)
HOUR = NOW.replace(minute=0)
CHARGER = EvCharger(phases=3, min_a=6, max_a=32, capacity_kwh=60.0, efficiency=1.0)


def _prices():
    return {HOUR + timedelta(hours=n): 1.0 for n in range(11)}


def _charging(amps: int, at: float = 0.0) -> SolarCharge:
    """Solar charging at ``amps`` with no settle window left."""
    solar = SolarCharge()
    solar.amps = amps
    return solar


# Settings.

def test_stop_and_force_turn_each_other_off():
    s = EvSettings(mode="control")
    assert s.set("force", True) and s.force
    assert s.set("stop", True) and s.stop and not s.force
    assert s.set("force", True) and s.force and not s.stop
    # Turning one off leaves the other alone.
    assert s.set("force", False) and not s.force and not s.stop


def test_new_settings_are_clamped():
    s = EvSettings()
    assert s.solar_max_amps == 16 and s.solar_drop_delay == 30
    assert s.spike_delay == 10 and s.import_threshold == 50
    s.set("solar_max_amps", 99)
    s.set("solar_drop_delay", 1)
    s.set("spike_delay", -5)
    assert (s.solar_max_amps, s.solar_drop_delay, s.spike_delay) == (32, 5, 0)
    assert not s.set("boost_start", "25:99")
    assert s.set("boost_start", "23:00") and s.boost_start == "23:00"
    assert s.set("boost_schedule", 1) and s.boost_schedule is True


# Boost schedule.

def test_boost_window_same_day_and_past_midnight():
    day = datetime(2026, 11, 27)
    assert in_boost_window(day.replace(hour=12), "10:00", "14:00") == day.replace(hour=10)
    assert in_boost_window(day.replace(hour=14), "10:00", "14:00") is None
    assert in_boost_window(day.replace(hour=23), "22:00", "06:00") == day.replace(hour=22)
    early = day.replace(hour=5, minute=59)
    assert in_boost_window(early, "22:00", "06:00") == day.replace(hour=22) - timedelta(days=1)
    assert in_boost_window(day.replace(hour=6), "22:00", "06:00") is None
    assert in_boost_window(day.replace(hour=12), "10:00", "10:00") is None


def test_scheduled_boost_charges_like_boost():
    s = EvSettings(mode="shadow", boost_amps=10, boost_target=80)
    plan = plan_ev(s, CHARGER, NOW, HOUR, _prices(), 20.0, scheduled_boost=True)
    assert plan.reason == REASON_BOOST and plan.want_a == 10
    assert plan_ev(s, CHARGER, NOW, HOUR, _prices(), 20.0).reason != REASON_BOOST


# Solar ceiling and drop delay.

def test_solar_max_amps_caps_solar_charging():
    solar = _charging(10)
    d = solar.update(30 * A, LEVELS, 3, 0.0, max_a=16)
    assert d.target_a == 16
    # A lower ceiling is followed at once.
    solar = _charging(16)
    d = solar.update(30 * A, LEVELS, 3, 0.0, max_a=12)
    assert d.amps == 12


def test_drop_delay_is_a_setting():
    solar = _charging(10)
    assert solar.update(0, LEVELS, 3, 0.0, drop_delay_s=90).pending == "stop"
    assert solar.update(0, LEVELS, 3, 60.0, drop_delay_s=90).amps == 10
    assert solar.update(0, LEVELS, 3, 90.0, drop_delay_s=90).amps == 0


# Spike fast path.

def test_spike_lowers_in_one_step():
    solar = _charging(16)
    spare = 10 * A  # what spare_power reads while importing
    d = solar.update(spare, LEVELS, 3, 0.0, grid_w=2000, solar_w=5000)
    assert d.pending == PENDING_SPIKE and d.pending_s == 10
    d = solar.update(spare, LEVELS, 3, 10.0, grid_w=2000, solar_w=5000)
    # The dead band at the lowest level (6 - 5.5 A) lets 345 W through:
    # 16 - (2000 - 345 + 100) / 690 = 13.46 -> 13 A in one step.
    assert d.amps == 13


def test_spike_below_lowest_level_stops():
    solar = _charging(8)
    solar.update(0, LEVELS, 3, 0.0, grid_w=3000, solar_w=4000)
    d = solar.update(0, LEVELS, 3, 10.0, grid_w=3000, solar_w=4000)
    assert d.amps == 0


def test_spike_leaves_a_cloud_to_the_drop_delay():
    solar = _charging(16)
    solar.update(0, LEVELS, 3, 0.0, grid_w=2000, solar_w=5000)
    d = solar.update(0, LEVELS, 3, 10.0, grid_w=2000, solar_w=3000)
    assert d.amps == 16 and d.pending != PENDING_SPIKE


def test_spike_waits_its_interval_and_can_be_turned_off():
    solar = _charging(16)
    solar.update(10 * A, LEVELS, 3, 0.0, grid_w=2000, solar_w=5000)
    assert solar.update(10 * A, LEVELS, 3, 10.0, grid_w=2000, solar_w=5000).amps == 13
    # Still importing: the next step waits for the settle and the 30 s.
    solar.update(10 * A, LEVELS, 3, 20.0, grid_w=1500, solar_w=5000)
    assert solar.update(10 * A, LEVELS, 3, 30.0, grid_w=1500, solar_w=5000).amps == 13
    off = _charging(16)
    d = off.update(10 * A, LEVELS, 3, 0.0, grid_w=2000, solar_w=5000, spike_delay_s=0)
    assert d.pending == PENDING_DECREASE


def test_import_below_threshold_is_not_a_spike():
    solar = _charging(16)
    d = solar.update(16 * A, LEVELS, 3, 0.0, grid_w=40, solar_w=5000)
    assert d.pending != PENDING_SPIKE
    d = solar.update(16 * A, LEVELS, 3, 0.0, grid_w=400, solar_w=5000, import_threshold_w=500)
    assert d.pending != PENDING_SPIKE
