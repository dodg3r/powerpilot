"""PowerPilot's own EV charging (pure, v0.16.0 / v0.17.0)."""
from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.powerpilot.ev_charge import (
    EV_STATE_CHARGE,
    EV_STATE_IDLE,
    EV_STATE_PAUSED,
    EV_STATE_SOLAR,
    EvCharger,
    EvPlan,
    EvSettings,
    REASON_BOOST,
    REASON_BOOST_DONE,
    REASON_FORCE,
    REASON_FUSE,
    REASON_GUEST,
    REASON_NO_CAPACITY,
    REASON_NO_CAR,
    REASON_NO_PRICES,
    REASON_NO_READY_DAY,
    REASON_NO_SOC,
    REASON_PLANNED,
    REASON_READ_MODE,
    REASON_SOLAR,
    REASON_STOPPED,
    REASON_TARGET,
    REASON_WAITING,
    REASON_WAITING_PRICES,
    SunInfo,
    TargetLatch,
    apply_ceiling,
    in_boost_window,
    next_deadline,
    parse_time,
    passed_ready_days,
    plan_ev,
    solar_skip_hours,
)

NOW = datetime(2026, 11, 27, 20, 10)          # a Friday
HOUR = NOW.replace(minute=0)
DEADLINE = datetime(2026, 11, 28, 7, 0)
CHARGER = EvCharger(phases=3, min_a=6, max_a=16, capacity_kwh=60.0, efficiency=1.0)


def _prices(cheap: tuple[int, ...] = (2, 3, 4)) -> dict[datetime, float]:
    """Hours 20:00 to 06:00 at 2.0, the given hours after midnight at 0.5."""
    out = {}
    for n in range(11):
        start = HOUR + timedelta(hours=n)
        out[start] = 0.5 if start.hour in cheap else 2.0
    return out


def _shadow(target=80.0, **kw) -> EvSettings:
    """Shadow, car ready Saturday 07:00 at ``target``, solar profile."""
    s = EvSettings(mode="shadow", **kw)
    s.set("ready_saturday", True)
    s.set("time_saturday", "07:00")
    s.set("target_saturday", target)
    return s


def test_parse_time():
    assert parse_time("07:00") == 420
    assert parse_time("7:5") == 425
    assert parse_time("08:00:00") == 480
    assert parse_time("24:00") is None
    assert parse_time("x") is None
    assert parse_time(None) is None


def test_next_deadline_skips_days_without_car_ready():
    s = EvSettings()
    assert next_deadline(NOW, s) == (None, None)
    s.set("ready_tuesday", True)
    assert next_deadline(NOW, s) == (datetime(2026, 12, 1, 8, 0), "tuesday")
    s.set("ready_saturday", True)
    s.set("time_saturday", "06:30")
    assert next_deadline(NOW, s) == (datetime(2026, 11, 28, 6, 30), "saturday")
    # Friday's own time already passed today: next Friday.
    only_friday = EvSettings()
    only_friday.set("ready_friday", True)
    assert next_deadline(NOW, only_friday)[0] == datetime(2026, 12, 4, 8, 0)


def test_passed_ready_days():
    s = _shadow()
    assert passed_ready_days(None, NOW, s) == []
    before = datetime(2026, 11, 28, 6, 59)
    after = datetime(2026, 11, 28, 7, 1)
    assert passed_ready_days(before, after, s) == ["saturday"]
    assert passed_ready_days(after, after + timedelta(minutes=1), s) == []


def test_settings_set():
    s = EvSettings()
    assert s.set("target_monday", 150) and s.get("target_monday") == 100.0
    assert not s.set("target_monday", 100)
    assert not s.set("time_monday", "25:00")
    assert s.set("time_monday", "06:30") and s.get("time_monday") == "06:30"
    assert s.set("ready_monday", 1) and s.get("ready_monday") is True
    assert s.set("profile", "manual") and not s.set("profile", "bogus")
    assert s.set("boost", True) and s.set("night_amps", 10)
    assert not s.set("unknown", 1)
    assert not s.set("ready_funday", True)
    assert s.set("mode", "control") and s.get("mode") == "control"


def test_charger_values():
    c = EvCharger.from_values(1, 0, 32, None)
    assert (c.phases, c.min_a, c.max_a, c.capacity_kwh) == (1, 6, 32, 0.0)
    assert EvCharger.from_values(3, 10, 8, 50).max_a == 10  # max never below min
    assert CHARGER.power_kw(16) == 11.04
    assert CHARGER.levels[0] == 6 and CHARGER.levels[-1] == 16
    assert CHARGER.amps_for(None) == 0
    assert CHARGER.amps_for(3000) == 0          # 4.3 A: below the minimum
    assert CHARGER.amps_for(5000) == 7
    assert CHARGER.amps_for(20000) == 16        # never above the maximum
    assert round(CHARGER.current_for(6900), 1) == 10.0
    tuya = EvCharger.from_values(3, 6, 16, 60, model="tuya")
    assert tuya.levels == [6, 8, 10, 13, 16]
    assert tuya.amps_for(8500) == 10            # 12.3 A -> 10 A


def test_read_mode_plans_nothing():
    plan = plan_ev(EvSettings(), CHARGER, NOW, HOUR, _prices(), 20.0)
    assert plan.state is None and plan.reason == REASON_READ_MODE
    assert apply_ceiling(plan, 0, CHARGER).allowed_a == 0
    assert plan.state is None


def test_no_ready_day_is_an_overview():
    plan = plan_ev(EvSettings(mode="shadow"), CHARGER, NOW, HOUR, _prices(), 20.0)
    assert plan.reason == REASON_NO_READY_DAY and plan.planned == []
    assert len(plan.cheapest) == 5
    assert plan.deadline is None


def test_need_goes_on_the_cheapest_hours():
    # 20 % -> 80 % of 60 kWh = 36 kWh at 11.04 kW: 4 hours.
    plan = plan_ev(_shadow(), CHARGER, NOW, HOUR, _prices(cheap=(1, 2, 3, 4)), 20.0)
    assert plan.needed_kwh == 36.0
    assert [s.hour for s in plan.planned] == [1, 2, 3, 4]
    assert plan.state == EV_STATE_IDLE and plan.reason == REASON_WAITING
    assert plan.want_a == 0
    assert plan.plan_active and plan.ready_day == "saturday" and plan.target_soc == 80
    kwh = plan.kwh_by_hour()
    assert sum(kwh.values()) == 36.0
    assert kwh[plan.planned[-1]] == round(36.0 - 3 * 11.04, 3)
    assert plan.deadline == DEADLINE
    assert any(row["charge"] for row in plan.hours)


def test_plan_is_made_before_the_car_is_plugged_in():
    # v0.30.0: the chosen car's level, target and ready time give the plan
    # also without the plug; only charging waits for it.
    plan = plan_ev(_shadow(), CHARGER, NOW, HOUR, _prices(cheap=(1, 2, 3, 4)), 20.0,
                   connected=False)
    assert plan.needed_kwh == 36.0
    assert [s.hour for s in plan.planned] == [1, 2, 3, 4]
    assert sum(plan.kwh_by_hour().values()) == 36.0
    assert plan.reason == REASON_NO_CAR and plan.state == EV_STATE_IDLE
    assert plan.want_a == 0 and not plan.connected
    # In a planned hour it still does not charge without the car.
    at = plan.planned[0]
    plan = plan_ev(_shadow(), CHARGER, at + timedelta(minutes=5), at,
                   _prices(cheap=(1, 2, 3, 4)), 20.0, connected=False)
    assert at in plan.planned and plan.want_a == 0 and plan.reason == REASON_NO_CAR


def test_night_current_and_limit():
    s = _shadow(target=90.0, night_amps=10)
    plan = plan_ev(s, CHARGER, NOW, HOUR, _prices(cheap=(20,)), 20.0, limit=30)
    assert plan.target_soc == 30                # capped by the car's limit
    assert plan.power_kw == CHARGER.power_kw(10)
    assert HOUR in plan.planned
    assert plan.state == EV_STATE_CHARGE and plan.reason == REASON_PLANNED
    assert plan.want_a == 10


def test_plan_waits_for_prices_until_sunset():
    partial = {HOUR + timedelta(hours=n): 1.0 for n in range(3)}   # until 23:00
    sun = SunInfo(sunset_before_deadline=datetime(2026, 11, 27, 21, 0))
    plan = plan_ev(_shadow(), CHARGER, NOW, HOUR, partial, 20.0, sun=sun)
    assert not plan.plan_active and plan.planned == []
    assert plan.reason == REASON_WAITING_PRICES
    late = plan_ev(_shadow(), CHARGER, NOW.replace(hour=21, minute=5), HOUR.replace(hour=21),
                   partial, 20.0, sun=sun)
    assert late.plan_active and late.planned


def test_sunny_day_makes_the_night_a_reserve():
    hours = [HOUR + timedelta(hours=n) for n in range(11)]
    deadline = datetime(2026, 11, 28, 12, 0)
    rise, eve = datetime(2026, 11, 28, 8, 0), datetime(2026, 11, 27, 16, 0)
    skip = solar_skip_hours(hours, deadline, rise, eve, 20.0, 15.0)
    assert skip == set(hours)
    assert solar_skip_hours(hours, deadline, rise, eve, 10.0, 15.0) == set()
    assert solar_skip_hours(hours, DEADLINE, rise, eve, 20.0, 15.0) == set()  # 07:00 < 08:00 + 2 h
    assert solar_skip_hours(hours, deadline, rise, eve, 20.0, 0) == set()


def test_target_latch():
    latch = TargetLatch()
    assert latch.update(DEADLINE, 80, 81)
    assert latch.update(DEADLINE, 80, 79)       # a 1 % drop does not restart
    assert not latch.update(DEADLINE, 90, 79)   # a higher target re-opens
    s = _shadow()
    plan = plan_ev(s, CHARGER, NOW, HOUR, _prices(), 80.0, latch=TargetLatch())
    assert plan.reason == REASON_TARGET and plan.planned == []


def test_solar_surplus_outside_planned_hours():
    plan = plan_ev(_shadow(target=40), CHARGER, NOW, HOUR, _prices(), 20.0, spare_w=5000)
    assert HOUR not in plan.planned
    assert plan.state == EV_STATE_SOLAR and plan.reason == REASON_SOLAR
    assert plan.want_a == 7
    off = plan_ev(_shadow(target=40, profile="manual"), CHARGER, NOW, HOUR, _prices(), 20.0, spare_w=5000)
    assert off.state == EV_STATE_IDLE
    full = plan_ev(_shadow(), CHARGER, NOW, HOUR, _prices(), 100.0, spare_w=5000)
    assert full.state == EV_STATE_IDLE and full.reason == REASON_TARGET


def test_priority_stop_no_car_force_boost():
    prices = _prices()
    assert plan_ev(_shadow(stop=True, force=True), CHARGER, NOW, HOUR, prices, 20.0).reason == REASON_STOPPED
    assert plan_ev(_shadow(force=True), CHARGER, NOW, HOUR, prices, 20.0,
                   connected=False).reason == REASON_NO_CAR
    force = plan_ev(_shadow(force=True, boost=True), CHARGER, NOW, HOUR, prices, 20.0)
    assert force.reason == REASON_FORCE and force.want_a == 16
    boost = plan_ev(_shadow(boost=True, boost_amps=10, boost_target=50), CHARGER, NOW, HOUR, prices, 20.0)
    assert boost.reason == REASON_BOOST and boost.want_a == 10
    done = plan_ev(_shadow(boost=True, boost_target=50), CHARGER, NOW, HOUR, prices, 60.0)
    assert done.reason == REASON_BOOST_DONE and done.want_a == 0
    # Boost without a level charges until switched off.
    assert plan_ev(_shadow(boost=True), CHARGER, NOW, HOUR, prices, None).reason == REASON_BOOST


def test_forecast_surplus_makes_an_hour_cheaper():
    prices = {HOUR + timedelta(hours=n): 1.0 for n in range(11)}
    sunny = HOUR + timedelta(hours=5)
    plan = plan_ev(
        _shadow(target=30), CHARGER, NOW, HOUR, prices, 20.0,
        surplus={sunny: 11.04}, sell={sunny: 0.2},
    )
    assert plan.planned == [sunny]
    assert plan.solar_hours == 1


def test_guest_and_reasons():
    guest = plan_ev(_shadow(), CHARGER, NOW, HOUR, _prices(cheap=(1, 2, 3, 4, 5)), None, guest=True)
    assert len(guest.planned) == 5 and guest.needed_kwh is None
    assert guest.reason == REASON_GUEST
    no_cap = EvCharger(capacity_kwh=0.0)
    # Without a size or a level: the cheapest hours (not now) are planned.
    late = _prices(cheap=(1, 2, 3, 4, 5))
    assert plan_ev(_shadow(), no_cap, NOW, HOUR, late, 20.0).reason == REASON_NO_CAPACITY
    no_soc = plan_ev(_shadow(), CHARGER, NOW, HOUR, late, None)
    assert no_soc.reason == REASON_NO_SOC and len(no_soc.planned) == 5
    assert plan_ev(_shadow(), CHARGER, NOW, HOUR, _prices(), 90.0).reason == REASON_TARGET
    assert plan_ev(_shadow(), CHARGER, NOW, HOUR, {}, 20.0).reason == REASON_NO_PRICES
    # v0.47.0: right after a start unknown prices are not planned …
    unknown = {s: None for s in _prices()}
    assert plan_ev(_shadow(), CHARGER, NOW, HOUR, unknown, 20.0, startup_grace=True).planned == []
    # … later the live plan uses them, latest first (EV Smart Charger v2.21.0).
    fallback = plan_ev(_shadow(), CHARGER, NOW, HOUR, unknown, 20.0)
    assert fallback.unpriced and fallback.planned[-1] == HOUR + timedelta(hours=10)


def test_apply_ceiling():
    plan = EvPlan(EV_STATE_CHARGE, REASON_PLANNED, want_a=16)
    assert apply_ceiling(plan, None, CHARGER).allowed_a == 16
    assert apply_ceiling(plan, 10, CHARGER).allowed_a == 10
    assert plan.state == EV_STATE_CHARGE
    tuya = EvCharger(model="tuya", max_a=16)
    assert apply_ceiling(EvPlan(EV_STATE_CHARGE, REASON_PLANNED, want_a=16), 12, tuya).allowed_a == 10
    apply_ceiling(plan, 4, CHARGER)  # below the minimum: pause
    assert plan.allowed_a == 0
    assert plan.state == EV_STATE_PAUSED and plan.reason == REASON_FUSE
    idle = apply_ceiling(EvPlan(EV_STATE_IDLE, REASON_WAITING), 0, CHARGER)
    assert idle.state == EV_STATE_IDLE and idle.allowed_a == 0


def test_kwh_by_hour_without_a_need():
    start = HOUR
    plan = EvPlan(EV_STATE_IDLE, REASON_WAITING, planned=[start], power_kw=7.0)
    assert plan.kwh_by_hour() == {start: 7.0}


def test_hours_after_the_ready_time_are_shown():
    # v0.32.0: every hour with a known price is shown, also after the ready
    # time (marked ``after_deadline``, never planned).
    prices = _prices(cheap=(1, 2, 3, 4))
    for n in range(11, 20):
        prices[HOUR + timedelta(hours=n)] = 0.3
    plan = plan_ev(_shadow(), CHARGER, NOW, HOUR, prices, 20.0)
    starts = [datetime.fromisoformat(r["start"]) for r in plan.hours]
    # v0.33.0: at least 24 hours, like the heat pump schedule.
    assert starts[0] == HOUR and starts[-1] == HOUR + timedelta(hours=23)
    after = [r for r in plan.hours if r["after_deadline"]]
    assert after and all(datetime.fromisoformat(r["start"]) >= DEADLINE for r in after)
    assert not any(r["charge"] or r["cheapest"] for r in after)
    assert [s.hour for s in plan.planned] == [1, 2, 3, 4]


def test_hours_without_a_price_fill_the_day():
    # v0.33.0: the chart shows the same 24 hours as the heat pump schedule;
    # hours whose price is not published yet carry no price.
    prices = _prices(cheap=(1, 2, 3, 4))
    plan = plan_ev(_shadow(), CHARGER, NOW, HOUR, prices, 20.0)
    starts = [datetime.fromisoformat(r["start"]) for r in plan.hours]
    assert len(starts) == 24 and starts[-1] == HOUR + timedelta(hours=23)
    unknown = [r for r in plan.hours if r["price"] is None]
    assert unknown and not any(r["charge"] or r["cheapest"] for r in unknown)


# Stop / Force, new settings and the Boost schedule (v0.48.0).

CHARGER_32 = EvCharger(phases=3, min_a=6, max_a=32, capacity_kwh=60.0, efficiency=1.0)


def _flat_prices():
    return {HOUR + timedelta(hours=n): 1.0 for n in range(11)}


def test_stop_and_force_turn_each_other_off():
    s = EvSettings(mode="control")
    assert s.set("force", True) and s.force
    assert s.set("stop", True) and s.stop and not s.force
    assert s.set("force", True) and s.force and not s.stop
    # Turning one off leaves the other alone.
    assert s.set("force", False) and not s.force and not s.stop


def test_new_settings_are_clamped():
    s = EvSettings()
    assert s.solar_max_amps == 16 and s.solar_drop_delay == 30
    assert s.spike_delay == 10 and s.import_threshold == 50
    s.set("solar_max_amps", 99)
    s.set("solar_drop_delay", 1)
    s.set("spike_delay", -5)
    assert (s.solar_max_amps, s.solar_drop_delay, s.spike_delay) == (32, 5, 0)
    assert not s.set("boost_start", "25:99")
    assert s.set("boost_start", "23:00") and s.boost_start == "23:00"
    assert s.set("boost_schedule", 1) and s.boost_schedule is True


# Boost schedule.

def test_boost_window_same_day_and_past_midnight():
    day = datetime(2026, 11, 27)
    assert in_boost_window(day.replace(hour=12), "10:00", "14:00") == day.replace(hour=10)
    assert in_boost_window(day.replace(hour=14), "10:00", "14:00") is None
    assert in_boost_window(day.replace(hour=23), "22:00", "06:00") == day.replace(hour=22)
    early = day.replace(hour=5, minute=59)
    assert in_boost_window(early, "22:00", "06:00") == day.replace(hour=22) - timedelta(days=1)
    assert in_boost_window(day.replace(hour=6), "22:00", "06:00") is None
    assert in_boost_window(day.replace(hour=12), "10:00", "10:00") is None


def test_scheduled_boost_charges_like_boost():
    s = EvSettings(mode="shadow", boost_amps=10, boost_target=80)
    plan = plan_ev(s, CHARGER_32, NOW, HOUR, _flat_prices(), 20.0, scheduled_boost=True)
    assert plan.reason == REASON_BOOST and plan.want_a == 10
    assert plan_ev(s, CHARGER_32, NOW, HOUR, _flat_prices(), 20.0).reason != REASON_BOOST
