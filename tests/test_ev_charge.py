"""PowerPilot's own EV charging (pure, v0.16.0)."""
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
    REASON_FUSE,
    REASON_NO_CAPACITY,
    REASON_NO_PRICES,
    REASON_NO_SOC,
    REASON_PLANNED,
    REASON_READ_MODE,
    REASON_SOLAR,
    REASON_TARGET,
    REASON_WAITING,
    apply_ceiling,
    deadline_after,
    parse_time,
    plan_ev,
)

NOW = datetime(2026, 11, 27, 20, 10)
HOUR = NOW.replace(minute=0)
CHARGER = EvCharger(phases=3, min_a=6, max_a=16, capacity_kwh=60.0, efficiency=1.0)


def _prices(cheap: tuple[int, ...] = (2, 3, 4)) -> dict[datetime, float]:
    """Hours 20:00 to 06:00 at 2.0, the given hours after midnight at 0.5."""
    out = {}
    for n in range(11):
        start = HOUR + timedelta(hours=n)
        out[start] = 0.5 if start.hour in cheap else 2.0
    return out


def _shadow(**kw) -> EvSettings:
    return EvSettings(mode="shadow", **kw)


def test_parse_time_and_deadline():
    assert parse_time("07:00") == 420
    assert parse_time("7:5") == 425
    assert parse_time("24:00") is None
    assert parse_time("x") is None
    assert parse_time(None) is None
    assert deadline_after(NOW, "07:00") == datetime(2026, 11, 28, 7, 0)
    assert deadline_after(NOW, "21:00") == datetime(2026, 11, 27, 21, 0)
    assert deadline_after(NOW, "bad") == datetime(2026, 11, 28, 7, 0)


def test_settings_set():
    s = EvSettings()
    assert s.set("target_soc", 150) and s.target_soc == 100.0
    assert not s.set("target_soc", 100)
    assert not s.set("ready_by", "25:00")
    assert s.set("ready_by", "06:30") and s.ready_by == "06:30"
    assert s.set("solar_charging", 0) and s.solar_charging is False
    assert not s.set("unknown", 1)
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


def test_read_mode_plans_nothing():
    plan = plan_ev(EvSettings(), CHARGER, NOW, HOUR, _prices(), 20.0)
    assert plan.state is None and plan.reason == REASON_READ_MODE
    assert apply_ceiling(plan, 0, CHARGER).allowed_a == 0
    assert plan.state is None


def test_need_goes_on_the_cheapest_hours():
    # 20 % -> 80 % of 60 kWh = 36 kWh at 11.04 kW: 4 hours.
    plan = plan_ev(_shadow(), CHARGER, NOW, HOUR, _prices(cheap=(1, 2, 3, 4)), 20.0)
    assert plan.needed_kwh == 36.0
    assert [s.hour for s in plan.planned] == [1, 2, 3, 4]
    assert plan.state == EV_STATE_IDLE and plan.reason == REASON_WAITING
    assert plan.want_a == 0
    kwh = plan.kwh_by_hour()
    assert sum(kwh.values()) == 36.0
    assert kwh[plan.planned[-1]] == round(36.0 - 3 * 11.04, 3)
    assert plan.deadline == datetime(2026, 11, 28, 7, 0)
    assert any(row["charge"] for row in plan.hours)


def test_a_planned_hour_charges_at_full_current():
    prices = _prices(cheap=(20,))
    plan = plan_ev(_shadow(target_soc=30), CHARGER, NOW, HOUR, prices, 20.0)
    assert HOUR in plan.planned
    assert plan.state == EV_STATE_CHARGE and plan.reason == REASON_PLANNED
    assert plan.want_a == 16


def test_solar_surplus_outside_planned_hours():
    plan = plan_ev(_shadow(target_soc=40), CHARGER, NOW, HOUR, _prices(), 20.0, spare_w=5000)
    assert HOUR not in plan.planned
    assert plan.state == EV_STATE_SOLAR and plan.reason == REASON_SOLAR
    assert plan.want_a == 7
    off = plan_ev(_shadow(target_soc=40, solar_charging=False), CHARGER, NOW, HOUR, _prices(), 20.0, spare_w=5000)
    assert off.state == EV_STATE_IDLE
    full = plan_ev(_shadow(), CHARGER, NOW, HOUR, _prices(), 100.0, spare_w=5000)
    assert full.state == EV_STATE_IDLE and full.reason == REASON_TARGET


def test_forecast_surplus_makes_an_hour_cheaper():
    prices = {HOUR + timedelta(hours=n): 1.0 for n in range(11)}
    sunny = HOUR + timedelta(hours=5)
    plan = plan_ev(
        _shadow(target_soc=30), CHARGER, NOW, HOUR, prices, 20.0,
        surplus={sunny: 11.04}, sell={sunny: 0.2},
    )
    assert plan.planned == [sunny]
    assert plan.solar_hours == 1


def test_reasons_when_nothing_is_planned():
    no_cap = EvCharger(capacity_kwh=0.0)
    assert plan_ev(_shadow(), no_cap, NOW, HOUR, _prices(), 20.0).reason == REASON_NO_CAPACITY
    assert plan_ev(_shadow(), CHARGER, NOW, HOUR, _prices(), None).reason == REASON_NO_SOC
    assert plan_ev(_shadow(), CHARGER, NOW, HOUR, _prices(), 90.0).reason == REASON_TARGET
    assert plan_ev(_shadow(), CHARGER, NOW, HOUR, {}, 20.0).reason == REASON_NO_PRICES
    # Unknown prices are never planned.
    unknown = {s: None for s in _prices()}
    assert plan_ev(_shadow(), CHARGER, NOW, HOUR, unknown, 20.0).planned == []


def test_apply_ceiling():
    plan = EvPlan(EV_STATE_CHARGE, REASON_PLANNED, want_a=16)
    assert apply_ceiling(plan, None, CHARGER).allowed_a == 16
    assert apply_ceiling(plan, 10, CHARGER).allowed_a == 10
    assert plan.state == EV_STATE_CHARGE
    apply_ceiling(plan, 4, CHARGER)  # below the minimum: pause
    assert plan.allowed_a == 0
    assert plan.state == EV_STATE_PAUSED and plan.reason == REASON_FUSE
    idle = apply_ceiling(EvPlan(EV_STATE_IDLE, REASON_WAITING), 0, CHARGER)
    assert idle.state == EV_STATE_IDLE and idle.allowed_a == 0


def test_kwh_by_hour_without_a_need():
    start = HOUR
    plan = EvPlan(EV_STATE_IDLE, REASON_WAITING, planned=[start], power_kw=7.0)
    assert plan.kwh_by_hour() == {start: 7.0}
