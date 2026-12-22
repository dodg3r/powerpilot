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


def test_device_tabs_share_one_order_settings_last():
    """Device, plan, controls, weekly planner, results, settings last."""
    tab = _part("  _deviceTab(t, devices, device) {", "  // v0.99.0: one header for every device")
    assert "this._scheduleCard(t, device) + week + this._hpSettingsCard(t, device)" in tab
    assert ("${this._batteryPlanCard(t)}${this._batteryValueCard(t)}${this._historyCard(t, plan, this._inverter())}"
            "${this._cyclesCard(t, device)}${this._learningCard(t)}${this._inverter() ? this._modeCard(t) : \"\"}"
            "${this._settingsCard(t)}") in tab
    assert "this._solarLearnCard(t) + this._solarSettingsCard(t)" in tab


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


def test_settings_card_always_named_settings_mode_first():
    ev = _part("  _evSettingsCard(t, d) {", "  _carSelect(t, entityId) {")
    assert ev.index("this._group(g.mode") < ev.index("this._group(g.chargePlan")
    assert ev.index("this._group(g.chargePlan") < ev.index('id("select", "car")')
    assert "basics" not in PANEL
    car = _part("  _carSettingsCard(t, d) {", "  _solarLine(e, a) {")
    assert "<h2>${t.hp.settingsTitle}</h2>" in car and "this._group(p.title" in car
    solar = _part("  _solarSettingsCard(t) {", "  _solarLearnCard(t) {")
    assert "this._group(s.group" in solar and "SOLAR_LEARNING" in solar
    learn = PANEL[PANEL.index("  _solarLearnCard(t) {"):]
    assert "this._switchButton(SOLAR_LEARNING" not in learn[:learn.index("\n  }\n")]
    assert 'title: "Planerad drift"' in PANEL and 'title: "Planned run"' in PANEL


def test_charge_plan_on_the_tab_leaves_out_the_header():
    plan = _part("  _evPlanCard(t, d, chartOnly = false) {", "  _evChart(t, a) {")
    assert "const card = !!this._config && !this._withHero;" in plan
    assert "...(card && a.car ?" in plan and "card && charged" in plan


def test_battery_strategy_and_wear_cost_in_its_settings():
    """The strategy is picked on the battery's tab; the wear cost sits with
    the planner while the strategy in use sells."""
    bat = _part("  _settingsCard(t) {", "  _plannedStrategy() {")
    assert 'data-select-entity="${STRATEGY}"' in bat and "strategyChange" not in PANEL
    assert 'def.key === "wearCost" && def.strategies.includes(used)' in bat
    assert 'def.key !== "wearCost"' in bat
    assert "_strategyCard" not in PANEL and "aiTitle" not in PANEL
    inv = _part("  _inverterCard(t) {", "  _wireProfiles() {")
    assert 'def.key !== "wearCost"' in inv
    assert inv.index("${tools}") < inv.index('<p class="muted small">${v.note}</p>') < inv.index("${rows}")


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
