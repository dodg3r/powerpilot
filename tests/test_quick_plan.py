"""The one-tap charge plan, "Charge plan for tomorrow" (v0.77.0; a switch
since v0.79.0)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pytest_homeassistant_custom_component.common import MockConfigEntry
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import (
    CONF_CAR_BATTERY,
    CONF_CAR_SOC,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_SWITCH,
    CONF_DEVICE_POWER,
    CONF_DEVICES,
    CONF_GRID_POWER,
    CONF_HP_RUNNING,
    DOMAIN,
)
from custom_components.powerpilot.ev_charge import (
    EvSettings,
    QuickPlan,
    next_deadline,
    quick_plan_deadline,
)
from custom_components.powerpilot.history import HistoryParts, dump, load
from custom_components.powerpilot.solar_surplus import HourlyLoad

TZ = timezone(timedelta(hours=1))


def _at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=TZ)    # 7 Dec = Monday


def test_deadline_is_tomorrow_or_tonight():
    assert quick_plan_deadline(_at(7, 21), "10:00") == _at(8, 10)
    assert quick_plan_deadline(_at(7, 8), "10:00") == _at(8, 10)
    # Before 04:00 it is still the night before.
    assert quick_plan_deadline(_at(8, 1, 30), "10:00") == _at(8, 10)
    # Never a time already passed.
    assert quick_plan_deadline(_at(8, 3), "02:00") == _at(9, 2)
    assert quick_plan_deadline(_at(7, 21), "bad") == _at(8, 10)


def test_tap_sets_tomorrow_and_gives_it_back():
    settings = EvSettings()
    quick = QuickPlan()
    changed = quick.start(_at(7, 21), settings)        # Monday evening
    assert sorted(changed) == ["ready_tuesday", "time_tuesday"]   # target already 80
    assert settings.ready["tuesday"] and settings.ready_time["tuesday"] == "10:00"
    assert settings.target["tuesday"] == 80
    assert next_deadline(_at(7, 21), settings) == (_at(8, 10), "tuesday")
    assert quick.update(_at(8, 9, 59), settings) == []
    assert sorted(quick.update(_at(8, 10), settings)) == ["ready_tuesday", "time_tuesday"]
    assert not settings.ready["tuesday"] and settings.ready_time["tuesday"] == "08:00"
    assert not quick.active


def test_own_target_and_time():
    settings = EvSettings()
    settings.set("quick_target", 90)
    settings.set("quick_time", "07:30")
    settings.set("target_tuesday", 60)
    quick = QuickPlan()
    quick.start(_at(7, 21), settings)
    assert settings.target["tuesday"] == 90 and settings.ready_time["tuesday"] == "07:30"
    quick.update(_at(8, 7, 30), settings)
    assert settings.target["tuesday"] == 60


def test_a_hand_change_is_kept():
    settings = EvSettings()
    quick = QuickPlan()
    quick.start(_at(7, 21), settings)
    settings.set("target_tuesday", 100)                # changed by hand
    quick.update(_at(8, 10), settings)
    assert settings.target["tuesday"] == 100
    assert not settings.ready["tuesday"]


def test_a_weekly_day_stays_on():
    settings = EvSettings()
    settings.set("ready_tuesday", True)
    settings.set("time_tuesday", "07:00")
    quick = QuickPlan()
    assert quick.start(_at(7, 21), settings) == ["time_tuesday"]
    quick.update(_at(8, 10), settings)
    assert settings.ready["tuesday"] and settings.ready_time["tuesday"] == "07:00"


def test_tap_again_keeps_the_first_values():
    settings = EvSettings()
    quick = QuickPlan()
    quick.start(_at(7, 21), settings)
    quick.start(_at(7, 22), settings)                  # same deadline
    quick.update(_at(8, 10), settings)
    assert not settings.ready["tuesday"]
    # A tap the next evening gives Tuesday back and plans Wednesday.
    quick.start(_at(7, 21), settings)
    changed = quick.start(_at(8, 21), settings)
    assert "ready_tuesday" in changed and "ready_wednesday" in changed
    assert not settings.ready["tuesday"] and settings.ready["wednesday"]


def test_kept_over_a_restart():
    settings = EvSettings()
    quick = QuickPlan()
    quick.start(_at(7, 21), settings)
    parts = HistoryParts(hourly_load=HourlyLoad(), days={}, quick={"garage": quick})
    data = dump(parts)
    again = QuickPlan()
    load(HistoryParts(hourly_load=HourlyLoad(), days={}, quick={"garage": again}),
         data, _at(7, 21).date())
    assert again.day == "tuesday" and again.deadline == _at(8, 10)
    again.update(_at(8, 10), settings)
    assert not settings.ready["tuesday"]
    assert dump(HistoryParts(hourly_load=HourlyLoad(), days={}, quick={"g": QuickPlan()}))["quick"] == {}


async def _setup(hass, entry_id=None):
    hass.states.async_set("sensor.grid", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.ev_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.volvo_soc", "40")
    hass.states.async_set("input_number.ev_current", "6", {"min": 6, "max": 16, "step": 1})
    hass.states.async_set("input_boolean.ev_switch", "off")
    data = {
        "name": "PowerPilot",
        CONF_HP_RUNNING: None,
        CONF_GRID_POWER: "sensor.grid",
        CONF_DEVICES: [
            {"name": "Garage", "type": "ev_charger", "slug": "garage",
             CONF_DEVICE_POWER: "sensor.ev_power",
             CONF_CHARGER_CURRENT: "input_number.ev_current",
             CONF_CHARGER_SWITCH: "input_boolean.ev_switch"},
            {"name": "Volvo", "type": "car", "slug": "volvo",
             CONF_CAR_SOC: "sensor.volvo_soc", CONF_CAR_BATTERY: 60},
        ],
    }
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data=data)
    entry.add_to_hass(hass)
    return entry


async def _switch(hass, entity_id, on):
    await hass.services.async_call(
        "switch", "turn_on" if on else "turn_off", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()


async def test_switch_on_and_off(hass):
    entry = await _setup(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    quick = "switch.powerpilot_garage_quick_plan"
    assert hass.states.get(quick).state == "off"
    assert hass.states.get("select.powerpilot_garage_quick_time").state == "10:00"
    assert float(hass.states.get("number.powerpilot_garage_quick_target").state) == 80
    await _switch(hass, quick, True)
    deadline = quick_plan_deadline(dt_util.now(), "10:00")
    day = deadline.strftime("%A").lower()
    assert hass.states.get(f"switch.powerpilot_garage_{day}_ready").state == "on"
    assert hass.states.get(f"select.powerpilot_garage_{day}_ready_time").state == "10:00"
    state = hass.states.get(quick)
    assert state.state == "on"
    assert state.attributes["ready_by"] == deadline.isoformat()
    assert state.attributes["target"] == 80
    # Off gives the day back at once.
    await _switch(hass, quick, False)
    assert hass.states.get(quick).state == "off"
    assert hass.states.get(f"switch.powerpilot_garage_{day}_ready").state == "off"
    assert hass.states.get(f"select.powerpilot_garage_{day}_ready_time").state == "08:00"


async def test_old_button_is_removed(hass):
    entry = await _setup(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "button", DOMAIN, f"{entry.entry_id}_garage_quick_plan",
        config_entry=entry, suggested_object_id="powerpilot_garage_quick_plan",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("button", DOMAIN, f"{entry.entry_id}_garage_quick_plan") is None
    assert registry.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_garage_quick_plan")
