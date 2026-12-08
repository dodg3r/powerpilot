"""What a charging session saved against charging at once (v0.85.0)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.ev_saving import (
    EvSession,
    HourFacts,
    at_once,
    session_saving,
)

TZ = timezone.utc
PLUG = datetime(2026, 12, 8, 17, 30, tzinfo=TZ)


def h(hour, day=8):
    return datetime(2026, 12, day, hour, tzinfo=TZ) if hour < 24 else datetime(2026, 12, day + 1, hour - 24, tzinfo=TZ)


def facts(prices, solar=None, export=None):
    out = {}
    for hour, price in prices.items():
        out[h(hour)] = HourFacts(price, 0.5, (export or {}).get(hour, 0.0), (solar or {}).get(hour, 0.0))
    return out


def test_charging_at_once_fills_from_the_plug_in():
    plan = at_once(PLUG, 20.0, 11.0)
    assert plan == {h(17): 5.5, h(18): 11.0, h(19): 3.5}


def test_night_charging_saves_against_the_evening_peak():
    prices = {17: 3.0, 18: 3.0, 19: 3.0, 20: 2.0, 21: 1.5, 22: 1.0, 23: 1.0, 24: 0.5, 25: 0.5}
    charged = {h(24): 10.0, h(25): 10.0}
    out = session_saving(PLUG, charged, facts(prices), 11.0)
    assert out["kwh"] == 20.0
    assert out["cost"] == 10.0
    assert out["at_once"] == 60.0
    assert out["saving"] == 50.0


def test_solar_counts_on_both_sides():
    # Charged on the sun at noon instead of at once in the evening... the
    # other way: plugged in at noon, charging at once would have used the
    # sun; charging at night instead costs more.
    plug = h(12)
    prices = {12: 2.0, 13: 2.0, 24: 1.0}
    solar = {12: 6.0, 13: 6.0}
    export = {12: 5.0, 13: 5.0}
    out = session_saving(plug, {h(24): 10.0}, facts(prices, solar, export), 11.0)
    # At once: 10 kWh at 12:00, 5 from the sun at the sell price 0.5.
    assert out["at_once"] == 5 * 0.5 + 5 * 2.0
    assert out["cost"] == 10.0
    assert out["saving"] == 2.5


def test_a_missing_hour_or_a_tiny_session_is_not_costed():
    assert session_saving(PLUG, {h(18): 5.0}, facts({17: 1.0}), 11.0) is None
    assert session_saving(PLUG, {h(18): 0.1}, facts({17: 1.0, 18: 1.0}), 11.0) is None


def test_a_session_counts_power_per_hour_and_round_trips():
    session = EvSession()
    session.begin(PLUG)
    session.add(PLUG + timedelta(seconds=60), 11000, False)
    session.add(PLUG + timedelta(seconds=120), 11000, True)
    session.add(PLUG + timedelta(hours=2), 11000, True)    # a gap counts 120 s
    assert session.controlled
    assert round(sum(session.hours.values()), 3) == round(11 * 240 / 3600, 3)
    other = EvSession()
    other.load(session.dump())
    assert other.hours == session.hours and other.start == PLUG
    start, charged, controlled = session.end()
    assert start == PLUG and controlled and not session.active
    assert session.dump() is None
