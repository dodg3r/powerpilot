"""The page while a car's sensors are silent, and the hours a heat pump's
price limit stops (v0.122.0)."""
from __future__ import annotations

from tests.panel_source import between, panel_text

PANEL = panel_text()


def test_the_plan_says_the_level_is_the_last_known():
    line = between(PANEL, "  _rememberedLine(t, a) {", "  // When something was read")
    assert "a.level_remembered" in line and "charged_since_kwh" in line
    card = between(PANEL, "  _evPlanCard(t, d, chartOnly = false) {", "  // The charge plan as a price chart")
    assert "this._rememberedLine(t, a)" in card
    # Not explanatory text: never hidden behind the card's "i".
    assert 'class="muted small">${this._rememberedLine' in card
    assert 'lastKnown: "last known"' in PANEL and 'lastKnown: "senast känd"' in PANEL


def test_price_stopped_hours_have_a_colour_and_a_legend():
    chart = between(PANEL, "  _hpChart(", "legendPrice")
    assert "price_stopped" in chart
    assert ".np-bar.plan-price" in PANEL
    assert 'legendPrice: "Stopped by the price limit"' in PANEL
    assert 'legendPrice: "Stoppad av prisgränsen"' in PANEL


def test_no_text_points_at_a_menu_that_is_gone():
    assert "All settings" not in PANEL and "Alla inställningar" not in PANEL
