"""The charger's own status and a full car on the page (v0.123.0)."""
from __future__ import annotations

from .panel_source import between, panel_text


def test_the_chargers_status_has_a_tile():
    card = between(panel_text(), "  _deviceCard(t, device) {", "\n  }\n")
    assert "this._chargerWord(t, device)" in card and "this._esc(word)" in card
    word = between(panel_text(), "  _chargerWord(t, device) {", "\n  }\n")
    assert "charger_status_entity" in word and "formatEntityState" in word


def test_a_full_car_says_so_with_force_charging_on():
    hero = between(panel_text(), "  _heroCard(t, device, a, tileHtml, live = {}) {", "\n  }\n")
    assert 'pa.reason === "full"' in hero and 'on("boost") ? ` · ${e.boost}`' in hero


def test_texts_in_both_languages():
    text = panel_text()
    for words in (
        'full: "fully charged"', 'full: "fulladdad"',
        'chargerStatus: "Charger status"', 'chargerStatus: "Laddarens status"',
    ):
        assert text.count(words) == 1
