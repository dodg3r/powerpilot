"""When a heat pump would run (pure)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.heat_pump_schedule import (
    DAYS,
    TIME_OPTIONS,
    DaySetting,
    ScheduleSettings,
    cheapest_hours,
    manual_fraction,
    parse_time,
    plan_heat_pump,
)

TZ = timezone(timedelta(hours=1))
# 2026-11-30 is a Monday.
MONDAY = datetime(2026, 11, 30, 0, 0, tzinfo=TZ)


def _days(**changes):
    days = {day: DaySetting(enabled=False) for day in DAYS}
    days.update(changes)
    return days


def test_parse_time():
    assert parse_time("06:30") == 390
    assert parse_time("23:45:00") == 23 * 60 + 45
    assert parse_time("24:00") is None
    assert parse_time("x") is None
    assert parse_time(None) is None
    assert TIME_OPTIONS[0] == "00:00" and TIME_OPTIONS[-1] == "23:45" and len(TIME_OPTIONS) == 96


def test_manual_window_in_a_day():
    days = _days(monday=DaySetting(True, "06:15", "08:00"))
    assert manual_fraction(MONDAY.replace(hour=5), days) == 0
    assert manual_fraction(MONDAY.replace(hour=6), days) == 0.75
    assert manual_fraction(MONDAY.replace(hour=7), days) == 1
    assert manual_fraction(MONDAY.replace(hour=8), days) == 0
    # Tuesday is off.
    assert manual_fraction(MONDAY.replace(hour=7) + timedelta(days=1), days) == 0


def test_manual_window_past_midnight():
    days = _days(sunday=DaySetting(True, "22:00", "02:30"))
    sunday_night = MONDAY - timedelta(hours=1)  # Sunday 23:00
    assert manual_fraction(sunday_night, days) == 1
    assert manual_fraction(MONDAY.replace(hour=1), days) == 1
    assert manual_fraction(MONDAY.replace(hour=2), days) == 0.5
    assert manual_fraction(MONDAY.replace(hour=3), days) == 0


def test_cheapest_hours_per_day():
    prices = {MONDAY + timedelta(hours=h): float(h % 24) for h in range(48)}
    prices[MONDAY + timedelta(hours=30)] = None
    picked = cheapest_hours(prices, 2.5)
    assert picked == {
        MONDAY, MONDAY + timedelta(hours=1), MONDAY + timedelta(hours=2),
        MONDAY + timedelta(hours=24), MONDAY + timedelta(hours=25),
        MONDAY + timedelta(hours=26),
    }
    assert cheapest_hours(prices, 0) == set()


def test_equal_prices_go_to_the_earlier_hour():
    prices = {MONDAY + timedelta(hours=h): 1.0 for h in range(24)}
    assert cheapest_hours(prices, 1) == {MONDAY}


def test_read_mode_has_no_plan():
    plan = plan_heat_pump(ScheduleSettings(), MONDAY, {}, None)
    assert plan.state is None
    assert plan.reason == "read_mode"
    assert plan.hours == []


def test_auto_runs_on_the_cheapest_hours():
    settings = ScheduleSettings(mode="shadow", run_hours=3)
    prices = {MONDAY + timedelta(hours=h): (0.5 if h in (3, 4, 5) else 2.0) for h in range(24)}
    plan = plan_heat_pump(settings, MONDAY.replace(hour=2), prices, None)
    assert plan.reason == "auto"
    assert plan.state == "off"
    runs = [h["start"] for h in plan.hours if h["run"]]
    assert runs == [(MONDAY + timedelta(hours=h)).isoformat() for h in (3, 4, 5)]
    assert plan.planned_hours_today == 3
    # 24 hours from 02:00 even though the prices end at midnight.
    assert len(plan.hours) == 24
    assert plan.planned_hours == 3
    assert plan.planned_until == MONDAY + timedelta(hours=26)


def test_auto_without_prices():
    settings = ScheduleSettings(mode="shadow")
    plan = plan_heat_pump(settings, MONDAY, {}, None)
    assert plan.reason == "no_prices"
    assert plan.state == "off"


def test_manual_plan_and_outdoor_limit():
    settings = ScheduleSettings(
        mode="shadow", schedule_mode="manual", outdoor_limit=True, max_outdoor_c=5,
        days=_days(monday=DaySetting(True, "00:00", "04:00")),
    )
    plan = plan_heat_pump(settings, MONDAY, {}, 2.0)
    assert plan.reason == "manual"
    assert plan.state == "run"
    assert plan.planned_hours_today == 4
    warm = plan_heat_pump(settings, MONDAY, {}, 8.0)
    assert warm.reason == "outdoor_limit"
    assert warm.state == "off"
    assert warm.blocked
    assert warm.hours[0]["scheduled"] == 1 and warm.hours[0]["run"] == 0
    # Without a temperature the limit does not stop it.
    assert plan_heat_pump(settings, MONDAY, {}, None).state == "run"


def test_hours_follow_the_prices_up_to_two_days():
    settings = ScheduleSettings(mode="shadow")
    prices = {MONDAY + timedelta(hours=h): 1.0 for h in range(48)}
    plan = plan_heat_pump(settings, MONDAY.replace(hour=13), prices, None)
    assert len(plan.hours) == 35
    # Until the last known price. Equal prices: today's 8 h were the first
    # hours of the day (already past), so 8 h of tomorrow are ahead.
    assert plan.planned_until == MONDAY + timedelta(hours=48)
    assert plan.planned_hours == 8


def test_settings_set_and_get():
    settings = ScheduleSettings()
    assert settings.set("monday_start", "05:30")
    assert not settings.set("monday_start", "05:30")
    assert not settings.set("monday_start", "bad")
    assert settings.get("monday_start") == "05:30"
    assert settings.set("sunday_enabled", False)
    assert settings.get("sunday_enabled") is False
    assert settings.set("run_hours", 5)
    assert settings.run_hours == 5.0
    assert settings.set("outdoor_limit", True)
    assert not settings.set("unknown", 1)
    assert settings.set("schedule_mode", "manual")


def test_auto_moves_to_solar_surplus():
    # v0.15.0: night hours are cheapest by price, but a sunny noon hour
    # costs only what the solar would sell for.
    settings = ScheduleSettings(mode="shadow", run_hours=2)
    prices = {MONDAY + timedelta(hours=h): 1.0 for h in range(24)}
    prices[MONDAY + timedelta(hours=2)] = 0.5
    prices[MONDAY + timedelta(hours=3)] = 0.6
    noon = MONDAY + timedelta(hours=12)
    effective = dict(prices)
    effective[noon] = 0.3
    plan = plan_heat_pump(settings, MONDAY, prices, None, effective, {noon: 3.0})
    run = {MONDAY + timedelta(hours=i) for i, r in enumerate(plan.hours) if r["run"] > 0}
    assert run == {MONDAY + timedelta(hours=2), noon}
    assert plan.solar_hours == 1.0
    assert plan.hours[12]["surplus_kwh"] == 3.0
    assert plan.hours[12]["effective_price"] == 0.3
    # Without the surplus the night wins.
    plain = plan_heat_pump(settings, MONDAY, prices, None)
    assert plain.solar_hours == 0.0
    assert {MONDAY + timedelta(hours=i) for i, r in enumerate(plain.hours) if r["run"] > 0} == {
        MONDAY + timedelta(hours=2), MONDAY + timedelta(hours=3)
    }


def test_price_limit_makes_the_run_hours_a_maximum():
    """v0.105.0: Auto runs only in hours under the limit."""
    prices = {MONDAY + timedelta(hours=h): 0.5 + h / 10 for h in range(24)}
    settings = ScheduleSettings(mode="shadow", run_hours=8, max_price=0.8)

    def runs(plan):
        return [datetime.fromisoformat(r["start"]).hour for r in plan.hours if r["run"]]

    # Off: the limit does nothing.
    assert runs(plan_heat_pump(settings, MONDAY, prices, None)) == list(range(8))
    assert settings.set("price_limit", True)
    # Only three hours are under it (0.8 itself is not).
    plan = plan_heat_pump(settings, MONDAY, prices, None)
    assert runs(plan) == [0, 1, 2]
    assert plan.state == "run" and plan.reason == "auto"
    assert plan.planned_hours_today == 3
    # More hours under it than the run hours: the run hours are the most.
    assert settings.set("max_price", 2)
    assert runs(plan_heat_pump(settings, MONDAY, prices, None)) == list(range(8))
    # No hour under it: no run hours.
    settings.set("max_price", 0.5)
    plan = plan_heat_pump(settings, MONDAY, prices, None)
    assert runs(plan) == [] and plan.state == "off" and plan.reason == "price_limit"


def test_price_limit_is_the_reason_only_when_it_decides():
    prices = {MONDAY + timedelta(hours=h): 0.5 + h / 10 for h in range(24)}
    settings = ScheduleSettings(mode="shadow", run_hours=8, price_limit=True, max_price=0.8)
    assert plan_heat_pump(settings, MONDAY.replace(hour=5), prices, None).reason == "price_limit"
    # Hour 12 is not among the eight cheapest anyway.
    assert plan_heat_pump(settings, MONDAY.replace(hour=12), prices, None).reason == "auto"
    assert plan_heat_pump(settings, MONDAY, {}, None).reason == "no_prices"


def test_price_limit_counts_solar_at_its_own_price_and_not_in_manual():
    prices = {MONDAY + timedelta(hours=h): 2.0 for h in range(24)}
    noon = MONDAY.replace(hour=12)
    settings = ScheduleSettings(mode="shadow", run_hours=4, price_limit=True, max_price=1.0)
    plan = plan_heat_pump(settings, noon, prices, None, {**prices, noon: 0.6}, {noon: 2.0})
    assert plan.state == "run" and plan.planned_hours_today == 1
    settings.schedule_mode = "manual"
    settings.days = _days(monday=DaySetting(True, "00:00", "04:00"))
    assert plan_heat_pump(settings, MONDAY, prices, None).state == "run"


def test_hours_only_the_price_limit_stops_are_marked():
    """v0.122.0: for the chart; the run hours are as before."""
    prices = {MONDAY + timedelta(hours=h): 0.5 + h / 10 for h in range(24)}
    settings = ScheduleSettings(mode="shadow", run_hours=8, price_limit=True, max_price=0.8)

    def stopped():
        rows = plan_heat_pump(settings, MONDAY, prices, None).hours
        assert not any(r["price_stopped"] and r["run"] for r in rows)
        return [datetime.fromisoformat(r["start"]).hour for r in rows if r["price_stopped"]]

    # 0-7 are the cheapest eight; the limit leaves 0-2.
    assert stopped() == [3, 4, 5, 6, 7]
    settings.set("max_price", 2)
    assert stopped() == []
    settings.set("max_price", 0.8)
    settings.set("price_limit", False)
    assert stopped() == []
