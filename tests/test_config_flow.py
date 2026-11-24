"""Config and options flow."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powerpilot.const import (
    CONF_HP_ENERGY,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
    DOMAIN,
)


async def test_full_flow_creates_entry(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Palatset"}
    )
    assert result["step_id"] == "heat_pump"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HP_RUNNING: "switch.hp", CONF_HP_POWER: "sensor.hp_power"},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "Palatset"
    assert result["data"][CONF_HP_RUNNING] == "switch.hp"
    assert result["data"][CONF_HP_ENERGY] is None


async def test_running_required_with_other_fields(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HP_POWER: "sensor.hp_power"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_HP_RUNNING: "running_required"}


async def test_no_heat_pump_is_allowed(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HP_RUNNING] is None


async def test_single_instance(hass):
    MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_change_mapping(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp"},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "heat_pump"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_HP_RUNNING: "binary_sensor.hp", CONF_HP_ENERGY: "sensor.hp_energy"},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_HP_RUNNING] == "binary_sensor.hp"
    assert entry.options[CONF_HP_ENERGY] == "sensor.hp_energy"
