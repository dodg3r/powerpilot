"""Learning from the inverter's own AI (v0.69.0, inverter_learning.py)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from custom_components.powerpilot.inverter_learning import (
    MIN_HOURS,
    PATTERN_CHARGED,
    PATTERN_SKIPPED_CHARGE,
    PATTERN_SOLD,
    SELL,
    UP,
    HourFacts,
    InverterLearning,
    ai_direction,
    ai_stored,
    lesson,
    pattern,
    patterns_of,
    replay_hour,
    settings_key,
    stored_value,
    suggest,
    suggestions,
    summarize,
)
from custom_components.powerpilot.planner import BatterySpec

T0 = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
SPEC = BatterySpec(
    capacity_kwh=10, max_kw=5, min_soc=10, efficiency=1.0, strategy="self_use",
    min_spread=0.2, wear_cost=0.1,
)


def facts(**kw):
    base = dict(
        start=T0, price=1.0, sell=0.5, house_kwh=1.0, solar_kwh=0.0,
        soc_start=50.0, soc_end=50.0, grid_kwh=1.0, battery_kwh=0.0,
        action="idle", reason="hold", planned_kwh=0.0,
    )
    base.update(kw)
    return HourFacts(**base)


def test_ai_stored_from_level_else_meter():
    assert ai_stored(facts(soc_start=50, soc_end=70), SPEC) == pytest.approx(2.0)
    assert ai_stored(facts(soc_start=None, battery_kwh=-1.5), SPEC) == pytest.approx(-1.5)
    assert ai_stored(facts(soc_start=None, battery_kwh=None), SPEC) is None


def test_ai_direction_tells_selling_from_covering():
    h = facts(soc_start=50, soc_end=30, grid_kwh=-1.0)  # 2 kWh out, 1 exported
    assert ai_direction(h, -2.0) == SELL
    h = facts(soc_start=50, soc_end=40, grid_kwh=0.0)
    assert ai_direction(h, -1.0) == "down"
    assert ai_direction(h, 0.1) == "rest"
    assert ai_direction(h, 1.0) == UP


def test_replay_from_the_real_level_within_limits():
    # Charge the planned kWh, held to the room left.
    assert replay_hour(facts(action="charge", planned_kwh=3.0, soc_start=50), SPEC) == (3.0, False)
    assert replay_hour(facts(action="charge", planned_kwh=3.0, soc_start=90), SPEC)[0] == pytest.approx(1.0)
    # Discharge covers the house only.
    assert replay_hour(facts(action="discharge", house_kwh=1.2), SPEC) == (pytest.approx(-1.2), False)
    assert replay_hour(facts(action="sell", planned_kwh=-2.0), SPEC) == (-2.0, True)
    assert replay_hour(facts(action=None), SPEC) is None
    assert replay_hour(facts(soc_start=None), SPEC) is None


def test_lesson_counts_what_the_ai_did_better_in_money():
    # Cheap hour: the AI charged 2 kWh, PowerPilot rested. The energy left
    # is worth 2 kr/kWh, the hour cost 1 kr/kWh: the AI won 2 kr.
    h = facts(soc_start=50, soc_end=70, grid_kwh=3.0, action="idle")
    x = lesson(h, SPEC, stored_value=2.0)
    assert x["ai"] == UP and x["pp"] == "rest"
    assert x["gain"] == pytest.approx(2.0)
    assert x["set"] == settings_key(SPEC)
    assert pattern(x["pp"], x["ai"]) == PATTERN_CHARGED
    # The same, but kWh worth less than the price: the AI lost.
    assert lesson(h, SPEC, stored_value=0.5)["gain"] == pytest.approx(-1.0)


def test_lesson_needs_a_decision_level_and_full_hour():
    assert lesson(facts(action=None), SPEC, 1.0) is None
    assert lesson(facts(soc_start=None, battery_kwh=None), SPEC, 1.0) is None
    assert lesson(facts(seconds=600), SPEC, 1.0) is None


def test_full_battery_decision_counts_as_rest():
    h = facts(action="charge", planned_kwh=2.0, soc_start=100, soc_end=100)
    assert lesson(h, SPEC, 1.0)["pp"] == "rest"


def test_stored_value_is_the_days_median_after_losses():
    prices = {T0 + timedelta(hours=i): float(i) for i in range(5)}
    assert stored_value(prices, T0.date(), lambda s: s, 9.0, 0.81) == pytest.approx(2 * 0.9)
    assert stored_value({}, T0.date(), lambda s: s, 3.0, 1.0) == 3.0


def test_profiles_names_and_switching():
    learning = InverterLearning()
    learning.ensure_default()
    assert learning.names == ["Profit Max"]
    own = learning.add_profile("  Egen   förbrukning ", "self_use")
    assert own["name"] == "Egen förbrukning"
    with pytest.raises(ValueError):
        learning.add_profile("egen förbrukning")
    with pytest.raises(ValueError):
        learning.add_profile("x", "inverter")
    with pytest.raises(ValueError):
        learning.add_profile("   ")
    assert learning.active_profile["name"] == "Profit Max"
    assert learning.select_name("Egen förbrukning")
    assert learning.active == own["id"]
    learning.update_profile(own["id"], name="Self-consumption", strategy="balanced")
    assert learning.active_profile == {"id": own["id"], "name": "Self-consumption", "strategy": "balanced"}
    learning.remove_profile(own["id"])
    assert learning.names == ["Profit Max"] and learning.active == learning.profiles[0]["id"]
    with pytest.raises(ValueError):
        learning.remove_profile(learning.profiles[0]["id"])


def test_lessons_are_kept_per_profile_and_survive_storage():
    learning = InverterLearning()
    learning.ensure_default()
    first = learning.active
    learning.add({"start": T0.isoformat(), "pp": "rest", "ai": "up", "gain": 1.0})
    learning.add({"start": T0.isoformat(), "pp": "rest", "ai": "up", "gain": 2.0})  # same hour
    other = learning.add_profile("Self-consumption", "self_use")
    learning.select(other["id"])
    learning.add({"start": T0.isoformat(), "pp": "up", "ai": "rest", "gain": -1.0})
    assert len(learning.items(first)) == 1 and learning.items(first)[0]["gain"] == 2.0
    assert len(learning.items()) == 1
    # Kept 60 days.
    learning.add({"start": (T0 + timedelta(days=61)).isoformat(), "pp": "up", "ai": "up", "gain": 0})
    assert len(learning.items()) == 1

    copy = InverterLearning()
    copy.load(learning.dump())
    assert copy.profiles == learning.profiles
    assert copy.active == other["id"]
    assert copy.items(first) == learning.items(first)
    # Ids stay unique after a load.
    assert copy.add_profile("Third")["id"] not in {p["id"] for p in learning.profiles}
    # Broken data keeps what is there.
    copy.load({"profiles": "x"})
    assert copy.names == ["Profit Max", "Self-consumption", "Third"]


def test_wipe_keeps_profiles():
    learning = InverterLearning()
    learning.ensure_default()
    for d in range(3):
        learning.add({"start": (T0 + timedelta(days=d)).isoformat(), "pp": "up", "ai": "up"})
    assert learning.wipe(date(2026, 12, 2), lambda s: s) == 1
    assert learning.wipe(None, lambda s: s) == 2
    assert learning.names == ["Profit Max"]


def _rows(n, pp, ai, gain, reason="hold", key=None, days=4):
    return [
        {
            "start": (T0 + timedelta(hours=i * 24 * days // n)).isoformat(),
            "pp": pp, "ai": ai, "gain": gain, "reason": reason, "q": i % 2 == 0,
            "set": key or settings_key(SPEC),
        }
        for i in range(n)
    ]


def test_patterns_add_up_per_kind():
    rows = _rows(6, "rest", "up", 0.5) + _rows(2, "up", "rest", -0.2) + _rows(3, "up", "up", 0)
    out = {p["pattern"]: p for p in patterns_of(rows)}
    assert out[PATTERN_CHARGED]["hours"] == 6
    assert out[PATTERN_CHARGED]["kr"] == pytest.approx(3.0)
    assert out[PATTERN_CHARGED]["better"] == 6
    assert out[PATTERN_CHARGED]["quarter_hours"] == 3
    assert out[PATTERN_SKIPPED_CHARGE]["worse"] == 2
    assert len(out) == 2


def test_suggestions_follow_clear_patterns():
    # The AI charged when PowerPilot did not and won: lower the spread.
    s = suggest(_rows(10, "rest", "up", 0.5), SPEC)
    assert s == [{"setting": "min_spread", "current": 0.2, "value": 0.15,
                  "pattern": PATTERN_CHARGED, "kr": 5.0, "hours": 10}]
    # ... held back by the cycle limit: raise it.
    limited = BatterySpec(**{**SPEC.__dict__, "max_cycles": 1.0})
    s = suggest(_rows(10, "rest", "up", 0.5, reason="cycle_limit"), limited)
    assert s[0]["setting"] == "max_cycles" and s[0]["value"] == 1.5
    # The AI skipped PowerPilot's charge and won: raise the spread.
    assert suggest(_rows(10, "up", "rest", 0.5), SPEC)[0]["value"] == 0.25
    # The AI sold and won, the strategy never sells: Profit Max.
    s = suggest(_rows(10, "rest", "sell", 0.5), SPEC)
    assert s[0]["setting"] == "strategy" and s[0]["value"] == "profit"
    # ... with a selling strategy: lower the wear cost.
    profit = BatterySpec(**{**SPEC.__dict__, "strategy": "profit"})
    assert suggest(_rows(10, "rest", "sell", 0.5), profit)[0]["setting"] == "wear_cost"
    # Too little money, too few hours or no clear side: nothing.
    assert suggest(_rows(10, "rest", "up", 0.1), SPEC) == []
    assert suggest(_rows(3, "rest", "up", 2.0), SPEC) == []
    mixed = _rows(5, "rest", "up", 2.0) + _rows(5, "rest", "up", -0.1)
    assert suggest(mixed, SPEC) == []


def test_summary_waits_for_enough_hours_on_todays_settings():
    learning = InverterLearning()
    learning.ensure_default()
    spec = BatterySpec(**{**SPEC.__dict__, "strategy": "profit"})
    for x in _rows(MIN_HOURS - 1, "rest", "up", 0.5, key=settings_key(spec)):
        learning.add(x)
    out = summarize(learning, spec, True, today="2026-12-01")
    assert out["state"] == "needs_data" and out["suggestions"] == []
    assert out["profile_name"] == "Profit Max" and out["learning"] is True
    assert out["patterns"][0]["pattern"] == PATTERN_CHARGED
    assert out["today_hours"] > 0
    learning.add({**_rows(1, "rest", "up", 0.5, key=settings_key(spec))[0],
                  "start": (T0 + timedelta(days=5)).isoformat()})
    out = summarize(learning, spec, True)
    assert out["state"] == "ready"
    assert out["suggestions"][0]["setting"] == "min_spread"
    # Lessons on other settings are counted but not suggested from.
    other = BatterySpec(**{**spec.__dict__, "min_spread": 0.5})
    out = summarize(learning, other, False)
    assert out["state"] == "needs_data" and out["hours"] == MIN_HOURS
    assert out["profiles"][0]["hours"] == MIN_HOURS
    assert PATTERN_SOLD not in {p["pattern"] for p in out["patterns"]}


def test_no_suggestion_when_the_other_value_points_back():
    """Lessons at 0.25 say lower to 0.20 (+2.4 kr); lessons at 0.20 say
    raise to 0.25 (+29.8 kr): stay at 0.25 with no suggestion, and at 0.20
    suggest going back (v0.100.0)."""
    at25 = BatterySpec(**{**SPEC.__dict__, "min_spread": 0.25})
    at20 = BatterySpec(**{**SPEC.__dict__, "min_spread": 0.20})
    rows = (_rows(MIN_HOURS, "rest", "up", 0.3, key=settings_key(at25))
            + _rows(MIN_HOURS, "up", "rest", 0.7, key=settings_key(at20)))
    assert suggest([r for r in rows if r["set"] == settings_key(at25)], at25)[0]["value"] == 0.2
    assert suggestions(rows, at25) == []
    back = suggestions(rows, at20)
    assert back[0]["setting"] == "min_spread" and back[0]["value"] == 0.25
    # The other value pointing back by less money does not hide it.
    rows = (_rows(MIN_HOURS, "rest", "up", 0.7, key=settings_key(at25))
            + _rows(MIN_HOURS, "up", "rest", 0.3, key=settings_key(at20)))
    assert suggestions(rows, at25)[0]["value"] == 0.2
    # Too few hours on the other value: the suggestion stands.
    rows = (_rows(MIN_HOURS, "rest", "up", 0.3, key=settings_key(at25))
            + _rows(10, "up", "rest", 0.7, key=settings_key(at20)))
    assert suggestions(rows, at25)[0]["value"] == 0.2
