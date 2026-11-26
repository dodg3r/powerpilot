"""Total price and the chart's hours."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.price import (
    build_snapshot,
    keep_known_prices,
    price_level,
    total_price,
    total_prices,
)


def test_total_price():
    # 1Komma5 example: (1.85 + 0.48) x 1.25 = 2.9125
    assert round(total_price(1.85, 0.48, 25), 4) == 2.9125
    assert total_price(1.0, 0, 0) == 1.0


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
    prices = total_prices(raw, 0.5, 25)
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
    # New prices always win.
    assert keep_known_prices(old, {now: 5.0}, now) == ({now: 5.0}, False)
    # An empty read keeps today and later, not yesterday.
    kept, was_kept = keep_known_prices(old, {}, now)
    assert was_kept is True
    assert kept == {now - timedelta(hours=2): 1.0, now: 2.0, now + timedelta(hours=5): 3.0}
    # Nothing known: nothing kept.
    assert keep_known_prices({yesterday: 9.0}, {}, now) == ({}, False)
