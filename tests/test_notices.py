"""Notifications to the mobile app (pure, v0.22.0)."""
from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.powerpilot.notices import (
    EVENT_CHARGING,
    EVENT_HARD_TRIP,
    EVENT_PLUG_IN,
    EVENT_PRICES_MISSING,
    EVENT_TARGET_REACHED,
    EVENT_TARGET_RISK,
    ChargerView,
    HouseView,
    Notifier,
)

NOW = datetime(2026, 11, 27, 12, 0)
READY = datetime(2026, 11, 28, 7, 0)


def _view(mono, now=NOW, **charger):
    base = dict(slug="garage", name="Garage", charging=False, car="Volvo", target=80, deadline=READY)
    base.update(charger)
    return HouseView(now=now, mono=mono, chargers=[ChargerView(**base)])


def test_charging_needs_a_minute_and_not_at_start():
    n = Notifier("en")
    assert n.check(_view(0, charging=True, power_w=7400)) == []      # found at start
    assert n.check(_view(10, charging=False)) == []
    assert n.check(_view(40, charging=True)) == []                   # a short dip is forgotten
    assert n.check(_view(50, charging=False)) == []
    out = n.check(_view(115, charging=False, charged_today_kwh=12.3))
    assert [x.event for x in out] == [EVENT_CHARGING]
    assert out[0].title == "Garage: charging stopped" and "12.3 kWh" in out[0].message
    # Started again soon after: held back by the 10 min gap.
    n.check(_view(200, charging=True, power_w=3600))
    assert n.check(_view(270, charging=True, power_w=3600)) == []
    n.check(_view(800, charging=False))
    assert n.check(_view(870, charging=False))[0].event == EVENT_CHARGING


def test_swedish_texts():
    n = Notifier("sv")
    n.check(_view(0))
    n.check(_view(10, charging=True, power_w=7400))
    out = n.check(_view(80, charging=True, power_w=7400))
    assert out[0].title == "Garage: laddar" and "7.4 kW" in out[0].message


def test_target_reached_once_and_not_at_start():
    n = Notifier("en")
    assert n.check(_view(0, reached=True)) == []                     # already reached at start
    assert n.check(_view(10, reached=True)) == []
    later = READY + timedelta(days=1)
    n.check(_view(20, deadline=later))
    out = n.check(_view(30, deadline=later, reached=True))
    assert [x.event for x in out] == [EVENT_TARGET_REACHED]
    assert n.check(_view(40, deadline=later, reached=True)) == []


def test_target_risk_once_per_ready_time():
    n = Notifier("en")
    out = n.check(_view(0, needed_kwh=30, planned_kwh=22))
    assert [x.event for x in out] == [EVENT_TARGET_RISK] and "8.0 kWh" in out[0].message
    assert n.check(_view(10, needed_kwh=30, planned_kwh=20)) == []
    assert n.check(_view(20, deadline=READY + timedelta(days=1), needed_kwh=30, planned_kwh=29.5)) == []


def test_plug_in_from_20():
    n = Notifier("en")
    args = dict(needed_kwh=12, planned_kwh=12, connected=False, has_status=True)
    assert n.check(_view(0, **args)) == []
    evening = NOW.replace(hour=20, minute=5)
    out = n.check(_view(10, now=evening, **args))
    assert [x.event for x in out] == [EVENT_PLUG_IN]
    assert n.check(_view(20, now=evening, **args)) == []
    # Without a status sensor nothing is known about the plug.
    n2 = Notifier("en")
    assert n2.check(_view(0, now=evening, needed_kwh=12, planned_kwh=12, connected=False)) == []


def test_hard_trip_and_prices():
    n = Notifier("en")
    view = HouseView(now=NOW.replace(hour=16), mono=0, hard_trip=True, hard_limit_a=30,
                     has_price_sensor=True, tomorrow_prices=False)
    out = n.check(view)
    assert {x.event for x in out} == {EVENT_HARD_TRIP, EVENT_PRICES_MISSING}
    assert "30 A" in [x for x in out if x.event == EVENT_HARD_TRIP][0].message
    view.mono = 10
    assert n.check(view) == []
    morning = HouseView(now=NOW.replace(hour=9), mono=20, has_price_sensor=True, tomorrow_prices=False)
    assert n.check(morning) == []
