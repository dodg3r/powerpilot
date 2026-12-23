"""The device tabs of the panel: one look for every device (v0.99.0)."""
from __future__ import annotations

from .panel_source import between, panel_text

PANEL = panel_text()


def _part(start: str, end: str) -> str:
    return between(PANEL, start, end)


def test_every_device_gets_the_same_header():
    """The hero for every device; the state only in the status line."""
    card = _part("  _deviceCard(t, device) {", "  // The EV Smart Charger hero (v0.25.0)")
    assert "return this._heroCard(t, device, a, tileHtml, { power, energy: energy ? energy.state : null });" in card
    assert 'if (["ev_charger", "car", "battery"].includes(device.type))' not in card
    # No tile repeating the status line.
    assert "t.deviceTypes[device.type]" not in card and "t.chargerStatus" not in card
    assert "t.planNow" not in card and "t.level" not in card
    hero = PANEL[PANEL.index("  _heroCard(t, device, a, tileHtml, live = {}) {"):]
    assert "big = live.power;" in hero and "t.hero.today" in hero and "t.hero.solar" in hero
    assert 'hero: { today: "{kwh} i dag", solar: "Producerat mot prognosen" }' in PANEL
    assert 'hero: { today: "{kwh} today", solar: "Produced against the forecast" }' in PANEL


def test_device_tabs_share_one_order():
    """Device, plan, controls, weekly planner, results, everyday settings,
    the link to the rest (v0.114.0)."""
    tab = _part("  _deviceTab(t, devices, device) {", "  // v0.99.0: one header for every device")
    assert "this._scheduleCard(t, device) + week + this._hpSettingsCard(t, device)" in tab
    assert ("${this._batteryPlanCard(t)}${this._batteryValueCard(t)}${this._historyCard(t, plan, this._inverter())}"
            "${this._cyclesCard(t, device)}`") in tab
    assert "this._solarLearnCard(t);" in tab
    assert "return picker + this._deviceWhole(t, device);" in tab
    assert "return this._deviceCard(t, device) + extra + this._setupLink(t, device);" in tab
    # The learning card is under Settings only.
    assert "_learningCard" not in tab


def test_one_time_settings_under_settings_devices():
    """v0.114.0: what is set once is under Settings → Devices, what is
    changed in daily use on the device's tab; no setting on both."""
    setup = _part("  _deviceSetup(t, d) {", "  _setupLink(t, d) {")
    for call in ("_hpSetup(t, d)", "_evSetup(t, d)", "_batterySetup(t)", "_solarSetup(t)", "_carSetup(t, d)", "_learningCard(t)"):
        assert call in setup
    hp_day = _part("  _hpSettingsCard(t, d) {", "  _hpUsesEco(d) {") + _part("  _hpEcoSettings(t, d) {", "  _ecoLoadSettings(t, d) {")
    hp_once = _part("  _hpSetup(t, d) {", "  // Auto's price limit") + _part("  _ecoLoadSettings(t, d) {", "  _ecoColdLines(t, d, a) {")
    for key in ('"schedule_mode"', '"run_hours"', '"outdoor_limit"', '"eco_max_hours"', "this._switchButton(ecoSw"):
        assert key in hp_day and key not in hp_once
    for key in ('t.modes', "this._hpControlType(t, d)", '"eco_cold_limit"', '"eco_min_outdoor"', '"eco_during_kwh"', '"eco_rebound_kwh"'):
        assert key in hp_once and key not in hp_day
    ev_day = _part("  _evSettingsCard(t, d) {", "  _evStep(")
    ev_once = _part("  _evSetup(t, d) {", "  _carSelect(t, entityId) {")
    for key in ('id("select", "car")', '"night_amps"', '"keep_weekly"'):
        assert key in ev_day and key not in ev_once
    # v0.116.0: the charging profile is an on / off toggle, set once.
    for key in ('this._optionToggle(id("select", "profile"), "solar_surplus", "manual", e.solarOn)',
                "t.modes", '"solar_skip_kwh"', '"battery_first"', '"solar_start_offset"', '"import_threshold"'):
        assert key in ev_once and key not in ev_day
    assert 'const SETUP_ANCHORS = ["devices", "planner", "priority"];' in PANEL
    go = _part("  _goSetting(slug, anchor, devices) {", "  _gotoAttr(slug, anchor) {")
    assert "if (this._isSetupAnchor(anchor)) {" in go and "this._openSetup(slug);" in go
    # v0.117.0: no common heading, each group a card of its own.
    assert "dailyTitle" not in PANEL
    for text in ('nightAmps: "Charge plan max current"', 'nightAmps: "Laddplanens maxström"',
                 'setupLink: "More settings for {name}"', 'setupLink: "Fler inställningar för {name}"'):
        assert text in PANEL


def test_settings_tab_in_groups():
    """v0.115.0: General, Notifications, Maintenance and one per device;
    only the picked group is shown."""
    tab = _part("  _settingsTab(t, devices = this._devices()) {", "  _notifyCard(t) {")
    assert "return `${this._setupTabs(t, groups)}${bodies[groups.group]()}`;" in tab
    general = tab[tab.index("general: ()"):tab.index("notices: ()")]
    for call in ("_autoCard(", "_viewCard(", "_houseStyleCard(", "_ceilingCard(", "${covers}"):
        assert call in general
    assert "notices: () => `${this._notifyCard(t)}${this._quietCard(t)}${this._liveCard(t, devices)}`" in tab
    assert ("maintenance: () => `${this._healthCard(t)}${this._xferCard(t)}${this._debugCard(t)}"
            "${this._wipeCard(t)}`") in tab
    assert 'this._setupGroup = "general";' in PANEL
    # A setting's link, on the page and from a card, lands on its device.
    assert 'this._setupGroup = "device";' in _part("  _openSetup(slug) {", "\n}\n")
    assert 'if (this._isSetupAnchor(anchor)) this._setupGroup = "device";' in _part("  _render() {", "    const t = this._t();")
    # The open delete form holds redraws only while it is on screen.
    assert "this._wipe.open && maintenance)" in PANEL
    assert 'setupGroups: { general: "Allmänt", notices: "Notiser", maintenance: "Underhåll" }' in PANEL
    assert 'setupGroups: { general: "General", notices: "Notifications", maintenance: "Maintenance" }' in PANEL


def test_battery_plan_card_like_the_other_plans():
    plan = _part("  _batteryPlanCard(t) {", "  _deviceTab(t, devices, device) {")
    assert "this._planChart(t, cols, legend)" in plan and '<div class="plan-now">' in plan
    assert "a.suggestion" in plan and "t.outdoorNow" in plan and "t.tempEffect" in plan
    chart = _part("  _planChart(t, cols, legend, ready = null", "  /* ---------- the price chart's parts (v0.60.0) ---------- */")
    assert 'discharge: "a-discharge", sell: "a-sell"' in chart
    assert 'batteryPlan: { title: "Batteriets plan" }' in PANEL and 'batteryPlan: { title: "Battery plan" }' in PANEL
    # v0.100.0: the readout names the hour's action once, as the suggestion
    # under the inverter's own AI (no planLabel repeating it).
    assert "planLabel" not in plan and "suggested: !!a.suggestion" in plan


def test_setup_groups_mode_first():
    ev = _part("  _evSetup(t, d) {", "  _carSelect(t, entityId) {")
    assert ev.index("this._group(g.mode") < ev.index("this._group(g.planLimits") < ev.index("this._group(g.solar")
    bat = _part("  _batterySetup(t) {", "  _plannedStrategy() {")
    assert bat.index("this._group(g.mode") < bat.index("this._group(g.strategy") < bat.index("this._group(g.planner")
    assert "this._group(p.title" in _part("  _carSetup(t, d) {", "  _solarLine(e, a) {")
    solar = _part("  _solarSetup(t) {", "  _solarLearnCard(t) {")
    assert "this._group(s.group" in solar and "SOLAR_LEARNING" in solar
    learn = PANEL[PANEL.index("  _solarLearnCard(t) {"):]
    assert "this._switchButton(SOLAR_LEARNING" not in learn[:learn.index("\n  }\n")]
    assert 'title: "Planerad drift"' in PANEL and 'title: "Planned run"' in PANEL


def test_charge_plan_on_the_tab_leaves_out_the_header():
    plan = _part("  _evPlanCard(t, d, chartOnly = false) {", "  _evChart(t, a) {")
    assert "const card = !!this._config && !this._withHero;" in plan
    assert "...(card && a.car ?" in plan and "card && charged" in plan


def test_battery_strategy_and_wear_cost_in_its_settings():
    """The strategy is picked with the battery's settings; the wear cost
    sits with the planner while the strategy in use sells."""
    bat = _part("  _batterySetup(t) {", "  _plannedStrategy() {")
    assert 'data-select-entity="${STRATEGY}"' in bat and "strategyChange" not in PANEL
    assert 'def.key === "wearCost" && def.strategies.includes(used)' in bat
    assert 'def.key !== "wearCost"' in bat
    assert "_strategyCard" not in PANEL and "aiTitle" not in PANEL
    inv = _part("  _inverterProfiles(t) {", "  _wireProfiles() {")
    # v0.115.0: with the battery's settings, not on its tab.
    assert "this._inverter() ? this._inverterProfiles(t)" in bat
    assert "_inverterProfiles" not in _part("  _deviceTab(t, devices, device) {", "  // v0.99.0: one header for every device")
    assert 'this._profileEdit && this._tab === "settings"' in PANEL
    # v0.114.0: only the profile, no planner numbers.
    assert "_settingRow" not in inv
    assert inv.index("${tools}") < inv.index('<p class="muted small">${v.note}</p>')


def test_heat_pump_week_in_the_weekly_planner():
    week = _part("  _hpWeekCard(t, d) {", "  _wpNumber(ent) {")
    assert 'toggle: (day) => id("switch", day)' in week and "dims: true" in week
    assert '`${day}_start`' in week and '`${day}_stop`' in week
    planner = _part("  _weekPlanner(t, spec) {", "  // v0.98.0: Force charging")
    assert "data-all-ready" in planner and "wp-today-badge" in planner and '" off"' in planner
    assert ".wp-cell.off .wp-soc" in PANEL
    assert 'class="week"' not in PANEL and ".day-row" not in PANEL
    assert 'week: "Veckoschema"' in PANEL and 'week: "Weekly schedule"' in PANEL


def test_mode_badge_only_in_the_device_list():
    assert PANEL.count('<span class="shadow">') == 2  # _modeBadge's two
    assert "${this._modeBadge(t, d)}" in _part("  _devicesCard(t, devices) {", "  _plannedRun(t, d) {")
    assert "readBadge" not in PANEL


def test_no_system_pill_and_no_inverter_line_over_the_price_chart():
    render = _part("  _render() {", "  _held() {")
    assert 'class="badge' not in render and "controlsDevices" not in PANEL
    card = _part("  _priceCard(t, price, plan) {", "  /* ---------- history per day (v0.24.0) ---------- */")
    assert 'if (plan && a.strategy !== "inverter") {' in card


def test_day_nav_in_one_spot_with_now():
    nav = _part("  _dayNav(t, price = false) {", "  // The chosen day's answer")
    assert "t.day.now" in nav and 'now("data-day-today")' in nav and "now('data-tomorrow=\"0\"')" in nav
    day = _part("  _priceDayCard(t) {", "  // The Overview's cost tiles")
    assert '<div class="price-tools">${this._dayNav(t)}</div>' in day
    assert ".day-nav { display: flex; align-items: center; justify-content: flex-start;" in PANEL
    assert 'now: "Nu"' in PANEL and 'now: "Now"' in PANEL


def test_fuse_row_without_the_charger_line():
    row = _part("  _fuseRow(t, always = false, head = true) {", "  _loadBalanceCard(t) {")
    assert "room_a" not in row and "roomOne" not in PANEL
