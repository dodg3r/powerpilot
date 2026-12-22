"""A heat pump's own settings, its schedule sensor and Eco in Control."""
from __future__ import annotations

from datetime import timedelta

import pytest

from homeassistant.core import State
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
    mock_restore_cache,
)

from custom_components.powerpilot.const import (
    CONF_HP_ECO_CONTROL,
    CONF_HP_OUTDOOR,
    CONF_HP_RUNNING,
    CONF_PRICE_SENSOR,
    DOMAIN,
)

SCHEDULE = "sensor.powerpilot_heat_pump_schedule"


async def _setup(hass):
    hass.states.async_set("switch.hp", "on")
    hass.states.async_set("sensor.outdoor", "-3")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp", CONF_HP_OUTDOOR: "sensor.outdoor"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _select(hass, entity_id, option):
    await hass.services.async_call(
        "select", "select_option", {"entity_id": entity_id, "option": option}, blocking=True
    )
    await hass.async_block_till_done()



@pytest.fixture(autouse=True)
def _no_startup_grace(monkeypatch):
    """Heat pump Control waits 30 s after setup (v0.41.1); not in these tests."""
    monkeypatch.setattr("custom_components.powerpilot.heat_pump_control.CONTROL_STARTUP_GRACE_SECONDS", 0)

async def test_settings_entities_and_read_mode(hass):
    await _setup(hass)
    mode = hass.states.get("select.powerpilot_heat_pump_mode")
    assert mode.state == "read"
    # Control is offered since v0.35.0 (it switches the Eco entity only).
    assert mode.attributes["options"] == ["read", "shadow", "control"]
    assert hass.states.get("switch.powerpilot_heat_pump_eco_expensive").state == "on"
    assert float(hass.states.get("number.powerpilot_heat_pump_eco_max_hours").state) == 3
    # Less house use in the battery plan during Eco (v0.38.0), more after it
    # (v0.71.0, replaces "Less use the hour after Eco").
    assert float(hass.states.get("number.powerpilot_heat_pump_eco_during_kwh").state) == 0.2
    assert float(hass.states.get("number.powerpilot_heat_pump_eco_rebound_kwh").state) == 0.5
    assert float(hass.states.get("number.powerpilot_heat_pump_eco_rebound_hours").state) == 1
    assert hass.states.get("number.powerpilot_heat_pump_eco_after_kwh") is None
    assert hass.states.get("select.powerpilot_heat_pump_schedule_mode").state == "auto"
    assert float(hass.states.get("number.powerpilot_heat_pump_run_hours").state) == 8
    assert float(hass.states.get("number.powerpilot_heat_pump_max_outdoor_temp").state) == 5
    assert hass.states.get("switch.powerpilot_heat_pump_outdoor_limit").state == "off"
    assert hass.states.get("switch.powerpilot_heat_pump_monday").state == "on"
    assert hass.states.get("select.powerpilot_heat_pump_monday_start").state == "06:00"
    assert hass.states.get("select.powerpilot_heat_pump_sunday_stop").state == "22:00"
    schedule = hass.states.get(SCHEDULE)
    assert schedule.state == "unknown"
    assert schedule.attributes["reason"] == "read_mode"
    assert schedule.attributes["hours"] == []


async def test_shadow_manual_schedule_and_outdoor_limit(hass):
    await _setup(hass)
    await _select(hass, "select.powerpilot_heat_pump_mode", "shadow")
    await _select(hass, "select.powerpilot_heat_pump_schedule_mode", "manual")
    # Run around the clock today, whatever weekday the test runs on.
    for day in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
        await _select(hass, f"select.powerpilot_heat_pump_{day}_start", "00:00")
        await _select(hass, f"select.powerpilot_heat_pump_{day}_stop", "00:00")
    schedule = hass.states.get(SCHEDULE)
    assert schedule.attributes["plan_state"] == "run"
    # Eco only (the default, v0.62.0): the state tells Eco, not run / off.
    assert schedule.state == "normal"
    assert schedule.attributes["reason"] == "manual"
    assert schedule.attributes["outdoor_temperature"] == -3
    assert len(schedule.attributes["hours"]) == 24

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.powerpilot_heat_pump_outdoor_limit"},
        blocking=True,
    )
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.powerpilot_heat_pump_max_outdoor_temp", "value": -5},
        blocking=True,
    )
    await hass.async_block_till_done()
    schedule = hass.states.get(SCHEDULE)
    assert schedule.attributes["plan_state"] == "off"
    assert schedule.attributes["reason"] == "outdoor_limit"
    # With on / off control the state is the schedule's.
    await _select(hass, "select.powerpilot_heat_pump_control_type", "onoff")
    assert hass.states.get(SCHEDULE).state == "off"
    assert schedule.attributes["blocked"] is True


async def test_auto_without_prices(hass):
    await _setup(hass)
    await _select(hass, "select.powerpilot_heat_pump_mode", "shadow")
    schedule = hass.states.get(SCHEDULE)
    assert schedule.attributes["plan_state"] == "off"
    assert schedule.attributes["reason"] == "no_prices"


async def test_settings_are_kept_over_a_restart(hass):
    mock_restore_cache(hass, [
        State("select.powerpilot_heat_pump_mode", "shadow"),
        State("select.powerpilot_heat_pump_schedule_mode", "manual"),
        State("switch.powerpilot_heat_pump_sunday", "off"),
        State("select.powerpilot_heat_pump_monday_start", "05:15"),
        State("number.powerpilot_heat_pump_run_hours", "5"),
        State("select.powerpilot_heat_pump_tuesday_stop", "not a time"),
    ])
    await _setup(hass)
    assert hass.states.get("select.powerpilot_heat_pump_mode").state == "shadow"
    assert hass.states.get("switch.powerpilot_heat_pump_sunday").state == "off"
    assert hass.states.get("select.powerpilot_heat_pump_monday_start").state == "05:15"
    assert hass.states.get("select.powerpilot_heat_pump_tuesday_stop").state == "22:00"
    assert float(hass.states.get("number.powerpilot_heat_pump_run_hours").state) == 5
    schedule = hass.states.get(SCHEDULE)
    assert schedule.attributes["mode"] == "shadow"
    assert schedule.attributes["schedule_mode"] == "manual"
    assert schedule.attributes["reason"] in ("manual", "outdoor_limit")


async def test_no_heat_pump_no_settings(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={"name": "PowerPilot"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("select.powerpilot_heat_pump_mode") is None
    assert sorted(hass.states.async_entity_ids("switch")) == [
        "switch.powerpilot_debug_log", "switch.powerpilot_simple_view_lock",
    ]


async def test_control_sets_eco_on_an_expensive_hour_and_gives_it_back(hass):
    """The day's dearest hour: Control sets the Eco entity and turns it back
    when Control is left (v0.35.0; v0.41.0 the day's dearest hours)."""
    start = dt_util.now().replace(minute=0, second=0, microsecond=0)
    today = start.replace(hour=0)
    raw = []
    for h in range(48):
        at = today + timedelta(hours=h)
        raw.append({"start": at.isoformat(), "value": 5.0 if at == start else 1.0 + h / 100})
    hass.states.async_set("sensor.nordpool", "1.0", {
        "raw_today": raw[:24], "raw_tomorrow": raw[24:], "unit_of_measurement": "SEK/kWh",
    })
    hass.states.async_set("switch.hp", "on")
    hass.states.async_set("input_boolean.hp_eco", "off")
    on = async_mock_service(hass, "input_boolean", "turn_on")
    off = async_mock_service(hass, "input_boolean", "turn_off")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={
            "name": "PowerPilot", CONF_HP_RUNNING: "switch.hp",
            CONF_HP_ECO_CONTROL: "input_boolean.hp_eco",
            CONF_PRICE_SENSOR: "sensor.nordpool",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await _select(hass, "select.powerpilot_heat_pump_mode", "shadow")
    schedule = hass.states.get(SCHEDULE)
    assert schedule.attributes["eco_now"] is True
    assert schedule.attributes["eco_reason"] == "dearest"
    # Eco only (the default control type): no run hours used (v0.41.0).
    assert schedule.attributes["schedule_used"] is False
    assert start.isoformat() in schedule.attributes["eco_hours"]
    assert schedule.attributes["hours"][0]["eco"] is True
    assert not on  # Shadow only shows

    await _select(hass, "select.powerpilot_heat_pump_mode", "control")
    await hass.async_block_till_done()
    assert len(on) == 1
    assert on[0].data["entity_id"] == "input_boolean.hp_eco"
    # Sent, but Eco counts as set only once the entity shows it (v0.37.0).
    assert hass.states.get(SCHEDULE).attributes["eco_control"] == "pending"
    hass.states.async_set("input_boolean.hp_eco", "on")
    await hass.async_block_till_done()
    assert hass.states.get(SCHEDULE).attributes["eco_set_by_powerpilot"] is True
    assert hass.states.get(SCHEDULE).attributes["eco_control"] == "owned"

    await _select(hass, "select.powerpilot_heat_pump_mode", "read")
    await hass.async_block_till_done()
    assert len(off) == 1
    assert hass.states.get(SCHEDULE).attributes["eco_set_by_powerpilot"] is False


async def test_price_limit_settings(hass):
    """v0.105.0: Auto's price limit, in the price's unit, kept over a restart."""
    today = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
    raw = [
        {"start": (today + timedelta(hours=h)).isoformat(), "value": 2.0} for h in range(24)
    ]
    hass.states.async_set("sensor.nordpool", "2.0", {
        "raw_today": raw, "raw_tomorrow": [], "unit_of_measurement": "SEK/kWh",
    })
    mock_restore_cache(hass, [
        State("select.powerpilot_heat_pump_mode", "shadow"),
        State("number.powerpilot_heat_pump_run_hours", "24"),
        State("number.powerpilot_heat_pump_max_price", "1.5"),
    ])
    hass.states.async_set("switch.hp", "on")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
        data={
            "name": "PowerPilot", CONF_HP_RUNNING: "switch.hp",
            CONF_PRICE_SENSOR: "sensor.nordpool",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    limit = hass.states.get("number.powerpilot_heat_pump_max_price")
    assert float(limit.state) == 1.5
    assert limit.attributes["unit_of_measurement"] == "SEK/kWh"
    assert hass.states.get("switch.powerpilot_heat_pump_price_limit").state == "off"
    assert hass.states.get(SCHEDULE).attributes["plan_state"] == "run"
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.powerpilot_heat_pump_price_limit"},
        blocking=True,
    )
    await hass.async_block_till_done()
    schedule = hass.states.get(SCHEDULE).attributes
    assert schedule["plan_state"] == "off" and schedule["reason"] == "price_limit"
    assert schedule["price_limit"] is True and schedule["max_price"] == 1.5
