"""The Settings tab of the panel."""
from __future__ import annotations

from pathlib import Path

PANEL = (Path(__file__).parent.parent / "custom_components" / "powerpilot" / "frontend"
         / "powerpilot-panel.js").read_text(encoding="utf-8")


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
