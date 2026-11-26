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
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_POWER,
    CONF_DEVICES,
    CONF_HP_ENERGY,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
    DOMAIN,
)


async def _to_devices(hass, house=None, price=None, battery=None):
    """Walk name -> house -> price -> battery; return the device list."""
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
    assert result["step_id"] == "devices"
    return result


async def _add_device(hass, result, name, device_type, entities, options=False):
    """From the device list: add a device; return the next form."""
    flow = hass.config_entries.options if options else hass.config_entries.flow
    result = await flow.async_configure(result["flow_id"], {"action": "add"})
    assert result["step_id"] == "device"
    result = await flow.async_configure(
        result["flow_id"], {"name": name, "type": device_type}
    )
    assert result["step_id"] == f"device_{device_type}"
    return await flow.async_configure(result["flow_id"], entities)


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
    assert result["step_id"] == "devices"
    result = await _add_device(
        hass, result, "Värmepump", "heat_pump",
        {CONF_HP_RUNNING: "switch.hp", CONF_HP_POWER: "sensor.hp_power"},
    )
    assert result["step_id"] == "devices"
    result = await _add_device(
        hass, result, "Garage", "ev_charger", {CONF_DEVICE_POWER: "sensor.ev_power"}
    )
    assert result["step_id"] == "devices"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"action": "done"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "Palatset"
    pump, charger = result["data"][CONF_DEVICES]
    assert pump["slug"] == "varmepump"
    assert pump["name"] == "Värmepump"
    assert pump["type"] == "heat_pump"
    assert pump[CONF_HP_RUNNING] == "switch.hp"
    assert pump[CONF_HP_ENERGY] is None
    assert charger["slug"] == "garage"
    assert charger[CONF_DEVICE_POWER] == "sensor.ev_power"
    assert charger[CONF_DEVICE_ENERGY] is None
    # The single heat pump of before v0.8.0 is not used any more.
    assert result["data"][CONF_HP_RUNNING] is None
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
    result = await _to_devices(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"action": "done"}
    )
    assert result["data"][CONF_BATTERY_CAPACITY] == 0
    assert result["data"][CONF_BATTERY_MAX_CHARGE] == 0
    assert result["data"][CONF_BATTERY_MAX_DISCHARGE] == 0
    assert result["data"][CONF_DEVICES] == []


async def test_heat_pump_needs_running(hass):
    result = await _to_devices(hass)
    result = await _add_device(
        hass, result, "Heat pump", "heat_pump", {CONF_HP_POWER: "sensor.hp_power"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "device_heat_pump"
    assert result["errors"] == {CONF_HP_RUNNING: "running_required"}


async def test_charger_needs_power_or_energy(hass):
    result = await _to_devices(hass)
    result = await _add_device(hass, result, "Charger", "ev_charger", {})
    assert result["step_id"] == "device_ev_charger"
    assert result["errors"] == {CONF_DEVICE_POWER: "power_or_energy_required"}


async def test_device_names_must_differ(hass):
    result = await _to_devices(hass)
    result = await _add_device(
        hass, result, "Sauna", "other", {CONF_DEVICE_ENERGY: "sensor.sauna_energy"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"action": "add"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "sauna", "type": "other"}
    )
    assert result["step_id"] == "device"
    assert result["errors"] == {"name": "name_exists"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "  ", "type": "other"}
    )
    assert result["errors"] == {"name": "name_required"}


async def test_single_instance(hass):
    MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def _options_menu(hass, entry, choice):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.MENU
    assert result["menu_options"] == ["devices", "house"]
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": choice}
    )


async def test_options_change_mapping(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp"},
        options={"kept": 1},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "house")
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
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_GRID_INVERT] is True
    assert entry.options[CONF_PRICE_VAT] == 25
    assert entry.options[CONF_BATTERY_CAPACITY] == 12
    assert entry.options[CONF_BATTERY_MAX_DISCHARGE] == 4
    # The walk does not touch the devices or other stored options.
    assert entry.options["kept"] == 1
    assert CONF_DEVICES not in entry.options


async def test_options_devices_take_over_the_old_heat_pump(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp", CONF_GRID_POWER: "sensor.grid"},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "devices")
    assert result["step_id"] == "devices"
    assert "Heat pump" in result["description_placeholders"]["devices"]
    # Rename it: the slug (and so the entity ids) stay.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "edit:0"}
    )
    assert result["step_id"] == "device"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Bergvärme", "type": "heat_pump"}
    )
    assert result["step_id"] == "device_heat_pump"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_HP_RUNNING: "switch.hp", CONF_HP_ENERGY: "sensor.hp_energy"}
    )
    assert result["step_id"] == "devices"
    result = await _add_device(
        hass, result, "Pool", "other", {CONF_DEVICE_POWER: "sensor.pool"}, options=True
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "done"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    pump, pool = entry.options[CONF_DEVICES]
    assert pump["slug"] == "heat_pump"
    assert pump["name"] == "Bergvärme"
    assert pump[CONF_HP_ENERGY] == "sensor.hp_energy"
    assert pool["slug"] == "pool"
    assert entry.options[CONF_HP_RUNNING] is None
    assert CONF_GRID_POWER not in entry.options


async def test_options_remove_a_device(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp"},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "devices")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "remove:0"}
    )
    assert result["step_id"] == "devices"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "done"}
    )
    assert entry.options[CONF_DEVICES] == []


async def test_options_keep_a_single_forecast_from_before(hass):
    """A forecast stored as one id (v0.3.0) is offered as a list."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_SOLAR_FORECAST_TODAY: "sensor.forecast_today"},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "house")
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
    result = await _options_menu(hass, entry, "house")
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["step_id"] == "battery"
    defaults = {
        str(k): k.default() for k in result["data_schema"].schema
        if str(k) in (CONF_BATTERY_MAX_CHARGE, CONF_BATTERY_MAX_DISCHARGE)
    }
    assert defaults == {CONF_BATTERY_MAX_CHARGE: 5, CONF_BATTERY_MAX_DISCHARGE: 5}
