"""The Overview's 3D house, charger card and Force charging (v0.72.0)."""
from __future__ import annotations

from pathlib import Path

PANEL = (Path(__file__).parent.parent / "custom_components" / "powerpilot" / "frontend"
         / "powerpilot-panel.js").read_text(encoding="utf-8")


def test_3d_house_is_a_house_style():
    assert "HOUSE_LAYOUTS.iso = {" in PANEL
    assert 'houseStyles: { iso: "3D house"' in PANEL and 'houseStyles: { iso: "3D-hus"' in PANEL
    assert '(styleState && styleState.state) || "iso"' in PANEL


def test_charger_card_on_the_overview():
    assert PANEL.count("${this._chargerCards(t, devices)}") == 2
    # Force charging is the charger's own boost switch and numbers.
    card = PANEL[PANEL.index("  _chargerCard(t, d) {"):PANEL.index("  _chargerCards(t, devices) {")]
    assert 'data-toggle="${id("switch", "boost")}"' in card
    assert 'id("number", "boost_amps")' in card and 'id("number", "boost_target")' in card
    assert "callService" not in card


def test_old_force_and_boost_schedule_are_gone():
    for gone in ('["switch", "force"]', '"boost_schedule"', '"force_auto_off"', '"boost_start"',
                 'id("switch", "force")'):
        assert gone not in PANEL


def test_main_mode_is_gone():
    """v0.73.0: no main mode AI / Manual and no Manual card."""
    for gone in ("powerpilot_main_mode", "_mainModeCard", "_manualCard", "_manual()", "mainModes"):
        assert gone not in PANEL


def test_house_heading_has_no_price_level_and_shows_the_sell_price():
    """v0.73.0: no "Cheap now" in the 3D house heading; sell price under."""
    body = PANEL[PANEL.index("  _isoPrice(t) {"):PANEL.index("  _isoWidth(")]
    assert "priceNow" not in body and "lvl-" not in body
    assert "export_price" in body and "t.iso.sell" in body
    assert 'in: "laddar"' in PANEL and 'out: "laddar ur"' in PANEL


def test_one_energy_statistics_card_with_cost_tiles():
    """v0.73.0: "Bought and sold" merged into Energy statistics."""
    assert "_gridValueCard" not in PANEL and "_gridDayCard" not in PANEL
    assert "${this._flowCard(t, true, true)}" in PANEL
    start = PANEL.index("  _costTiles(t, house) {")
    tiles = PANEL[start:PANEL.index("  _flowCard(t, nav", start)]
    assert "c.cost" in tiles and "c.paid" in tiles and "a.has_battery" in tiles


def test_charger_card_has_a_mode_badge():
    badge = PANEL[PANEL.index("  _chargeBadge(t, d, info, color) {"):PANEL.index("  _chargerCards(t, devices) {")]
    for key in ("b.stopped", "b.read", "b.force", "b.solar", "b.byPlan", "b.plan", "b.prices", "b.off"):
        assert key in badge
    assert 'off: "Laddning: Av"' in PANEL
