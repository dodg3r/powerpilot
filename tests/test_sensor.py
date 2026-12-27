"""Sensors follow the mapped entities."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
    CONF_BATTERY_MAX_POWER,
    CONF_BATTERY_SOC,
    CONF_GRID_POWER,
    CONF_PRICE_ADDITION,
    CONF_PRICE_SENSOR,
    CONF_PRICE_VAT,
    CONF_SOLAR_FORECAST_TODAY,
    CONF_SOLAR_POWER,
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_POWER,
    CONF_DEVICES,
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


def _registry_device(hass, entry, suffix=""):
    """The entry's Home Assistant device with this identifier, or None."""
    from homeassistant.helpers import device_registry as dr

    wanted = (DOMAIN, f"{entry.entry_id}{suffix}")
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    return next((d for d in devices if wanted in d.identifiers), None)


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
    hass.states.async_set("sensor.hp_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.hp_energy", "1001.5", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_heat_pump_status").state == "off"
    assert hass.states.get("sensor.powerpilot_heat_pump_energy_today").state == "1.5"


async def test_no_heat_pump_no_sensors(hass):
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    assert hass.states.get("sensor.powerpilot_heat_pump_status") is None
    house = hass.states.get("sensor.powerpilot_house")
    assert house is not None
    assert house.attributes["has_heat_pump"] is False
    assert hass.states.get("sensor.powerpilot_price") is None


async def test_devices_get_their_own_sensors(hass):
    hass.states.async_set("sensor.ev_power", "7.2", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.ev_status", "charging")
    hass.states.async_set("sensor.pool_energy", "50", {"unit_of_measurement": "kWh"})
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_DEVICES: [
            {"name": "Garage", "type": "ev_charger", "slug": "garage",
             CONF_DEVICE_POWER: "sensor.ev_power", "charger_status": "sensor.ev_status"},
            {"name": "Pool", "type": "other", "slug": "pool",
             CONF_DEVICE_ENERGY: "sensor.pool_energy"},
        ],
    })
    garage = hass.states.get("sensor.powerpilot_garage_status")
    assert garage.state == "charging"
    assert garage.attributes["charger_status"] == "charging"
    assert garage.attributes["device_type"] == "ev_charger"
    assert hass.states.get("sensor.powerpilot_garage_power").state == "7200.0"
    pool = hass.states.get("sensor.powerpilot_pool_status")
    assert pool.state == "unknown"  # no power yet, the meter has not stepped
    assert hass.states.get("sensor.powerpilot_pool_energy_today").state == "0.0"
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["has_heat_pump"] is False
    assert [d["slug"] for d in house.attributes["devices"]] == ["garage", "pool"]
    assert house.attributes["devices"][0]["power_w"] == 7200.0

    # v0.62.1: not drawing, the charger's own status says which state.
    hass.states.async_set("sensor.ev_power", "0", {"unit_of_measurement": "kW"})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_garage_status").state == "connected"
    hass.states.async_set("sensor.ev_status", "Available")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_garage_status").state == "no_car"


async def test_old_heat_pump_keeps_its_ids_as_a_device(hass):
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    hass.states.async_set("switch.hp", "on")
    entry = await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp"})
    entity = er.async_get(hass).async_get("sensor.powerpilot_heat_pump_status")
    assert entity.unique_id == f"{entry.entry_id}_heat_pump_status"
    registry = dr.async_get(hass)
    device = registry.async_get(entity.device_id)
    assert device.name == "Heat pump"
    main = _registry_device(hass, entry)
    assert device.via_device_id == main.id
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["devices"][0]["slug"] == "heat_pump"


def test_via_link_follows_home_assistant():
    from custom_components.powerpilot.device import via_link

    # Home Assistant 2026.9 and later: the registry id, never identifiers.
    assert via_link("e1", "abc", supported=True) == {"via_device_id": "abc"}
    assert via_link("e1", None, supported=True) == {}
    # Older versions only know identifiers.
    assert via_link("e1", "abc", supported=False) == {"via_device": (DOMAIN, "e1")}


async def test_removed_device_leaves_home_assistant(hass):
    hass.states.async_set("switch.hp", "on")
    entry = await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp"})
    assert _registry_device(hass, entry, "_heat_pump")
    hass.config_entries.async_update_entry(entry, options={CONF_DEVICES: []})
    await hass.async_block_till_done()
    assert _registry_device(hass, entry, "_heat_pump") is None
    assert _registry_device(hass, entry) is not None
    assert hass.states.get("sensor.powerpilot_heat_pump_status") is None


async def test_house_sensor(hass):
    hass.states.async_set("sensor.grid", "-800", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.solar", "3.0", {"unit_of_measurement": "kW"})
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_SOLAR_POWER: "sensor.solar",
        CONF_HP_RUNNING: None,
    })
    house = hass.states.get("sensor.powerpilot_house")
    assert house.state == "2200.0"
    assert house.attributes["grid_w"] == -800
    assert house.attributes["situation"] == "solar_export"
    assert house.attributes["has_solar"] is True
    hass.states.async_set("sensor.grid", "1500", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_house").state == "4500.0"


async def test_price_sensor(hass):
    today = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
    raw = [
        {"start": (today + timedelta(hours=h)).isoformat(), "value": 1.0 + h / 10}
        for h in range(24)
    ]
    hass.states.async_set(
        "sensor.nordpool", "1.0", {"raw_today": raw, "unit_of_measurement": "SEK/kWh"}
    )
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_PRICE_ADDITION: 0.5,
        CONF_PRICE_VAT: 25,
        CONF_HP_RUNNING: None,
    })
    price = hass.states.get("sensor.powerpilot_price")
    hour = dt_util.now().hour
    assert float(price.state) == round((1.0 + hour / 10 + 0.5) * 1.25, 3)
    assert price.attributes["unit_of_measurement"] == "SEK/kWh"
    assert len(price.attributes["hours"]) == 24 - hour
    assert price.attributes["source"] == "attributes"


async def test_buy_and_sell_price_sensors(hass):
    """v0.40.0: buy and sell prices from their parts."""
    today = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
    raw = [
        {"start": (today + timedelta(hours=h)).isoformat(), "value": 1.0 + h / 10}
        for h in range(24)
    ]
    hass.states.async_set(
        "sensor.nordpool", "1.0", {"raw_today": raw, "unit_of_measurement": "SEK/kWh"}
    )
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_PRICE_VAT: 25,
        "buy_markup": 0.125,
        "buy_grid_fee": 0.26,
        "buy_energy_tax": 0.45,
        "sell_grid_benefit_high": 0.063,
        "sell_grid_benefit_low": 0.051,
        # No high-load months: every hour is low load.
        "peak_months": [],
        CONF_HP_RUNNING: None,
    })
    spot = 1.0 + dt_util.now().hour / 10
    price = hass.states.get("sensor.powerpilot_price")
    assert float(price.state) == pytest.approx(spot * 1.25 + 0.835, abs=1e-3)
    assert price.attributes["spot"] == pytest.approx(spot)
    assert price.attributes["parts"]["high_load"] is False
    assert price.attributes["hours"][0]["sell"] == pytest.approx(spot + 0.051, abs=1e-4)
    sell = hass.states.get("sensor.powerpilot_sell_price")
    assert float(sell.state) == pytest.approx(spot + 0.051, abs=1e-3)
    assert sell.attributes["grid_benefit"] == 0.051


def _price_state(hass):
    today = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
    raw = []
    for h in range(48):
        value = 3.0 if h % 24 in (7, 8, 17, 18, 19) else 1.0
        raw.append({"start": (today + timedelta(hours=h)).isoformat(), "value": value})
    hass.states.async_set(
        "sensor.nordpool",
        "1.0",
        {"raw_today": raw[:24], "raw_tomorrow": raw[24:], "unit_of_measurement": "SEK/kWh"},
    )


async def _shadow(hass):
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_battery_mode", "option": "shadow"},
        blocking=True,
    )
    await hass.async_block_till_done()


async def test_battery_plan_sensor(hass):
    _price_state(hass)
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "50")
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_BATTERY_SOC: "sensor.soc",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_BATTERY_CAPACITY: 10,
        CONF_BATTERY_MAX_POWER: 5,
        CONF_HP_RUNNING: None,
    })
    # The battery starts in read mode: no plan until shadow is picked.
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan.attributes["mode"] == "read"
    assert plan.attributes["reason"] == "read_mode"
    assert plan.attributes["hours"] == []
    assert hass.states.get("select.powerpilot_battery_mode").state == "read"
    await _shadow(hass)
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan is not None
    assert plan.state in ("idle", "charge", "solar", "discharge")
    assert plan.attributes["mode"] == "shadow"
    assert plan.attributes["hours"]
    assert {h["action"] for h in plan.attributes["hours"]} & {"charge", "discharge"}
    first = plan.attributes["hours"][0]
    assert {"start", "price", "level", "action", "reason", "soc", "load_kwh"} <= set(first)
    assert first["load_kwh"] == 1.0
    assert plan.attributes["load_average_kw"] == 1.0
    assert len(plan.attributes["load_profile"]["hours"]) == 24
    assert plan.attributes["max_cycles"] == 0
    assert plan.attributes["min_spread"] == 0
    assert plan.attributes["discharged_today_kwh"] == 0


async def test_battery_plan_without_level(hass):
    _price_state(hass)
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_BATTERY_SOC: "sensor.soc",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_BATTERY_CAPACITY: 10,
        CONF_BATTERY_MAX_POWER: 5,
        CONF_HP_RUNNING: None,
    })
    await _shadow(hass)
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan.attributes["reason"] == "no_soc"
    assert plan.attributes["hours"] == []


async def test_no_planner_without_size(hass):
    _price_state(hass)
    hass.states.async_set("sensor.soc", "50")
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_BATTERY_SOC: "sensor.soc",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_HP_RUNNING: None,
    })
    assert hass.states.get("sensor.powerpilot_battery_plan") is None


async def test_unload(hass):
    hass.states.async_set("switch.hp", "on")
    entry = await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp"})
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.entry_id not in hass.data[DOMAIN]


async def test_solar_forecast_sensors_are_summed(hass):
    from custom_components.powerpilot.battery_plan import BatteryPlanner

    hass.states.async_set("sensor.east", "4.5", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.west", "3000", {"unit_of_measurement": "Wh"})
    hass.states.async_set("sensor.broken", "unavailable")
    planner = BatteryPlanner(hass, {
        CONF_SOLAR_FORECAST_TODAY: ["sensor.east", "sensor.west", "sensor.broken"],
    })
    assert planner._forecast_kwh(CONF_SOLAR_FORECAST_TODAY) == 7.5
    single = BatteryPlanner(hass, {CONF_SOLAR_FORECAST_TODAY: "sensor.east"})
    assert single._forecast_kwh(CONF_SOLAR_FORECAST_TODAY) == 4.5
    none = BatteryPlanner(hass, {CONF_SOLAR_FORECAST_TODAY: ["sensor.broken"]})
    assert none._forecast_kwh(CONF_SOLAR_FORECAST_TODAY) is None


async def test_restore_keeps_the_load_estimate(hass):
    from custom_components.powerpilot.battery_plan import BatteryPlanner

    old = BatteryPlanner(hass, {})
    old.restore(1.8, [])  # v0.3.0 kept only a single average
    assert old.load.average_kw == 1.8
    assert old.load.estimate(12) == 1.8

    new = BatteryPlanner(hass, {})
    new.restore(1.8, [], {"average_kw": 1.1, "hours": [None] * 18 + [3.2] + [None] * 5})
    assert new.load.average_kw == 1.1
    assert new.load.estimate(18) == 3.2
    assert new.load.estimate(2) == 1.1


async def test_discharged_today_counts_finished_hours_of_today(hass):
    from custom_components.powerpilot.battery_plan import BatteryPlanner

    planner = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 5})
    now = dt_util.as_local(dt_util.parse_datetime("2026-11-26T15:30:00+01:00"))
    current = now.replace(minute=0)
    planner._history = [
        {"start": (current - timedelta(hours=1)).isoformat(), "battery_w": -2000},
        {"start": (current - timedelta(hours=2)).isoformat(), "battery_w": 1500},
        {"start": (current - timedelta(days=1)).isoformat(), "battery_w": -3000},
    ]
    assert planner._discharged_today(current) == 2.0


async def _setup_planner(hass, **extra):
    _price_state(hass)
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "50")
    return await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_BATTERY_SOC: "sensor.soc",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_BATTERY_CAPACITY: 10,
        CONF_BATTERY_MAX_CHARGE: 3,
        CONF_BATTERY_MAX_DISCHARGE: 5,
        CONF_HP_RUNNING: None,
        **extra,
    })


async def test_planner_settings_are_numbers(hass):
    await _setup_planner(hass, battery_max_cycles=1.5)  # kept by v0.5.0
    await _shadow(hass)
    level = hass.states.get("number.powerpilot_min_battery_level")
    cycles = hass.states.get("number.powerpilot_max_battery_cycles")
    spread = hass.states.get("number.powerpilot_min_price_spread")
    assert float(level.state) == 10
    assert float(cycles.state) == 1.5
    assert float(spread.state) == 0
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan.attributes["max_charge_kw"] == 3
    assert plan.attributes["max_discharge_kw"] == 5

    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_min_price_spread", "value": 0.25},
        blocking=True,
    )
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_min_battery_level", "value": 20},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert float(hass.states.get("number.powerpilot_min_price_spread").state) == 0.25
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan.attributes["min_spread"] == 0.25
    assert plan.attributes["min_soc"] == 20
    assert all(h["soc"] >= 20 for h in plan.attributes["hours"])


async def test_battery_energy_in_kwh(hass):
    """v0.36.0: the level and the battery size give the energy in kWh."""
    await _setup_planner(hass)
    await _shadow(hass)
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["battery_energy_kwh"] == 5.0
    battery = hass.states.get("sensor.powerpilot_battery_status")
    assert battery.attributes["capacity_kwh"] == 10
    assert battery.attributes["stored_kwh"] == 5.0
    assert battery.attributes["usable_kwh"] == 4.0
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    hours = plan.attributes["hours"]
    assert hours
    for h in hours:
        assert h["soc_kwh"] == round(h["soc"] / 100 * 10, 2)


async def test_no_setting_numbers_without_planner(hass):
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    assert hass.states.get("number.powerpilot_max_battery_cycles") is None


async def test_control_mode_is_not_offered(hass):
    await _setup_planner(hass)
    mode = hass.states.get("select.powerpilot_battery_mode")
    assert mode.attributes["options"] == ["read", "shadow"]
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_battery_mode", "option": "shadow"},
        blocking=True,
    )
    assert hass.states.get("select.powerpilot_battery_mode").state == "shadow"


async def test_battery_strategy_select(hass):
    """v0.43.0: Self-use First by default; the strategy and its settings
    reach the planner and the plan sensor."""
    entry = await _setup_planner(hass)
    await _shadow(hass)
    st = hass.states.get("select.powerpilot_battery_strategy")
    assert st.state == "self_use"
    assert st.attributes["options"] == ["self_use", "balanced", "profit", "inverter"]
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_battery_strategy", "option": "profit"},
        blocking=True,
    )
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_battery_reserve_level", "value": 40},
        blocking=True,
    )
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_battery_wear_cost", "value": 0.2},
        blocking=True,
    )
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub.planner.spec.strategy == "profit"
    assert hub.planner.spec.reserve_soc == 40
    assert hub.planner.spec.wear_cost == 0.2
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan.attributes["strategy"] == "profit"
    assert plan.attributes["reserve_soc"] == 40
    for h in plan.attributes["hours"]:
        assert "battery_export_kwh" in h
        assert h["battery_house_kwh"] >= 0


async def test_no_main_mode_and_inverter_ai_is_read(hass):
    """v0.73.0: the main mode PowerPilot AI / Manual is gone, PowerPilot
    always plans; the inverter's own AI is Read since v0.69.0."""
    entry = await _setup_planner(hass)
    await _shadow(hass)
    assert hass.states.get("select.powerpilot_main_mode") is None
    assert "inverter" in hass.states.get("select.powerpilot_battery_strategy").attributes["options"]
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_battery_strategy", "option": "profit"},
        blocking=True,
    )
    await hass.async_block_till_done()
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert "main_mode" not in plan.attributes
    assert plan.attributes["strategy"] == "profit"
    assert plan.attributes["hours"]
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_battery_strategy", "option": "inverter"},
        blocking=True,
    )
    await hass.async_block_till_done()
    # v0.69.0: no decision with the inverter's own AI, PowerPilot plans in
    # the background with the default profile (Profit Max).
    # v0.70.0: its hours are shown as PowerPilot's suggestion.
    # v0.93.5: shown as Shadow (Read before); still no decision.
    assert hass.states.get("select.powerpilot_battery_mode").state == "shadow"
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan.attributes["reason"] == "inverter_ai"
    assert plan.state in ("unknown", None)
    assert plan.attributes["suggestion"] is True
    assert plan.attributes["hours"]
    assert plan.attributes["suggestion_action"] in ("charge", "discharge", "idle", "solar", "sell")
    assert plan.attributes["saving"] is None
    # No decision for the notices: nothing about the plan is sent.
    hub = hass.data["powerpilot"][entry.entry_id]
    view = hub._battery_view()
    assert view is not None and view.action is None
    learning = plan.attributes["inverter_learning"]
    assert learning["learning"] is True
    assert learning["profile_name"] == "Profit Max"
    assert learning["strategy"] == "profit"
    assert learning["state"] == "needs_data"
    profile = hass.states.get("select.powerpilot_inverter_profile")
    assert profile.state == "Profit Max"
    assert profile.attributes["options"] == ["Profit Max"]
    planner = hass.data["powerpilot"][entry.entry_id].planner
    assert planner._hour_plan is not None  # planned in the background


async def test_house_picture_select(hass):
    """The house picture: since v0.72.0 the 3D house, since v0.82.0 Neon
    glass by default; the gabled house and the villa removed in v0.84.0."""
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    style = hass.states.get("select.powerpilot_house_style")
    assert style.state == "neon"
    assert style.attributes["options"] == ["neon", "iso"]
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_house_style", "option": "iso"},
        blocking=True,
    )
    assert hass.states.get("select.powerpilot_house_style").state == "iso"


@pytest.mark.parametrize("saved", ["villa", "gabled"])
async def test_removed_house_picture_restores_as_neon(hass, saved):
    """v0.84.0: a saved gabled house or villa comes back as Neon glass."""
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache

    mock_restore_cache(hass, [State("select.powerpilot_house_style", saved)])
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    assert hass.states.get("select.powerpilot_house_style").state == "neon"


async def test_price_chart_ceiling_number(hass):
    """v0.88.0: the price charts' ceiling, 3 by default, kept over a
    restart, only read by the page."""
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    ceiling = hass.states.get("number.powerpilot_price_chart_ceiling")
    assert float(ceiling.state) == 3.0
    assert ceiling.attributes["min"] == 0.5 and ceiling.attributes["step"] == 0.5
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_price_chart_ceiling", "value": 4},
        blocking=True,
    )
    assert float(hass.states.get("number.powerpilot_price_chart_ceiling").state) == 4.0


async def test_price_chart_ceiling_restored(hass):
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache

    mock_restore_cache(hass, [State("number.powerpilot_price_chart_ceiling", "5.5")])
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    assert float(hass.states.get("number.powerpilot_price_chart_ceiling").state) == 5.5


async def test_price_chart_green_line_number(hass):
    """v0.90.0: the price charts' green line, 0 (none) by default, kept
    over a restart, only read by the page."""
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache

    mock_restore_cache(hass, [State("number.powerpilot_price_chart_green_line", "1.75")])
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    line = hass.states.get("number.powerpilot_price_chart_green_line")
    assert float(line.state) == 1.75
    assert line.attributes["min"] == 0 and line.attributes["step"] == 0.25
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_price_chart_green_line", "value": 2},
        blocking=True,
    )
    assert float(hass.states.get("number.powerpilot_price_chart_green_line").state) == 2.0


async def test_price_chart_green_line_default(hass):
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    assert float(hass.states.get("number.powerpilot_price_chart_green_line").state) == 0.0


async def test_finished_hour_goes_into_the_day(hass):
    from custom_components.powerpilot.battery_hour import HourAverage
    from custom_components.powerpilot.battery_plan import BatteryPlanner
    from custom_components.powerpilot.house import HouseSnapshot

    planner = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 5})
    start = dt_util.as_local(dt_util.parse_datetime("2026-11-26T18:00:00+01:00"))
    hour = HourAverage(start)
    # Grid 500 W while the battery gives 1500 W: without it 2000 W.
    hour.add(HouseSnapshot(grid_w=500, solar_w=None, battery_w=-1500, battery_soc=None, house_w=2000), 3600)
    planner._planned_saving = 2.5
    planner._close_hour(hour, None, {start: 2.0})
    day = planner._days[-1]
    assert day["date"] == start.date().isoformat()
    assert day["actual"] == 3.0
    assert day["planned"] == 2.5
    assert planner._history[-1]["saving_actual"] == 3.0


async def test_charge_plan_is_a_load_the_battery_does_not_cover(hass, monkeypatch):
    """PowerPilot's own charge plan (Shadow / Control) is a load in the
    battery plan; since v0.55.0 it is the only one (no EV Smart Charger
    charge plan sensor)."""
    from custom_components.powerpilot.ev_charge import EvPlan

    now_hour = dt_util.now().replace(minute=0, second=0, microsecond=0)
    # The dear hours 17-19 tomorrow are planned charging hours of the car.
    tomorrow = now_hour.replace(hour=0) + timedelta(days=1)
    planned = {tomorrow + timedelta(hours=h): 7.0 for h in (17, 18)}
    own = {"plan": planned}
    monkeypatch.setattr(EvPlan, "kwh_by_hour", lambda self: dict(own["plan"]))
    hass.states.async_set("sensor.ev_power", "0", {"unit_of_measurement": "W"})
    await _setup_planner(hass, **{CONF_DEVICES: [
        {"name": "Garage", "type": "ev_charger", "slug": "garage",
         CONF_DEVICE_POWER: "sensor.ev_power"},
    ]})
    await _shadow(hass)
    # A charger in Read has no plan of its own: nothing counts.
    assert hass.states.get("sensor.powerpilot_battery_plan").attributes["ev_kwh"] is None
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_garage_mode", "option": "shadow"},
        blocking=True,
    )
    await hass.async_block_till_done()
    covers = hass.states.get("switch.powerpilot_battery_covers_ev")
    assert covers.state == "off"
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan.attributes["covers_ev"] is False
    assert plan.attributes["ev_kwh"] == 14.0
    by_start = {datetime.fromisoformat(h["start"]): h for h in plan.attributes["hours"]}
    for start in planned:
        assert by_start[start]["ev_kwh"] == 7.0
    assert sum(h["ev_kwh"] for h in plan.attributes["hours"]) == 14.0
    garage = hass.states.get("sensor.powerpilot_garage_status")
    assert "planned_hours" not in garage.attributes

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.powerpilot_battery_covers_ev"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_battery_plan").attributes["covers_ev"] is True

    # A new charge plan is used at once.
    own["plan"] = {}
    hass.states.async_set("sensor.ev_power", "1", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_battery_plan").attributes["ev_kwh"] is None


async def test_price_sensor_keeps_prices_on_an_empty_read(hass):
    _price_state(hass)
    await _setup(hass, {"name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.nordpool", CONF_HP_RUNNING: None})
    hours = len(hass.states.get("sensor.powerpilot_price").attributes["hours"])
    assert hours > 0
    # The price sensor comes back without its price lists (not ready).
    hass.states.async_set("sensor.nordpool", "unavailable", {})
    await hass.async_block_till_done()
    price = hass.states.get("sensor.powerpilot_price")
    assert len(price.attributes["hours"]) == hours
    assert price.attributes["source"] == "attributes"
    assert price.attributes["price_sensor"] == "sensor.nordpool"


async def test_price_sensor_late_start(hass):
    await _setup(hass, {"name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.nordpool", CONF_HP_RUNNING: None})
    price = hass.states.get("sensor.powerpilot_price")
    assert price.attributes["source"] == "sensor_missing"
    assert price.attributes["hours"] == []
    _price_state(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_price").attributes["hours"]


async def test_debug_log_switch_off_by_default(hass):
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    switch = hass.states.get("switch.powerpilot_debug_log")
    assert switch.state == "off"
    assert switch.attributes["log_file"] is None


async def test_debug_log_is_on_from_the_start(hass, monkeypatch):
    """On before the restart: the file is on before the first price read,
    in old and new Home Assistant alike."""
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache

    from custom_components.powerpilot.hub import PowerPilotHub

    calls = []

    async def turned_on(self, enabled):
        calls.append(enabled)

    monkeypatch.setattr(PowerPilotHub, "async_set_debug_log", turned_on)
    mock_restore_cache(hass, [State("switch.powerpilot_debug_log", "on")])
    hub = PowerPilotHub(hass, "entry", {"name": "PowerPilot"})
    await hub._async_restore_debug_log()
    assert calls == [True]


async def test_simple_view_lock_switch(hass):
    """v0.66.0: off by default; only the page reads it."""
    await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: None})
    entity_id = "switch.powerpilot_simple_view_lock"
    assert hass.states.get(entity_id).state == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": entity_id}, blocking=True)
    assert hass.states.get(entity_id).state == "on"
    await hass.services.async_call("switch", "turn_off", {"entity_id": entity_id}, blocking=True)
    assert hass.states.get(entity_id).state == "off"


async def test_old_solar_and_battery_are_devices(hass):
    """v0.13.0: solar and battery set up before are devices; the battery's
    settings and plan sit on the battery device and keep their entity ids."""
    _price_state(hass)
    hass.states.async_set("sensor.grid", "-1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.solar", "3000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.batt", "1500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "60")
    entry = await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_SOLAR_POWER: "sensor.solar",
        "battery_power": "sensor.batt",
        CONF_BATTERY_SOC: "sensor.soc",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_BATTERY_CAPACITY: 10,
        CONF_BATTERY_MAX_POWER: 5,
    })
    battery = hass.states.get("sensor.powerpilot_battery_status")
    assert battery.state == "charging"
    assert battery.attributes["level"] == 60
    assert hass.states.get("sensor.powerpilot_battery_energy_today") is None
    solar = hass.states.get("sensor.powerpilot_solar_status")
    assert solar.state == "producing"
    house = hass.states.get("sensor.powerpilot_house")
    assert [d["type"] for d in house.attributes["devices"]] == ["solar", "battery"]
    assert house.attributes["has_battery"] is True
    assert house.attributes["solar_self_use_w"] == 2000
    assert house.attributes["export_w"] == 1000
    assert hass.states.get("sensor.powerpilot_battery_plan") is not None
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    ent = er.async_get(hass).async_get("select.powerpilot_battery_mode")
    device = dr.async_get(hass).async_get(ent.device_id)
    assert (DOMAIN, f"{entry.entry_id}_battery") in device.identifiers


async def test_solar_without_battery(hass):
    hass.states.async_set("sensor.grid", "-500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.roof", "2000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.f_today", "12.5")
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        "house_devices_moved": True,
        CONF_DEVICES: [
            {"name": "Roof", "type": "solar", "slug": "roof",
             CONF_SOLAR_POWER: "sensor.roof", CONF_SOLAR_FORECAST_TODAY: ["sensor.f_today"]},
        ],
    })
    roof = hass.states.get("sensor.powerpilot_roof_status")
    assert roof.state == "producing"
    assert roof.attributes["forecast_today_kwh"] == 12.5
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["has_solar"] is True
    assert house.attributes["has_battery"] is False
    assert house.attributes["solar_w"] == 2000
    assert house.attributes["solar_self_use_w"] == 1500
    assert house.state == "1500.0"
    assert hass.states.get("sensor.powerpilot_battery_plan") is None
    assert hass.states.get("select.powerpilot_battery_mode") is None
    # v0.15.0: solar's worth today, also without a battery.
    assert house.attributes["solar_today"]["self_use_kwh"] == 0.0
    assert isinstance(house.attributes["surplus_hours"], list)


async def test_heat_pump_schedule_has_solar_hours(hass):
    """v0.15.0: the schedule tells how many run hours sit on solar."""
    _price_state(hass)
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        "house_devices_moved": True,
        CONF_DEVICES: [
            {"name": "Heat pump", "type": "heat_pump", "slug": "hp", CONF_HP_RUNNING: "switch.hp"},
        ],
    })
    schedule = hass.states.get("sensor.powerpilot_hp_schedule")
    assert schedule.attributes["solar_hours"] == 0.0
    assert schedule.attributes["running_kw"] == 2.0
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["solar_today"] is None
    assert house.attributes["export_price"] is not None
    # v0.20.0: bought and sold today for the whole house, without solar too.
    assert house.attributes["grid_today"]["import_kwh"] == 0.0
    assert set(house.attributes["grid_today"]) == {
        "import_kwh", "import_cost", "export_kwh", "export_value", "source"
    }


async def test_plan_follows_the_outdoor_temperature(hass):
    """v0.14.0: the outdoor sensor and the weather forecast reach the plan."""
    _price_state(hass)
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "50")
    hass.states.async_set("sensor.outdoor", "-4.5")
    start = dt_util.now().replace(minute=0, second=0, microsecond=0)
    forecast = [
        {"datetime": (start + timedelta(hours=i)).isoformat(), "temperature": -5 - i}
        for i in range(6)
    ]
    hass.states.async_set("weather.home", "cloudy", {"forecast": forecast})
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_BATTERY_SOC: "sensor.soc",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_BATTERY_CAPACITY: 10,
        CONF_BATTERY_MAX_POWER: 5,
        "outdoor_temp": "sensor.outdoor",
        "weather_entity": "weather.home",
    })
    await _shadow(hass)
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan.attributes["outdoor_temperature"] == -4.5
    assert plan.attributes["load_slope_kw_per_c"] == 0.0
    hours = plan.attributes["hours"]
    assert hours[0]["temp"] == -4.5          # the temperature now
    assert hours[2]["temp"] == -7            # the forecast


async def test_house_shows_the_weather_temperature(hass):
    """v0.93.4: with only a weather entity picked the house view still has
    the outdoor temperature now (its temperature attribute)."""
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set(
        "weather.home", "cloudy", {"temperature": -3.2, "temperature_unit": "°C"}
    )
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        "weather_entity": "weather.home",
    })
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["outdoor_now"] == -3.2


async def test_history_is_kept_over_a_restart(hass, hass_storage):
    """v0.22.0: today's counters come back from the storage."""
    from homeassistant.util import dt as dt_util

    today = dt_util.now().date().isoformat()
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
                            data={"name": "PowerPilot", CONF_GRID_POWER: "sensor.grid"})
    hass_storage[f"{DOMAIN}.{entry.entry_id}.history"] = {
        "version": 1, "key": f"{DOMAIN}.{entry.entry_id}.history",
        "data": {"days": {"grid": {"day": today, "self_use_kwh": 4.5, "export_kwh": 2.0,
                                   "self_use_value": 9.0, "export_value": 1.0}}},
    }
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["grid_today"]["import_kwh"] == 4.5
    assert house.attributes["grid_today"]["export_kwh"] == 2.0


async def test_notifications_go_to_the_phones(hass):
    """v0.22.0: a notice goes to each picked phone unless its kind is off."""
    from pytest_homeassistant_custom_component.common import async_mock_service

    from custom_components.powerpilot.notices import Notice

    calls = async_mock_service(hass, "notify", "mobile_app_pixel")
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    entry = await _setup(hass, {"name": "PowerPilot", CONF_GRID_POWER: "sensor.grid",
                                "notify_services": ["mobile_app_pixel"]})
    assert hass.states.get("switch.powerpilot_notify_hard_trip").state == "on"
    # v0.26.0: the battery plan kinds are on, the battery's own state is off.
    assert hass.states.get("switch.powerpilot_notify_battery_plan").state == "on"
    assert hass.states.get("switch.powerpilot_notify_battery_mismatch").state == "on"
    assert hass.states.get("switch.powerpilot_notify_battery_state").state == "off"
    hub = hass.data[DOMAIN][entry.entry_id]
    hub.notifier.check = lambda view: [Notice("hard_trip", "Main fuse", "Stopped")]
    hub.refresh()
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert calls[0].data == {"title": "Main fuse", "message": "Stopped"}
    # v0.27.0: kept for the page.
    assert [x["title"] for x in hub.recent_notices.items] == ["Main fuse"]
    assert hub.recent_notices.items[0]["sent"] is True
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.powerpilot_notify_hard_trip"}, blocking=True
    )
    hub.refresh()
    await hass.async_block_till_done()
    assert len(calls) == 1
    # v0.43.0: the switch only turns off the phones; the notice is kept.
    assert [x["title"] for x in hub.recent_notices.items] == ["Main fuse", "Main fuse"]
    assert hub.recent_notices.items[0]["sent"] is False
    assert hub.recent_notices.items[0]["phone_off"] is True



async def test_eco_lowers_the_house_use_in_the_plan(hass):
    """Heat pump Eco takes its part off the house use (v0.38.0)."""
    entry = await _setup_planner(hass)
    await _shadow(hass)
    hub = hass.data[DOMAIN][entry.entry_id]
    planner = hub.planner
    rows = planner.snapshot.hours
    assert rows and all(r["eco_cut_kwh"] == 0 for r in rows)
    first = dt_util.parse_datetime(rows[0]["start"])
    second = dt_util.parse_datetime(rows[1]["start"])
    base = rows[1]["load_kwh"]
    prices = {dt_util.parse_datetime(r["start"]): r["price"] for r in rows}
    now = dt_util.now()
    planner.update(now, hub.house_snapshot, prices, first, eco_cut={second: 0.3})
    row = planner.snapshot.hours[1]
    assert row["eco_cut_kwh"] == 0.3
    assert row["load_kwh"] == round(base - 0.3, 2)
    # Never below zero.
    planner.update(now, hub.house_snapshot, prices, first, eco_cut={second: 50})
    assert planner.snapshot.hours[1]["load_kwh"] == 0


async def test_inverter_ai_hour_teaches_a_lesson(hass):
    """v0.69.0: with the inverter's own AI a finished hour is compared with
    PowerPilot's background decision for it, per inverter profile."""
    from custom_components.powerpilot.battery_hour import HourAverage
    from custom_components.powerpilot.battery_plan import BatteryPlanner
    from custom_components.powerpilot.house import HouseSnapshot

    planner = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 5})
    planner.set_strategy("inverter")
    assert planner.effective_mode == "shadow"
    assert planner.plan_spec.strategy == "profit"
    start = dt_util.as_local(dt_util.parse_datetime("2026-11-26T03:00:00+01:00"))
    hour = HourAverage(start)
    # The AI charged 2 kWh (40 -> 60 %) on a cheap hour, PowerPilot rested.
    hour.add(HouseSnapshot(grid_w=3000, solar_w=None, battery_w=2000, battery_soc=40, house_w=1000), 3600)
    planner._hour_plan = {"start": start.isoformat(), "action": "idle", "reason": "hold",
                          "soc": 40, "saving": 0.0, "battery_kwh": 0.0}
    prices = {start + timedelta(hours=i): (0.5 if i == 0 else 2.0) for i in range(5)}
    planner._close_hour(hour, HouseSnapshot(grid_w=0, solar_w=None, battery_w=0, battery_soc=60, house_w=1000), prices)
    items = planner.learning.items()
    assert len(items) == 1
    assert items[0]["ai"] == "up" and items[0]["pp"] == "rest"
    assert items[0]["gain"] > 0
    summary = planner.learning_summary()
    assert summary["patterns"][0]["pattern"] == "charged"
    # Not learnt with PowerPilot's own strategy.
    planner.set_strategy("profit")
    assert planner.learning_summary()["learning"] is False


async def test_inverter_profiles_over_the_websocket(hass, hass_ws_client):
    """v0.69.0: the page adds, renames and picks inverter profiles; the
    select entity follows and the profiles survive in the history."""
    from custom_components.powerpilot.history import HistoryParts, dump, load
    from custom_components.powerpilot.inverter_learning import InverterLearning

    entry = await _setup_planner(hass)
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_battery_strategy", "option": "inverter"},
        blocking=True,
    )
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/inverter_profiles", "action": "add",
                            "name": "Egen förbrukning", "strategy": "self_use"})
    res = await client.receive_json()
    assert res["success"], res
    new_id = res["result"]["profile"]["id"]
    await client.send_json({"id": 2, "type": "powerpilot/inverter_profiles", "action": "add",
                            "name": "egen FÖRBRUKNING"})
    assert not (await client.receive_json())["success"]
    await client.send_json({"id": 3, "type": "powerpilot/inverter_profiles", "action": "select",
                            "profile": new_id})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    sel = hass.states.get("select.powerpilot_inverter_profile")
    assert sel.state == "Egen förbrukning"
    assert sel.attributes["options"] == ["Profit Max", "Egen förbrukning"]
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    assert plan.attributes["inverter_learning"]["strategy"] == "self_use"
    # The select entity picks by name.
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_inverter_profile", "option": "Profit Max"},
        blocking=True,
    )
    await hass.async_block_till_done()
    hub = hass.data["powerpilot"][entry.entry_id]
    assert hub.planner.learning.active_profile["name"] == "Profit Max"
    # Kept in the history store.
    data = dump(hub._history_parts())
    again = InverterLearning()
    load(HistoryParts(hourly_load=hub._hourly_load, days={}, inverter=again), data,
         dt_util.now().date())
    assert again.names == ["Profit Max", "Egen förbrukning"]


async def test_live_activity_for_the_battery_selling(hass):
    """v0.101.0: the battery selling to the grid shows a live card on the
    phone; it ends with clear_notification once it stops."""
    from unittest.mock import patch

    from pytest_homeassistant_custom_component.common import async_mock_service

    from custom_components.powerpilot import notice_control

    calls = async_mock_service(hass, "notify", "mobile_app_pixel")
    hass.states.async_set("sensor.battery_power", "-5000", {"unit_of_measurement": "W"})
    entry = await _setup_planner(hass, notify_services=["mobile_app_pixel"],
                                 battery_power="sensor.battery_power")
    assert hass.states.get("switch.powerpilot_live_battery").state == "on"
    assert hass.states.get("switch.powerpilot_live_heat_pump_eco").state == "off"
    hub = hass.data[DOMAIN][entry.entry_id]
    hub.notifier.check = lambda view: []
    # The cards' content, whatever time the test runs.
    hub.quiet.enabled = False
    hass.states.async_set("sensor.grid", "-4800", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    hub.refresh()
    await hass.async_block_till_done()
    live = [c.data for c in calls if c.data.get("data", {}).get("tag") == "powerpilot_battery"]
    assert live and live[0]["data"]["live_update"] is True
    assert live[0]["title"] == "Battery selling"
    assert live[0]["data"]["critical_text"] == "50 %"
    # Away from home: a new card does not start.
    hass.states.async_set("device_tracker.pixel", "not_home")
    hub.live_phones.clear()
    calls.clear()
    hub.refresh()
    await hass.async_block_till_done()
    assert not [c for c in calls if c.data.get("data", {}).get("live_update")]
    # Home again; the battery stops; after the grace the card is cleared.
    hass.states.async_set("device_tracker.pixel", "home")
    hub.refresh()
    await hass.async_block_till_done()
    hass.states.async_set("sensor.battery_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    calls.clear()
    real = notice_control.time.monotonic()
    with patch.object(notice_control.time, "monotonic", return_value=real + 1000):
        hub.refresh()
        hub.refresh()
    await hass.async_block_till_done()
    assert {"message": "clear_notification", "data": {"tag": "powerpilot_battery"}} in [c.data for c in calls]
