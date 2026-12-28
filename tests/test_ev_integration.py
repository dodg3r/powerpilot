"""PowerPilot's own EV charging, cars and the main fuse in Home Assistant
(v0.16.0 / v0.17.0)."""
from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.powerpilot.const import (
    CONF_CAR_BATTERY,
    CONF_CAR_CONNECTION,
    CONF_CAR_LOCATION,
    CONF_CAR_SOC,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_START_BUTTON,
    CONF_CHARGER_STATUS,
    CONF_CHARGER_STOP_BUTTON,
    CONF_CHARGER_SWITCH,
    CONF_DEVICE_ENERGY,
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
CAR = "select.powerpilot_garage_car"
FUSE = "sensor.powerpilot_main_fuse"


def _charger(**extra) -> dict:
    return {
        "name": "Garage", "type": "ev_charger", "slug": "garage",
        CONF_DEVICE_POWER: "sensor.ev_power",
        CONF_CHARGER_CURRENT: "input_number.ev_current",
        CONF_CHARGER_SWITCH: "input_boolean.ev_switch",
        **extra,
    }


def _car(name="Volvo", slug="volvo", **extra) -> dict:
    return {
        "name": name, "type": "car", "slug": slug,
        CONF_CAR_SOC: f"sensor.{slug}_soc", CONF_CAR_BATTERY: 60, **extra,
    }


class _Clock:
    """The hub's monotonic clock, moved by the tests (solar delays)."""

    def __init__(self) -> None:
        self.t = 1000.0

    def monotonic(self) -> float:
        return self.t


@pytest.fixture
def clock(monkeypatch):
    from custom_components.powerpilot import (
        device, ev_control, heat_pump_control, hub, notice_control,
    )

    fake = _Clock()
    for module in (hub, device, ev_control, heat_pump_control, notice_control):
        monkeypatch.setattr(module, "time", fake)
    return fake


async def _later(hass, clock, seconds, grid="-8000"):
    """Move the clock and let the hub plan again (a new grid reading)."""
    clock.t += seconds
    hass.states.async_set("sensor.grid", grid, {"unit_of_measurement": "W", "n": clock.t})
    await hass.async_block_till_done()


async def _setup(hass, *, fuse=25, phases=False, grid="-8000", devices=None, **extra):
    hass.states.async_set("sensor.grid", grid, {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.ev_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.volvo_soc", "40")
    hass.states.async_set("input_number.ev_current", "6", {"min": 6, "max": 16, "step": 1})
    hass.states.async_set("input_boolean.ev_switch", "off")
    data = {
        "name": "PowerPilot",
        CONF_HP_RUNNING: None,
        CONF_GRID_POWER: "sensor.grid",
        CONF_MAIN_FUSE: fuse,
        CONF_DEVICES: devices if devices is not None else [_charger(), _car()],
        **extra,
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


async def _select(hass, entity_id, option):
    await hass.services.async_call(
        "select", "select_option", {"entity_id": entity_id, "option": option}, blocking=True
    )
    await hass.async_block_till_done()


async def _switch(hass, entity_id, on=True):
    await hass.services.async_call(
        "switch", "turn_on" if on else "turn_off", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()


async def test_charger_settings_and_read_mode(hass):
    calls = async_mock_service(hass, "input_number", "set_value")
    await _setup(hass)
    mode = hass.states.get(MODE)
    assert mode.state == "read"
    assert mode.attributes["options"] == ["read", "shadow", "control"]
    assert hass.states.get("select.powerpilot_garage_profile").state == "solar_surplus"
    assert hass.states.get("select.powerpilot_garage_monday_ready_time").state == "08:00"
    assert hass.states.get("switch.powerpilot_garage_monday_ready").state == "off"
    assert float(hass.states.get("number.powerpilot_garage_monday_target").state) == 80
    assert float(hass.states.get("number.powerpilot_garage_night_amps").state) == 16
    assert hass.states.get("switch.powerpilot_garage_keep_weekly").state == "on"
    for key in ("boost", "stop"):
        assert hass.states.get(f"switch.powerpilot_garage_{key}").state == "off"
    # v0.16.0's settings are gone.
    assert hass.states.get("number.powerpilot_garage_target_soc") is None
    plan = hass.states.get(PLAN)
    assert plan.attributes["reason"] == "read_mode"
    assert plan.attributes["car"] == "Volvo"
    assert plan.attributes["car_soc"] == 40
    assert plan.attributes["max_a"] == 16
    assert plan.attributes["control"] == "switch"
    # A heat pump schedule is not made for a charger.
    assert hass.states.get("sensor.powerpilot_garage_schedule") is None
    # The car is its own device with its own status sensor.
    assert hass.states.get("sensor.powerpilot_volvo_status") is not None
    assert calls == []


async def test_guest_is_always_there(hass):
    await _setup(hass, grid="500", devices=[_charger()])
    car = hass.states.get(CAR)
    assert car.state == "Guest"
    assert car.attributes["options"] == ["Guest"]
    await _select(hass, MODE, "shadow")
    plan = hass.states.get(PLAN)
    assert plan.attributes["car_guest"] is True
    assert plan.attributes["reason"] == "no_ready_day"


async def test_shadow_with_a_ready_day(hass, clock):
    current = async_mock_service(hass, "input_number", "set_value")
    switch = async_mock_service(hass, "input_boolean", "turn_on")
    await _setup(hass)
    for day in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
        await _switch(hass, f"switch.powerpilot_garage_{day}_ready")
    await _select(hass, MODE, "shadow")
    # Solar starts once the surplus has held for 60 s (v0.18.0).
    await _later(hass, clock, 61)
    plan = hass.states.get(PLAN)
    assert plan.attributes["mode"] == "shadow"
    assert plan.attributes["ready_day"] is not None
    assert plan.attributes["target_soc"] == 80
    # 40 % -> 80 % of 60 kWh at 90 %.
    assert plan.attributes["needed_kwh"] == 26.67
    # 8 kW sold: the car would take it.
    assert plan.state in ("solar", "charge")
    assert 6 <= plan.attributes["want_a"] <= 16
    assert plan.attributes["current_a"] > 0
    assert current == [] and switch == []


async def test_stop_and_boost(hass):
    await _setup(hass, grid="500")
    await _select(hass, MODE, "shadow")
    await _switch(hass, "switch.powerpilot_garage_boost")
    plan = hass.states.get(PLAN)
    assert plan.attributes["reason"] == "boost"
    assert plan.attributes["want_a"] == 16
    await _switch(hass, "switch.powerpilot_garage_stop")
    assert hass.states.get(PLAN).attributes["reason"] == "stopped"
    await _switch(hass, "switch.powerpilot_garage_stop", False)
    # Boost turns itself off at its target.
    hass.states.async_set("sensor.volvo_soc", "85")
    await hass.async_block_till_done()
    assert hass.states.get("switch.powerpilot_garage_boost").state == "off"


async def test_control_sets_the_charger(hass, clock):
    current = async_mock_service(hass, "input_number", "set_value")
    switch = async_mock_service(hass, "input_boolean", "turn_on")
    await _setup(hass)
    await _select(hass, MODE, "control")
    await _later(hass, clock, 61)
    plan = hass.states.get(PLAN)
    assert plan.attributes["mode"] == "control"
    assert current, "the current was not set"
    assert current[-1].data["entity_id"] == "input_number.ev_current"
    assert 6 <= current[-1].data["value"] <= 16
    assert switch and switch[-1].data["entity_id"] == "input_boolean.ev_switch"


async def test_control_presses_buttons(hass, clock):
    press = async_mock_service(hass, "button", "press")
    async_mock_service(hass, "input_number", "set_value")
    hass.states.async_set("button.ev_start", "unknown")
    hass.states.async_set("button.ev_stop", "unknown")
    hass.states.async_set("sensor.ev_status", "Preparing")
    charger = _charger(**{
        CONF_CHARGER_SWITCH: None, CONF_CHARGER_START_BUTTON: "button.ev_start",
        CONF_CHARGER_STOP_BUTTON: "button.ev_stop", CONF_CHARGER_STATUS: "sensor.ev_status",
    })
    await _setup(hass, devices=[charger, _car()])
    assert hass.states.get(PLAN).attributes["control"] == "buttons"
    await _select(hass, MODE, "control")
    await _later(hass, clock, 61)
    assert press and press[-1].data["entity_id"] == "button.ev_start"


async def test_no_car_plugged_in(hass):
    hass.states.async_set("sensor.ev_status", "Available")
    await _setup(hass, devices=[_charger(**{CONF_CHARGER_STATUS: "sensor.ev_status"}), _car()])
    await _select(hass, MODE, "shadow")
    plan = hass.states.get(PLAN)
    assert plan.attributes["reason"] == "no_car"
    assert plan.attributes["connected"] is False
    assert isinstance(plan.attributes["planned_kwh_by_hour"], dict)


async def test_control_stops_when_nothing_is_wanted(hass):
    off = async_mock_service(hass, "input_boolean", "turn_off")
    async_mock_service(hass, "input_number", "set_value")
    await _setup(hass, grid="500")
    hass.states.async_set("input_boolean.ev_switch", "on")
    await hass.async_block_till_done()
    await _select(hass, MODE, "control")
    await hass.async_block_till_done()
    assert hass.states.get(PLAN).attributes["reason"] == "no_ready_day"
    assert off and off[-1].data["entity_id"] == "input_boolean.ev_switch"


async def test_car_auto_select(hass):
    hass.states.async_set("sensor.saab_soc", "70")
    hass.states.async_set("device_tracker.saab", "not_home")
    hass.states.async_set("sensor.saab_plug", "disconnected")
    saab = _car("Saab", "saab", **{
        CONF_CAR_LOCATION: "device_tracker.saab", CONF_CAR_CONNECTION: "sensor.saab_plug",
    })
    await _setup(hass, devices=[_charger(), _car(), saab])
    assert hass.states.get(CAR).state == "Volvo"
    assert hass.states.get(CAR).attributes["options"] == ["Guest", "Volvo", "Saab"]
    hass.states.async_set("device_tracker.saab", "home")
    hass.states.async_set("sensor.saab_plug", "connected")
    await hass.async_block_till_done()
    assert hass.states.get(CAR).state == "Saab"
    assert hass.states.get(PLAN).attributes["car_soc"] == 70
    # A manual choice stays.
    await _select(hass, CAR, "Guest")
    assert hass.states.get(CAR).state == "Guest"


async def test_old_charger_car_level_becomes_a_car(hass):
    hass.states.async_set("sensor.car_soc", "55")
    await _setup(hass, devices=[_charger(car_soc="sensor.car_soc", car_capacity=75)])
    assert hass.states.get(CAR).state == "Car"
    plan = hass.states.get(PLAN)
    assert plan.attributes["car_soc"] == 55
    assert plan.attributes["car_capacity_kwh"] == 75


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
    await _select(hass, MODE, "shadow")
    await _switch(hass, "switch.powerpilot_garage_boost")
    fuse = hass.states.get(FUSE)
    assert fuse.attributes["overloaded"] is True
    assert hass.states.get(PLAN).attributes["current_a"] == 0


async def test_no_fuse_no_fuse_sensor(hass):
    await _setup(hass, fuse=0)
    assert hass.states.get(FUSE) is None


async def test_solar_waits_for_a_stable_surplus(hass, clock):
    await _setup(hass)
    await _select(hass, MODE, "shadow")
    plan = hass.states.get(PLAN)
    assert plan.attributes["solar_pending"] == "start"
    assert plan.attributes["spare_w"] == 8000
    assert plan.attributes["start_threshold_a"] == 6.5
    # 8 kW over three phases: 11.6 A, so 11 A.
    assert plan.attributes["solar_target_a"] == 11
    assert plan.attributes["current_a"] == 0
    await _later(hass, clock, 61)
    plan = hass.states.get(PLAN)
    assert plan.state == "solar" and plan.attributes["current_a"] == 11
    # The start offset moves the thresholds.
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_garage_solar_start_offset", "value": -2},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(PLAN).attributes["stop_threshold_a"] == 3.5
    # The fast response to a sudden load is tested on its own below.
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_garage_spike_delay", "value": 0},
        blocking=True,
    )
    await hass.async_block_till_done()
    # Buying: the charger stops after 30 s …
    await _later(hass, clock, 1, grid="2000")
    assert hass.states.get(PLAN).attributes["solar_pending"] == "stop"
    # … and, right after its own start, not before the charger has had
    # 60 s to settle (v0.47.0).
    await _later(hass, clock, 31, grid="2000")
    plan = hass.states.get(PLAN).attributes
    assert plan["solar_pending"] == "settle" and plan["current_a"] == 11
    await _later(hass, clock, 30, grid="2000")
    assert hass.states.get(PLAN).attributes["current_a"] == 0
    # Home battery first only with a home battery.
    assert hass.states.get("number.powerpilot_garage_battery_first") is None
    assert hass.states.get("sensor.powerpilot_garage_charged_today") is not None


async def test_sudden_load_gets_the_fast_response(hass, clock):
    """v0.48.0: buying while charging on solar is answered after 10 s."""
    await _setup(hass)
    await _select(hass, MODE, "shadow")
    await _later(hass, clock, 61)
    assert hass.states.get(PLAN).attributes["current_a"] == 11
    await _later(hass, clock, 1, grid="2000")
    plan = hass.states.get(PLAN).attributes
    assert plan["solar_pending"] == "spike" and plan["solar_pending_s"] == 10
    assert plan["spike_delay"] == 10 and plan["import_threshold"] == 50
    assert plan["solar_max_amps"] == 16


def _battery(**extra) -> dict:
    return {"name": "Battery", "type": "battery", "slug": "battery",
            "battery_power": "sensor.bat_power", "battery_soc": "sensor.bat_soc", **extra}


async def test_battery_first(hass, clock):
    hass.states.async_set("sensor.bat_power", "3500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.bat_soc", "70")
    await _setup(hass, grid="0", devices=[_charger(), _car(), _battery()])
    await _select(hass, MODE, "shadow")
    # The battery's charging counts for the car (car first).
    assert hass.states.get(PLAN).attributes["spare_w"] == 3500
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_garage_battery_first", "value": 90},
        blocking=True,
    )
    await hass.async_block_till_done()
    plan = hass.states.get(PLAN)
    assert plan.attributes["battery_first_active"] is True
    assert plan.attributes["battery_reserved_w"] == 3500
    assert plan.attributes["spare_w"] == 0


async def test_fuse_display_only_shows(hass):
    await _setup(hass, fuse=20, phases=True, grid="6900", fuse_mode="display")
    for n in (1, 2, 3):
        hass.states.async_set(f"sensor.l{n}", "24", {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    await _select(hass, MODE, "shadow")
    await _switch(hass, "switch.powerpilot_garage_boost")
    fuse = hass.states.get(FUSE)
    assert fuse.attributes["mode"] == "display"
    assert fuse.attributes["overloaded"] is True
    plan = hass.states.get(PLAN)
    assert plan.attributes["fuse_would_a"] == 0
    assert plan.attributes["current_a"] == 16


async def test_fuse_ceiling_shown_while_waiting(hass):
    """v0.75.1: a charger set to 0 A (nothing to charge now) still shows
    what the main fuse leaves it (``fuse_would_a``), so the card's "Main
    fuse allows" is not 0 A while the fuse has room."""
    await _setup(hass, fuse=25, phases=True, grid="0")
    for n in (1, 2, 3):
        hass.states.async_set(f"sensor.l{n}", "3", {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    await _select(hass, MODE, "shadow")
    plan = hass.states.get(PLAN).attributes
    assert plan["fuse_mode"] == "adjust"
    assert plan["current_a"] == 0
    assert plan["fuse_would_a"] == 16


async def test_fuse_off(hass):
    await _setup(hass, fuse=25, phases=True, fuse_mode="none")
    assert hass.states.get(FUSE) is None
    await _select(hass, MODE, "shadow")
    await _switch(hass, "switch.powerpilot_garage_boost")
    assert hass.states.get(PLAN).attributes["current_a"] == 16


async def test_fuse_hard_trip(hass):
    await _setup(hass, fuse=25, phases=True, grid="6900", fuse_hard_trip=5)
    hass.states.async_set("sensor.l1", "31", {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    await _select(hass, MODE, "shadow")
    await _switch(hass, "switch.powerpilot_garage_boost")
    fuse = hass.states.get(FUSE)
    assert fuse.attributes["hard_limit_a"] == 30
    assert fuse.attributes["hard_trip"] is True
    plan = hass.states.get(PLAN)
    assert plan.attributes["fuse_state"] == "hard_trip"
    assert plan.attributes["current_a"] == 0


async def test_fuse_trip_with_no_car_charging(hass):
    """v0.75.0: a phase above the hard limit with no charger charging is
    the phase above the limit, not "chargers stopped"."""
    entry = await _setup(hass, fuse=20, phases=True, grid="6900")
    hub = hass.data[DOMAIN][entry.entry_id]
    hass.states.async_set("sensor.l2", "30.8", {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    trip = hub.fuse_trip()
    assert trip["phase"] == 2 and trip["current_a"] == 30.8
    assert trip["stopped"] is False and trip["charging"] is False
    events = [n["event"] for n in hub.recent_notices.dump()]
    assert "fuse_overload" in events and "hard_trip" not in events
    hass.states.async_set("sensor.l2", "12", {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    assert hub.fuse_trip() == {}


async def test_self_balancing_battery_with_one_power_sensor(hass, clock):
    """v0.27.0: the battery's power sensor split over three phases."""
    hass.states.async_set("sensor.bat_power", "10.35", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.bat_soc", "50")
    battery = _battery(battery_self_balancing=True)
    await _setup(hass, fuse=20, phases=True, grid="16560", devices=[_charger(), _car(), battery])
    for n in (1, 2, 3):
        hass.states.async_set(f"sensor.l{n}", "24", {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    await _select(hass, MODE, "shadow")
    fuse = hass.states.get(FUSE)
    assert fuse.attributes["battery_self_balancing"] is True
    assert fuse.attributes["battery_balance_source"] == "total"
    assert fuse.attributes["phases"][0]["battery_flex_a"] == 15


async def test_self_balancing_battery_is_credited(hass, clock):
    hass.states.async_set("sensor.bat_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.bat_soc", "50")
    for n in (1, 2, 3):
        hass.states.async_set(f"sensor.b{n}", "3450", {"unit_of_measurement": "W"})
    battery = _battery(battery_self_balancing=True, **{
        f"battery_phase_power_l{n}": f"sensor.b{n}" for n in (1, 2, 3)
    })
    await _setup(hass, fuse=20, phases=True, grid="6900", devices=[_charger(), _car(), battery])
    # v0.28.0: a charger in Read takes no part in load balancing, so the
    # automation is turned on before the phases rise.
    await _select(hass, MODE, "shadow")
    await _switch(hass, "switch.powerpilot_garage_boost")
    assert hass.states.get(PLAN).attributes["current_a"] == 16
    for n in (1, 2, 3):
        hass.states.async_set(f"sensor.l{n}", "24", {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    fuse = hass.states.get(FUSE)
    assert fuse.attributes["battery_self_balancing"] is True
    assert fuse.attributes["phases"][0]["battery_flex_a"] == 15
    assert fuse.attributes["overloaded"] is False
    # A lower current waits for the battery's power sensor (v0.113.0: 10 s)…
    assert hass.states.get(PLAN).attributes["current_a"] == 16
    # … then, once the phases are read again, 20 - 1 margin - 24 (the
    # battery did not back off, so its 15 A no longer count back).
    clock.t += 11
    for n in (1, 2, 3):
        hass.states.async_set(f"sensor.l{n}", "23.9", {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    assert hass.states.get(FUSE).attributes["battery_backed_off"] is False
    assert hass.states.get(PLAN).attributes["current_a"] == 0


def _carport(**extra) -> dict:
    return {
        "name": "Carport", "type": "ev_charger", "slug": "carport",
        CONF_DEVICE_POWER: "sensor.ev2_power",
        CONF_CHARGER_CURRENT: "input_number.ev2_current",
        CONF_CHARGER_SWITCH: "input_boolean.ev2_switch",
        **extra,
    }


async def _two_chargers(hass):
    hass.states.async_set("sensor.ev2_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.tesla_soc", "40")
    hass.states.async_set("input_number.ev2_current", "6", {"min": 6, "max": 16, "step": 1})
    hass.states.async_set("input_boolean.ev2_switch", "off")
    await _setup(
        hass, fuse=25, phases=True, grid="6900",
        devices=[_charger(), _carport(), _car(), _car("Tesla", "tesla")],
    )
    await _select(hass, CAR, "Volvo")
    await _select(hass, "select.powerpilot_carport_car", "Tesla")


async def test_charger_priority_order(hass):
    """v0.28.0: the car's priority decides which charger keeps its current."""
    await _two_chargers(hass)
    priority = hass.states.get("select.powerpilot_tesla_priority")
    assert priority.state == "auto"
    assert priority.attributes["options"] == ["high", "normal", "auto"]
    await _select(hass, MODE, "shadow")
    await _select(hass, "select.powerpilot_carport_mode", "shadow")
    await _select(hass, "select.powerpilot_tesla_priority", "high")
    carport = hass.states.get("sensor.powerpilot_carport_charge_plan").attributes
    garage = hass.states.get(PLAN).attributes
    assert (carport["priority_rank"], carport["priority_why"]) == (1, "high")
    assert (garage["priority_rank"], garage["priority_why"]) == (2, "normal")
    assert carport["priority"] == "high"
    order = hass.states.get(FUSE).attributes["priority_order"]
    assert [r["slug"] for r in order] == ["carport", "garage"]
    assert hass.states.get("sensor.powerpilot_tesla_status").attributes["priority"] == "high"
    # Force charging counts as high: equal, so the device list order decides.
    await _switch(hass, "switch.powerpilot_garage_boost")
    garage = hass.states.get(PLAN).attributes
    assert (garage["priority_rank"], garage["priority_why"]) == (1, "boost")


async def test_room_goes_by_priority_and_read_is_left_out(hass, clock):
    """v0.28.0: 25 A fuse, 1 A margin, 10 A of house: 14 A of room. The
    first charger takes it all, the second is paused; a charger in Read
    takes no part."""
    await _two_chargers(hass)
    await _select(hass, MODE, "shadow")
    await _select(hass, "select.powerpilot_carport_mode", "shadow")
    await _switch(hass, "switch.powerpilot_garage_boost")
    await _switch(hass, "switch.powerpilot_carport_boost")
    garage = hass.states.get(PLAN).attributes
    carport = hass.states.get("sensor.powerpilot_carport_charge_plan").attributes
    assert garage["current_a"] == 14
    assert carport["current_a"] == 0
    assert carport["fuse_gave_way"] is True
    assert carport["fuse_offered_a"] == 0
    # The garage's automation off: the carport gets the room (after the
    # restart block of a stopped charger).
    await _select(hass, MODE, "read")
    await _later(hass, clock, 130, grid="6900")
    garage = hass.states.get(PLAN).attributes
    carport = hass.states.get("sensor.powerpilot_carport_charge_plan").attributes
    assert garage["fuse_excluded"] is True
    assert garage["priority_rank"] is None
    assert carport["priority_rank"] == 1
    assert carport["current_a"] == 14
    order = hass.states.get(FUSE).attributes["priority_order"]
    assert order[-1] == {"slug": "garage", "rank": None, "why": "excluded"}


async def test_charger_phases_from_power_attributes(hass):
    """v0.29.0: an OCPP power sensor with L1 / L2 / L3 attributes gives the
    charger's power and current per phase, without L2 / L3 sensors."""
    await _setup(hass)
    hass.states.async_set("sensor.ev_power", "11.04", {
        "unit_of_measurement": "kW", "L1": 3.68, "L2": 3.68, "L3": 3.68,
    })
    await hass.async_block_till_done()
    plan = hass.states.get(PLAN).attributes
    assert plan["charger_power_w"] == pytest.approx(11040)
    assert plan["charger_phase_a"] == [16.0, 16.0, 16.0]
    assert plan["charger_phase_w"] == pytest.approx([3680, 3680, 3680])
    # Stopped: the attributes keep their last value, the state says 0.
    hass.states.async_set("sensor.ev_power", "0", {
        "unit_of_measurement": "kW", "L1": 3.68, "L2": 3.68, "L3": 3.68,
    })
    await hass.async_block_till_done()
    assert hass.states.get(PLAN).attributes["charger_phase_a"] == [0.0, 0.0, 0.0]


async def test_charger_current_attributes(hass):
    """EV Smart Charger: one current sensor with L1 / L2 / L3 attributes."""
    hass.states.async_set("sensor.ev_amps", "12", {
        "unit_of_measurement": "A", "L1": 16, "L2": 0, "L3": 8,
    })
    await _setup(hass, devices=[_charger(charger_current_l1="sensor.ev_amps"), _car()])
    assert hass.states.get(PLAN).attributes["charger_phase_a"] == [16.0, 0.0, 8.0]


async def test_fuse_phases_from_one_sensor_with_attributes(hass):
    """v0.29.0: one phase current sensor with L1 / L2 / L3 attributes."""
    hass.states.async_set("sensor.fuse", "12", {
        "unit_of_measurement": "A", "L1": 12, "L2": 8, "L3": 5,
    })
    await _setup(hass, fuse=20, grid="6900", phase_current_l1="sensor.fuse")
    phases = hass.states.get(FUSE).attributes["phases"]
    assert [p["grid_a"] for p in phases] == [12, 8, 5]


async def test_fuse_direction_per_phase(hass):
    """v0.130.0: consumed power per phase tells which phases sell."""
    async def show(currents, watts, grid):
        for n in range(3):
            hass.states.async_set(f"sensor.l{n + 1}", str(currents[n]), {"unit_of_measurement": "A"})
            hass.states.async_set(f"sensor.w{n + 1}", str(watts[n]), {"unit_of_measurement": "W"})
        hass.states.async_set("sensor.grid", str(grid), {"unit_of_measurement": "W"})
        await hass.async_block_till_done()
        fuse = hass.states.get(FUSE)
        return float(fuse.state), [p["grid_a"] for p in fuse.attributes["phases"]]

    await _setup(hass, fuse=20, phases=True, grid="6900", **{
        f"phase_power_l{n}": f"sensor.w{n}" for n in (1, 2, 3)
    })
    assert await show((16, 12, 12), (3680, 0, 0), -1840) == (16, [16, -12, -12])
    assert await show((10, 15, 15), (0, 3450, 3450), 4600) == (15, [-10, 15, 15])
    # Every phase sells: no load, 0 and not a minus.
    assert await show((10, 10, 10), (0, 0, 0), -6900) == (0, [-10, -10, -10])


async def test_fuse_returned_power_per_phase(hass):
    """v0.130.0: small and large sales beside each other, measured."""
    for n, sold in enumerate((4600, 460, 4600), 1):
        hass.states.async_set(f"sensor.w{n}", "0", {"unit_of_measurement": "kW"})
        hass.states.async_set(f"sensor.r{n}", str(sold / 1000), {"unit_of_measurement": "kW"})
    await _setup(hass, fuse=20, phases=True, grid="-9000", **{
        f"phase_{kind}_l{n}": f"sensor.{name}{n}"
        for kind, name in (("power", "w"), ("export", "r")) for n in (1, 2, 3)
    })
    for n, amps in enumerate((20, 2, 20), 1):
        hass.states.async_set(f"sensor.l{n}", str(amps), {"unit_of_measurement": "A"})
    await hass.async_block_till_done()
    phases = hass.states.get(FUSE).attributes["phases"]
    assert [p["grid_a"] for p in phases] == [-20, -2, -20]


async def test_charger_has_no_energy_today(hass):
    """v0.62.0: "Energy today" is gone for EV chargers ("Charged today"
    counts the same) and a leftover registry entry is removed at setup."""
    from homeassistant.helpers import entity_registry as er

    hass.states.async_set("sensor.grid", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.ev_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.volvo_soc", "40")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={
            "name": "PowerPilot", CONF_HP_RUNNING: None, CONF_GRID_POWER: "sensor.grid",
            CONF_DEVICES: [_charger(), _car()],
        },
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = f"{entry.entry_id}_garage_energy_today"
    registry.async_get_or_create(
        "sensor", DOMAIN, old, config_entry=entry,
        suggested_object_id="powerpilot_garage_energy_today",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_garage_energy_today") is None
    assert registry.async_get_entity_id("sensor", DOMAIN, old) is None
    assert hass.states.get("sensor.powerpilot_garage_charged_today") is not None


async def test_charger_has_no_cycles_sensor(hass):
    """v0.62.1: "Cycles today" belongs to the home battery only (v0.62.0
    gave it to EV chargers too); a leftover registry entry is removed."""
    from homeassistant.helpers import entity_registry as er
    from custom_components.powerpilot.const import (
        CONF_BATTERY_CAPACITY,
        CONF_BATTERY_MAX_POWER,
        CONF_BATTERY_SOC,
    )

    hass.states.async_set("sensor.grid", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.ev_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "50")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={
            "name": "PowerPilot", CONF_HP_RUNNING: None, CONF_GRID_POWER: "sensor.grid",
            CONF_BATTERY_SOC: "sensor.soc", CONF_BATTERY_CAPACITY: 10,
            CONF_BATTERY_MAX_POWER: 5,
            CONF_DEVICES: [_charger()],
        },
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = f"{entry.entry_id}_garage_cycles_today"
    registry.async_get_or_create(
        "sensor", DOMAIN, old, config_entry=entry,
        suggested_object_id="powerpilot_garage_cycles_today",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_garage_cycles_today") is None
    assert registry.async_get_entity_id("sensor", DOMAIN, old) is None
    cycles = [
        e.entity_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.unique_id.endswith("_cycles_today")
    ]
    assert len(cycles) == 1 and "garage" not in cycles[0]


async def _button_charger(hass):
    hass.states.async_set("button.ev_start", "unknown")
    hass.states.async_set("button.ev_stop", "unknown")
    hass.states.async_set("sensor.ev_status", "Preparing")
    charger = _charger(**{
        CONF_CHARGER_SWITCH: None, CONF_CHARGER_START_BUTTON: "button.ev_start",
        CONF_CHARGER_STOP_BUTTON: "button.ev_stop", CONF_CHARGER_STATUS: "sensor.ev_status",
    })
    return await _setup(hass, devices=[charger, _car()])


async def test_buttons_pressed_three_times_then_notice(hass, clock):
    """v0.63.0: a start the charger never confirms is pressed three times,
    3 min apart, then a notice and no more presses."""
    press = async_mock_service(hass, "button", "press")
    async_mock_service(hass, "input_number", "set_value")
    entry = await _button_charger(hass)
    await _select(hass, MODE, "control")
    for _ in range(50):
        await _later(hass, clock, 20)
    starts = [c for c in press if c.data["entity_id"] == "button.ev_start"]
    assert len(starts) == 3
    hub = hass.data[DOMAIN][entry.entry_id]
    events = [n["event"] for n in hub.recent_notices.dump()]
    assert events.count("charger_no_response") == 1


async def test_rejected_start_is_not_pressed_again(hass, clock):
    from homeassistant.exceptions import HomeAssistantError

    calls = []

    async def _press(call):
        calls.append(call)
        raise HomeAssistantError("A transaction is already active")

    hass.services.async_register("button", "press", _press)
    async_mock_service(hass, "input_number", "set_value")
    entry = await _button_charger(hass)
    await _select(hass, MODE, "control")
    for _ in range(50):
        await _later(hass, clock, 20)
    assert len(calls) == 1
    hub = hass.data[DOMAIN][entry.entry_id]
    assert "charger_no_response" not in [n["event"] for n in hub.recent_notices.dump()]


async def test_pending_start_is_not_a_rejection(hass, clock, caplog):
    """v0.84.0: "Command ... is still pending" (no answer before the
    charger integration's timeout) is no rejection: the start counts as
    pressed, the readings decide, pressed again after the wait, logged at
    info."""
    import logging

    from homeassistant.exceptions import HomeAssistantError

    calls = []

    async def _press(call):
        calls.append(call)
        raise HomeAssistantError("Command RemoteStartTransaction is still pending")

    hass.services.async_register("button", "press", _press)
    async_mock_service(hass, "input_number", "set_value")
    entry = await _button_charger(hass)
    caplog.set_level(logging.INFO)
    await _select(hass, MODE, "control")
    for _ in range(9):
        await _later(hass, clock, 20)
        if calls:
            break
    assert len(calls) == 1
    # The charger answers late: a session opens, nothing pressed again.
    hass.states.async_set("sensor.ev_status", "Charging")
    for _ in range(20):
        await _later(hass, clock, 20)
    assert len(calls) == 1
    hub = hass.data[DOMAIN][entry.entry_id]
    assert "charger_no_response" not in [n["event"] for n in hub.recent_notices.dump()]
    pending = [r for r in caplog.records if "no answer from the charger yet" in r.getMessage()]
    assert pending and all(r.levelno == logging.INFO for r in pending)
    assert not [r for r in caplog.records if "button.press failed" in r.getMessage()]


async def test_pending_start_is_pressed_again_without_readings(hass, clock):
    """v0.84.0: a pending start the readings never confirm is pressed
    again like any unconfirmed press (three times, then the notice)."""
    from homeassistant.exceptions import HomeAssistantError

    calls = []

    async def _press(call):
        calls.append(call)
        raise HomeAssistantError("Command RemoteStartTransaction is still pending")

    hass.services.async_register("button", "press", _press)
    async_mock_service(hass, "input_number", "set_value")
    entry = await _button_charger(hass)
    await _select(hass, MODE, "control")
    for _ in range(50):
        await _later(hass, clock, 20)
    assert len([c for c in calls if c.data["entity_id"] == "button.ev_start"]) == 3
    hub = hass.data[DOMAIN][entry.entry_id]
    assert [n["event"] for n in hub.recent_notices.dump()].count("charger_no_response") == 1


async def test_old_force_and_boost_schedule_entities_are_gone(hass):
    """v0.72.0: Boost is Force charging; the old Force, Force off at unplug
    and the Boost schedule are gone."""
    await _setup(hass)
    assert hass.states.get("switch.powerpilot_garage_boost").attributes["friendly_name"].endswith("Force charging")
    for entity_id in (
        "switch.powerpilot_garage_force", "switch.powerpilot_garage_force_auto_off",
        "switch.powerpilot_garage_boost_schedule", "select.powerpilot_garage_boost_start",
        "select.powerpilot_garage_boost_end",
    ):
        assert hass.states.get(entity_id) is None
    plan = hass.states.get(PLAN).attributes
    for key in ("force", "force_auto_off", "boost_schedule", "scheduled_boost"):
        assert key not in plan


async def test_main_mode_select_is_removed(hass):
    """v0.73.0: the main mode PowerPilot AI / Manual is gone; a leftover
    registry entry is removed at setup."""
    from homeassistant.helpers import entity_registry as er

    hass.states.async_set("sensor.grid", "0", {"unit_of_measurement": "W"})
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_HP_RUNNING: None, CONF_GRID_POWER: "sensor.grid"},
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = f"{entry.entry_id}_main_mode"
    registry.async_get_or_create(
        "select", DOMAIN, old, config_entry=entry,
        suggested_object_id="powerpilot_main_mode",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("select.powerpilot_main_mode") is None
    assert registry.async_get_entity_id("select", DOMAIN, old) is None


async def test_silent_car_charges_on_its_last_known_level(hass, clock):
    """v0.122.0: the car's sensors drop out. Its car stays on the charger, the
    plan goes on from the last level plus what is charged, also over a
    restart, and the charger's "complete" ends it."""
    charger = _charger(**{
        CONF_DEVICE_ENERGY: "sensor.ev_energy", CONF_CHARGER_STATUS: "sensor.ev_status",
    })
    car = _car(**{CONF_CAR_CONNECTION: "sensor.volvo_plug", CONF_CAR_LOCATION: "device_tracker.volvo"})
    tesla = _car("Tesla", "tesla")

    def energy(kwh):
        hass.states.async_set("sensor.ev_energy", str(kwh), {"unit_of_measurement": "kWh"})

    energy(100)
    hass.states.async_set("sensor.ev_status", "Charging")
    hass.states.async_set("sensor.volvo_plug", "connected")
    hass.states.async_set("device_tracker.volvo", "home")
    hass.states.async_set("sensor.tesla_soc", "70")
    entry = await _setup(hass, devices=[charger, tesla, car])
    await _select(hass, CAR, "Volvo")
    for day in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
        await _switch(hass, f"switch.powerpilot_garage_{day}_ready")
    await _select(hass, MODE, "shadow")
    plan = hass.states.get(PLAN).attributes
    assert plan["car_soc"] == 40 and plan["needed_kwh"] == 26.67
    assert plan["level_remembered"] is False

    for entity in ("sensor.volvo_soc", "sensor.volvo_plug", "device_tracker.volvo"):
        hass.states.async_set(entity, "unavailable")
    await _later(hass, clock, 61)
    plan = hass.states.get(PLAN).attributes
    assert plan["car"] == "Volvo" and plan["car_soc"] == 40 and plan["level_remembered"] is True
    assert plan["needed_kwh"] == 26.67
    # 6 kWh charged: 5.4 kWh in the battery, 9 %.
    energy(106)
    await _later(hass, clock, 10)
    plan = hass.states.get(PLAN).attributes
    assert plan["car_soc"] == 49 and plan["level_read"] == 40
    assert plan["charged_since_kwh"] == 6 and plan["level_read_at"]
    status = hass.states.get("sensor.powerpilot_volvo_status").attributes
    assert status["level_remembered"] is True and status["level_read"] == 40

    # A restart while the sensors are still silent.
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    energy(108)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    plan = hass.states.get(PLAN).attributes
    assert plan["level_remembered"] is True and plan["car_soc"] == 52
    if hass.states.get(MODE).state != "shadow":     # settings are restored by a real start
        await _select(hass, MODE, "shadow")
        await _select(hass, CAR, "Volvo")
        for day in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
            if hass.states.get(f"switch.powerpilot_garage_{day}_ready").state == "off":
                await _switch(hass, f"switch.powerpilot_garage_{day}_ready")

    # It draws on what PowerPilot allows, then the charger says complete.
    hass.states.async_set("sensor.ev_power", "7000", {"unit_of_measurement": "W"})
    await _later(hass, clock, 200)
    await _later(hass, clock, 61)
    assert hass.states.get(PLAN).attributes["want_a"] > 0
    hass.states.async_set("sensor.ev_status", "Completed")
    hass.states.async_set("sensor.ev_power", "0", {"unit_of_measurement": "W"})
    await _later(hass, clock, 1)
    assert hass.states.get(PLAN).attributes["reason"] != "target_reached"
    await _later(hass, clock, 61)
    await _later(hass, clock, 1)
    plan = hass.states.get(PLAN).attributes
    assert plan["reason"] == "full" and plan["car_full"] and not plan["want_a"]

    # The car answers: its own level counts again.
    hass.states.async_set("sensor.volvo_soc", "60")
    await _later(hass, clock, 1)
    plan = hass.states.get(PLAN).attributes
    assert plan["car_soc"] == 60 and plan["level_remembered"] is False
    assert plan["reason"] != "full" and not plan["car_full"]
    assert plan["reason"] != "target_reached"


def _thor(**extra) -> dict:
    """A charger with buttons that only starts from "preparing"."""
    return _charger(**{
        CONF_CHARGER_SWITCH: None, CONF_CHARGER_START_BUTTON: "button.ev_start",
        CONF_CHARGER_STOP_BUTTON: "button.ev_stop", CONF_CHARGER_STATUS: "sensor.ev_status",
        **extra,
    })


async def _say(hass, clock, seconds, status, power="0"):
    """The charger's readings for ``seconds``, a round every 20 s."""
    hass.states.async_set("sensor.ev_status", status)
    hass.states.async_set("sensor.ev_power", power, {"unit_of_measurement": "W"})
    for _ in range(max(1, seconds // 20)):
        await _later(hass, clock, 20, grid="500")


async def test_force_charging_stays_on_with_a_full_car(hass, clock):
    """v0.123.0: a car without a level is full, the charger goes back to
    "preparing": no new start, Force charging on until the cable is out."""
    press = async_mock_service(hass, "button", "press")
    async_mock_service(hass, "input_number", "set_value")
    hass.states.async_set("button.ev_start", "unknown")
    hass.states.async_set("button.ev_stop", "unknown")
    hass.states.async_set("sensor.ev_status", "Preparing")
    await _setup(hass, grid="500", fuse=0, devices=[_thor()])
    await _select(hass, MODE, "control")
    await _switch(hass, "switch.powerpilot_garage_boost")
    await _say(hass, clock, 60, "Preparing")
    assert [c.data["entity_id"] for c in press] == ["button.ev_start"]
    await _say(hass, clock, 1200, "Charging", "11000")
    assert hass.states.get(PLAN).attributes["reason"] == "boost"
    for status, seconds in (("SuspendedEV", 40), ("Finishing", 40), ("Preparing", 3600)):
        await _say(hass, clock, seconds, status)
    plan = hass.states.get(PLAN)
    assert plan.attributes["reason"] == "full" and plan.attributes["car_full"] is True
    assert plan.attributes["charger_state"] == "complete"
    assert plan.attributes["charger_status_entity"] == "sensor.ev_status"
    assert hass.states.get("switch.powerpilot_garage_boost").state == "on"
    assert len(press) == 1
    # A blink is no unplug; the cable out is.
    await _say(hass, clock, 20, "Available")
    await _say(hass, clock, 60, "Preparing")
    assert hass.states.get("switch.powerpilot_garage_boost").state == "on" and len(press) == 1
    await _say(hass, clock, 100, "Available")
    assert hass.states.get("switch.powerpilot_garage_boost").state == "off"
    assert hass.states.get(PLAN).attributes["car_full"] is False


@pytest.mark.parametrize("silent_away", [False, True])
async def test_a_car_that_has_driven_is_charged_for_the_same_ready_time(hass, clock, silent_away):
    """v0.128.2: the target reached before the drive says nothing after it."""
    hass.states.async_set("sensor.ev_status", "Preparing")
    entry = await _setup(hass, grid="500", fuse=0, devices=[
        _charger(**{CONF_CHARGER_STATUS: "sensor.ev_status"}), _car()])
    device = hass.data[DOMAIN][entry.entry_id].ev_chargers[0]
    await _select(hass, MODE, "shadow")
    for day in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
        await _switch(hass, f"switch.powerpilot_garage_{day}_ready")
    hass.states.async_set("sensor.volvo_soc", "81")
    await _say(hass, clock, 40, "Preparing")
    deadline = device.ev_plan.deadline
    assert deadline is not None and device.ev_plan.reason == "target_reached"
    # Plugged in, a percent less does not start it again; nor does a blink.
    hass.states.async_set("sensor.volvo_soc", "79")
    await _say(hass, clock, 40, "Preparing")
    await _say(hass, clock, 20, "Available")
    await _say(hass, clock, 40, "Preparing")
    assert device.latch.deadline == deadline
    # Off for the day: reached as long as its level says so, then not.
    hass.states.async_set("sensor.volvo_soc", "81")
    await _say(hass, clock, 200, "Available")
    assert device.latch.deadline == deadline
    hass.states.async_set("sensor.volvo_soc", "unavailable" if silent_away else "38")
    await _say(hass, clock, 200, "Available")
    hass.states.async_set("sensor.volvo_soc", "38")
    await _say(hass, clock, 40, "Preparing")
    assert device.ev_plan.deadline == deadline and device.latch.deadline is None
    assert device.ev_plan.reason != "target_reached"
    assert device.ev_plan.needed_kwh == pytest.approx(60 * 0.42 / device.ev.efficiency, abs=0.1)


async def test_a_full_car_is_switched_off_on_the_schedule(hass, clock):
    """v0.123.0: without Force charging nothing is left on for the car."""
    async_mock_service(hass, "input_number", "set_value")
    async_mock_service(hass, "input_boolean", "turn_on")
    off = async_mock_service(hass, "input_boolean", "turn_off")
    hass.states.async_set("sensor.ev_status", "Preparing")
    from datetime import timedelta

    from homeassistant.util import dt as dt_util

    entry = await _setup(
        hass, grid="500", fuse=0, devices=[_charger(**{CONF_CHARGER_STATUS: "sensor.ev_status"})]
    )
    device = hass.data[DOMAIN][entry.entry_id].ev_chargers[0]
    await _select(hass, MODE, "control")
    for day in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
        await _switch(hass, f"switch.powerpilot_garage_{day}_ready")
    now = dt_util.now().replace(minute=0, second=0, microsecond=0)
    device.committed |= {now, now + timedelta(hours=1)}       # its hour has begun
    hass.states.async_set("input_boolean.ev_switch", "on")
    await _say(hass, clock, 600, "Charging", "11000")
    assert hass.states.get(PLAN).attributes["reason"] == "planned"
    assert off == []
    await _say(hass, clock, 100, "Charging")            # it draws nothing
    plan = hass.states.get(PLAN).attributes
    assert plan["reason"] == "full" and not plan["want_a"] and plan["planned_hours"] == []
    assert off and off[-1].data["entity_id"] == "input_boolean.ev_switch"


async def test_guest_picked_while_the_own_car_is_away(hass, clock):
    hass.states.async_set("sensor.ev_status", "Available")
    hass.states.async_set("device_tracker.volvo", "not_home")
    car = _car(**{CONF_CAR_LOCATION: "device_tracker.volvo"})
    await _setup(hass, devices=[_charger(**{CONF_CHARGER_STATUS: "sensor.ev_status"}), car])
    await _select(hass, CAR, "Volvo")
    await _say(hass, clock, 40, "Available")
    await _say(hass, clock, 200, "Preparing")
    assert hass.states.get(CAR).state == "Volvo"
    await _say(hass, clock, 200, "Preparing")
    assert hass.states.get(CAR).state == "Guest"
    await _say(hass, clock, 120, "Available")
    assert hass.states.get(CAR).state == "Volvo"
    # A silent location is no guest, and the car's place is unknown.
    hass.states.async_set("device_tracker.volvo", "unavailable")
    await _say(hass, clock, 600, "Preparing")
    assert hass.states.get(CAR).state == "Volvo"
    assert hass.states.get("sensor.powerpilot_volvo_status").state == "unknown"


async def test_a_connected_car_says_full_or_target_reached(hass, clock):
    """v0.124.0: also without a car-ready day or Force charging."""
    def shown(slug):
        devices = hass.states.get("sensor.powerpilot_house").attributes["devices"]
        d = next(d for d in devices if d["slug"] == slug)
        return d["level_state"], d["level_target"]

    async def level(value):
        hass.states.async_set("sensor.volvo_soc", str(value))
        await _later(hass, clock, 5, grid="500")

    hass.states.async_set("sensor.ev_status", "Preparing")
    hass.states.async_set("device_tracker.volvo", "home")
    car = _car(**{CONF_CAR_LOCATION: "device_tracker.volvo"})
    await _setup(
        hass, grid="500", fuse=0, devices=[_charger(**{CONF_CHARGER_STATUS: "sensor.ev_status"}), car]
    )
    await _select(hass, CAR, "Volvo")
    await _select(hass, MODE, "shadow")
    assert hass.states.get(PLAN).attributes["reason"] == "no_ready_day"
    assert shown("garage") == shown("volvo") == (None, None)
    await level(82)
    assert shown("garage") == shown("volvo") == ("target", 80)
    await level(100)
    assert shown("garage") == shown("volvo") == ("full", None)
    # Force charging on its way to 100 %: not there yet at 82 %.
    await level(82)
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_garage_boost_target", "value": 100}, blocking=True,
    )
    await _switch(hass, "switch.powerpilot_garage_boost")
    assert shown("garage") == (None, None)
    await _switch(hass, "switch.powerpilot_garage_boost", False)
    # Charging, unplugged, or another car on the charger: nothing.
    await _say(hass, clock, 20, "Charging", "7000")
    assert shown("garage") == shown("volvo") == (None, None)
    await _say(hass, clock, 20, "Preparing")
    assert shown("volvo") == ("target", 80)
    hass.states.async_set("device_tracker.volvo", "not_home")
    await _say(hass, clock, 20, "Preparing")
    assert shown("garage") == shown("volvo") == (None, None)
    hass.states.async_set("device_tracker.volvo", "home")
    await _say(hass, clock, 20, "Available")
    assert shown("garage") == shown("volvo") == (None, None)
