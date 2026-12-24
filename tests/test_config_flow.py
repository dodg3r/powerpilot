"""Config and options flow."""
from __future__ import annotations

import pytest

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
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_HOUSE_DEVICES_MOVED,
    CONF_SOLAR_FORECAST_TODAY,
    CONF_SOLAR_FORECAST_TOMORROW,
    CONF_GRID_EXPORT_ENERGY,
    CONF_GRID_IMPORT_ENERGY,
    CONF_GRID_INVERT,
    CONF_GRID_POWER,
    CONF_PRICE_ADDITION,
    CONF_PRICE_SENSOR,
    CONF_PRICE_VAT,
    CONF_BUY_ENERGY_TAX,
    CONF_BUY_GRID_FEE,
    CONF_BUY_GRID_FEE_LOW,
    CONF_BUY_MARKUP,
    CONF_PEAK_END,
    CONF_PEAK_HOLIDAYS_LOW,
    CONF_PEAK_MONTHS,
    CONF_PEAK_START,
    CONF_PEAK_WEEKDAYS,
    CONF_PHASE_CURRENTS,
    CONF_SELL_BENEFIT_HIGH,
    CONF_SELL_BENEFIT_LOW,
    CONF_SOLAR_POWER,
    DEVICE_TYPES,
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_POWER,
    CONF_DEVICES,
    CONF_HP_ENERGY,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
    DOMAIN,
)
from custom_components.powerpilot.config_flow import (
    FORM_GROUPS,
    device_entities_schema,
    flatten,
    form_errors,
    fuse_schema,
    grid_schema,
    grouped_schema,
)


def _fields(schema):
    """Every field of a form with its selector, those in groups too."""
    out = {}
    for marker, part in schema.schema.items():
        inner = str(marker).startswith("group_") and part.schema.schema
        out.update(inner or {marker: part})
    return out


def _nested(result, answers):
    """The answers as this Home Assistant's form gives them: in the form's
    groups since 2024.7 (v0.122.0), flat before."""
    groups = {
        str(marker): {str(k) for k in part.schema.schema}
        for marker, part in result["data_schema"].schema.items()
        if str(marker).startswith("group_")
    }
    out = {name: {k: v for k, v in answers.items() if k in keys} for name, keys in groups.items()}
    inside = set().union(*groups.values()) if groups else set()
    out.update({k: v for k, v in answers.items() if k not in inside})
    return out


async def _answer(hass, result, answers, options=False):
    flow = hass.config_entries.options if options else hass.config_entries.flow
    return await flow.async_configure(result["flow_id"], _nested(result, answers))


async def _to_devices(hass, grid=None, fuse=None, price=None):
    """Walk name -> price (with its parts) -> grid -> fuse; return the device
    list."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "price"
    result = await _answer(hass, result, price or {})
    if price:
        assert result["step_id"] == "prices"
        result = await _answer(hass, result, {})
        assert result["step_id"] == "prices_sell"
        result = await _answer(hass, result, {})
    assert result["step_id"] == "grid"
    result = await _answer(hass, result, grid or {})
    assert result["step_id"] == "fuse"
    result = await _answer(hass, result, fuse or {})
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
    return await _answer(hass, result, entities, options)


async def test_full_flow_creates_entry(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "My house"}
    )
    assert result["step_id"] == "price"
    result = await _answer(hass, result, {CONF_PRICE_SENSOR: "sensor.nordpool"})
    # The price's parts are part of the setup (v0.122.0), so the first plan
    # is made on what a kWh costs, not on the bare spot price.
    assert result["step_id"] == "prices"
    result = await _answer(hass, result, {CONF_BUY_GRID_FEE: 0.26})
    assert result["step_id"] == "prices_sell"
    result = await _answer(hass, result, {})
    assert result["step_id"] == "grid"
    result = await _answer(hass, result, {CONF_GRID_POWER: "sensor.grid"})
    assert result["step_id"] == "fuse"
    result = await _answer(hass, result, {})
    assert result["step_id"] == "devices"
    result = await _add_device(
        hass, result, "Tak", "solar",
        {
            CONF_SOLAR_POWER: "sensor.solar",
            CONF_SOLAR_FORECAST_TODAY: ["sensor.forecast_east", "sensor.forecast_west"],
        },
    )
    assert result["step_id"] == "devices"
    result = await _add_device(
        hass, result, "Batteri", "battery",
        {
            CONF_BATTERY_POWER: "sensor.battery_power",
            CONF_BATTERY_SOC: "sensor.battery_soc",
            CONF_BATTERY_CAPACITY: 10.6,
            CONF_BATTERY_MAX_CHARGE: 5,
            CONF_BATTERY_MAX_DISCHARGE: 6.5,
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
    assert result["title"] == "My house"
    solar, battery, pump, charger = result["data"][CONF_DEVICES]
    assert solar["slug"] == "tak"
    assert solar["type"] == "solar"
    assert solar[CONF_SOLAR_POWER] == "sensor.solar"
    assert solar[CONF_SOLAR_FORECAST_TODAY] == ["sensor.forecast_east", "sensor.forecast_west"]
    assert solar[CONF_SOLAR_FORECAST_TOMORROW] is None
    assert battery["slug"] == "batteri"
    assert battery[CONF_BATTERY_SOC] == "sensor.battery_soc"
    assert battery[CONF_BATTERY_INVERT] is False
    assert battery[CONF_BATTERY_CAPACITY] == 10.6
    assert battery[CONF_BATTERY_MAX_CHARGE] == 5
    assert battery[CONF_BATTERY_MAX_DISCHARGE] == 6.5
    assert pump["slug"] == "varmepump"
    assert pump["name"] == "Värmepump"
    assert pump["type"] == "heat_pump"
    assert pump[CONF_HP_RUNNING] == "switch.hp"
    assert pump[CONF_HP_ENERGY] is None
    assert charger["slug"] == "garage"
    assert charger[CONF_DEVICE_POWER] == "sensor.ev_power"
    assert charger[CONF_DEVICE_ENERGY] is None
    # The single heat pump of before v0.8.0 is not used any more, nor the
    # solar / battery keys of before v0.13.0.
    assert result["data"][CONF_HP_RUNNING] is None
    assert result["data"][CONF_SOLAR_POWER] is None
    assert result["data"][CONF_BATTERY_CAPACITY] is None
    assert result["data"][CONF_HOUSE_DEVICES_MOVED] is True
    assert result["data"][CONF_GRID_POWER] == "sensor.grid"
    assert result["data"][CONF_GRID_INVERT] is False
    assert result["data"][CONF_PRICE_SENSOR] == "sensor.nordpool"
    assert result["data"][CONF_BUY_GRID_FEE] == 0.26
    # Settings that change over time are number entities, not setup fields.
    assert CONF_BATTERY_MIN_SOC not in result["data"]


async def test_no_devices_is_fine(hass):
    """Nothing needs solar or a battery (v0.13.0)."""
    result = await _to_devices(hass, price={CONF_PRICE_SENSOR: "sensor.nordpool"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"action": "done"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_DEVICES] == []


async def test_one_battery_only(hass):
    result = await _to_devices(hass)
    result = await _add_device(
        hass, result, "Batteri", "battery", {CONF_BATTERY_SOC: "sensor.soc"}
    )
    assert result["step_id"] == "devices"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"action": "add"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Batteri 2", "type": "battery"}
    )
    assert result["step_id"] == "device"
    assert result["errors"] == {"type": "battery_exists"}


async def test_battery_needs_power_or_level(hass):
    result = await _to_devices(hass)
    result = await _add_device(hass, result, "Batteri", "battery", {CONF_BATTERY_CAPACITY: 10})
    assert result["step_id"] == "device_battery"
    assert result["errors"] == form_errors(
        "device_battery", {CONF_BATTERY_POWER: "power_or_level_required"}
    )


async def test_heat_pump_needs_running(hass):
    """v0.27.0: running is a required field (Home Assistant marks it with an
    asterisk and refuses the form without it)."""
    import voluptuous as vol

    result = await _to_devices(hass)
    flow = hass.config_entries.flow
    result = await flow.async_configure(result["flow_id"], {"action": "add"})
    result = await flow.async_configure(result["flow_id"], {"name": "Heat pump", "type": "heat_pump"})
    assert result["step_id"] == "device_heat_pump"
    markers = {str(k): k for k in _fields(result["data_schema"])}
    assert isinstance(markers[CONF_HP_RUNNING], vol.Required)
    assert not isinstance(markers[CONF_HP_POWER], vol.Required)
    with pytest.raises(vol.Invalid):
        await _answer(hass, result, {CONF_HP_POWER: "sensor.hp_power"})


async def test_charger_needs_power_or_energy(hass):
    result = await _to_devices(hass)
    result = await _add_device(hass, result, "Charger", "ev_charger", {})
    assert result["step_id"] == "device_ev_charger"
    assert result["errors"] == form_errors(
        "device_ev_charger", {CONF_DEVICE_POWER: "power_or_energy_required"}
    )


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
    assert result["menu_options"] == ["price", "grid", "fuse", "devices", "cars", "notifications"]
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
    result = await _options_menu(hass, entry, "grid")
    assert result["step_id"] == "grid"
    result = await _answer(
        hass, result, {CONF_GRID_POWER: "sensor.grid", CONF_GRID_INVERT: True}, options=True
    )
    # Each part is saved on its own (v0.122.0) and leaves the others alone.
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_GRID_INVERT] is True
    assert entry.options["kept"] == 1
    assert "fuse_mode" not in entry.options
    assert CONF_PRICE_SENSOR not in entry.options
    assert CONF_DEVICES not in entry.options

    result = await _options_menu(hass, entry, "fuse")
    result = await _answer(hass, result, {"main_fuse": 20}, options=True)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    # Load balancing (v0.18.0): show and limit, hard limit 10 A by default.
    assert entry.options["main_fuse"] == 20
    assert entry.options["fuse_mode"] == "adjust"
    assert entry.options["fuse_hard_trip"] == 10
    assert entry.options[CONF_GRID_POWER] == "sensor.grid"


async def test_options_price_sensor_removed(hass):
    """Without a price sensor there are no parts to ask for; the stored
    ones stay for a sensor picked later."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.nordpool"},
        options={CONF_BUY_GRID_FEE: 0.26},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "price")
    result = await _answer(hass, result, {}, options=True)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_PRICE_SENSOR] is None
    assert entry.options[CONF_BUY_GRID_FEE] == 0.26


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
    result = await _answer(
        hass, result, {CONF_HP_RUNNING: "switch.hp", CONF_HP_ENERGY: "sensor.hp_energy"},
        options=True,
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


async def test_options_move_old_solar_and_battery_to_devices(hass):
    """Solar and battery set up before v0.13.0 become devices; the forecast
    stored as one id (v0.3.0) is a list and the one power limit of
    v0.3.0-v0.5.0 fills both powers."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={
            "name": "PowerPilot",
            CONF_SOLAR_POWER: "sensor.solar",
            CONF_SOLAR_FORECAST_TODAY: "sensor.forecast_today",
            CONF_BATTERY_SOC: "sensor.soc",
            CONF_BATTERY_INVERT: True,
            CONF_BATTERY_CAPACITY: 10,
            CONF_BATTERY_MAX_POWER: 5,
        },
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "devices")
    assert "Solar" in result["description_placeholders"]["devices"]
    assert "Battery" in result["description_placeholders"]["devices"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "done"}
    )
    solar, battery = entry.options[CONF_DEVICES]
    assert solar["slug"] == "solar"
    assert solar[CONF_SOLAR_FORECAST_TODAY] == ["sensor.forecast_today"]
    assert battery["slug"] == "battery"
    assert battery[CONF_BATTERY_INVERT] is True
    assert battery[CONF_BATTERY_MAX_CHARGE] == 5
    assert battery[CONF_BATTERY_MAX_DISCHARGE] == 5
    assert entry.options[CONF_HOUSE_DEVICES_MOVED] is True
    assert entry.options[CONF_SOLAR_POWER] is None
    assert entry.options[CONF_BATTERY_SOC] is None


async def test_options_removed_battery_stays_removed(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_BATTERY_SOC: "sensor.soc"},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "devices")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "remove:0"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "done"}
    )
    assert entry.options[CONF_DEVICES] == []
    result = await _options_menu(hass, entry, "devices")
    assert "Battery" not in result["description_placeholders"]["devices"]


async def test_options_cars_list(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_HP_RUNNING: None, CONF_DEVICES: [
            {"name": "Garage", "type": "ev_charger", "slug": "garage",
             CONF_DEVICE_POWER: "sensor.ev"},
        ]},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "cars")
    assert result["step_id"] == "devices"
    assert "Garage" not in result["description_placeholders"]["devices"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "add"}
    )
    assert result["step_id"] == "device_name"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Gäst"}
    )
    assert result["errors"] == {"name": "car_name_reserved"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Volvo"}
    )
    assert result["step_id"] == "device_car"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"car_soc": "sensor.volvo_soc", "car_battery_kwh": 100}
    )
    assert result["step_id"] == "devices"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "done"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    garage, volvo = entry.options[CONF_DEVICES]
    assert garage["slug"] == "garage"
    assert volvo["type"] == "car" and volvo["car_battery_kwh"] == 100.0


async def test_charger_buttons_need_both(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_HP_RUNNING: None, CONF_DEVICES: []},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "devices")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "add"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Garage", "type": "ev_charger"}
    )
    assert result["step_id"] == "device_ev_charger"
    result = await _answer(hass, result, {CONF_DEVICE_POWER: "sensor.ev", "charger_start_button": "button.go",
        "charger_model": "tuya"}, options=True)
    assert result["errors"] == form_errors(
        "device_ev_charger", {"charger_stop_button": "buttons_both_required"}
    )
    result = await _answer(hass, result, {CONF_DEVICE_POWER: "sensor.ev", "charger_start_button": "button.go",
        "charger_stop_button": "button.halt", "charger_model": "tuya"}, options=True)
    assert result["step_id"] == "devices"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "done"}
    )
    (garage,) = entry.options[CONF_DEVICES]
    assert garage["charger_model"] == "tuya"
    assert garage["charger_stop_button"] == "button.halt"


async def test_fuse_mode_display(hass):
    result = await _to_devices(
        hass, fuse={"main_fuse": 20, "fuse_mode": "display", "fuse_hard_trip": 5}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"action": "done"})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"]["fuse_mode"] == "display"
    assert result["data"]["fuse_hard_trip"] == 5


async def test_self_balancing_battery_needs_every_phase(hass):
    """v0.29.0: the battery power is the total or L1; with L2 also L3."""
    result = await _to_devices(hass)
    result = await _add_device(hass, result, "Batteri", "battery", {
        CONF_BATTERY_SOC: "sensor.soc", "battery_self_balancing": True,
        "battery_power": "sensor.b1", "battery_phase_power_l2": "sensor.b2",
    })
    assert result["step_id"] == "device_battery"
    assert result["errors"] == form_errors(
        "device_battery", {"battery_phase_power_l3": "battery_phase_required"}
    )


def _flat(form, current=None):
    """The form's fields in the order they are shown."""
    schema = {"grid": grid_schema, "fuse": fuse_schema}.get(form)
    schema = schema(current) if schema else device_entities_schema(
        form.removeprefix("device_"), current
    )
    return [str(marker) for marker in _fields(schema)]


def test_fields_come_in_their_groups_order():
    """v0.122.0: the same order with and without groups; a field in no group
    (the colour) last. No group names a field the form does not have."""
    legacy = {"battery_phase_power_l1": "sensor.b1"}
    for form, groups in FORM_GROUPS.items():
        grouped = [key for keys, _folded in groups.values() for key in keys]
        assert len(grouped) == len(set(grouped)), form
        fields = _flat(form, legacy)
        assert fields[: len(grouped)] == grouped, form
        assert set(fields[len(grouped):]) <= {"color"}, form
    # The battery's old phase fields show only when an older setup has them.
    battery = _flat("device_battery")
    assert "battery_phase_power_l1" not in battery
    assert "battery_phase_invert" not in battery


class _Section:
    def __init__(self, schema, options):
        self.schema, self.options = schema, options

    def __call__(self, value):
        return self.schema(value)


def _folded(form, current=None, errors=None):
    """Which groups are folded where Home Assistant has groups."""
    current = current or {}
    flat = _fields(device_entities_schema(form.removeprefix("device_"), current))
    grouped = grouped_schema(form, flat, current, errors, make_section=_Section)
    return {
        str(name) for name, part in grouped.schema.items()
        if isinstance(part, _Section) and part.options["collapsed"]
    }


def test_groups_for_special_cases_are_folded_until_used():
    assert _folded("device_solar") == {"group_today"}
    assert _folded("device_solar", {"solar_energy_today": "sensor.today"}) == set()
    assert _folded("device_heat_pump") == {"group_current", "group_eco"}
    # Numbers with a default (phases, power factor) are no reason to open.
    assert _folded("device_heat_pump", {"heat_pump_phases": 3, "heat_pump_power_factor": 0.9}) == {
        "group_current", "group_eco"
    }
    assert _folded("device_ev_charger", {"charging_power_l2": "sensor.l2"}) == set()
    assert _folded("device_battery") == {"group_phases"}
    assert _folded("device_battery", {"battery_self_balancing": True}) == set()
    # A wrong answer is never hidden.
    assert _folded("device_battery", errors={"battery_phase_power_l3": "x"}) == set()


def test_flatten():
    assert flatten({"group_a": {"x": 1}, "group_b": {}, "color": "pink"}) == {
        "x": 1, "color": "pink"
    }


def test_type_comes_first_and_solar_leads():
    from custom_components.powerpilot.config_flow import _LABELS, device_schema

    assert [str(k) for k in device_schema(_LABELS["en"]).schema] == ["type", "name"]
    assert DEVICE_TYPES == ["solar", "battery", "heat_pump", "ev_charger", "car", "other"]


@pytest.mark.parametrize("path", ["strings.json", "translations/en.json", "translations/sv.json"])
def test_every_form_has_its_texts(path):
    """Each field has a label, flat and in its group, in setup and Configure."""
    import json
    from pathlib import Path

    import custom_components.powerpilot as pkg

    texts = json.loads((Path(pkg.__file__).parent / path).read_text(encoding="utf-8"))
    assert set(texts["options"]["step"]["init"]["menu_options"]) == {
        "price", "grid", "fuse", "devices", "cars", "notifications"
    }
    for part in ("config", "options"):
        for form, groups in FORM_GROUPS.items():
            step = texts[part]["step"][form]
            assert list(step["sections"]) == list(groups)
            for name, (keys, _folded_) in groups.items():
                group = step["sections"][name]
                assert group["name"]
                assert group["data"] == {k: step["data"][k] for k in keys}
                assert group.get("data_description", {}) == {
                    k: step["data_description"][k] for k in keys if k in step["data_description"]
                }
        for step in ("price", "prices", "prices_sell", "notifications"):
            assert texts[part]["step"][step]["title"]


async def test_setup_ends_with_the_phones(hass):
    """v0.122.0: only when Home Assistant knows a phone."""
    hass.services.async_register("notify", "mobile_app_pixel", lambda call: None)
    result = await _to_devices(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"action": "done"})
    assert result["step_id"] == "notifications"
    result = await _answer(hass, result, {"notify_services": ["mobile_app_pixel"]})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"]["notify_services"] == ["mobile_app_pixel"]


async def test_options_notifications(hass):
    """v0.22.0: the phones that get notifications."""
    hass.services.async_register("notify", "mobile_app_pixel", lambda call: None)
    hass.services.async_register("notify", "persistent_notification", lambda call: None)
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot"}, options={"kept": 1},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "notifications")
    assert result["step_id"] == "notifications"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"notify_services": ["mobile_app_pixel"]}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options["notify_services"] == ["mobile_app_pixel"]
    assert entry.options["kept"] == 1



async def test_options_prices_buy_and_sell(hass):
    """Configure -> Electricity price (v0.40.0): the buy parts, then the sell parts and
    the high-load window."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.nordpool",
              CONF_PRICE_ADDITION: 0.48, CONF_PRICE_VAT: 25},
        options={"kept": 1},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "price")
    result = await _answer(hass, result, {CONF_PRICE_SENSOR: "sensor.nordpool"}, options=True)
    assert result["step_id"] == "prices"
    # The old addition is shown as the markup with VAT (same buy price).
    defaults = {
        str(key): key.default() for key in result["data_schema"].schema
        if callable(getattr(key, "default", None))
    }
    assert defaults[CONF_BUY_MARKUP] == 0.6
    assert defaults[CONF_PRICE_VAT] == 25
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_PRICE_VAT: 25, CONF_BUY_MARKUP: 0.125, CONF_BUY_GRID_FEE: 0.26,
         CONF_BUY_ENERGY_TAX: 0.45},
    )
    assert result["step_id"] == "prices_sell"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SELL_BENEFIT_HIGH: 0.063, CONF_SELL_BENEFIT_LOW: 0.051,
         CONF_PEAK_MONTHS: ["1", "2", "3", "11", "12"],
         CONF_PEAK_WEEKDAYS: ["mon", "tue", "wed", "thu", "fri"],
         CONF_PEAK_START: "06:00", CONF_PEAK_END: "22:00",
         CONF_PEAK_HOLIDAYS_LOW: True},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    o = entry.options
    assert o[CONF_BUY_MARKUP] == 0.125 and o[CONF_BUY_GRID_FEE] == 0.26
    assert o[CONF_BUY_ENERGY_TAX] == 0.45 and o[CONF_BUY_GRID_FEE_LOW] is None
    assert o[CONF_PRICE_ADDITION] == 0.0
    assert o[CONF_SELL_BENEFIT_HIGH] == 0.063 and o[CONF_SELL_BENEFIT_LOW] == 0.051
    assert o[CONF_PEAK_MONTHS] == ["1", "2", "3", "11", "12"]
    assert o[CONF_PEAK_START] == "06:00" and o[CONF_PEAK_END] == "22:00"
    assert o["kept"] == 1


# ---------- only what fits a field (v0.126.0) ----------


def _units(hass):
    for entity, unit in (
        ("sensor.meter", "kWh"), ("sensor.meter_wh", "Wh"), ("sensor.watt", "W"),
        ("sensor.amps", "A"), ("sensor.price", "SEK/kWh"), ("sensor.plain", None),
    ):
        hass.states.async_set(entity, "10", {"unit_of_measurement": unit} if unit else {})


def _listed(result, key):
    return next(
        part.config["include_entities"]
        for marker, part in _fields(result["data_schema"]).items() if str(marker) == key
    )


async def test_fields_list_only_what_fits(hass):
    _units(hass)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_EXPORT_ENERGY: "sensor.watt",
    })
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "grid")
    assert _listed(result, CONF_GRID_POWER) == ["sensor.watt"]
    assert _listed(result, CONF_GRID_IMPORT_ENERGY) == ["sensor.meter", "sensor.meter_wh"]
    # A wrong one picked before still shows, so it can be seen and changed.
    assert "sensor.watt" in _listed(result, CONF_GRID_EXPORT_ENERGY)
    # ... and is refused, with the unit in the text.
    result = await _answer(hass, result, {CONF_GRID_EXPORT_ENERGY: "sensor.watt"}, options=True)
    assert result["type"] == FlowResultType.FORM and result["step_id"] == "grid"
    assert set(result["errors"].values()) == {"wrong_unit"}
    assert result["description_placeholders"]["wrong"] == "sensor.watt: W → kWh / Wh / MWh"
    result = await _answer(hass, result, {CONF_GRID_EXPORT_ENERGY: "sensor.meter"}, options=True)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_GRID_EXPORT_ENERGY] == "sensor.meter"


async def test_wrong_unit_in_the_fuse_and_price_steps(hass):
    _units(hass)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_PHASE_CURRENTS[0]: "sensor.watt",
        CONF_PRICE_SENSOR: "sensor.watt",
    })
    entry.add_to_hass(hass)
    for step, key, right in (
        ("fuse", CONF_PHASE_CURRENTS[0], "sensor.amps"),
        ("price", CONF_PRICE_SENSOR, "sensor.price"),
    ):
        result = await _options_menu(hass, entry, step)
        assert right in _listed(result, key)
        result = await _answer(hass, result, {key: "sensor.watt"}, options=True)
        assert result["step_id"] == step
        assert set(result["errors"].values()) == {"wrong_unit"}


async def test_wrong_unit_in_a_device(hass):
    _units(hass)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_HP_RUNNING: "switch.hp", CONF_HP_ENERGY: "sensor.watt",
    })
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "devices")
    for answer in ({"action": "edit:0"}, {"name": "Pump", "type": "heat_pump"}):
        result = await hass.config_entries.options.async_configure(result["flow_id"], answer)
    listed = _listed(result, CONF_HP_ENERGY)
    assert "sensor.watt" in listed and "sensor.plain" not in listed
    answers = {CONF_HP_RUNNING: "switch.hp", CONF_HP_ENERGY: "sensor.watt"}
    result = await _answer(hass, result, answers, options=True)
    assert result["step_id"] == "device_heat_pump"
    assert set(result["errors"].values()) == {"wrong_unit"}
    assert result["description_placeholders"]["wrong"].startswith("sensor.watt: W")
    answers[CONF_HP_ENERGY] = "sensor.meter"
    result = await _answer(hass, result, answers, options=True)
    assert result["step_id"] == "devices"
