"""EV charging details brought in from EV Smart Charger in v0.47.0 (pure)."""
from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.powerpilot.charger import (
    ChargerMemory,
    ChargerState,
    charger_current_counts,
    control_steps,
    is_active_charging,
    is_evse_paused,
)
from custom_components.powerpilot.ev_charge import (
    REASON_PLANNED,
    ConnectGrace,
    EvCharger,
    EvSettings,
    SunInfo,
    plan_ev,
)
from custom_components.powerpilot.solar_charge import (
    PENDING_BLOCKED,
    PENDING_HELD,
    PENDING_SETTLE,
    SolarCharge,
)

LEVELS = [6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
A = 3 * 230
NOW = datetime(2026, 11, 27, 20, 10)
HOUR = NOW.replace(minute=0)
CHARGER = EvCharger(phases=3, min_a=6, max_a=16, capacity_kwh=60.0, efficiency=1.0)


def _calls(steps):
    return [(s[1], s[2]) for s in steps if s[0] == "call"]


def _settings() -> EvSettings:
    s = EvSettings(mode="shadow")
    s.set("ready_saturday", True)
    s.set("time_saturday", "07:00")
    return s


# 1. No command is repeated while the charger catches up.

def test_stop_not_resent_within_30_s():
    state = ChargerState(switch="switch.ev", current="number.ev_a", switch_on=True, current_a=10)
    memory = ChargerMemory()
    assert _calls(control_steps(0, state, memory, "generic", 0.0)) == [("switch", "turn_off")]
    # The OCPP switch still reads "on": nothing is sent again for 30 s.
    assert control_steps(0, state, memory, "generic", 1.0) == []
    assert control_steps(0, state, memory, "generic", 29.0) == []
    assert _calls(control_steps(0, state, memory, "generic", 30.0)) == [("switch", "turn_off")]


def test_start_not_resent_within_60_s():
    state = ChargerState(switch="switch.ev", current="number.ev_a", switch_on=False, current_a=10)
    memory = ChargerMemory()
    assert _calls(control_steps(10, state, memory, "generic", 0.0)) == [("switch", "turn_on")]
    assert control_steps(10, state, memory, "generic", 59.0) == []
    assert _calls(control_steps(10, state, memory, "generic", 60.0)) == [("switch", "turn_on")]


def test_stop_right_after_a_start_is_sent():
    state = ChargerState(switch="switch.ev", current="number.ev_a", switch_on=False, current_a=10)
    memory = ChargerMemory()
    control_steps(10, state, memory, "generic", 0.0)
    state.switch_on = True
    assert _calls(control_steps(0, state, memory, "generic", 5.0)) == [("switch", "turn_off")]


def test_same_current_not_resent_within_30_s():
    state = ChargerState(switch="switch.ev", current="number.ev_a", switch_on=True, current_a=16)
    memory = ChargerMemory()
    assert _calls(control_steps(8, state, memory, "generic", 0.0)) == [("number", "set_value")]
    # The entity still shows 16 A.
    assert control_steps(8, state, memory, "generic", 10.0) == []
    # A different (lower) current goes at once.
    assert _calls(control_steps(6, state, memory, "generic", 11.0)) == [("number", "set_value")]
    assert _calls(control_steps(6, state, memory, "generic", 41.0)) == [("number", "set_value")]


# 2. A frozen charger current.

def test_frozen_current_counts_as_zero():
    assert charger_current_counts([5.9, 5.9, 5.9], 0.0, False) == [0.0, 0.0, 0.0]
    assert charger_current_counts([5.9, 5.9, 5.9], 150.0, False) == [0.0, 0.0, 0.0]
    # Drawing, the switch on or unknown, or no power reading: as measured.
    assert charger_current_counts([5.9, 5.9, 5.9], 4000.0, False) == [5.9, 5.9, 5.9]
    assert charger_current_counts([5.9, 5.9, 5.9], 0.0, True) == [5.9, 5.9, 5.9]
    assert charger_current_counts([5.9, 5.9, 5.9], 0.0, None) == [5.9, 5.9, 5.9]
    assert charger_current_counts([5.9, 5.9, 5.9], None, False) == [5.9, 5.9, 5.9]
    assert charger_current_counts(None, 0.0, False) is None


# 3. A status blink is not an unplug.

def test_connect_grace():
    grace = ConnectGrace()
    assert grace.update(True, True, 0.0)
    # Charging and "not connected": still connected for 60 s.
    assert grace.update(False, True, 10.0)
    assert grace.update(False, True, 69.0)
    assert not grace.update(False, True, 70.0)
    # Back: starts over.
    assert grace.update(True, False, 80.0)
    # Not charging: an unplug counts at once.
    assert not grace.update(False, False, 90.0)


# 4. A started planned hour stays planned.

def test_committed_hour_stays_planned():
    prices = {HOUR + timedelta(hours=n): (0.5 if n == 0 else 1.0) for n in range(11)}
    settings = _settings()
    plan = plan_ev(settings, CHARGER, NOW, HOUR, prices, 75.0)
    assert plan.reason == REASON_PLANNED and HOUR in plan.planned
    # Later in the hour the hour is no longer the cheapest …
    prices[HOUR] = 3.0
    later = NOW + timedelta(minutes=30)
    assert HOUR not in plan_ev(settings, CHARGER, later, HOUR, prices, 76.0).planned
    # … but once started it stays planned.
    kept = plan_ev(settings, CHARGER, later, HOUR, prices, 76.0, committed={HOUR})
    assert HOUR in kept.planned and kept.reason == REASON_PLANNED


def test_committed_hour_keeps_the_plan_live():
    # Prices only to midnight and the sunset far ahead: not live …
    prices = {HOUR + timedelta(hours=n): 1.0 for n in range(4)}
    sun = SunInfo(sunset_before_deadline=NOW + timedelta(days=1))
    assert not plan_ev(_settings(), CHARGER, NOW, HOUR, prices, 50.0, sun=sun).plan_active
    # … unless an hour is already running.
    assert plan_ev(_settings(), CHARGER, NOW, HOUR, prices, 50.0, sun=sun, committed={HOUR}).plan_active


# 5. A plan without prices at the sunset.

def test_sunset_fallback_plans_hours_without_a_price():
    # Prices to 22:00, the deadline 07:00, the sunset passed.
    prices = {HOUR + timedelta(hours=n): 1.0 for n in range(2)}
    sun = SunInfo(sunset_before_deadline=NOW - timedelta(hours=4))
    plan = plan_ev(_settings(), CHARGER, NOW, HOUR, prices, 20.0, sun=sun)
    assert plan.plan_active and plan.unpriced
    # 60 % of 60 kWh at 11 kW: 4 hours, the two priced and the latest unknown.
    assert len(plan.planned) == 4
    assert HOUR in plan.planned and HOUR + timedelta(hours=10) in plan.planned
    # Every price known: only priced hours, nothing flagged.
    full = {HOUR + timedelta(hours=n): 1.0 for n in range(11)}
    assert not plan_ev(_settings(), CHARGER, NOW, HOUR, full, 20.0, sun=sun).unpriced


def test_no_plan_without_prices_right_after_a_start():
    sun = SunInfo(sunset_before_deadline=NOW - timedelta(hours=4))
    plan = plan_ev(_settings(), CHARGER, NOW, HOUR, {}, 20.0, sun=sun, startup_grace=True)
    assert not plan.plan_active and plan.planned == []
    later = plan_ev(_settings(), CHARGER, NOW, HOUR, {}, 20.0, sun=sun)
    assert later.plan_active and len(later.planned) == 4 and later.unpriced


# 6. Solar charging waits for the charger.

def test_status_words():
    assert is_active_charging("Charging") and is_active_charging("charger_charging")
    assert not is_active_charging("SuspendedEV")
    assert is_evse_paused("SuspendedEVSE") and is_evse_paused("suspended_evse")
    assert not is_evse_paused("SuspendedEV")


def test_own_change_settles_60_s():
    solar = SolarCharge()
    solar.update(13.5 * A, LEVELS, 3, 0.0)
    assert solar.update(13.5 * A, LEVELS, 3, 60.0).amps == 13
    # The surplus drops at once: no change while the charger settles.
    d = solar.update(2 * A, LEVELS, 3, 61.0)
    assert d.amps == 13
    d = solar.update(2 * A, LEVELS, 3, 100.0)
    assert d.amps == 13 and d.pending == PENDING_SETTLE and d.pending_s == 20
    # The drop timer kept running: the stop comes when the settle ends.
    assert solar.update(2 * A, LEVELS, 3, 120.0).amps == 0


def test_status_change_settles_and_blocks():
    solar = SolarCharge()
    solar.settle(0.0)
    solar.block_start(0.0, 120.0)
    d = solar.update(12 * A, LEVELS, 3, 0.0)
    assert d.amps == 0 and d.pending == PENDING_BLOCKED
    assert solar.update(12 * A, LEVELS, 3, 119.0).amps == 0
    # After the block the surplus must hold 60 s, as for any start.
    assert solar.update(12 * A, LEVELS, 3, 120.0).amps == 0
    assert solar.update(12 * A, LEVELS, 3, 180.0).amps == 12


def test_charger_paused_holds():
    solar = SolarCharge()
    solar.amps = 10
    d = solar.update(0.0, LEVELS, 3, 0.0, hold=True)
    assert d.amps == 10 and d.pending == PENDING_HELD
    assert solar.update(0.0, LEVELS, 3, 100.0, hold=True).amps == 10
