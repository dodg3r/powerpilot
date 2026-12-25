"""The EV charge plan per quarter hour (v0.128.0)."""
from __future__ import annotations

from datetime import datetime, timedelta
import random
import time

import pytest

from custom_components.powerpilot.car_full import FullWatch
from custom_components.powerpilot.charge_planner import (
    PASS_COST,
    QUARTER,
    _pick_passes,
    pick_quarters,
    quarter_of,
    quarter_prices,
    window_quarters,
)
from custom_components.powerpilot.ev_charge import (
    REASON_PLANNED,
    REASON_WAITING,
    EvCharger,
    EvPlan,
    EvSettings,
    SunInfo,
    plan_ev,
)
from custom_components.powerpilot.ev_saving import EvSession, HourFacts, session_saving
from custom_components.powerpilot.live_activity import _window

NOW = datetime(2026, 11, 27, 20, 10)          # a Friday
HOUR = NOW.replace(minute=0)
DEADLINE = datetime(2026, 11, 28, 7, 0)
CHARGER = EvCharger(phases=3, min_a=6, max_a=16, capacity_kwh=60.0, efficiency=1.0)
SLOT_KWH = CHARGER.power_kw(16) / 4


def _settings(target=80.0, **kw) -> EvSettings:
    s = EvSettings(mode="shadow", **kw)
    s.set("ready_saturday", True)
    s.set("time_saturday", "07:00")
    s.set("target_saturday", target)
    return s


def _hours(price=2.0) -> dict[datetime, float]:
    return {HOUR + timedelta(hours=n): price for n in range(11)}


def _quarters(cheap: dict[str, float], price=2.0) -> dict[datetime, float]:
    """20:00 to 07:00 at ``price``, the given "HH:MM" quarters at their own."""
    return {
        q: cheap.get(f"{q:%H:%M}", price) for q in window_quarters(HOUR, DEADLINE)
    }


def _plan(quarters, soc=50.0, now=NOW, settings=None, **kw) -> EvPlan:
    return plan_ev(
        settings or _settings(plan_step="quarter"), CHARGER, now,
        now.replace(minute=0), _hours(), soc, quarters=quarters, **kw,
    )


def _times(starts) -> list[str]:
    return [f"{s:%H:%M}" for s in starts]


def test_quarter_of_and_prices():
    assert quarter_of(NOW, HOUR) == HOUR
    assert quarter_of(HOUR + timedelta(minutes=59), HOUR) == HOUR + QUARTER * 3
    prices = quarter_prices({HOUR: 1.0}, {HOUR + QUARTER: 0.5})
    assert list(prices.values()) == [1.0, 0.5, 1.0, 1.0]


def test_hour_is_the_default_and_unchanged_by_quarter_prices():
    quarters = _quarters({"02:15": 0.1})
    plain = plan_ev(_settings(), CHARGER, NOW, HOUR, _hours(), 50.0)
    given = _plan(quarters, settings=_settings())
    assert EvSettings().plan_step == "hour"
    assert given == plain and not given.quarters and "charge_q" not in given.hours[0]


def test_hourly_sensor_plans_per_hour():
    for quarters in (None, {}, {HOUR - timedelta(hours=1): 0.1}):
        plan = _plan(quarters)
        assert plan.step_min == 60
        assert plan == plan_ev(_settings(), CHARGER, NOW, HOUR, _hours(), 50.0)


def test_picks_the_cheapest_quarters_across_hours():
    cheap = {t: 0.5 for t in ("02:30", "02:45", "03:00", "03:15", "03:30", "03:45")}
    # 16.56 kWh: six quarters of 2.76 kWh.
    plan = _plan(_quarters(cheap), soc=80.0 - 6 * SLOT_KWH / 60 * 100)
    assert plan.quarters and plan.reason == REASON_WAITING
    assert _times(plan.planned) == list(cheap)
    assert _times(plan.planned_hours()) == ["02:00", "03:00"]
    by_hour = plan.kwh_by_hour()
    assert [round(v, 2) for v in by_hour.values()] == [5.52, 11.04]
    assert sum(by_hour.values()) == pytest.approx(plan.needed_kwh, abs=0.01)
    two = next(h for h in plan.hours if h["start"].endswith("02:00:00"))
    assert two["charge"] and two["charge_q"] == [0.0, 0.0, 2.76, 2.76]
    assert len(plan.hours) == 24          # the chart's hours stay hours


def test_a_small_gain_does_not_split_the_pass():
    base = {t: 0.5 for t in ("02:00", "02:15", "02:45", "03:00")}
    need = 80.0 - 5 * SLOT_KWH / 60 * 100
    # 02:30 a little dearer than 05:00: the pass goes on through it.
    small = _plan(_quarters({**base, "02:30": 0.7, "05:00": 0.5}), soc=need)
    assert _times(small.planned) == ["02:00", "02:15", "02:30", "02:45", "03:00"]
    # Much dearer: worth a pause and one more pass.
    big = _plan(_quarters({**base, "02:30": 9.0, "05:00": 0.5}), soc=need)
    assert "02:30" not in _times(big.planned) and len(big.planned) == 5


def _brute(costs, count, running, forced):
    from itertools import combinations

    best = None
    for pick in combinations(range(len(costs)), count):
        if forced and 0 not in pick:
            continue
        starts = sum(1 for i in pick if i - 1 not in pick and not (i == 0 and running))
        cost = sum(costs[i] for i in pick) + starts * PASS_COST
        if best is None or cost < best - 1e-9:
            best = cost
    return best


def test_the_plan_is_the_cheapest_there_is():
    rng = random.Random(4)
    for _ in range(150):
        n = rng.randint(1, 10)
        costs = tuple(round(rng.uniform(-1, 4), 3) for _ in range(n))
        count = rng.randint(1, n)
        running = rng.random() < 0.5
        forced = running and rng.random() < 0.5
        pick = _pick_passes(costs, count, running, forced)
        assert len(pick) == count and (not forced or 0 in pick)
        starts = sum(1 for i in pick if i - 1 not in pick and not (i == 0 and running))
        assert sum(costs[i] for i in pick) + starts * PASS_COST == pytest.approx(
            _brute(costs, count, running, forced)
        )


def test_the_plan_holds_while_it_charges():
    """Quarter after quarter with the need falling as planned: the plan made
    again is the rest of the first one."""
    rng = random.Random(7)
    for _ in range(20):
        quarters = {q: round(rng.uniform(0.2, 2.5), 2) for q in window_quarters(HOUR, DEADLINE)}
        slots, count, running, done = list(quarters), 14, False, []
        first = pick_quarters(slots, quarters, count, SLOT_KWH)
        while count:
            left = pick_quarters(slots, quarters, count, SLOT_KWH, running=running)
            assert done + left == first
            running = slots[0] in left
            if running:
                done.append(slots[0])
                count -= 1
            slots = slots[1:]


def test_started_quarter_stays_and_the_charger_stops_after_it():
    quarters = _quarters({"02:00": 0.5, "02:15": 0.5})
    start = datetime(2026, 11, 28, 2, 0)
    need = 80.0 - 2 * SLOT_KWH / 60 * 100
    plan = _plan(quarters, soc=need, now=start + timedelta(minutes=5))
    assert plan.reason == REASON_PLANNED and _times(plan.planned) == ["02:00", "02:15"]
    # New prices make 02:00 dear: the started quarter stays.
    dear = _quarters({"05:00": 0.1, "05:15": 0.1}, price=5.0)
    kept = _plan(dear, soc=need, now=start + timedelta(minutes=5), committed={start})
    assert kept.planned[0] == start and kept.reason == REASON_PLANNED
    after = _plan(dear, soc=need, now=start + timedelta(minutes=16), committed={start})
    assert _times(after.planned) == ["05:00", "05:15"] and after.want_a == 0


def test_never_past_the_ready_time():
    settings = _settings(plan_step="quarter")
    settings.set("time_saturday", "06:30")
    plan = _plan(_quarters({"06:30": 0.0, "06:45": 0.0}), soc=0.0, settings=settings)
    assert max(plan.planned) < datetime(2026, 11, 28, 6, 30)


def test_missing_prices_take_the_latest_quarters():
    known = {h: 1.0 for h in list(_hours())[:2]}
    plan = plan_ev(
        _settings(plan_step="quarter"), CHARGER, NOW, HOUR, known, 10.0,
        quarters={q: 1.0 for q in window_quarters(HOUR, HOUR + timedelta(hours=2))},
        sun=SunInfo(sunset_before_deadline=HOUR - timedelta(hours=5)),
    )
    # 42 kWh: 16 quarters, 8 of them priced, the rest right before 07:00.
    assert plan.unpriced and len(plan.planned) == 16
    assert _times(plan.planned)[8:] == [
        "05:00", "05:15", "05:30", "05:45", "06:00", "06:15", "06:30", "06:45"]


def test_sunny_day_keeps_the_dark_quarters_as_a_reserve():
    settings = _settings(plan_step="quarter", solar_skip_kwh=10.0)
    settings.set("time_saturday", "12:00")
    prices = {HOUR + timedelta(hours=n): 1.0 for n in range(16)}
    quarters = {h + QUARTER * k: 0.2 if h.hour == 2 else 1.0 for h in prices for k in range(4)}
    sun = SunInfo(sunrise=datetime(2026, 11, 28, 8, 0), sunset_eve=datetime(2026, 11, 27, 15, 0),
                  forecast_kwh=20.0)
    small = plan_ev(settings, CHARGER, NOW, HOUR, prices, 70.0, quarters=quarters, sun=sun)
    assert small.solar_skip and not small.reserve_used
    assert all(8 <= s.hour < 12 for s in small.planned)
    large = plan_ev(settings, CHARGER, NOW, HOUR, prices, 0.0, quarters=quarters, sun=sun)
    assert large.reserve_used and len([s for s in large.planned if 8 <= s.hour < 12]) == 16


def test_solar_surplus_counts_in_its_quarters():
    noon = datetime(2026, 11, 28, 5, 0)
    plan = _plan(_quarters({"02:00": 1.5}), soc=80.0 - 4 * SLOT_KWH / 60 * 100,
                 surplus={noon: 11.04}, sell={noon: 0.1})
    assert _times(plan.planned) == ["05:00", "05:15", "05:30", "05:45"]
    assert plan.solar_hours == 1


def test_a_car_without_a_level_gets_twenty_quarters():
    quarters = _quarters({t: 0.5 for t in ("03:00", "03:15")})
    plan = _plan(quarters, soc=None, guest=True)
    assert len(plan.planned) == 20 and plan.needed_kwh is None
    used = _plan(quarters, soc=None, guest=True, hours_used=18)
    assert _times(used.planned) == ["03:00", "03:15"]


def test_battery_plan_gets_the_hour_as_a_rate():
    now = datetime(2026, 11, 28, 2, 35)
    plan = EvPlan("charge", REASON_PLANNED, power_kw=11.0, step_min=15,
                  planned=window_quarters(datetime(2026, 11, 28, 2, 30), datetime(2026, 11, 28, 3, 15)))
    assert list(plan.kwh_by_hour().values()) == [5.5, 2.75]
    # Both quarters left of the hour now are charged: a full hour's power.
    assert list(plan.kwh_for_battery(now).values()) == [11.0, 2.75]


def test_full_watch_counts_hours_and_quarters():
    watch = FullWatch(plugged=True, draw_since=1.0)
    for k in range(6):
        watch.note_quarter(HOUR + QUARTER * k, DEADLINE)
    assert watch.quarters_before(HOUR + QUARTER * 5, DEADLINE) == 5
    assert watch.hours_before(HOUR + timedelta(hours=1), DEADLINE) == 1
    assert watch.hours_before(HOUR + timedelta(hours=2), DEADLINE) == 2


def test_a_session_counts_its_quarters_prices():
    session = EvSession()
    session.begin(HOUR)
    session.add_kwh(HOUR + timedelta(minutes=20), 2.0, True, 0.5)
    session.add_kwh(HOUR + timedelta(minutes=40), 2.0, True, 0.7)
    again = EvSession()
    again.load(session.dump())
    paid = again.paid_prices()
    assert paid[HOUR] == pytest.approx(0.6)
    facts = {HOUR: HourFacts(1.0, 0.2, 0.0, 0.0)}
    assert session_saving(HOUR, again.charged(), facts, 11.0)["saving"] == 0.0
    assert session_saving(HOUR, again.charged(), facts, 11.0, paid)["saving"] == pytest.approx(1.6)
    # Part of the hour without a quarter price: the hour's own price.
    again.add_kwh(HOUR + timedelta(minutes=50), 2.0, True)
    assert again.paid_prices() == {}


def test_live_activity_window_in_quarters():
    day = datetime(2026, 11, 28)
    quarters = window_quarters(day.replace(hour=1, minute=15), day.replace(hour=4, minute=30))
    assert _window(quarters, NOW, 15) == "01:15–04:30"
    assert _window(window_quarters(day.replace(hour=1), day.replace(hour=4)), NOW, 15) == "01–04"


def test_a_week_ahead_is_quick():
    slots = window_quarters(HOUR, HOUR + timedelta(days=7))
    prices = {s: (i * 37 % 101) / 50 for i, s in enumerate(slots)}
    began = time.perf_counter()
    assert len(pick_quarters(slots, prices, 80, 1.0)) == 80
    assert time.perf_counter() - began < 2


async def test_choice_per_charger_in_home_assistant(hass):
    """The select, its restart and the plan sensor with quarter prices."""
    from homeassistant.util import dt as dt_util

    from .test_quick_plan import _setup, _switch

    midnight = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
    raw = [
        {"start": (at := midnight + QUARTER * k).isoformat(), "end": (at + QUARTER).isoformat(),
         "value": 0.3 if k % 96 in (13, 14, 15, 16, 17) else 2.0}
        for k in range(192)
    ]
    hass.states.async_set("sensor.nordpool", "1.0", {
        "raw_today": raw[:96], "raw_tomorrow": raw[96:], "unit_of_measurement": "SEK/kWh",
    })
    entry = await _setup(hass)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "price_sensor": "sensor.nordpool"}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    step = "select.powerpilot_garage_plan_step"
    sensor = "sensor.powerpilot_garage_charge_plan"

    async def select(entity_id, option):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": entity_id, "option": option}, blocking=True)
        await hass.async_block_till_done()

    assert hass.states.get(step).state == "hour"
    await select("select.powerpilot_garage_mode", "shadow")
    await _switch(hass, "switch.powerpilot_garage_quick_plan", True)
    hourly = hass.states.get(sensor).attributes
    assert hourly["plan_step"] == "hour" and hourly["planned_step_min"] == 60
    assert hourly["planned_hours"] and hourly["planned_quarters"] == []
    await select(step, "quarter")
    a = hass.states.get(sensor).attributes
    assert a["plan_step"] == "quarter" and a["planned_step_min"] == 15
    assert len(a["planned_quarters"]) > len(a["planned_hours"]) > 0
    assert a["planned_kwh"] == pytest.approx(hourly["planned_kwh"], abs=0.05)
    assert any(any(h.get("charge_q", [])) for h in a["hours"])


async def test_choice_is_kept_over_a_restart(hass):
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache

    from .test_quick_plan import _setup

    step = "select.powerpilot_garage_plan_step"
    mock_restore_cache(hass, [State(step, "quarter")])
    entry = await _setup(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(step).state == "quarter"
    # No quarter prices: the plan is per hour.
    assert hass.states.get("sensor.powerpilot_garage_charge_plan").attributes["planned_step_min"] == 60


def test_the_page_shows_the_choice_and_the_quarters():
    from .panel_source import between, panel_text

    text = panel_text()
    assert '["select", "plan_step"]' in text
    setting = between(text, "  _planStepSetting(t, d) {", "\n  }\n")
    assert "e.planStepHourly" in setting and "this._segmented(id, e.planSteps)" in setting
    assert "this._planStepSetting(t, d)" in between(text, "  _evSetup(t, d) {", "\n  }\n")
    for words in ('planSteps: { hour: "Hour", quarter: "Quarter hour" }',
                  'planSteps: { hour: "Timme", quarter: "Kvart" }'):
        assert text.count(words) == 1
    chart = between(text, "  _evChart(t, a) {", "\n  }\n")
    assert "this._quarterFrame(price, cols)" in chart and "{ quarters }" in chart
    assert "this._planQuarters(a)" in between(text, "  _nextCharge(t, a) {", "\n  }\n")
