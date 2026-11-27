"""The charger's statuses and Control's steps (pure, v0.17.0)."""
from __future__ import annotations

from custom_components.powerpilot.charger import (
    ChargerMemory,
    ChargerState,
    amp_levels,
    car_connected,
    control_steps,
    is_complete,
    is_disconnected,
    is_on,
    is_session_closed,
    is_session_open,
    level_at_or_below,
)


def test_status_words():
    assert is_disconnected("charger_free") and is_disconnected("Available")
    assert is_disconnected("Not Connected")
    assert not is_disconnected("Charging") and not is_disconnected("weird_brand_word")
    assert is_complete("charger_end") and is_complete("Finishing")
    assert is_session_open("SuspendedEV") and is_session_open("suspended-evse")
    assert is_session_open("charger_charging")
    assert is_session_closed("Preparing") and not is_session_closed("unknown")
    assert car_connected(None, False)
    assert not car_connected("unavailable", True)
    assert not car_connected("available", True)
    assert car_connected("Charging", True)


def test_levels():
    assert amp_levels("tuya", 6, 32) == [6, 8, 10, 13, 16, 20, 24, 32]
    assert amp_levels("generic", 6, 8) == [6, 7, 8]
    assert level_at_or_below(12.5, [6, 8, 10, 13]) == 10
    assert level_at_or_below(5, [6, 8]) == 0


def _calls(steps):
    return [(s[1], s[2], s[3].get("value", s[3].get("option"))) for s in steps if s[0] == "call"]


def test_switch_start_set_and_raise_limit():
    state = ChargerState(switch="switch.ev", current="number.ev_a", switch_on=False, current_a=6)
    memory = ChargerMemory()
    steps = control_steps(10, state, memory, "generic", 100.0)
    assert _calls(steps) == [("number", "set_value", 10), ("switch", "turn_on", None)]
    # On at 10 A: a raise only after 30 s; a lower current at once.
    state.switch_on, state.current_a = True, 10
    assert control_steps(16, state, memory, "generic", 110.0) == []
    assert _calls(control_steps(16, state, memory, "generic", 131.0)) == [("number", "set_value", 16)]
    state.current_a = 16
    assert _calls(control_steps(8, state, memory, "generic", 132.0)) == [("number", "set_value", 8)]
    assert _calls(control_steps(0, state, memory, "generic", 133.0)) == [("switch", "turn_off", None)]


def test_select_current():
    state = ChargerState(switch="switch.ev", current="select.ev_a", switch_on=True, current_a=6)
    assert _calls(control_steps(8, state, ChargerMemory(), "generic", 0.0)) == [
        ("select", "select_option", "8")]


def test_tuya_lowers_with_stop_set_start():
    state = ChargerState(switch="switch.ev", current="number.ev_a", switch_on=True, current_a=16)
    steps = control_steps(10, state, ChargerMemory(), "tuya", 0.0)
    assert [s[0] for s in steps] == ["call", "sleep", "call", "sleep", "call"]
    assert _calls(steps) == [("switch", "turn_off", None), ("number", "set_value", 10),
                             ("switch", "turn_on", None)]


def test_buttons():
    state = ChargerState(start_button="button.start", stop_button="button.stop",
                         current="number.ev_a", current_a=10, status="Preparing", power_w=0)
    memory = ChargerMemory()
    assert state.uses_buttons
    assert not is_on(state, memory, 0.0)
    assert _calls(control_steps(10, state, memory, "generic", 0.0)) == [("button", "press", None)]
    # The press counts as on for 60 s.
    assert is_on(state, memory, 30.0)
    assert control_steps(10, state, memory, "generic", 30.0) == []
    # After 60 s an open session counts as on, whatever the power.
    state.status = "SuspendedEV"
    assert is_on(state, memory, 100.0)
    steps = control_steps(0, state, memory, "generic", 100.0)
    assert steps[0][3]["entity_id"] == "button.stop"
    # No stop press when no session is open and nothing draws.
    state.status = "Available"
    assert not is_on(state, memory, 200.0)
    assert control_steps(0, state, memory, "generic", 200.0) == []
    # No start press while a session is open (the charger rejects it).
    fresh = ChargerMemory()
    open_state = ChargerState(start_button="button.start", stop_button="button.stop",
                              status="charging", power_w=0)
    assert is_on(open_state, fresh, 0.0)


def test_charged_today():
    from custom_components.powerpilot.charger import ChargedToday

    counter = ChargedToday()
    assert counter.add(11000, 0.0, "2026-11-27") == 0
    # 11 kW for 10 s.
    assert counter.add(11000, 10.0, "2026-11-27") == 0.031
    # A long gap counts 50 s at most.
    assert counter.add(3600, 1000.0, "2026-11-27") == 0.081
    # Midnight: start over.
    assert counter.add(3600, 1010.0, "2026-11-28") == 0.01
    # Restored value continues.
    kept = ChargedToday("2026-11-28", 2.5)
    kept.add(0, 0.0, "2026-11-28")
    assert kept.add(3600, 10.0, "2026-11-28") == 2.51
