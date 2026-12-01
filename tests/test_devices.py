"""The device list (pure)."""
from __future__ import annotations

from custom_components.powerpilot.const import (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
    CONF_BATTERY_MAX_POWER,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_HOUSE_DEVICES_MOVED,
    CONF_SOLAR_FORECAST_TODAY,
    CONF_SOLAR_FORECAST_TOMORROW,
    CONF_SOLAR_POWER,
    has_planner,
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_POWER,
    CONF_DEVICES,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
)
from custom_components.powerpilot.devices import (
    battery_status,
    effective_config,
    solar_status,
    type_error,
    charger_status,
    clean_device,
    device_errors,
    device_status,
    devices_from_config,
    make_slug,
    name_error,
    slugify,
)


def test_slugify():
    assert slugify("Värmepump 2") == "varmepump_2"
    assert slugify("  Garage / Easee!  ") == "garage_easee"
    assert slugify("åäö") == "aao"
    assert slugify("!!!") == ""


def test_make_slug_avoids_taken_and_reserved():
    assert make_slug("Heat pump", "heat_pump", []) == "heat_pump"
    assert make_slug("Heat pump", "heat_pump", ["heat_pump"]) == "heat_pump_2"
    assert make_slug("Heat pump", "heat_pump", ["heat_pump", "heat_pump_2"]) == "heat_pump_3"
    assert make_slug("???", "other", []) == "other"
    # PowerPilot's own sensors.
    assert make_slug("House", "other", []) == "house_2"
    assert make_slug("Price", "other", []) == "price_2"


def test_old_heat_pump_becomes_a_device():
    config = {CONF_HP_RUNNING: "switch.hp", CONF_HP_POWER: "sensor.hp_power"}
    (device,) = devices_from_config(config)
    assert device["slug"] == "heat_pump"
    assert device["type"] == "heat_pump"
    assert device["name"] == "Heat pump"
    assert device[CONF_HP_RUNNING] == "switch.hp"
    assert device[CONF_HP_POWER] == "sensor.hp_power"


def test_no_heat_pump_no_devices():
    assert devices_from_config({}) == []
    assert devices_from_config({CONF_HP_RUNNING: None}) == []


def test_a_stored_list_wins_even_when_empty():
    assert devices_from_config({CONF_DEVICES: [], CONF_HP_RUNNING: "switch.hp"}) == []


def test_stored_devices_are_cleaned():
    stored = [
        {"name": "Garage", "type": "ev_charger", "slug": "garage",
         CONF_DEVICE_POWER: "sensor.ev", "junk": 1},
        {"name": "Copy", "type": "other", "slug": "garage"},   # same slug
        {"name": "Bad type", "type": "toaster", "slug": "x"},
        {"name": "No slug", "type": "other"},
        "not a dict",
    ]
    (device,) = devices_from_config({CONF_DEVICES: stored})
    assert device == {
        "name": "Garage", "type": "ev_charger", "slug": "garage",
        CONF_DEVICE_POWER: "sensor.ev", "charger_status": None, CONF_DEVICE_ENERGY: None,
        "charger_current": None, "charger_switch": None,
        # v0.17.0: start / stop buttons, power and current per phase, model.
        "charger_start_button": None, "charger_stop_button": None,
        "charging_power_l2": None, "charging_power_l3": None,
        "charger_current_l1": None, "charger_current_l2": None, "charger_current_l3": None,
        "charger_model": "generic",
        # The charger's facts (0 = the charger's default).
        "charger_phases": 0.0, "charger_min_a": 0.0, "charger_max_a": 0.0,
        # v0.50.0: its colour on the page, the first free one.
        "color": "orange",
    }


def test_a_charger_car_level_becomes_a_car():
    stored = [{"name": "Garage", "type": "ev_charger", "slug": "garage",
               CONF_DEVICE_POWER: "sensor.ev", "car_soc": "sensor.soc", "car_capacity": 75}]
    charger, car = devices_from_config({CONF_DEVICES: stored})
    assert "car_soc" not in charger
    assert car["type"] == "car" and car["slug"] == "car" and car["name"] == "Car"
    assert car["car_soc"] == "sensor.soc" and car["car_battery_kwh"] == 75.0
    # Not again once a car exists.
    assert len(devices_from_config({CONF_DEVICES: stored + [
        {"name": "Volvo", "type": "car", "slug": "volvo"}]})) == 2


def test_clean_device_without_name_uses_the_slug():
    assert clean_device({"type": "other", "slug": "pool"})["name"] == "pool"


def test_device_errors():
    assert device_errors("heat_pump", {}) == {CONF_HP_RUNNING: "running_required"}
    assert device_errors("heat_pump", {CONF_HP_RUNNING: "switch.hp"}) == {}
    assert device_errors("other", {}) == {CONF_DEVICE_POWER: "power_or_energy_required"}
    assert device_errors("ev_charger", {CONF_DEVICE_ENERGY: "sensor.e"}) == {}
    assert device_errors("ev_charger", {CONF_DEVICE_ENERGY: "sensor.e",
                                        "charger_start_button": "button.go"}) == {
        "charger_stop_button": "buttons_both_required"}
    assert device_errors("car", {}) == {}


def test_name_error():
    assert name_error("", []) == "name_required"
    assert name_error("Pool", ["pool"]) == "name_exists"
    assert name_error("Pool", ["Sauna"]) is None


def test_statuses():
    assert charger_status(None, 100) == "unknown"
    assert charger_status(50, 100) == "idle"
    assert charger_status(7000, 100) == "charging"
    # v0.62.1: with a status sensor, EV Smart Charger's words.
    assert charger_status(7000, 100, "available", True) == "charging"
    assert charger_status(0, 100, "charger_free", True) == "no_car"
    assert charger_status(0, 100, "not connected", True) == "no_car"
    assert charger_status(0, 100, "charger_end", True) == "complete"
    assert charger_status(0, 100, "Finishing", True) == "complete"
    assert charger_status(0, 100, "suspended_ev", True) == "connected"
    assert charger_status(0, 100, "Preparing", True) == "connected"
    assert charger_status(None, 100, "unavailable", True) == "offline"
    assert charger_status(None, 100, None, True) == "offline"
    assert charger_status(None, 100, "charging", True) == "connected"
    assert device_status(None, 5) == "unknown"
    assert device_status(2, 5) == "off"
    assert device_status(800, 5) == "on"


OLD_HOUSE = {
    CONF_SOLAR_POWER: "sensor.solar",
    CONF_SOLAR_FORECAST_TODAY: "sensor.forecast",
    CONF_BATTERY_POWER: "sensor.batt",
    CONF_BATTERY_INVERT: True,
    CONF_BATTERY_SOC: "sensor.soc",
    CONF_BATTERY_CAPACITY: 10,
    CONF_BATTERY_MAX_POWER: 5,
    "price_sensor": "sensor.nordpool",
}


def test_old_solar_and_battery_become_devices():
    devices = devices_from_config({CONF_DEVICES: [], **OLD_HOUSE})
    solar, battery = devices
    assert (solar["slug"], solar["type"], solar["name"]) == ("solar", "solar", "Solar")
    assert solar[CONF_SOLAR_FORECAST_TODAY] == ["sensor.forecast"]
    assert solar[CONF_SOLAR_FORECAST_TOMORROW] is None
    assert (battery["slug"], battery["type"]) == ("battery", "battery")
    assert battery[CONF_BATTERY_INVERT] is True
    assert battery[CONF_BATTERY_MAX_CHARGE] == 5
    assert battery[CONF_BATTERY_MAX_DISCHARGE] == 5
    # Once the list is saved the old keys are not used again.
    assert devices_from_config({CONF_DEVICES: [], CONF_HOUSE_DEVICES_MOVED: True, **OLD_HOUSE}) == []
    # A stored battery device wins over the old keys.
    stored = [{"name": "B", "type": "battery", "slug": "b", CONF_BATTERY_SOC: "sensor.x"}]
    types = [d["type"] for d in devices_from_config({CONF_DEVICES: stored, **OLD_HOUSE})]
    assert types == ["battery", "solar"]


def test_effective_config_from_devices():
    devices = devices_from_config({CONF_DEVICES: [], **OLD_HOUSE})
    devices.append(clean_device({
        "name": "Garage roof", "type": "solar", "slug": "garage_roof",
        CONF_SOLAR_POWER: "sensor.garage", CONF_SOLAR_FORECAST_TODAY: ["sensor.f2"],
    }))
    config = effective_config({CONF_DEVICES: [], **OLD_HOUSE}, devices)
    assert config[CONF_SOLAR_POWER] == ["sensor.solar", "sensor.garage"]
    assert config[CONF_SOLAR_FORECAST_TODAY] == ["sensor.forecast", "sensor.f2"]
    assert config[CONF_BATTERY_SOC] == "sensor.soc"
    assert config[CONF_BATTERY_INVERT] is True
    assert config[CONF_BATTERY_MAX_CHARGE] == 5
    assert has_planner(config)


def test_effective_config_without_solar_or_battery():
    config = effective_config({CONF_HOUSE_DEVICES_MOVED: True, **OLD_HOUSE}, [])
    assert config[CONF_SOLAR_POWER] is None
    assert config[CONF_SOLAR_FORECAST_TODAY] is None
    assert config[CONF_BATTERY_SOC] is None
    assert config[CONF_BATTERY_INVERT] is False
    assert not has_planner(config)


def test_solar_and_battery_errors_and_statuses():
    assert device_errors("solar", {}) == {CONF_SOLAR_POWER: "power_or_energy_required"}
    assert device_errors("solar", {CONF_SOLAR_POWER: "sensor.s"}) == {}
    assert device_errors("battery", {CONF_BATTERY_CAPACITY: 10}) == {
        CONF_BATTERY_POWER: "power_or_level_required"
    }
    assert device_errors("battery", {CONF_BATTERY_SOC: "sensor.soc"}) == {}
    one = [{"type": "battery", "slug": "b", "name": "B"}]
    assert type_error("battery", one, None) == "battery_exists"
    assert type_error("battery", one, 0) is None
    assert type_error("solar", one, None) is None
    assert battery_status(500, 30) == "charging"
    assert battery_status(-500, 30) == "discharging"
    assert battery_status(10, 30) == "idle"
    assert battery_status(None, 30) == "unknown"
    assert solar_status(1000, 30) == "producing"
    assert solar_status(0, 30) == "idle"


def test_battery_balancing_with_one_power_sensor():
    """v0.27.0: the battery's own power sensor instead of three phases."""
    from custom_components.powerpilot.devices import battery_grid_charge_a

    base = {"battery_power": "sensor.bp", "battery_self_balancing": True}
    assert device_errors("battery", base) == {}
    assert device_errors("battery", {"battery_soc": "sensor.soc", "battery_self_balancing": True}) == {
        "battery_power": "battery_balance_power_required"}
    # Some phase sensors but not all: still all three.
    assert device_errors("battery", {**base, "battery_phase_power_l1": "sensor.b1"}) == {
        "battery_phase_power_l2": "battery_phase_required"}
    # v0.29.0: the power sensor is L1, then L2 and L3 both or neither.
    assert device_errors("battery", {**base, "battery_phase_power_l3": "sensor.b3"}) == {
        "battery_phase_power_l2": "battery_phase_required"}
    assert device_errors("battery", {
        **base, "battery_phase_power_l2": "sensor.b2", "battery_phase_power_l3": "sensor.b3",
    }) == {}
    # 6.9 kW charging, all from the grid: 10 A per phase.
    assert battery_grid_charge_a(6900, 8000) == 10
    # Solar gives part of it: only what the grid gives counts.
    assert battery_grid_charge_a(6900, 3450) == 5
    assert battery_grid_charge_a(6900, -500) == 0
    assert battery_grid_charge_a(-3000, 2000) == 0          # discharging
    assert battery_grid_charge_a(6900, None) == 10
    assert battery_grid_charge_a(None, 1000) is None
