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
    async_read_price_points,
    has_attribute_prices,
    parse_core_nordpool_response,
    parse_price_entries,
    parse_price_list,
    points_from_attributes,
)


def prices_from_attributes(attributes, today):
    return aggregate_hourly(points_from_attributes(attributes, today))


async def async_read_prices(hass, entity_id):
    hourly, _quarters, source = await async_read_price_points(hass, entity_id)
    return hourly, source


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


# ---------- A ``forecast`` list from now on (1KOMMA5°, v0.95.0) ----------

from custom_components.powerpilot.price_source import (  # noqa: E402
    points_from_attributes,
    quarter_prices,
)


def _onekomma5(start_utc: datetime, count: int) -> list[dict]:
    slot = timedelta(minutes=15)
    return [
        {
            "start": (start_utc + slot * i).isoformat(),
            "end": (start_utc + slot * (i + 1)).isoformat(),
            "price": 2.0 + i / 100,
        }
        for i in range(count)
    ]


def test_forecast_attribute_is_read():
    today = dt_util.now().date()
    first = dt_util.as_utc(_midnight(today) + timedelta(hours=19))
    attributes = {
        "forecast": _onekomma5(first, 8),
        "cheapest_future_hour": first.isoformat(),
        "cheapest_future_price": 2.0,
    }
    assert has_attribute_prices(attributes)
    points = points_from_attributes(attributes, today)
    assert len(points) == 8
    hourly = aggregate_hourly(points)
    local19 = _midnight(today) + timedelta(hours=19)
    assert hourly[local19] == 2.015
    assert len(quarter_prices(points)) == 8


def test_forecast_keeps_only_today_and_tomorrow():
    today = dt_util.now().date()
    first = dt_util.as_utc(_midnight(today) + timedelta(hours=20))
    points = points_from_attributes({"forecast": _onekomma5(first, 30 * 4)}, today)
    last_day = today + timedelta(days=1)
    assert points
    assert all(today <= dt_util.as_local(start).date() <= last_day for start, _ in points)
    assert len(points) == (28 * 4)


def test_weather_style_forecast_is_no_price_list():
    weather = {"forecast": [{"datetime": "2026-12-19T18:00:00+00:00", "temperature": 1.0}]}
    assert not has_attribute_prices(weather)
    assert not has_attribute_prices({"forecast": []})
    # Nord Pool's own lists win over a forecast.
    today = date(2026, 11, 30)
    both = {"today": [1.0] * 24, "forecast": _onekomma5(dt_util.utcnow(), 4)}
    assert len(points_from_attributes(both, today)) == 24


async def test_hub_keeps_todays_past_quarters_from_a_forecast(hass):
    """A forecast from now on drops the past quarters at each read; the hub
    keeps them and the hour's price stays the mean of all its quarters."""
    midnight = _midnight(dt_util.now().date())
    first = dt_util.as_utc(midnight)
    hass.states.async_set("sensor.onekomma5", "2.0", {"forecast": _onekomma5(first, 8)})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.onekomma5", CONF_HP_RUNNING: None,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert len(hub._raw_quarters) == 8
    assert hub._raw_prices[midnight] == 2.015

    # Half an hour later the first two quarters are gone from the sensor.
    later = _onekomma5(first, 8)[2:]
    hass.states.async_set("sensor.onekomma5", "2.02", {"forecast": later})
    await hub.async_refresh_prices(force=True)
    assert len(hub._raw_quarters) == 8
    assert hub._raw_quarters[midnight] == 2.0
    assert hub._raw_prices[midnight] == 2.015
    assert hub._raw_prices[midnight + timedelta(hours=1)] == 2.055


async def test_todays_past_prices_survive_a_restart(hass, hass_storage, monkeypatch):
    """v0.110.0: a source that lists only from now on has lost the past
    quarters after a restart; they come from the history file."""
    # Two hours are all this source has, whatever the time is now.
    monkeypatch.setattr("custom_components.powerpilot.hub.prices_complete", lambda *_: True)
    midnight = _midnight(dt_util.now().date())
    slots = _onekomma5(dt_util.as_utc(midnight), 8)
    hass.states.async_set("sensor.onekomma5", "2.0", {"forecast": slots})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.onekomma5", CONF_HP_RUNNING: None,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # The sensor is not ready at start: the known prices show, and the quick
    # re-reads run until it answers.
    hass.states.async_remove("sensor.onekomma5")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert len(hub._raw_quarters) == 8
    assert hub._retry_unsubs

    prices = hass.states.get("sensor.powerpilot_price").attributes
    assert len(prices["quarters"]["buy"]) == 8

    # Then it lists from 00:30 on, the last slot with a new price.
    later = [dict(s) for s in slots[2:]]
    later[-1]["price"] = 5.0
    hass.states.async_set("sensor.onekomma5", "2.02", {"forecast": later})
    await hub.async_refresh_prices(force=True)
    hub.refresh()
    assert not hub._retry_unsubs
    quarters = hass.states.get("sensor.powerpilot_price").attributes["quarters"]["buy"]
    assert quarters[:3] == [2.0, 2.01, 2.02]
    assert quarters[7] == 5.0
    assert hub._raw_prices[midnight] == 2.015


async def test_tomorrow_survives_a_restart_with_only_today_in_the_sensor(hass, hass_storage, monkeypatch):
    """v0.118.0: right after a restart the sensor first lists only today:
    tomorrow's saved prices stay, and without them the quick re-reads go on
    until tomorrow is there."""
    monkeypatch.setattr("custom_components.powerpilot.price.TOMORROW_FROM_MINUTE", 0)
    today = dt_util.now().date()
    tomorrow = today + timedelta(days=1)

    def slots(day, price):
        first = _midnight(day)
        return [
            {"start": (first + timedelta(hours=h)).isoformat(),
             "end": (first + timedelta(hours=h + 1)).isoformat(), "value": price}
            for h in range(24)
        ]

    def show(**days):
        hass.states.async_set("sensor.spot", "1.0", {
            "raw_today": slots(today, days["now"]),
            "raw_tomorrow": slots(tomorrow, days["next"]) if "next" in days else [],
        })

    show(now=1.0)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.spot", CONF_HP_RUNNING: None,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub._prices_read and hub._retry_unsubs
    show(now=1.0, next=2.0)
    await hub.async_refresh_prices(force=True)
    assert not hub._retry_unsubs
    assert hub._raw_prices[_midnight(tomorrow)] == 2.0

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    show(now=1.5)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub._raw_prices[_midnight(today)] == 1.5
    assert hub._raw_prices[_midnight(tomorrow)] == 2.0
    assert not hub._retry_unsubs
    # The sensor's own tomorrow wins once it is there.
    show(now=1.5, next=3.0)
    await hub.async_refresh_prices(force=True)
    assert hub._raw_prices[_midnight(tomorrow)] == 3.0


def test_onekomma5_full_price_back_to_spot():
    """(spot + grid_costs) x (1 + vat) back to spot with the sensor's own
    ``grid_costs`` and ``vat_rate``."""
    today = dt_util.now().date()
    first = dt_util.as_utc(_midnight(today) + timedelta(hours=19))
    spot, grid = 1.328, 0.36
    entry = {"start": first.isoformat(), "end": first.isoformat(), "price": (spot + grid) * 1.25}
    attrs = {"forecast": [entry], "spot_price": spot, "grid_costs": grid, "vat_rate": 0.25}
    assert points_from_attributes(attrs, today)[0][1] == spot
    # Percent instead of a fraction.
    attrs["vat_rate"] = 25
    assert points_from_attributes(attrs, today)[0][1] == spot
    # Without the parts the price is read as it is.
    assert points_from_attributes({"forecast": [entry]}, today)[0][1] == entry["price"]


async def test_start_does_not_wait_for_a_slow_price_source(hass, hass_storage, monkeypatch):
    """v0.110.0: saved prices that cover the hour now are used at once; the
    first read runs beside the setup, and an unload in the middle stops it."""
    import asyncio

    from custom_components.powerpilot import hub as hub_module

    midnight = _midnight(dt_util.now().date())
    slots = _onekomma5(dt_util.as_utc(midnight), 100)
    hass.states.async_set("sensor.onekomma5", "2.0", {"forecast": slots})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_PRICE_SENSOR: "sensor.onekomma5", CONF_HP_RUNNING: None,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    never = asyncio.Event()

    async def slow(_hass, _entity_id):
        await never.wait()

    monkeypatch.setattr(hub_module, "async_read_price_points", slow)
    assert await asyncio.wait_for(hass.config_entries.async_setup(entry.entry_id), 10)
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub.price_snapshot.current is not None
    task = hub._first_read
    assert not task.done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert task.cancelled()
    assert not hub._retry_unsubs
