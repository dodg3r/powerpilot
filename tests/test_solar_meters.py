"""v0.86.0: a solar device's daily and lifetime energy sensors."""
from __future__ import annotations

from datetime import date

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powerpilot.const import (
    CONF_DEVICE_ENERGY,
    CONF_DEVICES,
    CONF_GRID_POWER,
    CONF_SOLAR_ENERGY_TODAY,
    CONF_SOLAR_POWER,
    DOMAIN,
)
from custom_components.powerpilot.devices import device_errors
from custom_components.powerpilot.solar_meters import SolarMeter

D1, D2 = date(2026, 12, 8), date(2026, 12, 9)


def test_both_sensors_are_shown_as_they_are():
    m = SolarMeter()
    assert m.read(4.2, 39000.0, D1, "sensor.day", "sensor.total") == (4.2, 39000.0)


def _both(m, daily, total, day):
    return m.read(daily, total, day, "sensor.day", "sensor.total")


def test_daily_sensor_that_keeps_yesterday_gives_way_to_the_total():
    m = SolarMeter()
    assert _both(m, 12.0, 1000.0, D1) == (12.0, 1000.0)
    # After midnight it still shows 12: the total says nothing was made.
    assert _both(m, 12.0, 1000.0, D2) == (0.0, 1000.0)
    assert _both(m, None, 1000.0, D2) == (0.0, 1000.0)
    assert _both(m, 12.0, 1000.2, D2) == (0.2, 1000.2)
    # The inverter wakes and the sensor starts over: its value again.
    assert _both(m, 0.3, 1000.3, D2) == (0.3, 1000.3)
    # ... also when it later passes what yesterday ended at.
    assert _both(m, 13.0, 1013.0, D2) == (13.0, 1013.0)


def test_daily_sensor_that_never_starts_over():
    m = SolarMeter()
    _both(m, 12.0, 1000.0, D1)
    assert _both(m, 15.0, 1003.0, D2)[0] == 3.0
    assert _both(m, 15.0, 1003.0, date(2026, 12, 10))[0] == 0.0


def test_daily_sensor_that_starts_over_at_midnight_is_believed():
    m = SolarMeter()
    _both(m, 12.0, 1000.0, D1)
    assert _both(m, 0.0, 1000.0, D2)[0] == 0.0
    # The total lags an hour behind; the daily sensor is shown.
    assert _both(m, 1.4, 1000.0, D2)[0] == 1.4


def test_restart_over_midnight_with_both_sensors():
    m = SolarMeter()
    _both(m, 5.0, 1000.0, D1)
    # Started over while Home Assistant was down: 7 made since midnight.
    fresh = SolarMeter()
    fresh.load(m.dump(), D2)
    assert _both(fresh, 7.0, 1007.5, D2)[0] == 7.0
    # Not started over: still yesterday's 5.
    old = SolarMeter()
    old.load(m.dump(), D2)
    assert _both(old, 5.0, 1000.0, D2)[0] == 0.0
    # Remembered over one more restart the same day.
    again = SolarMeter()
    again.load(old.dump(), D2)
    assert _both(again, 5.0, 1000.0, D2)[0] == 0.0


def test_daily_sensor_alone_or_without_total_reading_is_kept():
    m = SolarMeter()
    m.read(5.0, None, D1, "sensor.day")
    assert m.read(5.0, None, D2, "sensor.day")[0] == 5.0
    m = SolarMeter()
    _both(m, 5.0, None, D1)
    assert _both(m, 5.0, None, D2)[0] == 5.0  # the total was never read


def test_only_total_gives_today_from_its_increase():
    m = SolarMeter()
    assert m.read(None, 1000.0, D1, None, "sensor.total") == (0.0, 1000.0)
    assert m.read(None, 1003.5, D1, None, "sensor.total") == (3.5, 1003.5)
    assert m.read(None, 1004.0, D2, None, "sensor.total") == (0.5, 1004.0)


def test_only_daily_counts_the_total():
    m = SolarMeter()
    assert m.read(2.0, None, D1, "sensor.day") == (2.0, 0.0)   # starting point
    assert m.read(5.0, None, D1, "sensor.day") == (5.0, 3.0)
    assert m.read(4.9, None, D1, "sensor.day") == (4.9, 3.0)   # noise
    # Still yesterday's value after midnight (resets at sunrise): nothing new.
    assert m.read(5.0, None, D2, "sensor.day") == (5.0, 3.0)
    assert m.read(0.0, None, D2, "sensor.day") == (0.0, 3.0)   # the reset
    assert m.read(1.5, None, D2, "sensor.day") == (1.5, 4.5)


def test_a_swapped_daily_sensor_is_a_new_start():
    m = SolarMeter()
    m.read(2.0, None, D1, "sensor.a")
    m.read(3.0, None, D1, "sensor.a")
    assert m.read(50.0, None, D1, "sensor.b")[1] == 1.0
    assert m.read(51.0, None, D1, "sensor.b")[1] == 2.0


def test_seed_and_restart():
    m = SolarMeter()
    m.read(2.0, None, D1, "sensor.day")
    m.read(3.0, None, D1, "sensor.day")
    assert m.seed(1200.0)
    assert not m.seed(5000.0)                       # only once
    assert m.read(4.0, None, D1, "sensor.day")[1] == pytest.approx(1201.0)
    again = SolarMeter()
    again.load(m.dump(), D2)
    # Over a restart across midnight: the sensor started over, 1.2 made.
    assert again.read(1.2, None, D2, "sensor.day")[1] == pytest.approx(1202.2)
    assert again.seeded


def test_daily_sensor_alone_is_enough_for_a_solar_device():
    assert device_errors("solar", {CONF_SOLAR_ENERGY_TODAY: "sensor.day"}) == {}
    assert device_errors("solar", {}) != {}


async def test_solar_device_shows_produced_today_and_total(hass):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.roof", "1200", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.roof_day", "3200", {"unit_of_measurement": "Wh"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid", "house_devices_moved": True,
        CONF_DEVICES: [{"name": "Roof", "type": "solar", "slug": "roof",
                        CONF_SOLAR_POWER: "sensor.roof",
                        CONF_SOLAR_ENERGY_TODAY: "sensor.roof_day"}],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    # The daily sensor is the solar meter when there is no total.
    assert hub.energy_meter_entities()["solar"] == ["sensor.roof_day"]
    hass.states.async_set("sensor.roof_day", "3700", {"unit_of_measurement": "Wh"})
    await hass.async_block_till_done()
    status = hass.states.get("sensor.powerpilot_roof_status")
    assert status.attributes["produced_today_kwh"] == 3.7
    assert status.attributes["produced_total_kwh"] == pytest.approx(0.5)
    assert float(hass.states.get("sensor.powerpilot_roof_energy_today").state) == 3.7
    data = hub._history_data()
    assert data["solar_meters"]["roof"]["total_kwh"] == pytest.approx(0.5)


async def test_total_only_is_unchanged(hass):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.roof_total", "39000", {"unit_of_measurement": "kWh"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid", "house_devices_moved": True,
        CONF_DEVICES: [{"name": "Roof", "type": "solar", "slug": "roof",
                        CONF_DEVICE_ENERGY: "sensor.roof_total"}],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.roof_total", "39002.5", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    status = hass.states.get("sensor.powerpilot_roof_status")
    assert status.attributes["produced_total_kwh"] == 39002.5
    assert status.attributes["produced_today_kwh"] == 2.5
