"""The main fuse's watches (v0.113.0): the battery's time to back off, a
frozen phase, the lowest current as a stop's backup and at a shutdown."""
from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.powerpilot.charger import ChargerMemory, ChargerState, control_steps
from custom_components.powerpilot.const import CONF_PHASE_CURRENTS, CONF_PHASE_POWERS, DOMAIN
from custom_components.powerpilot.fuse_math import FuseLimiter, PhaseReading, compute_fuse_limit
from custom_components.powerpilot.fuse_watch import (
    METER_SILENT_S, PHASE_STILL_S, POWER_OFF_S, RETRY_S, BatteryBackoff, PhaseWatch,
)
from custom_components.powerpilot.health import HealthInput, check

from .test_ev_integration import (  # noqa: F401 - clock is a fixture
    FUSE, MODE, _battery, _car, _charger, _select, _setup, _switch, clock,
)


def _limit(grid, car=9.0, flex=11.0, fuse=20):
    return compute_fuse_limit(
        [PhaseReading(grid_current_a=g, charger_current_a=car, flexible_a=flex) for g in grid],
        fuse, 1, commanded_a=car, charger_on=True, hard_limit_a=fuse + 10,
    )


# ---------- the battery ----------

def test_battery_that_backs_off_keeps_its_credit():
    watch = BatteryBackoff()
    assert watch.update(_limit([29, 22, 22]), 20, 0, [0] * 3) is False
    assert watch.pending
    assert watch.update(_limit([29, 22, 22]), 20, 6, [6] * 3) is False
    assert watch.update(_limit([19, 12, 12], flex=1), 20, 8, [8] * 3) is False
    assert not watch.pending
    assert watch.update(_limit([29, 22, 22]), 20, 12, [12] * 3) is False   # starts over


def test_battery_at_the_fuse_is_not_a_failure():
    """A battery that regulates to the fuse sits at it, above the margin."""
    watch = BatteryBackoff()
    for t in range(0, 120, 2):
        assert watch.update(_limit([20.3, 15, 15]), 20, t, [t] * 3) is False


def test_battery_that_does_not_back_off_loses_its_credit():
    watch = BatteryBackoff()
    for t in range(0, 10, 2):
        assert watch.update(_limit([29, 22, 22]), 20, t, [t] * 3) is False
    assert watch.update(_limit([29, 22, 22]), 20, 10, [10] * 3) is True
    # Kept while the battery still charges, also when the car has made room.
    assert watch.update(_limit([19, 13, 13], car=0), 20, 100, [100] * 3) is True
    # Given back when it stops charging from the grid, else after a while.
    assert watch.update(_limit([9, 9, 9], car=0, flex=0), 20, 110, [110] * 3) is False
    watch.failed_at = 200
    assert watch.update(_limit([19, 13, 13], car=0), 20, 200 + RETRY_S, []) is False


def test_slow_meter_is_waited_for():
    watch = BatteryBackoff()
    watch.update(_limit([29, 22, 22]), 20, 0, [0] * 3)
    assert watch.update(_limit([29, 22, 22]), 20, 14, [0] * 3) is False    # an old value
    assert watch.update(_limit([19, 12, 12], flex=1), 20, 20, [20] * 3) is False
    watch.update(_limit([29, 22, 22]), 20, 40, [40] * 3)
    assert watch.update(_limit([29, 22, 22]), 20, 70, [40] * 3) is True    # not for ever


def test_limiter_lower_now_and_slow_meter():
    def limiter():
        out = FuseLimiter(list(range(6, 17)), 16, increase_delay_s=60, decrease_delay_s=10)
        out.allowed_a = 16
        return out

    high = _limit([28, 20, 20], car=16, flex=0)
    assert limiter().update(high, 0, True, lower_now=True).allowed_a == 7
    slow = limiter()
    assert slow.update(high, 0, True, reported_at=0).allowed_a == 16
    assert slow.lowering
    assert slow.update(high, 12, True, reported_at=0).allowed_a == 16
    assert slow.update(high, 12, True, reported_at=11).allowed_a == 7
    never = limiter()
    never.update(high, 0, True, reported_at=0)
    assert never.update(high, 30, True, reported_at=0).allowed_a == 7


# ---------- a frozen phase ----------

def test_silent_meter_is_frozen_until_it_reports():
    watch = PhaseWatch()
    assert watch.update([1, 1, 1], [5, 5, 5], [9, 9, 9], 0) == []
    assert watch.update([1, 1, 1], [5, 5, 5], [9, 9, 9], METER_SILENT_S - 1) == []
    assert watch.update([1, 1, 1], [5, 5, 5], [9, 9, 9], METER_SILENT_S) == [1, 2, 3]
    # One phase answers: the whole meter is back.
    assert watch.update([2, 1, 1], [5, 5, 5], [9, 9, 9], 1000) == []
    # It was steady, not dead: trusted for twice as long.
    assert watch.update([2, 1, 1], [5, 5, 5], [9, 9, 9], 1000 + METER_SILENT_S) == []
    assert watch.update([2, 1, 1], [5, 5, 5], [9, 9, 9], 1000 + 2 * METER_SILENT_S) == [1, 2, 3]


def test_one_phase_that_stands_still_while_charging():
    watch = PhaseWatch()
    car = [10, 10, 0]
    watch.update([0] * 3, [15, 13, 0.4], car, 0)
    out = []
    for t in range(10, int(PHASE_STILL_S) + 1, 10):
        out = watch.update([t] * 3, [15, 13 + t / 100, 0.4], car, t)
    # L3 is as still, but no charger draws on it: a calm phase.
    assert out == [1]
    t = PHASE_STILL_S + 10
    assert watch.update([t] * 3, [15, 14, 0.4], [0, 0, 0], t) == [1]
    assert watch.update([t + 1] * 3, [11, 14, 0.4], car, t + 1) == []


def test_calm_house_without_a_car_is_not_frozen():
    watch = PhaseWatch()
    for t in range(0, 7200, 60):
        assert watch.update([t] * 3, [1.0, 0.4, 0.0], [0, 0, 0], t) == []


def test_calm_house_with_sensors_that_only_report_changes():
    """v0.113.1: nothing reported for hours and no car: not frozen. The
    waits count from when the car begins to draw."""
    watch = PhaseWatch()
    still = ([1, 1, 1], [1.1, 2.0, 0.9])
    for t in range(0, 7200, 60):
        assert watch.update(*still, [0, 0, 0], t) == []
    assert watch.update(*still, [9, 9, 9], 7200) == []
    assert watch.update(*still, [9, 9, 9], 7200 + METER_SILENT_S - 1) == []
    assert watch.update(*still, [9, 9, 9], 7200 + METER_SILENT_S) == [1, 2, 3]
    # A dead meter stays frozen when the car has stopped: no new start on it.
    assert watch.update(*still, [0, 0, 0], 9000) == [1, 2, 3]
    assert watch.update([2, 1, 1], [1.2, 2.0, 0.9], [0, 0, 0], 9010) == []


def test_still_phase_counts_from_the_charge():
    watch = PhaseWatch()
    for t in range(0, 7200, 60):
        watch.update([t] * 3, [1.1, 2.0, 0.9], [0, 0, 0], t)
    assert watch.update([7200] * 3, [1.1, 2.0, 0.9], [9, 9, 9], 7200) == []


def test_missing_phase_is_not_called_frozen():
    watch = PhaseWatch()
    for t in range(0, 1200, 60):
        assert watch.update([1] * 3, [None, 5, 5], [9, 9, 9], t) == []


# ---------- a phase's power beside its current (v0.129.0) ----------

CAR = [9, 9, 9]


def _run(watch, start, stop, currents, power, reports=True, step=5):
    """The last answer; ``power(t)`` gives the power per phase."""
    out = []
    for t in range(start, stop + 1, step):
        out = watch.update([t if reports else 0] * 3, currents, CAR, t, power(t))
    return out


def _wobble(*base):
    return lambda t: [None if b is None else b + t // 5 % 3 for b in base]


@pytest.mark.parametrize("reports", [True, False])
def test_steady_load_with_a_moving_power_is_not_frozen(reports):
    watch = PhaseWatch()
    for t in range(0, 7200, 5):
        assert watch.update(
            [t if reports else 0] * 3, [7.4, 7.5, 8], CAR, t, _wobble(1670, 1690, 1800)(t)
        ) == []


def test_power_that_goes_away_shows_a_frozen_current():
    watch = PhaseWatch()
    assert _run(watch, 0, 1000, [7.4, 7.5, 8], _wobble(1670, 1690, 1800)) == []
    gone = _wobble(1670, 3000, 1800)
    assert _run(watch, 1005, 1000 + int(POWER_OFF_S), [7.4, 7.5, 8], gone) == []
    assert _run(watch, 1065, 1070, [7.4, 7.5, 8], gone) == [2]
    # Trusted again when the current moves.
    assert _run(watch, 1075, 1500, [7.4, 13, 8], gone) == []


def test_short_power_peak_is_no_proof():
    watch = PhaseWatch()
    _run(watch, 0, 600, [7.4] * 3, _wobble(1670, 1670, 1670))
    _run(watch, 605, 630, [7.4] * 3, _wobble(3000, 1670, 1670))
    assert _run(watch, 635, 900, [7.4] * 3, _wobble(1670, 1670, 1670)) == []


@pytest.mark.parametrize("late", [10, 45])
def test_power_that_follows_the_current_late(late):
    """A slow power sensor still shows the load before the step."""
    watch = PhaseWatch()
    _run(watch, 0, 600, [7.4] * 3, lambda t: [1670] * 3)
    assert _run(watch, 605, 605 + late, [15] * 3, lambda t: [1670] * 3) == []
    after = _wobble(3400, 3400, 3400)
    assert _run(watch, 610 + late, 1500, [15] * 3, after) == []


def test_both_still_is_frozen_as_before():
    watch = PhaseWatch()
    still = lambda t: [1670] * 3  # noqa: E731
    moves = lambda t: [7 + t / 1000, 7.5, 8]  # noqa: E731
    out = {}
    for t in range(0, int(PHASE_STILL_S) + 1, 5):
        out[t] = watch.update([t] * 3, moves(t), CAR, t, still(t))
    assert out[PHASE_STILL_S - 5] == [] and out[PHASE_STILL_S] == [2, 3]


def test_phase_without_a_power_is_judged_as_before():
    watch = PhaseWatch()
    assert _run(watch, 0, int(PHASE_STILL_S), [7, 7.5, 8], _wobble(1600, None, 1800)) == [2]
    # A meter that says nothing: a power on some phases only is no answer.
    watch = PhaseWatch()
    assert _run(
        watch, 0, int(METER_SILENT_S), [7, 7.5, 8], _wobble(1600, None, 1800), reports=False
    ) == [1, 2, 3]


def test_health_names_the_phases():
    from datetime import datetime, timezone

    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    found = check(HealthInput(now=now, started_at=now, frozen_phases=[1]))
    assert found == [{"code": "phase_frozen", "level": "error", "phases": ["L1"]}]


# ---------- a stop's backup ----------

SET6 = ("call", "number", "set_value", {"entity_id": "number.a", "value": 6})


def _state(**kw):
    base = {"switch": "switch.c", "current": "number.a", "switch_on": True,
            "current_a": 16, "power_w": 9000}
    return ChargerState(**{**base, **kw})


def test_fuse_stop_also_lowers():
    memory = ChargerMemory()
    steps = control_steps(0, _state(), memory, "generic", 100, min_a=6, fuse_stop=True)
    assert [s[2] for s in steps] == ["turn_off", "set_value"]
    assert steps[1] == SET6
    assert control_steps(0, _state(), memory, "generic", 102, min_a=6, fuse_stop=True) == []
    tuya = control_steps(0, _state(), ChargerMemory(), "tuya", 100, min_a=6, fuse_stop=True)
    assert [s[0] for s in tuya] == ["call", "sleep", "call"]        # never started again


def test_ordinary_stop_lowers_only_when_missed():
    memory = ChargerMemory()
    steps = control_steps(0, _state(), memory, "generic", 100, min_a=6)
    assert [s[2] for s in steps] == ["turn_off"]
    assert control_steps(0, _state(switch_on=False, power_w=0), memory, "generic", 135, min_a=6) == []
    control_steps(0, _state(), memory, "generic", 200, min_a=6)
    assert SET6 in control_steps(0, _state(), memory, "generic", 231, min_a=6)


def test_button_stop_not_confirmed_lowers():
    """A stop press waits 180 s for an answer; the current does not."""
    state = _state(switch=None, switch_on=None, start_button="button.on",
                   stop_button="button.off", status="Charging")
    memory = ChargerMemory()
    first = control_steps(0, state, memory, "generic", 100, min_a=6)
    assert [s[2] for s in first] == ["press"]
    assert control_steps(0, state, memory, "generic", 131, min_a=6) == [SET6]


# ---------- in Home Assistant ----------

async def _phases(hass, clock, values, step=0.0):
    clock.t += step
    for n, value in enumerate(values, 1):
        hass.states.async_set(
            f"sensor.l{n}", str(value), {"unit_of_measurement": "A", "n": clock.t}
        )
    await hass.async_block_till_done()


async def _charging(hass, amps):
    hass.states.async_set("input_number.ev_current", str(amps), {"min": 6, "max": 16, "step": 1})
    hass.states.async_set("input_boolean.ev_switch", "on")
    hass.states.async_set("sensor.ev_power", str(amps * 690), {"unit_of_measurement": "W"})
    await hass.async_block_till_done()


def _ceiling(hass, entry):
    return hass.data[DOMAIN][entry.entry_id].ev_chargers[0].fuse_ceiling_a


async def test_battery_that_stays_lowers_the_car(hass, clock):
    async_mock_service(hass, "input_number", "set_value")
    async_mock_service(hass, "input_boolean", "turn_off")
    async_mock_service(hass, "input_boolean", "turn_on")
    hass.states.async_set("sensor.bat_power", "7590", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.bat_soc", "50")
    entry = await _setup(
        hass, fuse=20, phases=True, grid="16000",
        devices=[_charger(), _car(), _battery(battery_self_balancing=True)],
    )
    await _select(hass, MODE, "control")
    await _switch(hass, "switch.powerpilot_garage_boost")
    await _charging(hass, 9)
    await _phases(hass, clock, (28, 21, 21))
    before = _ceiling(hass, entry)
    assert before >= 9
    await _phases(hass, clock, (28.1, 21, 21), 8)
    assert _ceiling(hass, entry) == before
    await _phases(hass, clock, (28, 21, 21), 3)
    # The house and the battery take 19 A of L1: no room for the car.
    assert _ceiling(hass, entry) == 0
    assert hass.states.get(FUSE).attributes["battery_backed_off"] is False


async def test_one_missing_phase_is_not_guessed(hass, clock):
    entry = await _setup(hass, fuse=20, phases=True, grid="8000")
    await _select(hass, MODE, "shadow")
    await _charging(hass, 10)
    await _phases(hass, clock, (13, 13, 13))
    assert _ceiling(hass, entry) > 6
    await _phases(hass, clock, ("unavailable", 13, 13), 1)
    assert hass.states.get(FUSE).attributes["valid"] is False
    assert _ceiling(hass, entry) == 6
    await _phases(hass, clock, ("unavailable", 13, 13), 121)
    assert _ceiling(hass, entry) == 0


async def test_frozen_meter_lowers_the_car(hass, clock):
    entry = await _setup(hass, fuse=20, phases=True, grid="8000")
    await _select(hass, MODE, "shadow")
    await _charging(hass, 8)
    await _phases(hass, clock, (15, 13, 13))
    for _ in range(5):
        clock.t += 30
        hass.states.async_set("sensor.ev_power", str(5520 + clock.t), {"unit_of_measurement": "W"})
        await hass.async_block_till_done()
    assert hass.states.get(FUSE).attributes["frozen_phases"] == [1, 2, 3]
    assert _ceiling(hass, entry) == 6
    await _phases(hass, clock, (14, 12, 12), 1)
    assert hass.states.get(FUSE).attributes["frozen_phases"] == []


@pytest.mark.parametrize("one_sensor", [False, True])
async def test_steady_phases_with_power_keep_the_car(hass, clock, one_sensor):
    """v0.129.0: currents that stand still beside powers that move."""
    names = ["sensor.fuse_w"] if one_sensor else [f"sensor.fuse_w{n}" for n in (1, 2, 3)]

    def powers(values):
        if one_sensor:
            hass.states.async_set(
                names[0], str(sum(values)),
                {"unit_of_measurement": "kW", **dict(zip(("L1", "L2", "L3"), values))},
            )
            return
        for name, value in zip(names, values):
            hass.states.async_set(name, str(value), {"unit_of_measurement": "kW"})

    powers((3.4, 2.9, 2.9))
    entry = await _setup(
        hass, fuse=20, phases=True, grid="8000", **dict(zip(CONF_PHASE_POWERS, names))
    )
    await _select(hass, MODE, "shadow")
    await _charging(hass, 8)
    await _phases(hass, clock, (15, 13, 13))

    async def wait(values):
        for n in range(20):
            clock.t += 30
            powers([v + n % 2 / 1000 for v in values])
            hass.states.async_set(
                "sensor.ev_power", str(5520 + clock.t), {"unit_of_measurement": "W"}
            )
            await hass.async_block_till_done()
        return hass.states.get(FUSE).attributes["frozen_phases"]

    assert await wait((3.4, 2.9, 2.9)) == []
    assert _ceiling(hass, entry) > 6
    # L2's power doubles and its current does not follow.
    assert await wait((3.4, 5.8, 2.9)) == [2]
    assert _ceiling(hass, entry) < 8


async def test_calm_house_keeps_its_readings(hass, clock):
    """v0.113.1: about 1 A per phase, no report for an hour, no car."""
    await _setup(hass, fuse=20, phases=True, grid="700")
    await _select(hass, MODE, "control")
    await _phases(hass, clock, (1.1, 2, 0.9))
    for _ in range(60):
        clock.t += 60
        hass.states.async_set("sensor.volvo_soc", "40", {"n": clock.t})
        await hass.async_block_till_done()
    fuse = hass.states.get(FUSE)
    assert fuse.state == "2.0"
    assert fuse.attributes["valid"] is True and fuse.attributes["frozen_phases"] == []


async def test_attribute_phases_that_vanish(hass, clock):
    """One sensor for three phases that loses its attributes is no
    single-phase meter."""
    hass.states.async_set("sensor.fuse", "13", {"L1": 13, "L2": 12, "L3": 11})
    await _setup(hass, fuse=20, **{CONF_PHASE_CURRENTS[0]: "sensor.fuse"})
    assert hass.states.get(FUSE).attributes["valid"] is True
    hass.states.async_set("sensor.fuse", "13", {})
    await hass.async_block_till_done()
    assert hass.states.get(FUSE).attributes["valid"] is False


@pytest.mark.parametrize("mode, fuse_mode, lowered", [
    ("control", "adjust", True), ("shadow", "adjust", False), ("control", "display", False),
])
async def test_shutdown_lowers_the_car(hass, clock, mode, fuse_mode, lowered):
    calls = async_mock_service(hass, "input_number", "set_value")
    for service in ("turn_on", "turn_off"):
        async_mock_service(hass, "input_boolean", service)
    entry = await _setup(hass, fuse=25, phases=True, grid="8000", fuse_mode=fuse_mode)
    await _select(hass, MODE, mode)
    await _select(hass, "select.powerpilot_garage_profile", "manual")
    await _charging(hass, 13)
    calls.clear()
    hub = hass.data[DOMAIN][entry.entry_id]
    await hub.async_shutdown_chargers()
    assert [c.data["value"] for c in calls] == ([6] if lowered else [])
    assert hub._history_data().get("shutdown_amps") == ({"garage": 13.0} if lowered else None)
    if not lowered:
        return
    # Nothing raises it again while Home Assistant stops …
    hass.states.async_set("input_number.ev_current", "6", {"min": 6, "max": 16, "step": 1})
    await _phases(hass, clock, (9, 9, 9), 200)
    assert len(calls) == 1
    # … and after the start a charge started by hand gets its current back.
    hub._stopping = False
    await _phases(hass, clock, (10, 9, 9), 61)
    await _phases(hass, clock, (9, 9, 9), 61)
    assert calls[-1].data["value"] == 13 and hub.shutdown_amps == {}


async def test_no_restore_for_a_car_that_left(hass, clock):
    calls = async_mock_service(hass, "input_number", "set_value")
    entry = await _setup(hass, fuse=25, phases=True, grid="1000")
    hub = hass.data[DOMAIN][entry.entry_id]
    hub.shutdown_amps["garage"] = 13.0
    await _select(hass, MODE, "control")
    await _phases(hass, clock, (3, 3, 3), 1)
    assert hub.shutdown_amps == {} and calls == []
