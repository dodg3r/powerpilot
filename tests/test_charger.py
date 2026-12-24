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
    is_ev_paused,
    is_on,
    is_passing,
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


def test_charged_today_cost():
    """v0.72.0: each part at the buy price when it was charged."""
    from custom_components.powerpilot.charger import ChargedToday

    counter = ChargedToday()
    counter.add_kwh(2.0, 0.0, "2026-12-03", 0.5)
    counter.add_kwh(1.0, 10.0, "2026-12-03", 2.0)
    # No price known: the energy counts, the cost does not.
    counter.add_kwh(1.0, 20.0, "2026-12-03", None)
    assert counter.kwh == 4.0 and round(counter.cost, 2) == 3.0
    counter.add(3600, 30.0, "2026-12-03", 1.0)
    counter.add(3600, 40.0, "2026-12-03", 1.0)
    assert round(counter.cost, 2) == 3.02
    # A new day starts both at 0; a restored cost continues.
    counter.add_kwh(1.0, 50.0, "2026-12-04", 1.0)
    assert (counter.kwh, counter.cost) == (1.0, 1.0)
    assert ChargedToday("2026-12-04", 2.0, 1.5).cost == 1.5


def _button_state(status="Preparing", power=0.0):
    return ChargerState(start_button="button.start", stop_button="button.stop",
                        current="number.ev_a", current_a=10, status=status, power_w=power)


def _presses(steps):
    return [s[3]["entity_id"] for s in steps if s[0] == "call" and s[2] == "press"]


def test_button_start_waits_for_the_power():
    """v0.63.0: a start press is confirmed by the power, not by a timer."""
    state, memory = _button_state(), ChargerMemory()
    assert _presses(control_steps(10, state, memory, "generic", 0.0)) == ["button.start"]
    # The THOR shows the power about a minute later: no second press.
    for t in (30.0, 60.0, 61.0, 90.0):
        assert _presses(control_steps(10, state, memory, "generic", t)) == []
    state.power_w = 7000
    assert control_steps(10, state, memory, "generic", 95.0) == []
    assert memory.confirmed and memory.presses == 0
    # A stop: confirmed when the power drops.
    assert _presses(control_steps(0, state, memory, "generic", 200.0)) == ["button.stop"]
    state.power_w, state.status = 0.0, "Finishing"
    assert control_steps(0, state, memory, "generic", 202.0) == []
    assert memory.confirmed and not is_on(state, memory, 202.0)


def test_button_retries_three_times_then_gives_up():
    state, memory = _button_state(), ChargerMemory()
    pressed = []
    for t in range(0, 1200, 2):
        pressed += [(t, p) for p in _presses(control_steps(10, state, memory, "generic", float(t)))]
    # Pressed at 0, 180 and 360 s; given up after that.
    assert [t for t, _ in pressed] == [0, 180, 360]
    assert memory.failed and memory.presses == 3
    # A new status word: tried again.
    state.status = "Faulted"
    assert _presses(control_steps(10, state, memory, "generic", 1300.0)) == ["button.start"]
    assert not memory.failed


def test_button_stop_with_slow_status_not_pressed_again():
    """The power drops at once but the status still says charging: the
    stop is not pressed again while the press waits."""
    state, memory = _button_state("Charging", 7000), ChargerMemory()
    assert _presses(control_steps(0, state, memory, "generic", 0.0)) == ["button.stop"]
    state.power_w = 0.0
    for t in (2.0, 60.0, 120.0, 170.0):
        assert control_steps(0, state, memory, "generic", t) == []
    state.status = "Finishing"
    assert control_steps(0, state, memory, "generic", 175.0) == []
    assert memory.confirmed


def test_button_rejections():
    from custom_components.powerpilot.charger import press_rejected, rejection_state

    assert rejection_state(True, "A transaction is already active") is True
    assert rejection_state(False, "No active transaction is known") is False
    assert rejection_state(False, "The charger is not connected") is False
    assert rejection_state(True, "No active transaction is known") is None
    assert rejection_state(True, "timeout") is None
    # v0.84.0: a press still pending is never a rejection.
    from custom_components.powerpilot.charger import press_pending

    pending = "Command RemoteStopTransaction is still pending: no active transaction"
    assert press_pending(pending)
    assert rejection_state(False, pending) is None
    assert not press_pending("A transaction is already active")
    # A rejected start is not pressed again, and gives no notice.
    state, memory = _button_state(), ChargerMemory()
    control_steps(10, state, memory, "generic", 0.0)
    press_rejected(memory)
    for t in (200.0, 400.0, 600.0):
        assert control_steps(10, state, memory, "generic", t) == []
    assert memory.failed and memory.failed_told


def test_switch_charger_unchanged_by_button_rules():
    state = ChargerState(switch="switch.ev", current="number.ev_a", switch_on=False, current_a=10)
    memory = ChargerMemory()
    assert _calls(control_steps(10, state, memory, "generic", 0.0)) == [("switch", "turn_on", None)]
    assert control_steps(10, state, memory, "generic", 30.0) == []
    assert _calls(control_steps(10, state, memory, "generic", 61.0)) == [("switch", "turn_on", None)]
    assert memory.presses == 0


def _buttons(status, power=0.0) -> ChargerState:
    return ChargerState(
        status=status, power_w=power, start_button="button.start", stop_button="button.stop",
        current="number.current", current_a=16,
    )


def test_no_start_while_finishing_or_held():
    """v0.123.0: a charger that ends a session starts from "preparing"; a
    full or pausing car gets no start, but its current is still set."""
    def presses(status, **kw):
        steps = control_steps(16, _buttons(status), ChargerMemory(), "generic", 1000.0, **kw)
        return [s for s in steps if s[0] == "call" and s[2] == "press"]

    assert presses("preparing") and not presses("finishing")
    assert not presses("preparing", no_start=True)
    steps = control_steps(10, _buttons("preparing"), ChargerMemory(), "generic", 1000.0, no_start=True)
    assert steps and all(s[2] != "press" for s in steps if s[0] == "call")


def test_passing_and_pausing_words():
    assert is_ev_paused("SuspendedEV") and is_ev_paused("suspended_ev")
    assert not is_ev_paused("SuspendedEVSE")
    assert is_passing("Idle") and not is_passing("Preparing")
