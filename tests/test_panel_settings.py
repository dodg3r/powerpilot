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
    # v0.99.0: the badge only in the Overview's device list.
    badge = PANEL[PANEL.index("  _modeBadge(t, d) {"):PANEL.index("  _devicesCard(t, devices) {")]
    assert 'd.type === "battery" && this._inverter()' in badge and "t.inv.badge" in badge
    assert "${this._modeBadge(t, d)}" in PANEL
    assert '<h2>${v.title}</h2>' in PANEL


def test_no_tap_hint_and_charge_plan_legend_always():
    """v0.98.0: no "Tap a bar" in any chart; the charge plan's readout has no
    words for a cheapest hour and its legend always names planned charging
    and the cheapest hours."""
    assert "tapHint" not in PANEL and "Tryck på en stapel" not in PANEL
    ev = PANEL[PANEL.index("  _evChart(t, a) {"):PANEL.index("  _hpChart(t, a, color = null) {")]
    assert 'kind === "cheap" ? e.legendCheap' not in ev
    assert '`<span><i class="dot a-charge"></i>${e.legendCharge}</span>`,' in ev
    assert '`<span><i class="dot plan-cheap"></i>${e.legendCheap}</span>`,' in ev
    assert 'class="np-legend xp"' not in PANEL


def test_device_settings_in_groups():
    """v0.98.0: a device's settings in groups; what does nothing now is left
    out."""
    hp = PANEL[PANEL.index("  _hpSettingsCard(t, d) {"):PANEL.index("  _hpControlType(t, d) {")]
    assert "this._group(g.modeControl" in hp and "this._group(g.outdoor" in hp
    assert "${limitOn ? `<div class=\"setting\">" in hp
    eco = PANEL[PANEL.index("  _hpEcoSettings(t, d) {"):PANEL.index("  _ecoColdSettings(t, d, a) {")]
    assert "this._group(this._eco(g.ecoPlan)" in eco and "ecoOn && hasBattery" in eco
    ev = PANEL[PANEL.index("  _evSettingsCard(t, d) {"):PANEL.index("  _carSelect(t, entityId) {")]
    assert "this._group(e.boost" in ev and "this._group(g.mode" in ev and "this._group(g.chargePlan" in ev
    assert "${solar ? this._group(g.solar" in ev
    bat = PANEL[PANEL.index("  _settingsCard(t) {"):PANEL.index("  _settingRow(t, def) {")]
    assert "this._group(g.mode" in bat and "this._group(g.strategy" in bat and "this._group(g.planner" in bat
    assert "_strategyLine" not in PANEL
    assert 'planner: "Planeraren"' in PANEL and 'planner: "Planner"' in PANEL
    assert ".setting-group {" in PANEL


def test_live_activities_card():
    """v0.101.0: Settings → Live activities, PowerPilot's own switches; a
    case for a device the house lacks is left out, the descriptions behind
    the "i"."""
    card = PANEL[PANEL.index("  _liveCard(t, devices) {"):PANEL.index("  // The latest notices")]
    assert '${this._group(l.phones, row("live_only_home"))}' in card
    assert 'has("battery") ? ["live_battery"]' in card
    assert 'on("live_charging") ? ["live_charging_waiting"]' in card
    assert 'class="setting-desc xp"' in card
    assert "${this._notifyCard(t)}${this._liveCard(t, devices)}" in PANEL
    assert "...LIVE_SWITCHES.map((k) => `${LIVE_PREFIX}${k}`)" in PANEL
    assert "LIVE_SWITCHES.some((k) => entityId === `${LIVE_PREFIX}${k}`)" in PANEL
    for lang in ("Live activities on the phone", "Live-aktiviteter på telefonen"):
        assert lang in PANEL
