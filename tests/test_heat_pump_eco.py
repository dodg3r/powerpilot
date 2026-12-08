"""Heat pump Eco on the most expensive hours of each day (v0.35.0, v0.41.0)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.heat_pump_eco import (
    CONFIRM_SECONDS,
    LATE_SECONDS,
    MIN_SWITCH_SECONDS,
    RETRIES,
    REASON_DEAREST,
    REASON_NO_PRICES,
    REASON_NONE_LEFT,
    REASON_NONE_NOW,
    REASON_OFF,
    EcoControl,
    EcoHour,
    add_cuts,
    cover_share,
    eco_count,
    eco_load_cut,
    eco_command,
    entity_is_eco,
    plan_eco,
)

NOW = datetime(2026, 11, 28, 16, 0, tzinfo=timezone.utc)


def _hours(prices, start=NOW):
    return [EcoHour(start + timedelta(hours=i), p) for i, p in enumerate(prices)]


def test_cover_share():
    assert cover_share(-2.0, 2.0, 0.0) == 1.0
    assert cover_share(-1.0, 2.0, 0.0) == 0.5
    assert cover_share(0.0, 2.0, 0.0) == 0.0
    assert cover_share(0.0, 1.0, 1.5) == 1.0       # the sun covers the house
    assert cover_share(-1.0, 2.0, 0.0, eta_out=0.9) == 0.45
    assert cover_share(None, 2.0, 0.0) == 0.0


def test_the_dearest_hours_of_the_day_whatever_the_battery():
    """The user's case: max 6 Eco hours = the day's 6 most expensive hours."""
    morning = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)
    prices = [1.0, 2.0, 9.0, 8.0, 3.0, 7.0, 6.0, 5.0, 4.0, 0.5]
    plan = plan_eco(_hours(prices, morning), morning, True, 6)
    assert plan.hours == {morning + timedelta(hours=i) for i in (2, 3, 5, 6, 7, 8)}
    assert plan.now is False
    assert plan.reason == REASON_NONE_NOW

    later = plan_eco(_hours(prices, morning), morning + timedelta(hours=2), True, 6)
    assert later.now is True
    assert later.reason == REASON_DEAREST


def test_max_hours_per_day_takes_the_dearest():
    hours = _hours([3.0, 5.0, 4.0, 3.5])
    plan = plan_eco(hours, NOW, True, 2)
    assert plan.hours == {NOW + timedelta(hours=1), NOW + timedelta(hours=2)}
    none = plan_eco(hours, NOW, True, 0)
    assert none.hours == frozenset()
    assert none.reason == REASON_NONE_LEFT


def test_part_hours_count_as_whole():
    assert eco_count(2.5) == 3
    assert eco_count(0) == 0
    assert eco_count(None) == 0
    assert eco_count(-1) == 0


def test_past_hours_keep_the_days_picks():
    """An Eco hour that has passed still counts for its day: the day never
    gets more than max hours as it goes on."""
    hours = _hours([9.0, 8.0, 1.0, 2.0])
    plan = plan_eco(hours, NOW + timedelta(hours=1), True, 2)
    assert plan.hours == {NOW + timedelta(hours=1)}
    assert plan.now is True
    gone = plan_eco(hours, NOW + timedelta(hours=2), True, 2)
    assert gone.hours == frozenset()
    assert gone.reason == REASON_NONE_LEFT


def test_each_day_on_its_own():
    day1 = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)
    hours = _hours([5.0, 4.0, 1.0, 9.0, 8.0, 7.0], start=day1)
    # 20-23 on day one, 00-01 on day two.
    hours = [
        EcoHour(h.start, h.price, h.start.date()) for h in hours
    ]
    plan = plan_eco(hours, day1, True, 1)
    assert plan.hours == {day1 + timedelta(hours=3), day1 + timedelta(hours=4)}


def test_local_day_is_used_when_given():
    """The hub gives the local calendar day; it wins over the UTC date."""
    start = datetime(2026, 11, 28, 22, 0, tzinfo=timezone.utc)
    hours = [
        EcoHour(start, 9.0, start.date()),
        EcoHour(start + timedelta(hours=1), 8.0, start.date()),  # local day one
        EcoHour(start + timedelta(hours=2), 1.0, (start + timedelta(hours=2)).date()),
    ]
    plan = plan_eco(hours, start, True, 1)
    assert plan.hours == {start, start + timedelta(hours=2)}


def test_ties_go_to_the_earlier_hour():
    plan = plan_eco(_hours([2.0, 2.0, 2.0]), NOW, True, 1)
    assert plan.hours == {NOW}


def test_off_and_no_prices():
    assert plan_eco(_hours([3.0]), NOW, False, 3).reason == REASON_OFF
    assert plan_eco([EcoHour(NOW, None)], NOW, True, 3).reason == REASON_NO_PRICES
    # Only past prices: nothing to plan.
    assert plan_eco(_hours([3.0]), NOW + timedelta(hours=1), True, 3).reason == REASON_NO_PRICES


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


def test_control_takes_away_eco_set_by_someone_else():
    """v0.42.0: Eco on when it should be off is turned off, whoever set it."""
    c = EcoControl()
    # Already Eco when the Eco hour starts: taken over, turned off after.
    assert c.step(True, True, "switch", True, "on", [], 0) is None
    assert c.claimed
    assert c.step(True, False, "switch", True, "on", [], 1000) == ("switch", "turn_off", {})
    # Eco set by hand outside the Eco hours: turned off too, to the normal option.
    d = EcoControl()
    opts = ["Comfort", "Eco"]
    assert d.step(True, False, "select", True, "Eco", opts, 0) == (
        "select", "select_option", {"option": "Comfort"})
    assert d.state == "releasing"
    assert d.step(True, False, "select", False, "Comfort", opts, 5) is None
    assert not d.claimed


def test_shadow_and_read_never_touch_eco_set_by_someone_else():
    c = EcoControl()
    assert c.step(False, False, "switch", True, "on", [], 0) is None
    assert c.step(False, True, "switch", True, "on", [], 0) is None
    assert not c.claimed


def test_eco_off_by_hand_in_an_eco_hour_is_still_left_alone():
    c = EcoControl()
    c.step(True, True, "switch", False, "off", [], 0)
    c.step(True, True, "switch", True, "on", [], 5)
    assert c.step(True, True, "switch", False, "off", [], 700) is None
    assert c.state == "by_hand"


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


def _owned_select():
    c = EcoControl()
    opts = ["Comfort", "Eco"]
    c.step(True, True, "select", False, "Comfort", opts, 0)
    c.step(True, True, "select", True, "Eco", opts, 1)
    return c, opts


def test_give_back_is_checked_and_sent_again():
    """v0.41.1: the entity must leave Eco after a give back, like Eco on."""
    c, opts = _owned_select()
    back = ("select", "select_option", {"option": "Comfort"})
    t = MIN_SWITCH_SECONDS
    assert c.step(True, False, "select", True, "Eco", opts, t) == back
    assert c.claimed and c.state == "releasing"
    assert c.step(True, False, "select", True, "Eco", opts, t + 60) is None   # waiting
    for _ in range(RETRIES):
        t += CONFIRM_SECONDS
        assert c.step(True, False, "select", True, "Eco", opts, t) == back
    t += CONFIRM_SECONDS
    assert c.step(True, False, "select", True, "Eco", opts, t) is None
    assert c.release_failed and not c.claimed
    # Said once, and not tried again while it stays in Eco.
    assert c.step(True, False, "select", True, "Eco", opts, t + 500) is None
    assert not c.release_failed
    assert c.step(True, False, "select", True, "Eco", opts, t + 5000) is None
    # Once out of Eco, Eco set again by someone is taken away again.
    assert c.step(True, False, "select", False, "Comfort", opts, t + 6000) is None
    assert c.step(True, False, "select", True, "Eco", opts, t + 7000) is not None


def test_give_back_seen_ends_the_claim():
    c, opts = _owned_select()
    c.step(True, False, "select", True, "Eco", opts, MIN_SWITCH_SECONDS)
    assert c.step(True, False, "select", False, "Comfort", opts, MIN_SWITCH_SECONDS + 5) is None
    assert not c.claimed and c.state == "idle"
    assert c.as_dict()["owned"] is False


def test_restart_in_the_middle_of_giving_back_gives_back_again():
    """The user's case: Home Assistant restarted just as Eco was to be
    turned off, so the command was lost. The claim is kept until the entity
    is seen out of Eco, and the next start gives it back."""
    c, opts = _owned_select()
    c.step(True, False, "select", True, "Eco", opts, MIN_SWITCH_SECONDS)  # sent, lost
    stored = c.as_dict()
    assert stored == {"owned": True, "restore_to": "Comfort"}
    fresh = EcoControl()
    fresh.restore(stored)
    assert fresh.step(True, False, "select", True, "Eco", opts, 0) == (
        "select", "select_option", {"option": "Comfort"})
    # Also when Control was left meanwhile (Read): still given back.
    other = EcoControl()
    other.restore(stored)
    assert other.step(False, False, "select", True, "Eco", opts, 0) is not None


def test_restart_while_eco_was_sent_but_not_seen():
    """A restart before the entity showed Eco keeps the claim too."""
    c = EcoControl()
    c.step(True, True, "switch", False, "off", [], 0)
    assert c.pending and c.as_dict()["owned"] is True
    fresh = EcoControl()
    fresh.restore(c.as_dict())
    # Eco arrived meanwhile, and the Eco hour is over: given back.
    assert fresh.step(True, False, "switch", True, "on", [], 0) == ("switch", "turn_off", {})


def test_restart_in_an_eco_hour_sets_a_missing_eco_again():
    """Read back after a restart, Eco hour, entity not in Eco: Eco is sent
    again (a lost command, not a change by hand)."""
    c, opts = _owned_select()
    fresh = EcoControl()
    fresh.restore(c.as_dict())
    assert fresh.step(True, True, "select", False, "Comfort", opts, 0) == (
        "select", "select_option", {"option": "Eco"})
    assert fresh.state == "pending"


def test_restart_outside_eco_with_eco_already_gone_drops_the_claim():
    c, opts = _owned_select()
    fresh = EcoControl()
    fresh.restore(c.as_dict())
    assert fresh.step(True, False, "select", False, "Comfort", opts, 0) is None
    assert not fresh.claimed


def test_unknown_state_waits():
    """An entity not back yet (unavailable) decides nothing."""
    c, opts = _owned_select()
    fresh = EcoControl()
    fresh.restore(c.as_dict())
    assert fresh.step(True, False, "select", None, None, opts, 0) is None
    assert fresh.claimed
    assert fresh.step(True, False, "select", True, "Eco", opts, 5) is not None


def test_a_late_eco_after_the_period_is_given_back():
    """The Eco period ends before a sent Eco shows up: the claim is kept
    for a while and the late Eco is given back."""
    c = EcoControl()
    c.step(True, True, "switch", False, "off", [], 0)
    assert c.step(True, False, "switch", False, "off", [], 30) is None
    assert c.claimed
    # It shows up: ours, given back once the 10 minutes between periods pass.
    assert c.step(True, False, "switch", True, "on", [], 90) is None
    assert c.owned
    assert c.step(True, False, "switch", True, "on", [], MIN_SWITCH_SECONDS) == ("switch", "turn_off", {})


def test_a_sent_eco_that_never_comes_is_let_go():
    c = EcoControl()
    c.step(True, True, "switch", False, "off", [], 0)
    c.step(True, False, "switch", False, "off", [], 30)
    assert c.step(True, False, "switch", False, "off", [], LATE_SECONDS + 1) is None
    assert not c.claimed
    # Eco set by hand later is not ours.
    assert c.step(True, False, "switch", True, "on", [], LATE_SECONDS + 100) is None


def test_eco_wanted_again_while_giving_back_keeps_it():
    c, opts = _owned_select()
    c.step(True, False, "select", True, "Eco", opts, MIN_SWITCH_SECONDS)
    assert c.step(True, True, "select", True, "Eco", opts, MIN_SWITCH_SECONDS + 5) is None
    assert c.owned and c.claimed and c.state == "owned"


def test_eco_load_cut_during_and_the_catch_up_after():
    """v0.38.0: a little less during Eco. v0.71.0: more after it (the heat
    pump catches up), spread over the hours picked; below zero = more."""
    h = [NOW + timedelta(hours=i) for i in range(8)]
    cut = eco_load_cut([h[1], h[2], h[4]], 0.2, 0.5)
    assert cut == {h[1]: 0.2, h[2]: 0.2, h[3]: -0.5, h[4]: 0.2, h[5]: -0.5}
    assert eco_load_cut([h[1]], 0, 0.5) == {h[2]: -0.5}
    assert eco_load_cut([h[1]], -1, 0) == {}
    assert eco_load_cut([], 0.2, 0.5) == {}
    # Spread over two hours; an Eco hour takes no share.
    assert eco_load_cut([h[1]], 0, 1.0, 2) == {h[2]: -0.5, h[3]: -0.5}
    assert eco_load_cut([h[1], h[3]], 0, 1.0, 2) == {h[2]: -0.5, h[4]: -0.5, h[5]: -0.5}
    # At least one hour, at most six.
    assert eco_load_cut([h[1]], 0, 0.6, 0) == {h[2]: -0.6}
    assert len(eco_load_cut([h[0]], 0, 1.2, 20)) == 6


def test_the_battery_plan_adds_the_catch_up():
    from custom_components.powerpilot.battery_plan import eco_load

    assert eco_load(2.0, 0.5) == 1.5
    assert eco_load(2.0, -0.5) == 2.5
    assert eco_load(0.2, 0.5) == 0.0


def test_cuts_of_two_heat_pumps_add_up():
    a = {NOW: 0.2}
    b = {NOW: 0.5, NOW + timedelta(hours=1): 0.3}
    assert add_cuts(a, b, {}) == {NOW: 0.7, NOW + timedelta(hours=1): 0.3}


# ---------- Fewer Eco hours when it is cold (v0.85.0) ----------

from custom_components.powerpilot.heat_pump_eco import cold_eco_hours  # noqa: E402


def test_cold_eco_hours_shrink_on_a_line():
    assert cold_eco_hours(4, 3.0, -20.0) == 4       # mild: all
    assert cold_eco_hours(4, 0.0, -20.0) == 4
    assert cold_eco_hours(4, -10.0, -20.0) == 2     # half way: half
    assert cold_eco_hours(4, -15.0, -20.0) == 1
    assert cold_eco_hours(4, -20.0, -20.0) == 0
    assert cold_eco_hours(4, -25.0, -20.0) == 0
    assert cold_eco_hours(4, None, -20.0) == 4      # no temperature: all
    assert cold_eco_hours(3, -1.0, -20.0) == 2      # rounded down


def test_plan_eco_takes_fewer_hours_on_a_cold_day():
    prices = [1.0, 5.0, 4.0, 3.0, 2.0, 1.0]
    day = NOW.date()
    hours = [EcoHour(NOW + timedelta(hours=i), p, day) for i, p in enumerate(prices)]
    full = plan_eco(hours, NOW, True, 3)
    assert len(full.hours) == 3
    cold = plan_eco(hours, NOW, True, 3, day_counts={day: 1})
    assert cold.hours == frozenset({NOW + timedelta(hours=1)})
    none = plan_eco(hours, NOW, True, 3, day_counts={day: 0})
    assert none.hours == frozenset()
