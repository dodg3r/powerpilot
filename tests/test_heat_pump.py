"""Heat pump reader: classification, units and derived power."""
from __future__ import annotations

import pytest

from custom_components.powerpilot.const import (
    CONF_HP_ECO,
    CONF_HP_ENERGY,
    CONF_HP_INDOOR,
    CONF_HP_OUTDOOR,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
    HP_DERIVED_POWER_TIMEOUT_SECONDS,
)
from custom_components.powerpilot.heat_pump import (
    HeatPumpReader,
    energy_to_kwh,
    heat_pump_status,
    is_eco_state,
    is_on_state,
    power_to_w,
)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("on", True),
        ("off", False),
        ("Heating", True),
        ("idle", False),
        ("standby", False),
        ("42.5", True),
        ("0", False),
        ("0.0", False),
        ("unavailable", None),
        ("unknown", None),
        (None, None),
        ("defrosting", None),
    ],
)
def test_is_on_state(state, expected):
    assert is_on_state(state) is expected


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("on", True),
        ("off", False),
        ("Eco", True),
        ("eco_mode", True),
        ("comfort", False),
        ("normal", False),
        ("unavailable", None),
    ],
)
def test_is_eco_state(state, expected):
    assert is_eco_state(state) is expected


def test_units():
    assert power_to_w(1.5, "kW") == 1500
    assert power_to_w(800, "W") == 800
    assert power_to_w(None, "kW") is None
    assert energy_to_kwh(2500, "Wh") == 2.5
    assert energy_to_kwh(1.2, "MWh") == 1200
    assert energy_to_kwh(10, "kWh") == 10


def test_status():
    assert heat_pump_status(None, None) == "unknown"
    assert heat_pump_status(False, True) == "eco_off"  # v0.37.0
    assert heat_pump_status(True, None) == "on"
    assert heat_pump_status(True, False) == "on"
    assert heat_pump_status(True, True) == "eco"


def test_status_follows_measured_power():
    # "Off" next to 1.8 kW (v0.14.1): a measured power means running.
    assert heat_pump_status(False, None, 1800.0) == "on"
    assert heat_pump_status(None, True, 1800.0) == "eco"
    assert heat_pump_status(False, None, 40.0) == "off"
    assert heat_pump_status(None, None, 0.0) == "unknown"


CONFIG = {
    CONF_HP_RUNNING: "switch.hp",
    CONF_HP_ECO: "select.hp_mode",
    CONF_HP_INDOOR: "sensor.indoor",
    CONF_HP_OUTDOOR: "sensor.outdoor",
    CONF_HP_POWER: "sensor.hp_power",
    CONF_HP_ENERGY: "sensor.hp_energy",
}


async def test_reader_reads_every_role(hass):
    hass.states.async_set("switch.hp", "on")
    hass.states.async_set("select.hp_mode", "Eco")
    hass.states.async_set("sensor.indoor", "21.4")
    hass.states.async_set("sensor.outdoor", "-3,5")
    hass.states.async_set("sensor.hp_power", "1.2", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.hp_energy", "1500", {"unit_of_measurement": "kWh"})
    snap = HeatPumpReader(hass, CONFIG).read(now=0)
    assert snap.status == "eco"
    assert snap.indoor_c == 21.4
    assert snap.outdoor_c == -3.5
    assert snap.power_w == 1200
    assert snap.power_source == "sensor"
    assert snap.energy_kwh == 1500


async def test_power_derived_from_energy(hass):
    config = {CONF_HP_RUNNING: "switch.hp", CONF_HP_ENERGY: "sensor.hp_energy"}
    hass.states.async_set("switch.hp", "on")
    hass.states.async_set("sensor.hp_energy", "100.0", {"unit_of_measurement": "kWh"})
    reader = HeatPumpReader(hass, config)
    assert reader.read(now=0).power_source == "none"
    # 0.1 kWh in 6 minutes = 1000 W
    hass.states.async_set("sensor.hp_energy", "100.1", {"unit_of_measurement": "kWh"})
    snap = reader.read(now=360)
    assert snap.power_w == pytest.approx(1000, abs=0.5)
    assert snap.power_source == "energy"
    # No new step for a long time: idle
    later = 360 + HP_DERIVED_POWER_TIMEOUT_SECONDS + 1
    assert reader.read(now=later).power_w == 0


async def test_power_zero_when_off_without_sensor(hass):
    config = {CONF_HP_RUNNING: "switch.hp"}
    hass.states.async_set("switch.hp", "off")
    snap = HeatPumpReader(hass, config).read(now=0)
    assert snap.status == "off"
    assert snap.power_w == 0
    assert snap.power_source == "off"


async def test_reader_without_states(hass):
    snap = HeatPumpReader(hass, {CONF_HP_RUNNING: "switch.missing"}).read(now=0)
    assert snap.status == "unknown"
    assert snap.power_w is None
