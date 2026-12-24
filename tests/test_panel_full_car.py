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


def test_a_connected_car_says_full_or_target_reached():
    """v0.124.0: the same words wherever a car's or charger's state shows."""
    text = panel_text()
    for words in ('full: "Fulladdad", target: "Målet nått ({target} %)"',
                  'full: "Fully charged", target: "Target reached ({target} %)"'):
        assert text.count(words) == 1
    for method in ("  _heroCard(t, device, a, tileHtml, live = {}) {", "  _chargerInfo(t, d) {",
                   "  _chargerLine(t, d, inList = false) {", "  _evPlanCard(t, d, chartOnly = false) {"):
        assert "_levelText(t, d" in between(text, method, "\n  }\n"), method
    assert "this._stateText(t, d)" in between(text, "  _devicesCard(t, devices) {", "\n  }\n")
