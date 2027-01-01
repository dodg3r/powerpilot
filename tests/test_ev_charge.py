"""PowerPilot's own EV charging (pure, v0.16.0 / v0.17.0)."""
from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.powerpilot.car_full import ForceTarget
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
    REASON_FULL,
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
    next_deadline,
    parse_time,
    plan_expected_at,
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


def test_priority_stop_no_car_force_charging():
    # Force charging is the ``boost`` setting since v0.72.0.
    prices = _prices()
    stopped = EvSettings(mode="shadow")
    stopped.set("boost", True)
    stopped.set("stop", True)
    assert plan_ev(stopped, CHARGER, NOW, HOUR, prices, 20.0).reason == REASON_STOPPED
    assert plan_ev(_shadow(boost=True), CHARGER, NOW, HOUR, prices, 20.0,
                   connected=False).reason == REASON_NO_CAR
    boost = plan_ev(_shadow(boost=True, boost_amps=10, boost_target=50), CHARGER, NOW, HOUR, prices, 20.0)
    assert boost.reason == REASON_BOOST and boost.want_a == 10
    done = plan_ev(_shadow(boost=True, boost_target=50), CHARGER, NOW, HOUR, prices, 60.0)
    assert done.reason == REASON_BOOST_DONE and done.want_a == 0
    # Force charging without a level charges until switched off.
    assert plan_ev(_shadow(boost=True), CHARGER, NOW, HOUR, prices, None).reason == REASON_BOOST


# Stop / Force charging and new settings (v0.48.0, v0.72.0).

CHARGER_32 = EvCharger(phases=3, min_a=6, max_a=32, capacity_kwh=60.0, efficiency=1.0)


def _flat_prices():
    return {HOUR + timedelta(hours=n): 1.0 for n in range(11)}


def test_stop_and_force_charging_turn_each_other_off():
    s = EvSettings(mode="control")
    assert s.set("boost", True) and s.boost
    assert s.set("stop", True) and s.stop and not s.boost
    assert s.set("boost", True) and s.boost and not s.stop
    # Turning one off leaves the other alone.
    assert s.set("boost", False) and not s.boost and not s.stop


def test_old_force_and_schedule_settings_are_gone():
    s = EvSettings()
    for key in ("force", "force_auto_off", "boost_schedule", "boost_start", "boost_end"):
        assert not hasattr(s, key)
        assert not s.set(key, True)


def test_new_settings_are_clamped():
    s = EvSettings()
    assert s.solar_max_amps == 16 and s.solar_drop_delay == 30
    assert s.spike_delay == 10 and s.import_threshold == 50
    s.set("solar_max_amps", 99)
    s.set("solar_drop_delay", 1)
    s.set("spike_delay", -5)
    assert (s.solar_max_amps, s.solar_drop_delay, s.spike_delay) == (32, 5, 0)


def test_target_latch_on_a_remembered_level():
    """v0.122.0: a latch without a reading gives way when the car answers."""
    latch = TargetLatch()
    assert latch.update(DEADLINE, 80, 81, estimated=True) and latch.estimated
    assert latch.update(DEADLINE, 80, 70, estimated=True)       # still silent
    assert not latch.update(DEADLINE, 80, 70)                   # read: misses energy
    # Read above the target: a real latch, a 1 % drop does not restart.
    latch.update(DEADLINE, 80, 81, estimated=True)
    assert latch.update(DEADLINE, 80, 81) and not latch.estimated
    assert latch.update(DEADLINE, 80, 79)


def test_a_full_car_ends_the_plan():
    """v0.123.0: scheduled charging is off, so nothing draws on dear hours."""
    plan = plan_ev(
        _shadow(), CHARGER, NOW, HOUR, _prices(), None, guest=True, full=True, spare_w=8000
    )
    assert plan.reason == REASON_FULL and plan.planned == [] and plan.want_a == 0


def test_a_full_car_with_force_charging():
    """The switch stays on, the charger stays available, idle."""
    s = _shadow(boost=True, boost_amps=10)
    plan = plan_ev(s, CHARGER, NOW, HOUR, _prices(), None, full=True)
    assert plan.reason == REASON_FULL and plan.state == EV_STATE_IDLE and plan.want_a == 10
    # Full by the car's own level, or at its own limit.
    s.set("boost_target", 100)
    assert plan_ev(s, CHARGER, NOW, HOUR, _prices(), 100.0).reason == REASON_FULL
    assert plan_ev(s, CHARGER, NOW, HOUR, _prices(), 80.0, limit=80.0).reason == REASON_FULL
    # A remembered level may be wrong: charge until the charger says so.
    assert plan_ev(s, CHARGER, NOW, HOUR, _prices(), 100.0, remembered=True).reason == REASON_BOOST


def test_force_target_reached_then_the_schedule():
    s, force = _shadow(boost=True, boost_target=70), ForceTarget()
    args = dict(force=force)
    assert plan_ev(s, CHARGER, NOW, HOUR, _prices(), 69.0, **args).reason == REASON_BOOST
    done = plan_ev(s, CHARGER, NOW, HOUR, _prices(), 70.0, **args)
    assert done.reason == REASON_BOOST_DONE and done.want_a == 0 and done.planned
    # A percent lower does not start it again.
    assert plan_ev(s, CHARGER, NOW, HOUR, _prices(), 69.0, **args).reason == REASON_BOOST_DONE
    # The schedule still charges to its own target in its hour.
    night = datetime(2026, 11, 28, 2, 10)
    assert plan_ev(
        s, CHARGER, night, night.replace(minute=0), _prices(), 70.0, **args
    ).reason == REASON_PLANNED


def test_guest_hours_are_not_picked_again():
    """v0.123.0: a rising evening price must not mean every hour."""
    prices = {HOUR + timedelta(hours=n): 1.0 + n * 0.1 for n in range(11)}
    used = []
    for hour in sorted(prices):
        plan = plan_ev(
            _shadow(), CHARGER, hour + timedelta(minutes=5), hour, prices, None,
            guest=True, hours_used=len(used),
        )
        if len(used) < 5 and hour in plan.planned:
            used.append(hour)
            assert len(plan.planned) == 6 - len(used)
        elif len(used) == 5:
            break
    assert used == sorted(prices)[:5]
    # Used up and still not full: every hour left, to full before the ready time.
    assert plan.planned == [h for h in sorted(prices) if h >= hour]


# v0.131.0: a ready time days away.

def _far_plan(known_hours: int, now=datetime(2026, 11, 28, 0, 13), **kw):
    """Saturday night, the car ready on Friday 10:00 (154 hours away)."""
    s = EvSettings(mode="control", **kw)
    s.set("ready_friday", True)
    s.set("time_friday", "10:00")
    hour = now.replace(minute=0)
    prices = {hour + timedelta(hours=n): 1.0 for n in range(known_hours)}
    sun = SunInfo(sunset_before_deadline=datetime(2026, 12, 3, 15, 0))
    return plan_ev(s, CHARGER, now, hour, prices, 50.0, sun=sun)


def test_a_far_ready_time_does_not_stretch_the_chart():
    plan = _far_plan(24)
    assert plan.reason == REASON_WAITING_PRICES and plan.planned == []
    assert plan.deadline == datetime(2026, 12, 4, 10, 0)
    assert len(plan.hours) == 24
    # Unpublished hours are still there, without a price.
    few = _far_plan(10)
    assert len(few.hours) == 24
    assert [h["price"] for h in few.hours].count(None) == 14
    # Every known price is shown, as before.
    assert len(_far_plan(48).hours) == 48


def test_a_near_ready_time_is_shown_as_before():
    s = EvSettings(mode="control")
    s.set("ready_sunday", True)
    s.set("time_sunday", "10:00")
    now = datetime(2026, 11, 28, 0, 13)
    hour = now.replace(minute=0)
    plan = plan_ev(s, CHARGER, now, hour, {hour + timedelta(hours=n): 1.0 for n in range(24)}, 50.0)
    assert len(plan.hours) == 34


def test_a_waiting_plan_says_when_it_is_made():
    assert _far_plan(24).expected_at == datetime(2026, 12, 3, 13, 0)     # Thursday
    # A plan that is made waits for nothing.
    assert _far_plan(160).expected_at is None
    now, ready = datetime(2026, 12, 1, 8, 0), datetime(2026, 12, 4, 10, 0)
    # The sunset before the ready time, when it comes first.
    early = datetime(2026, 12, 3, 12, 30)
    assert plan_expected_at(now, ready, early) == early
    # Ready at midnight needs only the day before's prices.
    assert plan_expected_at(now, datetime(2026, 12, 4), None) == datetime(2026, 12, 2, 13, 0)
    # The time has passed and the prices are late: no promise.
    assert plan_expected_at(datetime(2026, 12, 3, 13, 5), ready, None) is None
    assert plan_expected_at(now, None, None) is None
