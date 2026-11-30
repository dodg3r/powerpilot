"""v0.54.0: the price sensor carries the hours before the current one, so
the price chart can show today from midnight."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.price import build_snapshot, earlier_hours


START = datetime(2026, 11, 30, 0, tzinfo=timezone.utc)


def test_earlier_hours_from_midnight_to_the_current_hour():
    prices = {START + timedelta(hours=h): float(h) for h in range(48)}
    sell = {START + timedelta(hours=h): h / 2 for h in range(48)}
    snap = build_snapshot(prices, START + timedelta(hours=16), "SEK/kWh", "attributes", sell=sell)
    assert [h["price"] for h in snap.earlier] == [float(h) for h in range(16)]
    assert snap.earlier[0]["start"] == START.isoformat()
    assert snap.earlier[3]["sell"] == 1.5
    # The upcoming hours are unchanged.
    assert snap.hours[0]["price"] == 16.0
    assert len(snap.hours) == 32


def test_earlier_hours_keep_at_most_a_day():
    prices = {START + timedelta(hours=h): 1.0 for h in range(-30, 10)}
    out = earlier_hours(prices, START + timedelta(hours=5))
    assert len(out) == 24
    assert out[0]["start"] == (START - timedelta(hours=19)).isoformat()
    assert "sell" not in out[0]


def test_no_earlier_hours_without_prices():
    assert build_snapshot({}, START, None, "not_mapped").earlier == []


def test_version():
    import json
    from pathlib import Path

    from custom_components.powerpilot.const import VERSION

    manifest = json.loads(
        (Path(__file__).parent.parent / "custom_components/powerpilot/manifest.json").read_text()
    )
    assert manifest["version"] == VERSION == "0.54.0"
