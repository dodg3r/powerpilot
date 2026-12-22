"""The Settings tab of the panel."""
from __future__ import annotations

import re

from pathlib import Path
from .panel_source import between, panel_text

PANEL = panel_text()


def test_recent_notices_keep_their_scroll_position():
    """v0.74.2: a redraw does not send the notice list back to the top."""
    assert '<div class="notice-list" data-keep-scroll="notices">' in PANEL
    render = between(PANEL, "  _render() {", "  _wire(devices) {")
    saved = render.index('querySelectorAll("[data-keep-scroll]")')
    drawn = render.index("this.shadowRoot.innerHTML = `")
    restored = render.index('querySelectorAll("[data-keep-scroll]")', drawn)
    assert saved < drawn < restored
    assert "el.scrollTop = top" in render


def test_export_import_card_for_admins():
    """v0.87.0: Settings → Export / import, administrators only, sent over
    PowerPilot's own HTTP views (a year's day log is too large for a
    websocket message)."""
    card = between(PANEL, "  _xferCard(t) {", "  _wireXfer() {")
    assert 'if (!this._admin()) return "";' in card
    assert "${this._xferCard(t)}${this._debugCard(t)}${this._wipeCard(t)}" in PANEL
    assert "/api/powerpilot/export?learning=" in PANEL
    assert "/api/powerpilot/import?check=1" in PANEL
    assert "/api/powerpilot/import?parts=" in PANEL
    for lang in ("Export / import", "Exportera / importera"):
        assert lang in PANEL


def test_report_button_by_the_monthly_report():
    month = between(PANEL, "  _monthCard(t) {", "  _simpleMonthCard(t) {")
    assert "${this._reportForm(t)}" in month
    assert 'type: "powerpilot/report"' in PANEL
    assert 'report: "Ta ut rapport"' in PANEL and 'report: "Download report"' in PANEL


def test_solar_bar_has_its_own_column_and_a_forecast_marker():
    strip = between(PANEL, "  _solarStrip(t, a) {", "  _isoWidth(html, px) {")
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
    badge = between(PANEL, "  _modeBadge(t, d) {", "  _devicesCard(t, devices) {")
    assert 'd.type === "battery" && this._inverter()' in badge and "t.inv.badge" in badge
    assert "${this._modeBadge(t, d)}" in PANEL
    assert '<h2>${v.title}</h2>' in PANEL


def test_no_tap_hint_and_charge_plan_legend_always():
    """v0.98.0: no "Tap a bar" in any chart; the charge plan's readout has no
    words for a cheapest hour and its legend always names planned charging
    and the cheapest hours."""
    assert "tapHint" not in PANEL and "Tryck på en stapel" not in PANEL
    ev = between(PANEL, "  _evChart(t, a) {", "  _hpChart(t, a, color = null) {")
    assert 'kind === "cheap" ? e.legendCheap' not in ev
    assert '`<span><i class="dot a-charge"></i>${e.legendCharge}</span>`,' in ev
    assert '`<span><i class="dot plan-cheap"></i>${e.legendCheap}</span>`,' in ev
    assert 'class="np-legend xp"' not in PANEL


def test_device_settings_in_groups():
    """v0.98.0: a device's settings in groups; what does nothing now is left
    out."""
    hp = between(PANEL, "  _hpSettingsCard(t, d) {", "  _hpControlType(t, d) {")
    assert "this._group(g.modeControl" in between(PANEL, "  _hpSetup(t, d) {", "  _hpPriceLimit(t, d) {")
    # v0.106.0: on / off and Eco apart, each only when the control type uses it.
    assert "const onoffGroup = usesSchedule ? this._groupCard(g.onoff" in hp
    assert "this._hpPriceLimit(t, d)" in hp and '"outdoor_limit"' in hp and "this._hpPowerNote(t, d)" in hp
    # v0.115.0: which entity Control switches, or that none is picked, is
    # only behind the "i".
    assert '<p class="muted small xp">${h.powerEntity.' in PANEL
    assert '<p class="small warn-text xp">${h.powerEntityMissing}' in PANEL
    assert '<p class="muted small xp">${this._eco(h.ecoEntity.' in PANEL
    assert '<p class="small warn-text xp">${this._eco(h.ecoEntityMissing)}' in PANEL
    assert '${this._hpUsesEco(d) ? this._hpEcoSettings(t, d) : ""}' in hp
    assert 'onoff: "På/Av-inställningar", eco: "Eco-inställningar"' in PANEL
    assert 'onoff: "On / off settings", eco: "Eco settings"' in PANEL
    assert "${limitOn ? `<div class=\"setting\">" in hp
    eco = between(PANEL, "  _hpEcoSettings(t, d) {", "  _ecoLoadSettings(t, d) {")
    assert eco.count("this._groupCard(") == 1
    load = between(PANEL, "  _ecoLoadSettings(t, d) {", "  _ecoColdSettings(t, d) {")
    assert "t.groups.ecoPlan" in load and 'x.type === "battery"' in load
    ev = between(PANEL, "  _evSettingsCard(t, d) {", "  _carSelect(t, entityId) {")
    # v0.109.0: Force charging sits in the Controls card (_evControlsCard).
    assert "${this._evControlsCard(t, d)}" in ev and "this._group(g.mode" in ev and "this._groupCard(t.groups.chargePlan" in ev
    # v0.116.0: the group has the on / off toggle; the fine-tuning only while on.
    assert ev.index("this._group(g.solar") < ev.index("e.solarOnNote") < ev.index("${solar ? `") < ev.index('"solar_start_offset"')
    assert "weekSub" not in PANEL and "wp-sub" not in PANEL
    bat = between(PANEL, "  _batterySetup(t) {", "  _settingRow(t, def) {")
    assert "this._group(g.mode" in bat and "this._group(g.strategy" in bat and "this._group(g.planner" in bat
    assert "_strategyLine" not in PANEL
    assert 'planner: "Planeraren"' in PANEL and 'planner: "Planner"' in PANEL
    assert ".setting-group {" in PANEL


def test_live_activities_card():
    """v0.101.0: Settings → Live activities, PowerPilot's own switches; a
    case for a device the house lacks is left out, the descriptions behind
    the "i"."""
    card = between(PANEL, "  _liveCard(t, devices) {", "  // The latest notices")
    assert '${this._group(l.phones, row("live_only_home"))}' in card
    assert 'has("battery") ? ["live_battery"]' in card
    assert 'on("live_charging") ? ["live_charging_waiting"]' in card
    assert 'class="setting-desc xp"' in card
    assert "${this._notifyCard(t)}${this._quietCard(t)}${this._liveCard(t, devices)}" in PANEL
    assert "...LIVE_SWITCHES.map((k) => `${LIVE_PREFIX}${k}`)" in PANEL
    assert "LIVE_SWITCHES.some((k) => entityId === `${LIVE_PREFIX}${k}`)" in PANEL
    for lang in ("Live activities on the phone", "Live-aktiviteter på telefonen"):
        assert lang in PANEL


def test_quiet_nights_card():
    """v0.118.0: Settings → Notifications → Quiet nights; the times and the
    main fuse's exception only while it is on."""
    card = between(PANEL, "  _quietCard(t) {", "  _liveCard(t, devices) {")
    assert card.index('st.state === "on" ?') < card.index("time(QUIET_START") < card.index("QUIET_FUSE")
    assert "[COVERS_EV, DEBUG_LOG, QUIET, QUIET_FUSE].includes(entityId)" in PANEL
    assert "PROFILE, QUIET_START, QUIET_END];" in PANEL
    ids = between(PANEL, "  _settingIds(hass, devices) {", "  _deviceLiveIds(d) {")
    assert "QUIET, QUIET_FUSE, QUIET_START, QUIET_END," in ids
    assert 'title: "Tyst på natten"' in PANEL and 'title: "Quiet nights"' in PANEL


def test_eco_learnt_instead_of_the_numbers():
    """v0.118.0: with learning on the numbers are left out."""
    load = between(PANEL, "  _ecoLoadSettings(t, d) {", "  _ecoColdSettings(t, d) {")
    assert load.index("${learn ? this._ecoLearnt(t, d) : `") < load.index('row("eco_during_kwh"')
    assert '["switch", "eco_learn"]' in PANEL
    for code in ("data", "control", "temperature", "power"):
        assert len(re.findall(rf"\n        {code}: \"", between(PANEL, "ecoWaits: {", "ecoUntil"))) == 1
