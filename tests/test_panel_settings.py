"""The Settings tab of the panel."""
from __future__ import annotations

from pathlib import Path
from .panel_source import panel_text

PANEL = panel_text()


def test_recent_notices_keep_their_scroll_position():
    """v0.74.2: a redraw does not send the notice list back to the top."""
    assert '<div class="notice-list" data-keep-scroll="notices">' in PANEL
    render = PANEL[PANEL.index("  _render() {"):PANEL.index("  _wire(devices) {")]
    saved = render.index('querySelectorAll("[data-keep-scroll]")')
    drawn = render.index("this.shadowRoot.innerHTML = `")
    restored = render.index('querySelectorAll("[data-keep-scroll]")', drawn)
    assert saved < drawn < restored
    assert "el.scrollTop = top" in render


def test_export_import_card_for_admins():
    """v0.87.0: Settings → Export / import, administrators only, sent over
    PowerPilot's own HTTP views (a year's day log is too large for a
    websocket message)."""
    card = PANEL[PANEL.index("  _xferCard(t) {"):PANEL.index("  _wireXfer() {")]
    assert 'if (!this._admin()) return "";' in card
    assert "${this._xferCard(t)}${this._wipeCard(t)}" in PANEL
    assert "/api/powerpilot/export?learning=" in PANEL
    assert "/api/powerpilot/import?check=1" in PANEL
    assert "/api/powerpilot/import?parts=" in PANEL
    for lang in ("Export / import", "Exportera / importera"):
        assert lang in PANEL


def test_report_button_by_the_monthly_report():
    month = PANEL[PANEL.index("  _monthCard(t) {"):PANEL.index("  _simpleMonthCard(t) {")]
    assert "${this._reportForm(t)}" in month
    assert 'type: "powerpilot/report"' in PANEL
    assert 'report: "Ta ut rapport"' in PANEL and 'report: "Download report"' in PANEL


def test_solar_bar_has_its_own_column_and_a_forecast_marker():
    strip = PANEL[PANEL.index("  _solarStrip(t, a) {"):PANEL.index("  _isoWidth(html, px) {")]
    assert "grid-template-columns:repeat(${tiles.length}, minmax(0, 1fr))" in strip
    assert 'class="sol-mark"' in strip and 'class="sol-pct"' in strip
    assert ".sol-tile.sol-main { flex-grow: 2" not in PANEL


def test_inverter_ai_battery_shows_as_shadow_that_learns():
    """v0.93.5: with the inverter's own AI the battery shows as Shadow,
    learning from the AI, with no on / off switch of its own (the strategy
    decides)."""
    assert 'learns: "Skugga (lär sig av AI:n)"' in PANEL
    assert 'badge: "Skugga (lär sig av AI:n)"' in PANEL
    assert 'const learnsOf = (d) => d.type === "battery" && this._inverter();' in PANEL
    assert "if (learnsOf(d)) return a.learns;" in PANEL
    assert '${learnsOf(d) ? ` disabled title=' in PANEL
    assert "const toggle = toggles && st && !learns ?" in PANEL
    assert '<h2>${v.title} <span class="shadow">${v.badge}</span></h2>' in PANEL
    assert 'a.strategy === "inverter"\n            ? `<span class="shadow" title="${t.suggestionNote}">${t.inv.badge}</span>`' in PANEL
