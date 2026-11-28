"""Buy and sell prices from their parts (v0.40.0)."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from custom_components.powerpilot.price import (
    PeakWindow,
    PriceSettings,
    build_snapshot,
    buy_prices,
    peak_window,
    price_settings,
    sell_prices,
    swedish_holidays,
    total_price,
)

# Tibber + Ellevio, November 2026 (the maintainer's numbers).
CONFIG = {
    "price_vat": 25,
    "buy_markup": 0.125,
    "buy_grid_fee": 0.26,
    "buy_energy_tax": 0.45,
    "sell_grid_benefit_high": 0.063,
    "sell_grid_benefit_low": 0.051,
}
MON_NOON = datetime(2026, 11, 30, 12)   # Monday, high load
MON_NIGHT = datetime(2026, 11, 30, 23)  # Monday 23:00, low load
SAT_NOON = datetime(2026, 11, 28, 12)   # Saturday, low load
JUNE_NOON = datetime(2026, 6, 10, 12)   # Wednesday in June, low load


def test_buy_price_from_its_parts():
    s = price_settings(CONFIG)
    # 1.00 spot -> 1.25 with VAT + 0.125 + 0.26 + 0.45
    assert s.buy(1.0, MON_NOON) == pytest.approx(2.085)
    assert s.buy(0.0, SAT_NOON) == pytest.approx(0.835)


def test_sell_price_follows_the_high_load_window():
    s = price_settings(CONFIG)
    assert s.sell(1.0, MON_NOON) == pytest.approx(1.063)
    assert s.sell(1.0, MON_NIGHT) == pytest.approx(1.051)
    assert s.sell(1.0, SAT_NOON) == pytest.approx(1.051)
    assert s.sell(1.0, JUNE_NOON) == pytest.approx(1.051)


def test_ellevio_window_by_default():
    w = PeakWindow()
    assert w.is_peak(datetime(2026, 1, 13, 6))
    assert w.is_peak(datetime(2026, 1, 13, 21))
    assert not w.is_peak(datetime(2026, 1, 13, 22))
    assert not w.is_peak(datetime(2026, 1, 13, 5))
    assert not w.is_peak(datetime(2026, 4, 14, 12))   # April
    assert not w.is_peak(datetime(2026, 1, 17, 12))   # Saturday


def test_holidays_are_low_load_unless_turned_off():
    christmas_eve = datetime(2026, 12, 24, 12)  # Thursday
    assert not PeakWindow().is_peak(christmas_eve)
    assert PeakWindow(holidays_low=False).is_peak(christmas_eve)


def test_swedish_holidays():
    days = swedish_holidays(2026)
    assert date(2026, 4, 3) in days    # Good Friday
    assert date(2026, 4, 6) in days    # Easter Monday
    assert date(2026, 5, 14) in days   # Ascension Day
    assert date(2026, 6, 19) in days   # Midsummer Eve
    assert date(2026, 1, 6) in days
    assert date(2027, 3, 26) in swedish_holidays(2027)  # Good Friday 2027
    assert date(2026, 11, 30) not in days


def test_window_from_settings_and_past_midnight():
    w = peak_window(["1", "2"], ["sat", "sun"], "22:00", "06:00", False)
    assert w.months == {1, 2} and w.weekdays == {5, 6}
    assert w.is_peak(datetime(2026, 1, 3, 23))
    assert w.is_peak(datetime(2026, 1, 3, 2))
    assert not w.is_peak(datetime(2026, 1, 3, 12))
    # An end at midnight.
    w = peak_window(None, None, "06:00", "24:00")
    assert w.start == 6 and w.end == 0
    assert w.is_peak(datetime(2026, 1, 13, 23)) and not w.is_peak(datetime(2026, 1, 13, 5))


def test_time_based_grid_fee():
    s = price_settings({**CONFIG, "buy_grid_fee": 0.5, "buy_grid_fee_low": 0.2})
    assert s.buy(0.0, MON_NOON) == pytest.approx(0.125 + 0.5 + 0.45)
    assert s.buy(0.0, MON_NIGHT) == pytest.approx(0.125 + 0.2 + 0.45)
    # Empty low fee = the same every hour.
    assert price_settings(CONFIG).buy(0.0, MON_NIGHT) == pytest.approx(0.835)


def test_old_setup_keeps_its_price():
    """Before v0.40.0: (spot + addition) x (1 + VAT); sell = spot."""
    s = price_settings({"price_addition": 0.48, "price_vat": 25})
    for spot in (0.0, 0.73, 2.4):
        assert s.buy(spot, MON_NOON) == pytest.approx(total_price(spot, 0.48, 25))
        assert s.sell(spot, MON_NOON) == pytest.approx(spot)
    assert price_settings({}).buy(1.2, MON_NOON) == pytest.approx(1.2)


def test_spot_back_from_the_buy_price():
    s = price_settings(CONFIG)
    for when in (MON_NOON, MON_NIGHT):
        assert s.spot_from_buy(s.buy(0.8, when), when) == pytest.approx(0.8)
    assert s.spot_from_buy(None, MON_NOON) is None


def test_price_dicts_and_snapshot():
    s = price_settings(CONFIG)
    utc = datetime(2026, 11, 30, 11, tzinfo=timezone.utc)
    raw = {utc: 1.0}
    to_local = lambda d: d.replace(tzinfo=None) + (MON_NOON - utc.replace(tzinfo=None))  # noqa: E731
    buy = buy_prices(raw, s, to_local)
    sell = sell_prices(raw, s, to_local)
    assert buy[utc] == pytest.approx(2.085) and sell[utc] == pytest.approx(1.063)
    snap = build_snapshot(buy, utc, "SEK/kWh", "attributes", sell=sell, spot=raw)
    assert snap.current == buy[utc] and snap.sell_current == sell[utc]
    assert snap.spot_current == 1.0
    assert snap.hours[0]["sell"] == sell[utc]


def test_parts_for_the_sensor():
    parts = price_settings(CONFIG).parts(MON_NOON)
    assert parts["high_load"] is True and parts["grid_benefit"] == 0.063
    assert PriceSettings().parts(SAT_NOON)["high_load"] is False
