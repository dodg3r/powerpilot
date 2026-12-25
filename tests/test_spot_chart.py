"""The price charts in spot price (v0.94.0): the spot price per hour and
quarter on the price sensor, a past day's spot price, the basis select and
the spot charts' own ceiling and green line, and the page's use of them."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from custom_components.powerpilot.price import (
    build_snapshot,
    price_settings,
    quarter_series,
    with_spot_prices,
)

from .panel_source import between, panel_text
from .test_sensor import _setup

PANEL = panel_text()
CARDS = (Path(__file__).parent.parent / "custom_components" / "powerpilot" / "frontend"
         / "powerpilot-cards.js").read_text(encoding="utf-8")
_DAY = datetime(2026, 12, 19, 0, tzinfo=timezone.utc)


def test_hours_and_earlier_carry_the_spot_price():
    spot = {_DAY + timedelta(hours=h): h / 10 + 0.123456 for h in range(24)}
    buy = {k: v * 1.25 + 0.8 for k, v in spot.items()}
    snap = build_snapshot(buy, _DAY + timedelta(hours=10), "SEK/kWh", "attributes", spot=spot)
    assert snap.hours[0]["spot"] == round(1.123456, 4)
    assert snap.earlier[0]["spot"] == round(0.123456, 4)
    assert all("spot" in h for h in snap.hours + snap.earlier)
    # Without spot prices nothing is added.
    plain = build_snapshot(buy, _DAY + timedelta(hours=10), "SEK/kWh", "attributes")
    assert all("spot" not in h for h in plain.hours + plain.earlier)


def test_quarter_series_carries_the_spot_price():
    now = _DAY + timedelta(hours=1)
    keys = [_DAY + timedelta(minutes=15 * i) for i in range(8)]
    buy = {k: 1.0 + i for i, k in enumerate(keys)}
    spot = {k: 0.1 * i for i, k in enumerate(keys)}
    series = quarter_series(buy, {}, now, spot)
    assert series["spot"][:3] == [0.0, 0.1, 0.2]
    assert len(series["spot"]) == len(series["buy"])
    assert "spot" not in quarter_series(buy, {}, now)


def test_past_day_spot_price_from_the_buy_price():
    s = price_settings({
        "price_vat": 25, "buy_markup": 0.125, "buy_grid_fee": 0.26,
        "buy_energy_tax": 0.45,
    })
    start = datetime(2026, 7, 1, 12, tzinfo=timezone.utc)
    buy = s.buy(0.5, start)
    hours = [{"start": start.isoformat(), "price": buy}, {"start": start.isoformat(), "price": None}]
    out = with_spot_prices(hours, s)
    assert out[0]["spot_price"] == 0.5 and buy > 1.3
    assert "spot_price" not in out[1]
    assert with_spot_prices(None, s) is None


async def test_price_basis_select_and_spot_numbers(hass):
    await _setup(hass, {"name": "PowerPilot"})
    basis = hass.states.get("select.powerpilot_price_chart_basis")
    assert basis.state == "buy" and basis.attributes["options"] == ["buy", "spot"]
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.powerpilot_price_chart_basis", "option": "spot"}, blocking=True,
    )
    assert hass.states.get("select.powerpilot_price_chart_basis").state == "spot"
    ceiling = hass.states.get("number.powerpilot_price_chart_spot_ceiling")
    assert float(ceiling.state) == 1.5
    assert ceiling.attributes["min"] == 0.25 and ceiling.attributes["step"] == 0.25
    line = hass.states.get("number.powerpilot_price_chart_spot_green_line")
    assert float(line.state) == 0 and line.attributes["step"] == 0.05


def test_page_shows_spot_in_every_price_chart():
    assert 'const PRICE_BASIS = "select.powerpilot_price_chart_basis";' in PANEL
    assert 'const SPOT_CEILING = "number.powerpilot_price_chart_spot_ceiling";' in PANEL
    assert 'const SPOT_GREEN_LINE = "number.powerpilot_price_chart_spot_green_line";' in PANEL
    assert "const SELECTS_OWN = [HOUSE_STYLE, HOUSE_PRICE_BASIS, RESOLUTION, PRICE_BASIS, STRATEGY, PROFILE, QUIET_START, QUIET_END];" in PANEL
    # The Overview's chart, the device plans, the quarters and a past day.
    assert "live.cols = this._asSpot(live.cols, price);" in PANEL
    assert "cols = this._asSpot(cols, priceState);" in PANEL
    assert "const series = this._quarterSeries(q);" in PANEL
    assert "price: spot ? h.spot_price : h.price" in PANEL
    # No sell price in the readout when the charts show spot.
    asspot = between(PANEL, "  _asSpot(cols, price) {", "  _lowMax(values) {")
    assert "sell: undefined" in asspot
    # The spot charts' own ceiling and green line.
    assert "this._hass.states[spot ? SPOT_CEILING : CEILING]" in PANEL
    assert "this._spotMode() ? SPOT_GREEN_LINE : GREEN_LINE" in PANEL
    # Settings → Price chart: the choice, EN and SV.
    card = between(PANEL, "  _ceilingCard(t) {", "  _debugCard(t) {")
    assert "data-select-entity=\"${PRICE_BASIS}\"" in card
    assert 'basis: { buy: "Buy price", spot: "Spot price" }' in PANEL
    assert 'basis: { buy: "Köppris", spot: "Spotpris" }' in PANEL


def test_cards_pick_their_own_price_basis():
    assert 'this._config.price_basis === "spot"' in CARDS
    assert 'data-key="price_basis"' in CARDS
    assert "const CHART_IDS = [CEILING, GREEN_LINE, PRICE_BASIS, SPOT_CEILING, SPOT_GREEN_LINE];" in CARDS
    assert CARDS.count("...CHART_IDS]") == 4
    assert 'basisSpot: "Spotpris (utan moms)"' in CARDS


def test_buy_spot_toggle_on_the_chart():
    """v0.94.1: Buy / Spot by the price chart; a card's tap is its own."""
    assert "const basisToggle = this._basisToggle(t);" in PANEL
    assert "${this._resolutionToggle(t, price)}${basisToggle}" in PANEL
    toggle = between(PANEL, "  _basisToggle(t) {", "  _priceTitle(t) {")
    assert "this._simple()" in toggle and "PRICE_BASIS" in toggle
    assert 'basisShort: { buy: "Köp", spot: "Spot" }' in PANEL
    assert "this._basis || super._priceBasis()" in CARDS
    assert "data-card-basis" in CARDS and "this._basis = node.dataset.cardBasis;" in CARDS


def test_price_card_two_days_with_the_cheapest_hours():
    """v0.94.2: today and tomorrow in one chart, the n cheapest of all the
    hours shown (past ones too) marked."""
    two = between(PANEL, "  _twoDayCard(t, price, n = 5) {", "  _priceTitle(t) {")
    assert "cols = this._asSpot(cols, price);" in two
    assert ".slice(0, n)" in two and 'kind: "low"' in two
    assert "this._planChart(t, cols, legend, null, { nowIdx })" in two
    assert 'low: "cheap"' in PANEL and 'c.past ? "past" : ""' in PANEL
    assert 'cheapestLegend: "Billigaste timmarna"' in PANEL
    assert "cheapestN" not in PANEL and "planLabel: label" not in two
    # v0.97.1: legend always shown (v0.98.0: every chart's), Buy / Spot in
    # the heading, not in Simple.
    assert 'class="np-legend xp"' not in PANEL
    assert '<div class="head-right">${toggle}' in two
    assert 'if (this._simple()) return "";' in CARDS
    assert "this._config.two_days === true" in CARDS
    assert 'data-key="cheapest_hours"' in CARDS


def test_spot_heading_shows_the_price_now_on_tomorrow():
    """v0.94.3: the heading's spot price comes from the sensor, not from
    the day shown (Tomorrow showed "–")."""
    card = between(PANEL, "  _priceCard(t, price, plan) {", "  /* ---------- history per day")
    assert "${this._nowPriceTag(price, unit, quarters)}" in card
    now = between(PANEL, "  _nowPrice(price, quarter = false) {", "  _nowPriceTag(")
    assert "if (this._spotMode()) return this._spotNow(price, quarter);" in now
    assert "  _spotNow(price, quarter = false) {" in PANEL


def test_two_day_card_starts_at_the_hour_now():
    """v0.94.4: the two-day chart starts at the hour now; the cheapest are
    still picked from every hour read since today 00."""
    two = between(PANEL, "  _twoDayCard(t, price, n = 5) {", "  _priceTitle(t) {")
    assert two.index(".slice(0, n)") < two.index("cols = cols.slice(first)")
