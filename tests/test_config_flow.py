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
    CONF_SELL_BENEFIT_HIGH,
    CONF_SELL_BENEFIT_LOW,
    CONF_SOLAR_POWER,
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_POWER,
    CONF_DEVICES,
    CONF_HP_ENERGY,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
    DOMAIN,
)


async def _to_devices(hass, house=None, price=None):
    """Walk name -> grid -> price; return the device list."""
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
        result["flow_id"], {"name": "My house"}
    )
    assert result["step_id"] == "house"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GRID_POWER: "sensor.grid"}
    )
    assert result["step_id"] == "price"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_PRICE_SENSOR: "sensor.nordpool"},
    )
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
    # The price parts live under Configure -> Prices (v0.40.0).
    assert CONF_PRICE_ADDITION not in result["data"]
    assert CONF_PRICE_VAT not in result["data"]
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
    assert result["errors"] == {CONF_BATTERY_POWER: "power_or_level_required"}


async def test_heat_pump_needs_running(hass):
    """v0.27.0: running is a required field (Home Assistant marks it with an
    asterisk and refuses the form without it)."""
    import voluptuous as vol

    result = await _to_devices(hass)
    flow = hass.config_entries.flow
    result = await flow.async_configure(result["flow_id"], {"action": "add"})
    result = await flow.async_configure(result["flow_id"], {"name": "Heat pump", "type": "heat_pump"})
    assert result["step_id"] == "device_heat_pump"
    markers = {str(k): k for k in result["data_schema"].schema}
    assert isinstance(markers[CONF_HP_RUNNING], vol.Required)
    assert not isinstance(markers[CONF_HP_POWER], vol.Required)
    with pytest.raises(vol.Invalid):
        await flow.async_configure(result["flow_id"], {CONF_HP_POWER: "sensor.hp_power"})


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
    assert result["menu_options"] == ["devices", "cars", "house", "prices", "notifications"]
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
        result["flow_id"], {CONF_PRICE_SENSOR: "sensor.nordpool"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_GRID_INVERT] is True
    assert entry.options[CONF_PRICE_SENSOR] == "sensor.nordpool"
    # Load balancing (v0.18.0): show and limit, hard limit 10 A by default.
    assert entry.options["fuse_mode"] == "adjust"
    assert entry.options["fuse_hard_trip"] == 10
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
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_DEVICE_POWER: "sensor.ev", "charger_start_button": "button.go",
                            "charger_model": "tuya"}
    )
    assert result["errors"] == {"charger_stop_button": "buttons_both_required"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_DEVICE_POWER: "sensor.ev", "charger_start_button": "button.go",
                            "charger_stop_button": "button.halt", "charger_model": "tuya"}
    )
    assert result["step_id"] == "devices"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "done"}
    )
    (garage,) = entry.options[CONF_DEVICES]
    assert garage["charger_model"] == "tuya"
    assert garage["charger_stop_button"] == "button.halt"


async def test_fuse_mode_display(hass):
    result = await _to_devices(
        hass, house={"main_fuse": 20, "fuse_mode": "display", "fuse_hard_trip": 5}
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
    assert result["errors"] == {"battery_phase_power_l3": "battery_phase_required"}


def test_total_or_l1_fields_are_grouped():
    """v0.29.0: L2 and L3 follow their total-or-L1 field; the battery's
    old first phase sensor shows only when an older setup has it."""
    from custom_components.powerpilot.config_flow import device_entities_schema

    charger = [str(k) for k in device_entities_schema("ev_charger").schema]
    assert charger[:6] == [
        "device_power", "charging_power_l2", "charging_power_l3",
        "charger_current_l1", "charger_current_l2", "charger_current_l3",
    ]
    battery = [str(k) for k in device_entities_schema("battery").schema]
    assert battery[:4] == [
        "battery_power", "battery_phase_power_l2", "battery_phase_power_l3", "battery_soc",
    ]
    assert "battery_phase_power_l1" not in battery
    assert "battery_phase_invert" not in battery
    legacy = [str(k) for k in device_entities_schema(
        "battery", {"battery_phase_power_l1": "sensor.b1"}).schema]
    assert legacy[:2] == ["battery_power", "battery_phase_power_l1"]
    assert "battery_phase_invert" in legacy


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
    """Configure -> Prices (v0.40.0): the buy parts, then the sell parts and
    the high-load window."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.nordpool",
              CONF_PRICE_ADDITION: 0.48, CONF_PRICE_VAT: 25},
        options={"kept": 1},
    )
    entry.add_to_hass(hass)
    result = await _options_menu(hass, entry, "prices")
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
