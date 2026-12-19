"""Electricity price reader (from EV Smart Charger v2.20.0, MIT).

Reads hourly prices for today and tomorrow from a mapped price sensor.

Supported sources:
- Nord Pool (HACS) and similar sensors with ``raw_today`` / ``raw_tomorrow``
  attributes: lists of ``{start, end, value}`` (or ``hour`` / ``price``).
- Sensors with plain ``today`` / ``tomorrow`` attributes: lists of 24 (hourly)
  or 96 (15-minute) numbers starting at local midnight.
- Sensors with a ``forecast`` attribute: a list of ``{start, end, price}``
  from now on (1KOMMA5° Heartbeat, v0.95.0). Only today's and tomorrow's
  entries are used; the hub keeps today's past prices between reads. With
  ``grid_costs`` and ``vat_rate`` beside it (1KOMMA5°'s full price) the
  prices are turned back into spot prices (``forecast_to_spot``).
- The core Nord Pool integration: prices are fetched with the
  ``nordpool.get_prices_for_date`` service (currency per MWh, converted to
  currency per kWh).

15-minute prices are averaged into hourly prices; since v0.65.0 they are
also kept as they are (``quarter_prices``), for the price chart's 15-minute
view and the battery plan. A source with hourly prices only gives no
quarters and everything runs on hours. The parsing helpers are pure so they
can be tested without Home Assistant.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
from typing import Any, Iterable

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

_START_KEYS = ("start", "hour", "startsAt", "start_time", "time")
_VALUE_KEYS = ("value", "price", "total", "price_per_kwh")


def _to_datetime(value: Any) -> datetime | None:
    """Parse a datetime or an ISO string; naive values are local time."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = dt_util.parse_datetime(value)
        if parsed is None:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return parsed


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def hour_start(moment: datetime) -> datetime:
    """Return the start of the local hour containing ``moment``."""
    local = dt_util.as_local(moment)
    return local.replace(minute=0, second=0, microsecond=0)


def aggregate_hourly(points: Iterable[tuple[datetime, float]]) -> dict[datetime, float]:
    """Average price points (any resolution) into local hourly prices."""
    buckets: dict[datetime, list[float]] = {}
    for start, price in points:
        buckets.setdefault(hour_start(start), []).append(price)
    return {
        start: round(sum(values) / len(values), 5)
        for start, values in buckets.items()
        if values
    }


def quarter_start(moment: datetime) -> datetime:
    """Return the start of the local quarter hour containing ``moment``."""
    local = dt_util.as_local(moment)
    return local.replace(minute=local.minute - local.minute % 15, second=0, microsecond=0)


def quarter_prices(points: Iterable[tuple[datetime, float]]) -> dict[datetime, float]:
    """The price per local quarter hour (v0.65.0), only when the points are
    finer than an hour: two or more points in some hour. Hourly points give
    ``{}`` (an hourly price is not made into four equal quarters)."""
    points = list(points)
    per_hour: dict[datetime, int] = {}
    for start, _price in points:
        key = hour_start(start)
        per_hour[key] = per_hour.get(key, 0) + 1
    if not per_hour or max(per_hour.values()) < 2:
        return {}
    buckets: dict[datetime, list[float]] = {}
    for start, price in points:
        buckets.setdefault(quarter_start(start), []).append(price)
    return {
        start: round(sum(values) / len(values), 5)
        for start, values in buckets.items()
        if values
    }


def parse_price_entries(entries: Any, *, scale: float = 1.0) -> list[tuple[datetime, float]]:
    """Parse a list of price dicts into ``(start, price)`` points."""
    points: list[tuple[datetime, float]] = []
    if not isinstance(entries, (list, tuple)):
        return points
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        start = None
        for key in _START_KEYS:
            if key in entry:
                start = _to_datetime(entry[key])
                break
        price = None
        for key in _VALUE_KEYS:
            if key in entry:
                price = _to_float(entry[key])
                break
        if start is None or price is None:
            continue
        points.append((start, price * scale))
    return points


def parse_price_list(values: Any, day_start: datetime) -> list[tuple[datetime, float]]:
    """Parse a plain list of numbers starting at local midnight of a day."""
    if not isinstance(values, (list, tuple)) or not values:
        return []
    count = len(values)
    if count >= 92:  # 15-minute resolution (92-100 around DST changes)
        step = timedelta(minutes=15)
    elif count >= 23:
        step = timedelta(hours=1)
    else:
        return []
    points = []
    for index, value in enumerate(values):
        price = _to_float(value)
        if price is None:
            continue
        points.append((day_start + step * index, price))
    return points


def prices_from_attributes(
    attributes: dict[str, Any], today: date
) -> dict[datetime, float]:
    """Return hourly prices for today and tomorrow from sensor attributes."""
    return aggregate_hourly(points_from_attributes(attributes, today))


def points_from_attributes(
    attributes: dict[str, Any], today: date
) -> list[tuple[datetime, float]]:
    """The price points (any resolution) for today and tomorrow from sensor
    attributes."""
    points: list[tuple[datetime, float]] = []
    if not any(key in attributes for key in ("raw_today", "today")):
        return forecast_points(
            attributes.get("forecast"), today, to_spot=forecast_to_spot(attributes)
        )
    tomorrow_valid = attributes.get("tomorrow_valid")
    for raw_key, plain_key, day in (
        ("raw_today", "today", today),
        ("raw_tomorrow", "tomorrow", today + timedelta(days=1)),
    ):
        if raw_key == "raw_tomorrow" and tomorrow_valid is False:
            continue
        if raw_key in attributes:
            points.extend(parse_price_entries(attributes.get(raw_key)))
            continue
        day_start = datetime.combine(day, datetime.min.time()).replace(
            tzinfo=dt_util.DEFAULT_TIME_ZONE
        )
        points.extend(parse_price_list(attributes.get(plain_key), day_start))
    return points


def forecast_to_spot(attributes: dict[str, Any]):
    """How a 1KOMMA5° ``forecast`` price turns back into the spot price
    (v0.95.0), or None when the sensor does not say.

    1KOMMA5°'s price is ``(spot + grid_costs) x (1 + vat_rate)``: its own
    parts (energy tax, purchasing and so on, without VAT) and VAT. The
    sensor shows them for the price now as ``grid_costs`` and ``vat_rate``
    (a fraction, 0.25); they do not change through the day. PowerPilot
    works from the spot price like with Nord Pool, so the parts under
    Configure -> Prices apply as usual.
    """
    grid = _to_float(attributes.get("grid_costs"))
    vat = _to_float(attributes.get("vat_rate"))
    if grid is None or vat is None or vat < 0:
        return None
    if vat >= 1:  # given in percent
        vat /= 100
    return lambda price: round(price / (1 + vat) - grid, 6)


def forecast_points(
    entries: Any, today: date, to_spot=None
) -> list[tuple[datetime, float]]:
    """The price points of today and tomorrow (local days) from a
    ``forecast`` list of ``{start, end, price}`` (v0.95.0), as spot prices
    when ``to_spot`` is given (``forecast_to_spot``)."""
    last = today + timedelta(days=1)
    return [
        (start, to_spot(price) if to_spot else price)
        for start, price in parse_price_entries(entries)
        if today <= dt_util.as_local(start).date() <= last
    ]


def _is_price_forecast(value: Any) -> bool:
    """True for a list whose first entry has a start time and a price (a
    weather forecast has neither price key)."""
    if not isinstance(value, (list, tuple)) or not value:
        return False
    first = value[0]
    return (
        isinstance(first, dict)
        and any(key in first for key in _START_KEYS)
        and any(key in first for key in _VALUE_KEYS)
    )


def has_attribute_prices(attributes: dict[str, Any]) -> bool:
    """Return True when the sensor carries price lists in its attributes."""
    return any(key in attributes for key in ("raw_today", "today")) or (
        _is_price_forecast(attributes.get("forecast"))
    )


def parse_core_nordpool_response(
    response: Any, entity_id: str | None = None
) -> list[tuple[datetime, float]]:
    """Parse a core Nord Pool service response (currency per MWh)."""
    if not isinstance(response, dict) or not response:
        return []
    areas = [key for key, value in response.items() if isinstance(value, list)]
    if not areas:
        return []
    area = areas[0]
    if entity_id and len(areas) > 1:
        lowered = entity_id.lower()
        for candidate in areas:
            if candidate.lower() in lowered:
                area = candidate
                break
    return parse_price_entries(response[area], scale=0.001)


async def _async_core_nordpool_points(
    hass: HomeAssistant, entity_id: str, today: date
) -> list[tuple[datetime, float]]:
    """Fetch today's and tomorrow's prices from the core Nord Pool service."""
    if not hass.services.has_service("nordpool", "get_prices_for_date"):
        return []
    try:
        from homeassistant.helpers import entity_registry as er

        registry_entry = er.async_get(hass).async_get(entity_id)
    except Exception:  # noqa: BLE001 - registry lookup is best effort
        _LOGGER.debug("No registry entry for %s", entity_id, exc_info=True)
        registry_entry = None
    if registry_entry is None or not registry_entry.config_entry_id:
        return []

    points: list[tuple[datetime, float]] = []
    for day in (today, today + timedelta(days=1)):
        try:
            response = await hass.services.async_call(
                "nordpool",
                "get_prices_for_date",
                {
                    "config_entry": registry_entry.config_entry_id,
                    "date": day.isoformat(),
                },
                blocking=True,
                return_response=True,
            )
        except Exception as err:  # noqa: BLE001 - tomorrow is often not released yet
            _LOGGER.debug("Nord Pool prices for %s not available: %s", day, err)
            continue
        points.extend(parse_core_nordpool_response(response, entity_id))
    return points


PRICE_SOURCE_NOT_MAPPED = "not_mapped"
PRICE_SOURCE_MISSING = "sensor_missing"
PRICE_SOURCE_ATTRIBUTES = "attributes"
PRICE_SOURCE_NORDPOOL = "nordpool_service"
PRICE_SOURCE_UNSUPPORTED = "unsupported"


async def async_read_prices(
    hass: HomeAssistant, entity_id: str | None
) -> tuple[dict[datetime, float], str]:
    """Return hourly prices and where they came from (v2.21.1)."""
    hourly, _quarters, source = await async_read_price_points(hass, entity_id)
    return hourly, source


async def async_read_price_points(
    hass: HomeAssistant, entity_id: str | None
) -> tuple[dict[datetime, float], dict[datetime, float], str]:
    """Return hourly prices, quarter-hour prices (v0.65.0, ``{}`` when the
    source only has hours) and where they came from.

    The source tells the dashboard why there are no prices: no sensor
    mapped, the sensor does not exist, or it carries no price list that
    this reader understands.
    """
    if not entity_id:
        return {}, {}, PRICE_SOURCE_NOT_MAPPED
    state = hass.states.get(entity_id)
    today = dt_util.now().date()
    if state is not None and has_attribute_prices(state.attributes):
        points = points_from_attributes(dict(state.attributes), today)
        return aggregate_hourly(points), quarter_prices(points), PRICE_SOURCE_ATTRIBUTES
    points = await _async_core_nordpool_points(hass, entity_id, today)
    if points:
        return aggregate_hourly(points), quarter_prices(points), PRICE_SOURCE_NORDPOOL
    if state is None:
        return {}, {}, PRICE_SOURCE_MISSING
    return {}, {}, PRICE_SOURCE_UNSUPPORTED
