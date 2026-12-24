"""The charge plan an EV charger's outcome is compared with (v0.125.0)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from custom_components.powerpilot.day_outcome import KIND_EV, DeviceHours, merge_devices, summarize
from custom_components.powerpilot.ev_basis import PlanBasis
from custom_components.powerpilot.ev_charge import EvCharger, EvSettings, plan_ev

TZ = timezone(timedelta(hours=1))
D = datetime(2026, 12, 24, tzinfo=TZ)      # a Thursday
PRICES = [.40, .30, .25, .24, .25, .35, .5, .7, .9, .8, .7, .6, .55, .5, .55, .8, 1.1, 1.25, 1.23, 1.0, .8, .6, .5, .45]
KNOWN = {D + timedelta(hours=h): PRICES[h % 24] for h in range(48)}
POWER = 11.04


def _at(hour: int) -> datetime:
    return D + timedelta(hours=hour)


def _settings(ready="10:00", target=80.0) -> EvSettings:
    s = EvSettings(mode="control")
    for day in ("thursday", "friday"):
        s.set(f"ready_{day}", True)
        s.set(f"time_{day}", ready)
        s.set(f"target_{day}", target)
    return s


def _round(basis, hour, soc=50.0, *, settings=None, plugged=True, car="Car", prices=None, guest=False):
    """One round at the start of ``hour``; what was planned for it."""
    settings = settings or _settings()
    now = _at(hour)
    plan = plan_ev(
        settings, EvCharger(3, 6, 16, 79.0), now + timedelta(seconds=5), now,
        KNOWN if prices is None else prices, soc, guest=guest, connected=plugged,
    )
    basis.update(
        plan, now, plugged=plugged, target=settings.target.get(plan.ready_day), car=car,
        level_known=soc is not None,
    )
    return basis.reading(now)


def _total(readings) -> float:
    return sum(r["plan_kwh"] or 0.0 for r in readings)


NEED = 0.3 * 79.0 / 0.9


def test_a_need_that_is_not_charged_counts_once():
    basis = PlanBasis()
    total = _total(_round(basis, h) for h in range(10))
    assert total == pytest.approx(NEED, abs=0.02)
    # The live plan alone moved it on and counted it every hour.
    live = 0.0
    for h in range(10):
        plan = plan_ev(_settings(), EvCharger(3, 6, 16, 79.0), _at(h), _at(h), KNOWN, 50.0, guest=False)
        live += plan.kwh_by_hour().get(_at(h), 0.0)
    assert live > 2 * NEED


def test_the_next_ready_time_is_a_new_need():
    basis = PlanBasis()
    assert _total(_round(basis, h) for h in range(34)) == pytest.approx(2 * NEED, abs=0.04)


def test_nothing_is_planned_without_a_car():
    basis = PlanBasis()
    assert _total(_round(basis, h, plugged=False) for h in range(10)) == 0
    # Plugged in later: the plan from then on.
    basis = PlanBasis()
    readings = [_round(basis, h, plugged=h >= 5) for h in range(10)]
    assert _total(readings[:5]) == 0
    assert _total(readings) == pytest.approx(NEED, abs=0.02)


def test_plugged_in_again():
    # Before the first planned hour: the plan as it is now.
    basis = PlanBasis()
    _round(basis, 0)
    assert not basis.started
    _round(basis, 1, plugged=False)
    assert _total(_round(basis, h, soc=65.0) for h in range(2, 10)) == pytest.approx(NEED / 2, abs=0.02)
    # Once a planned hour has begun, a short gap starts no new count.
    basis = PlanBasis()
    readings = [_round(basis, h, plugged=h != 5) for h in range(10)]
    assert _total(readings) <= NEED + 0.02


def test_a_new_target_or_car_makes_a_new_plan():
    for change in ({"settings": _settings(target=100.0)}, {"car": "Other"}):
        basis = PlanBasis()
        _round(basis, 0)
        before = dict(basis.hours)
        _round(basis, 0, **{"soc": 40.0, **change})
        assert basis.hours != before


def test_an_unknown_level_is_no_number_until_it_is_read():
    basis = PlanBasis()
    readings = [_round(basis, h, soc=None) for h in range(10)]
    assert _total(readings) == 0
    assert sum(1 for r in readings if r.get("plan_unknown")) == 5
    # Read before the first planned hour: a known need.
    basis = PlanBasis()
    _round(basis, 0, soc=None)
    readings = [_round(basis, h) for h in range(1, 10)]
    assert not any(r.get("plan_unknown") for r in readings)
    assert _total(readings) == pytest.approx(NEED, abs=0.02)
    # A level lost later does not take the known need away.
    basis = PlanBasis()
    readings = [_round(basis, h, soc=50.0 if h < 3 else None) for h in range(10)]
    assert _total(readings) == pytest.approx(NEED, abs=0.02)


def test_waits_for_the_prices():
    basis = PlanBasis()
    today = {h: p for h, p in KNOWN.items() if h < _at(24)}
    _round(basis, 12, prices=today)
    assert basis.key is None
    _round(basis, 13)
    assert basis.key is not None


def test_kept_over_a_restart():
    basis = PlanBasis()
    first = [_round(basis, h) for h in range(4)]
    again = PlanBasis()
    again.load(json.loads(json.dumps(basis.dump())))
    rest = [_round(again, h) for h in range(4, 10)]
    assert _total(first + rest) == pytest.approx(NEED, abs=0.02)
    for broken in (None, {}, {"deadline": "x"}, {"deadline": D.isoformat(), "hours": 5}):
        empty = PlanBasis()
        empty.load(broken)
        assert empty.dump() is None


def _ev(**kw) -> dict:
    return {"g": {"kind": KIND_EV, "kwh": 0.0, "plan_kwh": 0.0, **kw}}


def test_plugged_in_during_a_planned_hour():
    meter = DeviceHours()
    meter.add(D, D, _ev(power_w=0.0))
    meter.add(D + timedelta(minutes=4), D, _ev(power_w=0.0, plan_kwh=POWER))
    assert meter.finish()["g"]["plan_kwh"] == POWER
    meter = DeviceHours()
    meter.add(D, D, _ev(power_w=0.0, plan_kwh=None, plan_unknown=True))
    assert meter.finish()["g"]["plan_unknown"] is True
    meter.add(D + timedelta(minutes=1), D, _ev(power_w=0.0, plan_kwh=POWER))
    assert meter.finish()["g"]["plan_kwh"] == POWER and "plan_unknown" not in meter.finish()["g"]


def test_an_hour_in_two_parts():
    unknown = _ev(plan_kwh=None, plan_unknown=True)
    assert merge_devices(_ev(), _ev(plan_kwh=5.0))["g"]["plan_kwh"] == 5.0
    assert merge_devices(unknown, _ev())["g"].get("plan_unknown") is True
    assert merge_devices(_ev(plan_kwh=5.0), unknown)["g"].get("plan_unknown") is None
    assert merge_devices(unknown, _ev(plan_kwh=5.0))["g"]["plan_kwh"] == 5.0


def test_energy_not_charged_is_no_money():
    hours = {
        _at(1): {"price": 0.5, "devices": _ev(kwh=10.0, plan_kwh=10.0)},
        _at(2): {"price": 0.5, "devices": _ev(plan_kwh=10.0)},
    }
    assert summarize(hours)["reasons"] == [{"code": "ev_less", "slug": "g", "name": "g", "kwh": 10.0}]
    # What was charged, at a dearer hour than planned.
    hours[_at(1)]["price"] = 1.5
    hours[_at(1)]["devices"] = _ev(kwh=5.0)
    reasons = {r["code"]: r for r in summarize(hours)["reasons"]}
    assert reasons["ev_moved"]["money"] == -5.0
    assert "money" not in reasons["ev_less"]


def test_an_unknown_need_has_no_sum():
    out = summarize({
        _at(1): {"price": 1.0, "house_kwh": 6.0, "plan_load_kwh": 1.0,
                 "devices": _ev(kwh=5.0, plan_kwh=None, plan_unknown=True)},
        _at(2): {"price": 1.0, "devices": _ev(plan_kwh=3.0)},
    })
    device = out["devices"][0]
    assert device["plan_unknown"] is True and device["planned_kwh"] is None and device["kwh"] == 5.0
    assert out["reasons"] == []
    assert out["house"]["actual"] == 1.0      # the charger is still left out
