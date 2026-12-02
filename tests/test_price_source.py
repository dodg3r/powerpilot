"""Reading the price sensor (``price_source.py``, v0.55.0 tests) and how
often the hub asks the core Nord Pool service."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import CONF_HP_RUNNING, CONF_PRICE_SENSOR, DOMAIN
from custom_components.powerpilot.price_source import (
    PRICE_SOURCE_ATTRIBUTES,
    PRICE_SOURCE_MISSING,
    PRICE_SOURCE_NORDPOOL,
    PRICE_SOURCE_NOT_MAPPED,
    PRICE_SOURCE_UNSUPPORTED,
    aggregate_hourly,
    async_read_prices,
    has_attribute_prices,
    parse_core_nordpool_response,
    parse_price_entries,
    parse_price_list,
    prices_from_attributes,
)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time()).replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)


def test_entries_with_any_known_keys():
    start = _midnight(date(2026, 11, 30))
    points = parse_price_entries([
        {"start": start.isoformat(), "value": 1.5},
        {"hour": (start + timedelta(hours=1)).isoformat(), "price": "2.0"},
        {"start": "not a time", "value": 1.0},
        {"start": start.isoformat(), "value": None},
        "junk",
    ])
    assert points == [(start, 1.5), (start + timedelta(hours=1), 2.0)]
    assert parse_price_entries(None) == []


def test_naive_times_are_local():
    points = parse_price_entries([{"start": "2026-11-30T05:00:00", "value": 1}])
    assert points[0][0].tzinfo is not None
    assert points[0][0].hour == 5


def test_plain_lists_hourly_and_quarter_hourly():
    start = _midnight(date(2026, 11, 30))
    hourly = parse_price_list([1.0] * 24, start)
    assert len(hourly) == 24 and hourly[1][0] == start + timedelta(hours=1)
    quarters = parse_price_list(list(range(96)), start)
    assert quarters[1][0] == start + timedelta(minutes=15)
    assert parse_price_list([1.0] * 10, start) == []
    assert parse_price_list("x", start) == []


def test_quarters_are_averaged_per_hour():
    start = _midnight(date(2026, 11, 30))
    points = [(start + timedelta(minutes=15 * i), float(i)) for i in range(8)]
    hourly = aggregate_hourly(points)
    assert hourly == {start: 1.5, start + timedelta(hours=1): 5.5}


def test_attributes_today_and_tomorrow():
    today = date(2026, 11, 30)
    raw = [{"start": (_midnight(today) + timedelta(hours=h)).isoformat(), "value": h} for h in range(24)]
    prices = prices_from_attributes({"raw_today": raw, "tomorrow": [2.0] * 24}, today)
    assert len(prices) == 48
    assert prices[_midnight(today + timedelta(days=1))] == 2.0
    # Nord Pool (HACS) says when tomorrow is not valid yet.
    prices = prices_from_attributes(
        {"raw_today": raw, "raw_tomorrow": raw, "tomorrow_valid": False}, today
    )
    assert len(prices) == 24
    assert has_attribute_prices({"today": []})
    assert not has_attribute_prices({"unit_of_measurement": "SEK/kWh"})


def test_core_nordpool_response_per_mwh():
    start = _midnight(date(2026, 11, 30))
    response = {
        "SE3": [{"start": start.isoformat(), "price": 1000.0}],
        "SE4": [{"start": start.isoformat(), "price": 2000.0}],
    }
    assert parse_core_nordpool_response(response, "sensor.nord_pool_se4_current_price") == [(start, 2.0)]
    assert parse_core_nordpool_response(response) == [(start, 1.0)]
    assert parse_core_nordpool_response({}) == []
    assert parse_core_nordpool_response({"x": 1}) == []


async def test_read_prices_says_where_from(hass):
    assert await async_read_prices(hass, None) == ({}, PRICE_SOURCE_NOT_MAPPED)
    assert await async_read_prices(hass, "sensor.gone") == ({}, PRICE_SOURCE_MISSING)
    hass.states.async_set("sensor.flat", "1.0")
    assert await async_read_prices(hass, "sensor.flat") == ({}, PRICE_SOURCE_UNSUPPORTED)
    hass.states.async_set("sensor.list", "1.0", {"today": [1.0] * 24})
    prices, source = await async_read_prices(hass, "sensor.list")
    assert source == PRICE_SOURCE_ATTRIBUTES and len(prices) == 24


async def test_core_nordpool_is_not_asked_on_every_change(hass, monkeypatch):
    """The core Nord Pool service is asked at start, then only when
    something is missing (v0.55.0); a sensor change does not ask again."""
    calls = []
    start = dt_util.now().replace(minute=0, second=0, microsecond=0)
    today = start.replace(hour=0)
    known = {today + timedelta(hours=h): 1.0 for h in range(48)}

    async def fake_read(hass_, entity_id):
        calls.append(entity_id)
        return dict(known), {}, PRICE_SOURCE_NORDPOOL

    monkeypatch.setattr("custom_components.powerpilot.hub.async_read_price_points", fake_read)
    hass.states.async_set("sensor.nord_pool", "1.0")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.nord_pool", CONF_HP_RUNNING: None,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert hass.states.get("sensor.powerpilot_price").state not in ("unknown", "unavailable")

    for value in ("1.1", "1.2", "1.3"):
        hass.states.async_set("sensor.nord_pool", value)
        await hass.async_block_till_done()
    assert len(calls) == 1
