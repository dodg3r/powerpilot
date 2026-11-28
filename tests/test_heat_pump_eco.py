"""Heat pump Eco on expensive hours the home battery cannot cover (v0.35.0)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.heat_pump_eco import (
    CONFIRM_SECONDS,
    MIN_SWITCH_SECONDS,
    RETRIES,
    REASON_BATTERY_SHORT,
    REASON_EXPENSIVE,
    REASON_NO_BATTERY_PLAN,
    REASON_NO_PRICES,
    REASON_NONE_NOW,
    REASON_NOT_NEEDED,
    REASON_OFF,
    EcoControl,
    EcoHour,
    add_cuts,
    cover_share,
    eco_load_cut,
    eco_command,
    entity_is_eco,
    plan_eco,
)

NOW = datetime(2026, 11, 28, 16, 0, tzinfo=timezone.utc)


def _hours(levels, covered=None, prices=None):
    out = []
    for i, level in enumerate(levels):
        price = prices[i] if prices else {"low": 1.0, "normal": 2.0, "high": 3.0}[level]
        out.append(EcoHour(NOW + timedelta(hours=i), price, level,
                           None if covered is None else covered[i]))
    return out


def test_cover_share():
    assert cover_share(-2.0, 2.0, 0.0) == 1.0
    assert cover_share(-1.0, 2.0, 0.0) == 0.5
    assert cover_share(0.0, 2.0, 0.0) == 0.0
    assert cover_share(0.0, 1.0, 1.5) == 1.0       # the sun covers the house
    assert cover_share(-1.0, 2.0, 0.0, eta_out=0.9) == 0.45
    assert cover_share(None, 2.0, 0.0) == 0.0


def test_battery_covers_17_but_not_18():
    """The user's case: the battery covers the first expensive hour, then
    runs short; only the uncovered one goes to Eco."""
    hours = _hours(["high", "high", "normal"], covered=[1.0, 0.2, 0.0])
    plan = plan_eco(hours, NOW, True, 3, has_battery=True, battery_planned=True)
    assert plan.hours == {NOW + timedelta(hours=1)}
    assert plan.now is False
    assert plan.reason == REASON_NONE_NOW
    assert plan.uncovered == 1

    later = plan_eco(hours, NOW + timedelta(hours=1), True, 3, True, True)
    assert later.now is True
    assert later.reason == REASON_BATTERY_SHORT


def test_all_covered_needs_no_eco():
    hours = _hours(["high", "high"], covered=[1.0, 0.9])
    plan = plan_eco(hours, NOW, True, 3, True, True)
    assert plan.hours == frozenset()
    assert plan.reason == REASON_NOT_NEEDED


def test_without_battery_every_expensive_hour_counts():
    hours = _hours(["high", "low", "high"])
    plan = plan_eco(hours, NOW, True, 3, has_battery=False, battery_planned=False)
    assert plan.hours == {NOW, NOW + timedelta(hours=2)}
    assert plan.reason == REASON_EXPENSIVE


def test_battery_without_plan_gives_no_eco():
    plan = plan_eco(_hours(["high"]), NOW, True, 3, has_battery=True, battery_planned=False)
    assert plan.hours == frozenset()
    assert plan.reason == REASON_NO_BATTERY_PLAN


def test_off_and_no_prices():
    assert plan_eco(_hours(["high"]), NOW, False, 3, False, False).reason == REASON_OFF
    assert plan_eco([EcoHour(NOW, None, None)], NOW, True, 3, False, False).reason == REASON_NO_PRICES


def test_max_hours_per_day_takes_the_dearest():
    hours = _hours(["high"] * 4, covered=[0.0] * 4, prices=[3.0, 5.0, 4.0, 3.5])
    plan = plan_eco(hours, NOW, True, 2, True, True)
    assert plan.hours == {NOW + timedelta(hours=1), NOW + timedelta(hours=2)}
    assert plan_eco(hours, NOW, True, 0, True, True).hours == frozenset()


def test_past_hours_are_left_out():
    hours = _hours(["high", "high"], covered=[0.0, 0.0])
    plan = plan_eco(hours, NOW + timedelta(hours=1), True, 3, True, True)
    assert plan.hours == {NOW + timedelta(hours=1)}


def test_eco_command():
    assert eco_command("switch", True) == ("switch", "turn_on", {})
    assert eco_command("input_boolean", False) == ("input_boolean", "turn_off", {})
    options = ["Normal", "Eco", "Boost"]
    assert eco_command("select", True, options) == ("select", "select_option", {"option": "Eco"})
    assert eco_command("select", False, options, "Boost") == ("select", "select_option", {"option": "Boost"})
    assert eco_command("select", False, options) == ("select", "select_option", {"option": "Normal"})
    assert eco_command("select", True, ["Normal", "Boost"]) is None
    assert eco_command("climate", True, ["none", "eco", "away"]) == (
        "climate", "set_preset_mode", {"preset_mode": "eco"})
    assert eco_command("climate", False, ["none", "eco", "away"]) == (
        "climate", "set_preset_mode", {"preset_mode": "none"})
    assert eco_command("sensor", True) is None


def test_entity_is_eco():
    assert entity_is_eco("switch", "on") is True
    assert entity_is_eco("switch", "off") is False
    assert entity_is_eco("select", "Eco") is True
    assert entity_is_eco("select", "Normal") is False
    assert entity_is_eco("climate", "heat", "eco") is True
    assert entity_is_eco("climate", "heat", None) is None


def test_control_sets_and_gives_back():
    c = EcoControl()
    opts = ["Comfort", "Eco"]
    assert c.step(True, True, "select", False, "Comfort", opts, 0) == (
        "select", "select_option", {"option": "Eco"})
    assert c.pending and not c.owned and c.restore_to == "Comfort"
    # The entity shows Eco: it is ours now (v0.37.0).
    assert c.step(True, True, "select", True, "Eco", opts, 10) is None
    assert c.owned and not c.pending and c.state == "owned"
    # No longer wanted, but too soon after Eco was set.
    assert c.step(True, False, "select", True, "Eco", opts, 20) is None
    assert c.step(True, False, "select", True, "Eco", opts, MIN_SWITCH_SECONDS) == (
        "select", "select_option", {"option": "Comfort"})
    assert not c.owned


def test_control_retries_until_the_entity_follows_then_gives_up():
    c = EcoControl()
    assert c.step(True, True, "switch", False, "off", [], 0) == ("switch", "turn_on", {})
    assert c.step(True, True, "switch", False, "off", [], 60) is None   # waiting
    sent = 1
    t = 0.0
    for _ in range(RETRIES):
        t += CONFIRM_SECONDS
        assert c.step(True, True, "switch", False, "off", [], t) == ("switch", "turn_on", {})
        sent += 1
    assert sent == 1 + RETRIES and c.tries == 1 + RETRIES
    t += CONFIRM_SECONDS
    assert c.step(True, True, "switch", False, "off", [], t) is None
    assert c.failed and c.state == "failed"
    # Said once; nothing more this Eco period.
    assert c.step(True, True, "switch", False, "off", [], t + 1000) is None
    assert not c.failed
    # The period ends: nothing to give back (it never went to Eco).
    assert c.step(True, False, "switch", False, "off", [], t + 2000) is None
    assert c.state == "idle"


def test_a_retry_that_works_is_ours():
    c = EcoControl()
    c.step(True, True, "switch", False, "off", [], 0)
    assert c.step(True, True, "switch", False, "off", [], CONFIRM_SECONDS) == ("switch", "turn_on", {})
    assert c.step(True, True, "switch", True, "on", [], CONFIRM_SECONDS + 5) is None
    assert c.owned and c.tries == 0


def test_control_leaves_eco_set_by_hand():
    c = EcoControl()
    # Already Eco by hand: not touched, and not turned off afterwards.
    assert c.step(True, True, "switch", True, "on", [], 0) is None
    assert c.step(True, False, "switch", True, "on", [], 1000) is None
    assert c.step(False, False, "switch", True, "on", [], 2000) is None


def test_off_by_hand_after_eco_was_seen_is_left_alone():
    c = EcoControl()
    assert c.step(True, True, "switch", False, "off", [], 0) == ("switch", "turn_on", {})
    assert c.step(True, True, "switch", True, "on", [], 5) is None      # seen
    # Turned off by hand: not set again this period, nothing to give back.
    assert c.step(True, True, "switch", False, "off", [], 700) is None
    assert c.state == "by_hand"
    assert c.step(True, True, "switch", False, "off", [], 1400) is None
    assert c.step(True, False, "switch", False, "off", [], 2100) is None
    assert not c.owned and c.state == "idle"
    # The next Eco period sets it again.
    assert c.step(True, True, "switch", False, "off", [], 2800) == ("switch", "turn_on", {})


def test_leaving_control_gives_back_at_once():
    c = EcoControl()
    c.step(True, True, "switch", False, "off", [], 0)
    c.step(True, True, "switch", True, "on", [], 2)
    assert c.step(False, True, "switch", True, "on", [], 5) == ("switch", "turn_off", {})
    assert c.step(False, True, "switch", False, "off", [], 6) is None


def test_leaving_control_while_waiting_gives_back_a_late_eco():
    c = EcoControl()
    c.step(True, True, "switch", False, "off", [], 0)
    # The entity went to Eco just as Control was left.
    assert c.step(False, True, "switch", True, "on", [], 5) == ("switch", "turn_off", {})


def test_control_kept_over_a_restart():
    c = EcoControl()
    c.step(True, True, "select", False, "Comfort", ["Comfort", "Eco"], 0)
    c.step(True, True, "select", True, "Eco", ["Comfort", "Eco"], 1)
    fresh = EcoControl()
    fresh.restore(c.as_dict())
    assert fresh.owned and fresh.restore_to == "Comfort"
    assert fresh.step(True, False, "select", True, "Eco", ["Comfort", "Eco"], 0) == (
        "select", "select_option", {"option": "Comfort"})


def test_eco_load_cut_during_and_the_hour_after():
    """v0.38.0: a little less during Eco, clearly less the hour after."""
    h = [NOW + timedelta(hours=i) for i in range(6)]
    cut = eco_load_cut([h[1], h[2], h[4]], 0.2, 0.5)
    assert cut == {h[1]: 0.2, h[2]: 0.2, h[3]: 0.5, h[4]: 0.2, h[5]: 0.5}
    assert eco_load_cut([h[1]], 0, 0.5) == {h[2]: 0.5}
    assert eco_load_cut([h[1]], -1, 0) == {}
    assert eco_load_cut([], 0.2, 0.5) == {}


def test_cuts_of_two_heat_pumps_add_up():
    a = {NOW: 0.2}
    b = {NOW: 0.5, NOW + timedelta(hours=1): 0.3}
    assert add_cuts(a, b, {}) == {NOW: 0.7, NOW + timedelta(hours=1): 0.3}
