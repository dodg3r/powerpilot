"""Price levels, the chart's hours and when prices are read."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.price import (
    build_snapshot,
    keep_known_prices,
    price_level,
    price_settings,
)


def test_old_style_total_price():
    # 1Komma5 example: (1.85 + 0.48) x 1.25 = 2.9125 (a setup from before
    # v0.40.0 keeps that price).
    s = price_settings({"price_addition": 0.48, "price_vat": 25})
    assert round(s.buy(1.85, datetime(2026, 7, 1, 12)), 4) == 2.9125


def test_price_level():
    prices = [1, 2, 3, 4, 5, 6]
    assert price_level(1, prices) == "low"
    assert price_level(2, prices) == "low"
    assert price_level(3, prices) == "normal"
    assert price_level(6, prices) == "high"
    assert price_level(1, [1, 2]) == "normal"


def test_snapshot_starts_at_the_current_hour():
    start = datetime(2026, 11, 25, 0, tzinfo=timezone.utc)
    raw = {start + timedelta(hours=h): float(h) for h in range(24)}
    prices = {start: (price + 0.5) * 1.25 for start, price in raw.items()}
    snap = build_snapshot(prices, start + timedelta(hours=10), "SEK/kWh", "attributes")
    assert len(snap.hours) == 14
    assert snap.current == (10 + 0.5) * 1.25
    assert snap.minimum == snap.current
    assert snap.maximum == (23 + 0.5) * 1.25
    assert snap.hours[0]["level"] == "low"
    assert snap.hours[-1]["level"] == "high"
    assert snap.unit == "SEK/kWh"


def test_snapshot_without_prices():
    snap = build_snapshot({}, datetime(2026, 11, 25, tzinfo=timezone.utc), None, "not_mapped")
    assert snap.hours == []
    assert snap.current is None


def test_keep_known_prices():
    now = datetime(2026, 11, 26, 20, tzinfo=timezone.utc)
    yesterday = now - timedelta(days=1)
    old = {yesterday: 9.0, now - timedelta(hours=2): 1.0, now: 2.0, now + timedelta(hours=5): 3.0}
    # New prices always win; today's earlier known prices stay with them
    # (a source that lists only from now on, v0.95.0), yesterday's do not.
    assert keep_known_prices(old, {now: 5.0}, now) == (
        {now - timedelta(hours=2): 1.0, now: 5.0, now + timedelta(hours=5): 3.0}, False
    )
    later = now + timedelta(hours=1)
    assert keep_known_prices(old, {now - timedelta(hours=3): 4.0, later: 6.0}, now) == (
        {now - timedelta(hours=3): 4.0, later: 6.0, now + timedelta(hours=5): 3.0}, False
    )
    # Only today after a restart: tomorrow's known prices stay, until the
    # source has tomorrow itself (v0.118.0).
    tomorrow = now + timedelta(hours=6)
    known = {now: 2.0, tomorrow: 7.0, tomorrow + timedelta(hours=1): 8.0}
    assert keep_known_prices(known, {now: 5.0}, now)[0] == {
        now: 5.0, tomorrow: 7.0, tomorrow + timedelta(hours=1): 8.0,
    }
    assert keep_known_prices(known, {now: 5.0, tomorrow: 6.0}, now)[0] == {now: 5.0, tomorrow: 6.0}
    # An empty read keeps today and later, not yesterday.
    kept, was_kept = keep_known_prices(old, {}, now)
    assert was_kept is True
    assert kept == {now - timedelta(hours=2): 1.0, now: 2.0, now + timedelta(hours=5): 3.0}
    # Nothing known: nothing kept.
    assert keep_known_prices({yesterday: 9.0}, {}, now) == ({}, False)


def test_prices_complete():
    morning = datetime(2026, 11, 26, 9, 20, tzinfo=timezone.utc)
    hour = morning.replace(minute=0)
    assert not prices_complete({}, morning)
    assert prices_complete({hour: 1.0}, morning)
    evening = {hour.replace(hour=20): 1.0}
    now = morning.replace(hour=20)
    assert not prices_complete(evening, now)
    assert prices_complete({**evening, hour + timedelta(days=1): 1.0}, now)


# ---------- When the core Nord Pool service is asked (v0.55.0) ----------

from datetime import timezone as _tz

from custom_components.powerpilot.price import PriceCache, price_read_due, prices_complete

_TZ = _tz(timedelta(hours=1))


def _day(d, hours=range(24)):
    start = datetime(2026, 11, d, tzinfo=_TZ)
    return {start + timedelta(hours=h): 1.0 for h in hours}


def test_read_due_without_a_read_or_a_price_now():
    now = datetime(2026, 11, 30, 10, 5, tzinfo=_TZ)
    assert price_read_due(None, _day(30), now, 600)
    assert price_read_due(now - timedelta(minutes=1), _day(30, range(0, 9)), now, 600)


def test_not_due_in_the_morning_with_today_known():
    now = datetime(2026, 11, 30, 10, 5, tzinfo=_TZ)
    assert not price_read_due(now - timedelta(hours=3), _day(30), now, 600)


def test_due_on_a_new_day():
    now = datetime(2026, 12, 1, 0, 2, tzinfo=_TZ)
    prices = {**_day(30), **{datetime(2026, 12, 1, tzinfo=_TZ) + timedelta(hours=h): 1.0 for h in range(24)}}
    assert price_read_due(datetime(2026, 11, 30, 23, 50, tzinfo=_TZ), prices, now, 600)


def test_tomorrow_asked_from_12_45_at_most_every_retry():
    prices = _day(30)
    early = datetime(2026, 11, 30, 12, 40, tzinfo=_TZ)
    assert not price_read_due(early - timedelta(hours=2), prices, early, 600)
    now = datetime(2026, 11, 30, 12, 50, tzinfo=_TZ)
    assert price_read_due(now - timedelta(hours=2), prices, now, 600)
    assert not price_read_due(now - timedelta(minutes=5), prices, now, 600)
    assert price_read_due(now - timedelta(minutes=10), prices, now, 600)


def test_not_due_once_tomorrow_is_known():
    now = datetime(2026, 11, 30, 15, 0, tzinfo=_TZ)
    prices = {**_day(30), **{datetime(2026, 12, 1, tzinfo=_TZ) + timedelta(hours=h): 1.0 for h in range(24)}}
    assert not price_read_due(now - timedelta(hours=2), prices, now, 600)


def test_price_cache_works_out_once_per_read():
    settings = price_settings({})
    cache = PriceCache()
    spot = _day(30, range(2))
    buy, sell = cache.get(1, settings, spot)
    assert set(buy) == set(spot) and set(sell) == set(spot)
    again, _ = cache.get(1, settings, {})
    assert again is buy
    newer, _ = cache.get(2, settings, {})
    assert newer == {}


# ---------- The hours before the current one (v0.54.0) ----------

from custom_components.powerpilot.price import earlier_hours

_DAY_START = datetime(2026, 11, 30, 0, tzinfo=timezone.utc)


def test_earlier_hours_from_midnight_to_the_current_hour():
    prices = {_DAY_START + timedelta(hours=h): float(h) for h in range(48)}
    sell = {_DAY_START + timedelta(hours=h): h / 2 for h in range(48)}
    snap = build_snapshot(prices, _DAY_START + timedelta(hours=16), "SEK/kWh", "attributes", sell=sell)
    assert [h["price"] for h in snap.earlier] == [float(h) for h in range(16)]
    assert snap.earlier[0]["start"] == _DAY_START.isoformat()
    assert snap.earlier[3]["sell"] == 1.5
    # The upcoming hours are unchanged.
    assert snap.hours[0]["price"] == 16.0
    assert len(snap.hours) == 32


def test_earlier_hours_keep_at_most_a_day():
    prices = {_DAY_START + timedelta(hours=h): 1.0 for h in range(-30, 10)}
    out = earlier_hours(prices, _DAY_START + timedelta(hours=5))
    assert len(out) == 24
    assert out[0]["start"] == (_DAY_START - timedelta(hours=19)).isoformat()
    assert "sell" not in out[0]


def test_no_earlier_hours_without_prices():
    assert build_snapshot({}, _DAY_START, None, "not_mapped").earlier == []


def test_manifest_version_matches_const():
    import json
    from pathlib import Path

    from custom_components.powerpilot.const import VERSION

    manifest = json.loads(
        (Path(__file__).parent.parent / "custom_components/powerpilot/manifest.json").read_text()
    )
    assert manifest["version"] == VERSION


def test_price_now_level_against_the_whole_day():
    """v0.84.0: the price now is judged against the calendar day 00-24,
    not the hours ahead (cheap night hours already past still count)."""
    from custom_components.powerpilot.price import day_level

    tz = timezone(timedelta(hours=1))
    day = datetime(2026, 12, 8, tzinfo=tz)
    # Night 1.10, day around 3, evening 2.7; tomorrow unknown.
    values = [1.1] * 6 + [3.0, 3.5, 3.9, 3.13, 3.3, 3.5, 3.6, 3.8, 3.9, 3.98, 3.7, 3.6, 3.5, 3.4, 3.2, 3.1, 2.7, 2.7]
    prices = {day + timedelta(hours=h): v for h, v in enumerate(values)}
    at = day + timedelta(hours=9)
    snap = build_snapshot(prices, at, "SEK/kWh", "attributes")
    # Among the hours ahead 3.13 is in the cheapest third...
    assert snap.hours[0]["level"] == "low"
    # ...but not among the whole day's hours.
    assert snap.level == "normal"
    assert day_level(prices, day + timedelta(hours=2)) == "low"
    assert day_level(prices, day + timedelta(hours=16)) == "high"
    # Tomorrow's prices do not count for today.
    more = {**prices, **{day + timedelta(days=1, hours=h): 0.1 for h in range(24)}}
    assert day_level(more, at) == "normal"
    assert day_level(prices, day + timedelta(days=2)) is None


def test_quarter_now_level_against_the_day_quarters():
    from custom_components.powerpilot.price import PriceSnapshot, add_quarters

    tz = timezone(timedelta(hours=1))
    day = datetime(2026, 12, 8, tzinfo=tz)
    buy = {day + timedelta(minutes=15 * i): (1.0 if i < 24 else 3.0 if i < 72 else 2.0) for i in range(96)}
    snap = add_quarters(PriceSnapshot(), buy, {}, day + timedelta(hours=9, minutes=20))
    assert snap.quarter_current == 3.0
    assert snap.quarter_level == "high"
    snap = add_quarters(PriceSnapshot(), buy, {}, day + timedelta(hours=1, minutes=5))
    assert snap.quarter_level == "low"


# ---------- Known prices over a restart (v0.110.0) ----------

def test_known_prices_round_trip():
    import json

    from custom_components.powerpilot.price import dump_known_prices, load_known_prices

    now = datetime(2026, 12, 22, 10, tzinfo=timezone.utc)
    hours = {now - timedelta(days=1): 9.0, now: 1.5, now + timedelta(days=1): -0.2}
    quarters = {now + timedelta(minutes=15): 1.6}
    data = json.loads(json.dumps(dump_known_prices("sensor.p", hours, quarters, now.date())))

    def at(epoch):
        return datetime.fromtimestamp(epoch, timezone.utc)

    # Yesterday's are not kept.
    kept = {now: 1.5, now + timedelta(days=1): -0.2}
    assert load_known_prices(data, "sensor.p", now.date(), at) == (kept, quarters)
    # The next day only that day's; another sensor or broken data gives none.
    tomorrow = now.date() + timedelta(days=1)
    assert load_known_prices(data, "sensor.p", tomorrow, at) == (
        {now + timedelta(days=1): -0.2}, {}
    )
    assert load_known_prices(data, "sensor.other", now.date(), at) == ({}, {})
    assert load_known_prices(None, "sensor.p", now.date(), at) == ({}, {})
    broken = {"entity": "sensor.p", "hours": [None, [1], ["x", 2], [0, None]], "quarters": 5}
    assert load_known_prices(broken, "sensor.p", now.date(), at) == ({}, {})
    assert dump_known_prices("sensor.p", {}, {}, now.date()) is None
