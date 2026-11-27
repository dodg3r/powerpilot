"""PowerPilot's own EV charging and the main fuse in Home Assistant (v0.16.0)."""
from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.powerpilot.const import (
    CONF_CAR_CAPACITY,
    CONF_CAR_SOC,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_SWITCH,
    CONF_DEVICE_POWER,
    CONF_DEVICES,
    CONF_GRID_POWER,
    CONF_HP_RUNNING,
    CONF_MAIN_FUSE,
    CONF_PHASE_CURRENTS,
    DOMAIN,
)

PLAN = "sensor.powerpilot_garage_charge_plan"
MODE = "select.powerpilot_garage_mode"
FUSE = "sensor.powerpilot_main_fuse"


async def _setup(hass, *, fuse=25, phases=False, grid="-8000"):
    hass.states.async_set("sensor.grid", grid, {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.ev_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.car_soc", "40")
    hass.states.async_set("input_number.ev_current", "6", {"min": 6, "max": 16, "step": 1})
    hass.states.async_set("input_boolean.ev_switch", "off")
    data = {
        "name": "PowerPilot",
        CONF_HP_RUNNING: None,
        CONF_GRID_POWER: "sensor.grid",
        CONF_MAIN_FUSE: fuse,
        CONF_DEVICES: [{
            "name": "Garage", "type": "ev_charger", "slug": "garage",
            CONF_DEVICE_POWER: "sensor.ev_power",
            CONF_CAR_SOC: "sensor.car_soc",
            CONF_CHARGER_CURRENT: "input_number.ev_current",
            CONF_CHARGER_SWITCH: "input_boolean.ev_switch",
            CONF_CAR_CAPACITY: 60,
        }],
    }
    if phases:
        for n, key in enumerate(CONF_PHASE_CURRENTS):
            hass.states.async_set(f"sensor.l{n + 1}", "10", {"unit_of_measurement": "A"})
            data[key] = f"sensor.l{n + 1}"
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _mode(hass, option):
    await hass.services.async_call(
        "select", "select_option", {"entity_id": MODE, "option": option}, blocking=True
    )
    await hass.async_block_till_done()


async def test_charger_settings_and_read_mode(hass):
    calls = async_mock_service(hass, "input_number", "set_value")
    await _setup(hass)
    mode = hass.states.get(MODE)
    assert mode.state == "read"
    assert mode.attributes["options"] == ["read", "shadow", "control"]
    assert hass.states.get("select.powerpilot_garage_ready_by").state == "07:00"
    assert float(hass.states.get("number.powerpilot_garage_target_soc").state) == 80
    assert hass.states.get("switch.powerpilot_garage_solar_charging").state == "on"
    plan = hass.states.get(PLAN)
    assert plan.attributes["reason"] == "read_mode"
    assert plan.attributes["car_soc"] == 40
    assert plan.attributes["max_a"] == 16
    # A heat pump schedule is not made for a charger.
    assert hass.states.get("sensor.powerpilot_garage_schedule") is None
    assert calls == []


async def test_shadow_shows_but_sends_nothing(hass):
    current = async_mock_service(hass, "input_number", "set_value")
    switch = async_mock_service(hass, "input_boolean", "turn_on")
    await _setup(hass)
    await _mode(hass, "shadow")
    plan = hass.states.get(PLAN)
    assert plan.attributes["mode"] == "shadow"
    # 40 % -> 80 % of 60 kWh at 90 %.
    assert plan.attributes["needed_kwh"] == 26.67
    # 8 kW sold: the car would take it.
    assert plan.state in ("solar", "charge")
    assert 6 <= plan.attributes["want_a"] <= 16
    assert plan.attributes["current_a"] > 0
    assert current == [] and switch == []


async def test_control_sets_the_charger(hass):
    current = async_mock_service(hass, "input_number", "set_value")
    switch = async_mock_service(hass, "input_boolean", "turn_on")
    await _setup(hass)
    await _mode(hass, "control")
    plan = hass.states.get(PLAN)
    assert plan.attributes["mode"] == "control"
    assert current, "the current was not set"
    assert current[-1].data["entity_id"] == "input_number.ev_current"
    assert 6 <= current[-1].data["value"] <= 16
    assert switch and switch[-1].data["entity_id"] == "input_boolean.ev_switch"


async def test_control_stops_when_nothing_is_wanted(hass):
    off = async_mock_service(hass, "input_boolean", "turn_off")
    async_mock_service(hass, "input_number", "set_value")
    await _setup(hass, grid="500")
    hass.states.async_set("sensor.car_soc", "90")  # above the target, no sun
    hass.states.async_set("input_boolean.ev_switch", "on")
    await hass.async_block_till_done()
    await _mode(hass, "control")
    assert hass.states.get(PLAN).attributes["reason"] == "target_reached"
    assert off and off[-1].data["entity_id"] == "input_boolean.ev_switch"


async def test_main_fuse_sensor(hass):
    # Buying: the phase sensors (no sign) are taken as import.
    await _setup(hass, fuse=20, phases=True, grid="6900")
    fuse = hass.states.get(FUSE)
    assert fuse is not None
    assert float(fuse.state) == 10.0
    assert fuse.attributes["fuse_a"] == 20
    assert fuse.attributes["valid"] is True
    assert len(fuse.attributes["phases"]) == 3
    assert fuse.attributes["overloaded"] is False
    # Over the fuse: the room is gone and the charger may not charge.
    for n in (1, 2, 3):
        hass.states.async_set(f"sensor.l{n}", "24", {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    await _mode(hass, "shadow")
    fuse = hass.states.get(FUSE)
    assert fuse.attributes["overloaded"] is True
    assert hass.states.get(PLAN).attributes["current_a"] == 0


async def test_no_fuse_no_fuse_sensor(hass):
    await _setup(hass, fuse=0)
    assert hass.states.get(FUSE) is None
