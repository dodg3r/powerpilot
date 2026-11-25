"""Electricity price with addition and VAT (read only).

The price sensor's prices (usually spot prices without VAT) are turned into
the total price per kWh: (price + addition) x (1 + VAT / 100). The math is
pure; reading the sensor is done by ``price_source``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


def total_price(price: float, addition: float, vat_percent: float) -> float:
    """Total price per kWh."""
    return (price + addition) * (1 + vat_percent / 100)


def total_prices(
    raw: dict[datetime, float], addition: float, vat_percent: float
) -> dict[datetime, float]:
    return {
        start: round(total_price(price, addition, vat_percent), 4)
        for start, price in raw.items()
    }


def price_level(price: float, prices: list[float]) -> str:
    """low / normal / high: the cheapest and dearest third of the known hours."""
    if len(prices) < 3:
        return "normal"
    ordered = sorted(prices)
    third = len(ordered) // 3
    if price <= ordered[third - 1]:
        return "low"
    if price >= ordered[-third]:
        return "high"
    return "normal"


@dataclass
class PriceSnapshot:
    """The hours the chart shows, from the current hour on."""

    current: float | None = None
    unit: str | None = None
    source: str = "not_mapped"
    hours: list[dict] = field(default_factory=list)  # {start, price, level}
    minimum: float | None = None
    maximum: float | None = None
    average: float | None = None


def build_snapshot(
    prices: dict[datetime, float],
    current_hour: datetime,
    unit: str | None,
    source: str,
) -> PriceSnapshot:
    """Hours from the current one to the last known price."""
    upcoming = sorted(
        (start, price) for start, price in prices.items() if start >= current_hour
    )
    values = [price for _, price in upcoming]
    snapshot = PriceSnapshot(unit=unit, source=source)
    snapshot.current = prices.get(current_hour)
    if values:
        snapshot.minimum = min(values)
        snapshot.maximum = max(values)
        snapshot.average = round(sum(values) / len(values), 4)
    snapshot.hours = [
        {
            "start": start.isoformat(),
            "price": price,
            "level": price_level(price, values),
        }
        for start, price in upcoming
    ]
    return snapshot
