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


def test_no_strategy_line_on_the_overview():
    card = PANEL[PANEL.index("  _mainModeCard(t) {"):PANEL.index("  _manualCard(t, devices) {")]
    assert "STRATEGY" not in card and "strategyChange" not in card
