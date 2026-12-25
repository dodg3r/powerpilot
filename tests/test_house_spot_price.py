"""The spot price in the house picture's heading (v0.127.0): its own select,
the house card's option, and the spot price's colour."""
from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from custom_components.powerpilot.price import add_quarters, build_snapshot

from .panel_source import between, panel_text
from .test_sensor import _setup

PANEL = panel_text()
CARDS = (Path(__file__).parent.parent / "custom_components" / "powerpilot" / "frontend"
         / "powerpilot-cards.js").read_text(encoding="utf-8")
_DAY = datetime(2026, 12, 25, 0, tzinfo=timezone.utc)


def test_spot_level_is_judged_among_the_spot_prices():
    """A high-load grid fee can make a low spot hour a dear hour to buy."""
    spot = {_DAY + timedelta(hours=h): 1.0 + h / 100 for h in range(24)}
    buy = {k: v + (2.0 if k.hour < 6 else 0) for k, v in spot.items()}
    snap = build_snapshot(buy, _DAY + timedelta(hours=2), "SEK/kWh", "attributes", spot=spot)
    assert snap.level == "high" and snap.spot_level == "low"
    # The quarter now likewise; nothing without spot prices.
    now = _DAY + timedelta(hours=2, minutes=20)
    spot_q = {_DAY + timedelta(minutes=15 * i): 1.0 + i / 100 for i in range(96)}
    buy_q = {k: v + (2.0 if k.hour < 6 else 0) for k, v in spot_q.items()}
    add_quarters(snap, buy_q, None, now, spot_q)
    assert snap.quarter_level == "high" and snap.spot_quarter_level == "low"
    plain = add_quarters(build_snapshot(buy, _DAY, "SEK/kWh", "attributes"), buy_q, None, now)
    assert plain.spot_level is None and plain.spot_quarter_level is None


async def test_the_house_picture_has_its_own_select(hass):
    await _setup(hass, {"name": "PowerPilot"})
    own = "select.powerpilot_house_price_basis"
    state = hass.states.get(own)
    assert state.state == "buy" and state.attributes["options"] == ["buy", "spot"]
    await hass.services.async_call(
        "select", "select_option", {"entity_id": own, "option": "spot"}, blocking=True,
    )
    assert hass.states.get(own).state == "spot"
    assert hass.states.get("select.powerpilot_price_chart_basis").state == "buy"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_heading_shows_spot_alone_or_buy_and_sell():
    heading = between(PANEL, "  _isoPrice(t) {", "  _solarStrip(t, a) {")
    method = heading[:heading.index("\n  }\n") + 4]
    script = """
const PRICE = "p", HOUSE = "h";
class P { """ + method + """
  _housePriceBasis() { return this.basis; }
  _spotNow() { return this.spot; }
  _buyNow() { return 2.13; }
  _esc(x) { return x; }
  _num(v, d) { return v.toFixed(d); }
  _hasPrice(v) { return v !== null && v !== undefined; }
  _priceTone(p, q, spot) { return spot ? "p-cheap" : "p-dear"; }
}
const run = (basis, spot) => {
  const x = new P(); x.basis = basis; x.spot = spot;
  x._hass = { states: { p: { attributes: { unit_of_measurement: "SEK/kWh" } }, h: { attributes: { export_price: 1.11, outdoor_now: 3 } } } };
  return x._isoPrice({ price: "Buy", spotPrice: "Spot", iso: { sell: "Sell", outdoor: "Out" } });
};
console.log(JSON.stringify([run("buy", 0.74), run("spot", 0.74), run("spot", null)]));
"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    buy, spot, unknown = json.loads(out.stdout)
    assert "Buy <b class=\"p-dear\">2.13" in buy and "Sell <b>1.11" in buy and "Out" in buy
    assert "Spot <b class=\"p-cheap\">0.74" in spot and "Out" in spot
    assert "Sell" not in spot and "2.13" not in spot
    assert unknown == ""


def test_settings_and_the_house_card_offer_it():
    card = between(PANEL, "  _houseStyleCard(t) {", "  _ceilingCard(t) {")
    assert 'data-select-entity="${HOUSE_PRICE_BASIS}"' in card
    settings = between(PANEL, "  _settingIds(hass, devices) {", "  _deviceLiveIds(d) {")
    assert "HOUSE_PRICE_BASIS" in settings
    house = CARDS.split("class PowerPilotHouseCard")[1].split("\nclass ")[0]
    assert "super._housePriceBasis()" in house
    assert '["powerpilot-price-card", "powerpilot-house-card"].includes' in CARDS
