"""Sensors follow the mapped entities."""
from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powerpilot.const import (
    CONF_HP_ENERGY,
    CONF_HP_INDOOR,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
    DOMAIN,
)


async def _setup(hass, data):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_heat_pump_sensors(hass):
    hass.states.async_set("switch.hp", "on")
    hass.states.async_set("sensor.indoor", "21")
    hass.states.async_set("sensor.hp_power", "900", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.hp_energy", "1000", {"unit_of_measurement": "kWh"})
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_HP_RUNNING: "switch.hp",
        CONF_HP_INDOOR: "sensor.indoor",
        CONF_HP_POWER: "sensor.hp_power",
        CONF_HP_ENERGY: "sensor.hp_energy",
    })
    status = hass.states.get("sensor.powerpilot_heat_pump_status")
    assert status.state == "on"
    assert status.attributes["indoor_temperature"] == 21
    assert hass.states.get("sensor.powerpilot_heat_pump_power").state == "900.0"
    assert hass.states.get("sensor.powerpilot_heat_pump_energy_today").state == "0.0"

    hass.states.async_set("switch.hp", "off")
    hass.states.async_set("sensor.hp_energy", "1001.5", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_heat_pump_status").state == "off"
    assert hass.states.get("sensor.powerpilot_heat_pump_energy_today").state == "1.5"


async def test_no_heat_pump_no_sensors(hass):
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    assert hass.states.get("sensor.powerpilot_heat_pump_status") is None


async def test_unload(hass):
    hass.states.async_set("switch.hp", "on")
    entry = await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp"})
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.entry_id not in hass.data[DOMAIN]
