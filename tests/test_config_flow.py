"""Config and options flow."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powerpilot.const import (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
    CONF_BATTERY_MAX_POWER,
    CONF_BATTERY_MIN_SOC,
    CONF_SOLAR_FORECAST_TODAY,
    CONF_SOLAR_FORECAST_TOMORROW,
    CONF_GRID_INVERT,
    CONF_GRID_POWER,
    CONF_PRICE_ADDITION,
    CONF_PRICE_SENSOR,
    CONF_PRICE_VAT,
    CONF_SOLAR_POWER,
    CONF_HP_ENERGY,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
    DOMAIN,
)


async def _to_heat_pump(hass, house=None, price=None, battery=None):
    """Walk name -> house -> price -> battery; return the heat pump form."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "house"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], house or {}
    )
    assert result["step_id"] == "price"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], price or {}
    )
    assert result["step_id"] == "battery"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], battery or {}
    )
    assert result["step_id"] == "heat_pump"
    return result


async def test_full_flow_creates_entry(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Palatset"}
    )
    assert result["step_id"] == "house"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_GRID_POWER: "sensor.grid", CONF_SOLAR_POWER: "sensor.solar"},
    )
    assert result["step_id"] == "price"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_PRICE_SENSOR: "sensor.nordpool", CONF_PRICE_ADDITION: 0.48, CONF_PRICE_VAT: 25},
    )
    assert result["step_id"] == "battery"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_BATTERY_CAPACITY: 10.6,
            CONF_BATTERY_MAX_CHARGE: 5,
            CONF_BATTERY_MAX_DISCHARGE: 6.5,
            CONF_SOLAR_FORECAST_TODAY: ["sensor.forecast_east", "sensor.forecast_west"],
        },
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
    assert result["data"][CONF_GRID_POWER] == "sensor.grid"
    assert result["data"][CONF_GRID_INVERT] is False
    assert result["data"][CONF_BATTERY_INVERT] is False
    assert result["data"][CONF_PRICE_SENSOR] == "sensor.nordpool"
    assert result["data"][CONF_PRICE_ADDITION] == 0.48
    assert result["data"][CONF_PRICE_VAT] == 25
    assert result["data"][CONF_BATTERY_CAPACITY] == 10.6
    assert result["data"][CONF_BATTERY_MAX_CHARGE] == 5
    assert result["data"][CONF_BATTERY_MAX_DISCHARGE] == 6.5
    # Settings that change over time are number entities, not setup fields.
    assert CONF_BATTERY_MIN_SOC not in result["data"]
    assert result["data"][CONF_SOLAR_FORECAST_TODAY] == [
        "sensor.forecast_east",
        "sensor.forecast_west",
    ]
    assert result["data"][CONF_SOLAR_FORECAST_TOMORROW] is None


async def test_battery_step_defaults_to_no_planner(hass):
    result = await _to_heat_pump(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["data"][CONF_BATTERY_CAPACITY] == 0
    assert result["data"][CONF_BATTERY_MAX_CHARGE] == 0
    assert result["data"][CONF_BATTERY_MAX_DISCHARGE] == 0


async def test_running_required_with_other_fields(hass):
    result = await _to_heat_pump(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HP_POWER: "sensor.hp_power"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_HP_RUNNING: "running_required"}


async def test_no_heat_pump_is_allowed(hass):
    result = await _to_heat_pump(hass)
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
    assert result["step_id"] == "house"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_GRID_POWER: "sensor.grid", CONF_GRID_INVERT: True}
    )
    assert result["step_id"] == "price"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_PRICE_VAT: 25}
    )
    assert result["step_id"] == "battery"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_BATTERY_CAPACITY: 12, CONF_BATTERY_MAX_CHARGE: 6, CONF_BATTERY_MAX_DISCHARGE: 4},
    )
    assert result["step_id"] == "heat_pump"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_HP_RUNNING: "binary_sensor.hp", CONF_HP_ENERGY: "sensor.hp_energy"},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_HP_RUNNING] == "binary_sensor.hp"
    assert entry.options[CONF_HP_ENERGY] == "sensor.hp_energy"
    assert entry.options[CONF_GRID_INVERT] is True
    assert entry.options[CONF_PRICE_VAT] == 25
    assert entry.options[CONF_BATTERY_CAPACITY] == 12
    assert entry.options[CONF_BATTERY_MAX_DISCHARGE] == 4


async def test_options_keep_a_single_forecast_from_before(hass):
    """A forecast stored as one id (v0.3.0) is offered as a list."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_SOLAR_FORECAST_TODAY: "sensor.forecast_today"},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["step_id"] == "battery"
    field = next(
        k for k in result["data_schema"].schema if k == CONF_SOLAR_FORECAST_TODAY
    )
    assert field.description == {"suggested_value": ["sensor.forecast_today"]}


async def test_options_split_the_single_power_from_before(hass):
    """The one power limit of v0.3.0-v0.5.0 fills both new fields."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 5},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["step_id"] == "battery"
    defaults = {
        str(k): k.default() for k in result["data_schema"].schema
        if str(k) in (CONF_BATTERY_MAX_CHARGE, CONF_BATTERY_MAX_DISCHARGE)
    }
    assert defaults == {CONF_BATTERY_MAX_CHARGE: 5, CONF_BATTERY_MAX_DISCHARGE: 5}
