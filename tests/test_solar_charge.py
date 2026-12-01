"""Charging on solar surplus like EV Smart Charger (pure, v0.18.0)."""
from __future__ import annotations

from custom_components.powerpilot.solar_charge import (
    PENDING_BLOCKED,
    PENDING_DEADBAND,
    PENDING_DECREASE,
    PENDING_INCREASE,
    PENDING_SPIKE,
    PENDING_START,
    PENDING_STOP,
    SolarCharge,
    battery_first_active,
    spare_power,
)

LEVELS = [6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
TUYA = [6, 8, 10, 13, 16]
A = 3 * 230  # watts per amp on three phases


def test_spare_power():
    # Selling 3 kW, the car takes 2 kW: 5 kW for the car.
    assert spare_power(-3000, 2000).watts == 5000
    # Buying: negative.
    assert spare_power(500, 0).watts == -500
    # The battery charging counts for the car (car first) …
    assert spare_power(0, 0, 3500).watts == 3500
    # … unless the battery comes first below its level.
    spare = spare_power(0, 0, 3500, battery_soc=78, first_soc=90)
    assert spare.watts == 0 and spare.reserved_w == 3500 and spare.battery_first
    assert spare_power(0, 0, 3500, battery_soc=95, first_soc=90).watts == 3500
    # A discharging battery is not solar.
    assert spare_power(0, 4000, -2000).watts == 2000
    assert spare_power(None, 0).watts is None


def test_battery_first():
    assert not battery_first_active(50, 0)
    assert battery_first_active(None, 100)
    assert not battery_first_active(None, 90)
    assert battery_first_active(89, 90)


def test_start_waits_60_s_then_starts_at_the_surplus():
    solar = SolarCharge()
    d = solar.update(10.4 * A, LEVELS, 3, 0.0)
    assert d.amps == 0 and d.pending == PENDING_START and d.pending_s == 60
    assert solar.update(10.4 * A, LEVELS, 3, 59.0).amps == 0
    assert solar.update(10.4 * A, LEVELS, 3, 60.0).amps == 10


def test_raise_one_level_per_minute():
    solar = SolarCharge()
    solar.amps = 6
    assert solar.update(13.5 * A, TUYA, 3, 0.0).pending == PENDING_INCREASE
    assert solar.update(13.5 * A, TUYA, 3, 60.0).amps == 8
    assert solar.update(13.5 * A, TUYA, 3, 61.0).amps == 8
    assert solar.update(13.5 * A, TUYA, 3, 121.0).amps == 10


def test_dead_band():
    solar = SolarCharge()
    # Off in the dead band: start at the lowest after 120 s.
    d = solar.update(6.0 * A, LEVELS, 3, 0.0)
    assert d.amps == 0 and d.pending == PENDING_DEADBAND
    assert solar.update(6.0 * A, LEVELS, 3, 119.0).amps == 0
    assert solar.update(6.0 * A, LEVELS, 3, 120.0).amps == 6
    # At the floor: keep.
    assert solar.update(5.6 * A, LEVELS, 3, 200.0).amps == 6
    # Above the floor: one level down after 30 s.
    solar.amps = 10
    assert solar.update(6.0 * A, LEVELS, 3, 300.0).pending == PENDING_DECREASE
    assert solar.update(6.0 * A, LEVELS, 3, 330.0).amps == 9


def test_stop_after_30_s_then_restart_block():
    solar = SolarCharge()
    solar.amps = 8
    d = solar.update(2.0 * A, LEVELS, 3, 0.0)
    assert d.amps == 8 and d.pending == PENDING_STOP
    # A short dip is forgotten.
    assert solar.update(9.0 * A, LEVELS, 3, 10.0).amps == 8
    solar.update(2.0 * A, LEVELS, 3, 20.0)
    assert solar.update(2.0 * A, LEVELS, 3, 50.0).amps == 0
    # No start for 120 s after the stop.
    assert solar.update(12 * A, LEVELS, 3, 60.0).pending == PENDING_BLOCKED
    solar.update(12 * A, LEVELS, 3, 170.0)
    assert solar.update(12 * A, LEVELS, 3, 230.0).amps == 12


def test_offset_moves_both_thresholds():
    solar = SolarCharge()
    d = solar.update(5.0 * A, LEVELS, 3, 0.0, offset_a=-2)
    assert (d.start_a, d.stop_a) == (4.5, 3.5)
    assert d.pending == PENDING_START and d.target_a == 6
    assert solar.update(5.0 * A, LEVELS, 3, 60.0, offset_a=-2).amps == 6
    # Clamped to -4 … +4.
    assert SolarCharge.thresholds(9) == (10.5, 9.5)


def test_no_grid_reading_no_solar():
    solar = SolarCharge()
    solar.amps = 10
    assert solar.update(None, LEVELS, 3, 0.0).amps == 0


# Solar ceiling, drop delay and the spike fast path (v0.48.0).

LEVELS_32 = [6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 20, 24, 32]


def _charging(amps: int) -> SolarCharge:
    """Solar charging at ``amps`` with no settle window left."""
    solar = SolarCharge()
    solar.amps = amps
    return solar


# Solar ceiling and drop delay.

def test_solar_max_amps_caps_solar_charging():
    solar = _charging(10)
    d = solar.update(30 * A, LEVELS_32, 3, 0.0, max_a=16)
    assert d.target_a == 16
    # A lower ceiling is followed at once.
    solar = _charging(16)
    d = solar.update(30 * A, LEVELS_32, 3, 0.0, max_a=12)
    assert d.amps == 12


def test_drop_delay_is_a_setting():
    solar = _charging(10)
    assert solar.update(0, LEVELS_32, 3, 0.0, drop_delay_s=90).pending == "stop"
    assert solar.update(0, LEVELS_32, 3, 60.0, drop_delay_s=90).amps == 10
    assert solar.update(0, LEVELS_32, 3, 90.0, drop_delay_s=90).amps == 0


# Spike fast path.

def test_spike_lowers_in_one_step():
    solar = _charging(16)
    spare = 10 * A  # what spare_power reads while importing
    d = solar.update(spare, LEVELS_32, 3, 0.0, grid_w=2000, solar_w=5000)
    assert d.pending == PENDING_SPIKE and d.pending_s == 10
    d = solar.update(spare, LEVELS_32, 3, 10.0, grid_w=2000, solar_w=5000)
    # The dead band at the lowest level (6 - 5.5 A) lets 345 W through:
    # 16 - (2000 - 345 + 100) / 690 = 13.46 -> 13 A in one step.
    assert d.amps == 13


def test_spike_below_lowest_level_stops():
    solar = _charging(8)
    solar.update(0, LEVELS_32, 3, 0.0, grid_w=3000, solar_w=4000)
    d = solar.update(0, LEVELS_32, 3, 10.0, grid_w=3000, solar_w=4000)
    assert d.amps == 0


def test_spike_leaves_a_cloud_to_the_drop_delay():
    solar = _charging(16)
    solar.update(0, LEVELS_32, 3, 0.0, grid_w=2000, solar_w=5000)
    d = solar.update(0, LEVELS_32, 3, 10.0, grid_w=2000, solar_w=3000)
    assert d.amps == 16 and d.pending != PENDING_SPIKE


def test_spike_waits_its_interval_and_can_be_turned_off():
    solar = _charging(16)
    solar.update(10 * A, LEVELS_32, 3, 0.0, grid_w=2000, solar_w=5000)
    assert solar.update(10 * A, LEVELS_32, 3, 10.0, grid_w=2000, solar_w=5000).amps == 13
    # Still importing: the next step waits for the settle and the 30 s.
    solar.update(10 * A, LEVELS_32, 3, 20.0, grid_w=1500, solar_w=5000)
    assert solar.update(10 * A, LEVELS_32, 3, 30.0, grid_w=1500, solar_w=5000).amps == 13
    off = _charging(16)
    d = off.update(10 * A, LEVELS_32, 3, 0.0, grid_w=2000, solar_w=5000, spike_delay_s=0)
    assert d.pending == PENDING_DECREASE


def test_import_below_threshold_is_not_a_spike():
    solar = _charging(16)
    d = solar.update(16 * A, LEVELS_32, 3, 0.0, grid_w=40, solar_w=5000)
    assert d.pending != PENDING_SPIKE
    d = solar.update(16 * A, LEVELS_32, 3, 0.0, grid_w=400, solar_w=5000, import_threshold_w=500)
    assert d.pending != PENDING_SPIKE
