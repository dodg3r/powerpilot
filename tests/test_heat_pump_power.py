"""Heat pump on / off by the schedule (v0.39.0)."""
from __future__ import annotations

from custom_components.powerpilot.heat_pump_eco import CONFIRM_SECONDS, MIN_SWITCH_SECONDS
from custom_components.powerpilot.heat_pump_power import (
    CONTROL_BOTH,
    CONTROL_ECO,
    CONTROL_ONOFF,
    DEFAULT_CONTROL_TYPE,
    PowerControl,
    controls_eco,
    schedule_state,
    controls_onoff,
    entity_is_off,
    off_hours,
    power_command,
    wants_off,
)
from custom_components.powerpilot.heat_pump_schedule import ScheduleSettings


def test_control_types():
    # Eco only is the default: on / off never acts unless picked.
    assert DEFAULT_CONTROL_TYPE == CONTROL_ECO
    assert controls_eco(CONTROL_ECO) and not controls_onoff(CONTROL_ECO)
    assert controls_onoff(CONTROL_ONOFF) and not controls_eco(CONTROL_ONOFF)
    assert controls_eco(CONTROL_BOTH) and controls_onoff(CONTROL_BOTH)
    assert controls_eco(None) and not controls_onoff(None)


def test_settings_control_type():
    s = ScheduleSettings()
    assert s.control_type == CONTROL_ECO
    assert s.set("control_type", CONTROL_BOTH) is True
    assert s.control_type == CONTROL_BOTH
    assert s.set("control_type", CONTROL_BOTH) is False
    assert s.set("control_type", "fly") is False
    assert s.control_type == CONTROL_BOTH


def test_wants_off_only_outside_run_hours_with_a_price():
    assert wants_off("off", True) is True
    assert wants_off("run", True) is False
    # No price for the hour now: no schedule to go by, stay on.
    assert wants_off("off", False) is False
    assert wants_off(None, True) is False


def test_entity_is_off():
    assert entity_is_off("switch", "off") is True
    assert entity_is_off("input_boolean", "on") is False
    assert entity_is_off("climate", "off") is True
    assert entity_is_off("climate", "heat") is False
    assert entity_is_off("switch", "unavailable") is None
    assert entity_is_off("switch", None) is None
    assert entity_is_off("sensor", "off") is None


def test_power_command():
    assert power_command("switch", False) == ("switch", "turn_off", {})
    assert power_command("input_boolean", True) == ("input_boolean", "turn_on", {})
    assert power_command("climate", False) == ("climate", "set_hvac_mode", {"hvac_mode": "off"})
    # Back to the HVAC mode it had.
    assert power_command("climate", True, "heat_cool", ["off", "heat", "heat_cool"]) == (
        "climate", "set_hvac_mode", {"hvac_mode": "heat_cool"})
    # Not known: heat first.
    assert power_command("climate", True, None, ["off", "auto", "heat"]) == (
        "climate", "set_hvac_mode", {"hvac_mode": "heat"})
    assert power_command("climate", True, "off", []) == ("climate", "turn_on", {})
    assert power_command("select", True) is None


def test_control_turns_off_and_on_again():
    c = PowerControl()
    modes = ["off", "heat"]
    assert c.step(True, True, "climate", False, "heat", modes, 0) == (
        "climate", "set_hvac_mode", {"hvac_mode": "off"})
    assert c.pending and c.restore_to == "heat"
    assert c.step(True, True, "climate", True, "off", modes, 10) is None
    assert c.owned
    # A run hour comes (after the gap): back on to heat.
    assert c.step(True, False, "climate", True, "off", modes, MIN_SWITCH_SECONDS) == (
        "climate", "set_hvac_mode", {"hvac_mode": "heat"})
    assert not c.owned


def test_control_leaves_a_heat_pump_turned_on_by_hand():
    c = PowerControl()
    assert c.step(True, True, "switch", False, "on", [], 0) == ("switch", "turn_off", {})
    assert c.step(True, True, "switch", True, "off", [], 10) is None
    # Turned on by hand during the off period: left alone.
    assert c.step(True, True, "switch", False, "on", [], 20) is None
    assert c.state == "by_hand"
    assert c.step(True, True, "switch", False, "on", [], 2000) is None


def test_control_never_turns_on_a_heat_pump_it_did_not_turn_off():
    c = PowerControl()
    # Off by hand before: not ours, nothing sent, nothing given back.
    assert c.step(True, True, "switch", True, "off", [], 0) is None
    assert c.step(True, False, "switch", True, "off", [], 2000) is None


def test_leaving_control_turns_it_on_at_once():
    c = PowerControl()
    c.step(True, True, "switch", False, "on", [], 0)
    c.step(True, True, "switch", True, "off", [], 10)
    assert c.step(False, True, "switch", True, "off", [], 20) == ("switch", "turn_on", {})


def test_kept_over_a_restart():
    c = PowerControl()
    c.step(True, True, "climate", False, "heat", ["off", "heat"], 0)
    c.step(True, True, "climate", True, "off", ["off", "heat"], 10)
    fresh = PowerControl()
    fresh.restore(c.as_dict())
    assert fresh.owned and fresh.restore_to == "heat"
    assert fresh.step(True, False, "climate", True, "off", ["off", "heat"], 0) == (
        "climate", "set_hvac_mode", {"hvac_mode": "heat"})


def test_restart_just_as_the_heat_pump_was_to_be_turned_on():
    """v0.41.1: a restart right after the turn-on command (lost) still turns
    the heat pump on: the claim is kept until it is seen on."""
    c = PowerControl()
    modes = ["off", "heat"]
    c.step(True, True, "climate", False, "heat", modes, 0)
    c.step(True, True, "climate", True, "off", modes, 10)
    assert c.step(True, False, "climate", True, "off", modes, MIN_SWITCH_SECONDS) == (
        "climate", "set_hvac_mode", {"hvac_mode": "heat"})
    fresh = PowerControl()
    fresh.restore(c.as_dict())
    assert fresh.step(True, False, "climate", True, "off", modes, 0) == (
        "climate", "set_hvac_mode", {"hvac_mode": "heat"})
    assert fresh.step(True, False, "climate", False, "heat", modes, 5) is None
    assert not fresh.claimed


def test_turn_on_is_checked_and_sent_again():
    c = PowerControl()
    c.step(True, True, "switch", False, "on", [], 0)
    c.step(True, True, "switch", True, "off", [], 10)
    t = MIN_SWITCH_SECONDS
    assert c.step(True, False, "switch", True, "off", [], t) == ("switch", "turn_on", {})
    assert c.step(True, False, "switch", True, "off", [], t + CONFIRM_SECONDS) == ("switch", "turn_on", {})


def test_schedule_state_tells_eco_with_eco_only():
    """v0.62.0: with Eco only the schedule sensor says Eco / Normal, not
    run / not run (the heat pump runs every hour)."""
    assert schedule_state(CONTROL_ECO, "off", True) == "eco"
    assert schedule_state(CONTROL_ECO, "run", False) == "normal"
    assert schedule_state(None, "off", False) == "normal"
    assert schedule_state(CONTROL_ECO, None, True) is None
    assert schedule_state(CONTROL_ONOFF, "off", True) == "off"
    assert schedule_state(CONTROL_BOTH, "run", False) == "run"


def test_off_hours_only_with_both():
    """v0.66.0: with Both, the hours the schedule turns the heat pump off
    get no Eco; an hour without a price is never off."""
    from datetime import datetime, timedelta, timezone

    from custom_components.powerpilot.heat_pump_eco import EcoHour, plan_eco

    start = datetime(2026, 12, 2, 16, 0, tzinfo=timezone.utc)
    rows = [
        {"start": (start + timedelta(hours=i)).isoformat(), "run": run, "price": price}
        for i, (run, price) in enumerate([(0.0, 3.0), (1.0, 2.5), (0.0, 2.0), (0.5, 1.0), (0.0, None)])
    ]
    assert off_hours(CONTROL_ECO, rows) == frozenset()
    assert off_hours(CONTROL_ONOFF, rows) == frozenset()
    off = off_hours(CONTROL_BOTH, rows)
    assert off == {start, start + timedelta(hours=2)}
    assert off_hours(CONTROL_BOTH, [{"start": "bad", "run": 0, "price": 1.0}]) == frozenset()

    hours = [EcoHour(start + timedelta(hours=i), p) for i, p in enumerate([3.0, 2.5, 2.0, 1.0])]
    # Without the off hours the dearest two are 16:00 and 17:00; the pump
    # is off at 16:00, so Eco moves to the dearest hours it runs.
    assert plan_eco(hours, start, True, 2).hours == {start, start + timedelta(hours=1)}
    plan = plan_eco(hours, start, True, 2, off)
    assert plan.hours == {start + timedelta(hours=1), start + timedelta(hours=3)}
    assert not plan.now
