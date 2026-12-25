"""The Overview's 3D house, charger card and Force charging (v0.72.0)."""
from __future__ import annotations

from pathlib import Path
from .panel_source import between, panel_text

PANEL = panel_text()


def test_3d_house_is_a_house_style():
    assert "HOUSE_LAYOUTS.iso = {" in PANEL
    assert 'iso: "3D house"' in PANEL and 'iso: "3D-hus"' in PANEL
    assert 'HOUSE_STYLE_KEYS.includes(style) ? style : "neon"' in PANEL


def test_neon_glass_house_style():
    """v0.82.0: Neon glass is the default style, on the 3D house's places."""
    assert "HOUSE_LAYOUTS.neon = {" in PANEL
    assert 'houseStyles: { neon: "Neon glass"' in PANEL and 'houseStyles: { neon: "Neonglas"' in PANEL
    layout = between(PANEL, "HOUSE_LAYOUTS.neon = {", "// The charger's status on the Overview")
    assert "neon: true" in layout and "labels: HOUSE_LAYOUTS.iso.labels" in layout
    # Every flow ends at the core inside the house.
    for key in ("grid", "solar", "battery", "pump", "ev"):
        line = next(x for x in layout.splitlines() if x.strip().startswith(f"{key}:"))
        assert line.rstrip().endswith("NEON_HUB),")
    card = between(PANEL, "  _isoCard(t, a, s, flows, labels, others, style) {", "  _isoPrice(t) {")
    assert "neon-card" in card and "this._neonArt(s)" in card


def test_neon_flows_and_art_respect_reduced_motion():
    flow = between(PANEL, "  _neonFlow(path, color, kw, dir, still, dur) {", "  // An EV charger on the Overview (v0.72.0)")
    assert "if (still) return html;" in flow
    assert flow.index("if (still) return html;") < flow.index("animateMotion")
    art = between(PANEL, "  _neonArt(s) {", "  _neonCar(")
    assert "const move = !s.still;" in art
    # Only what exists is drawn.
    for part in ("if (s.solar)", "if (s.battery)", "if (s.pump)", "if (s.charger)", "if (s.car)"):
        assert part in art
    # The flows' path keeps the live patch: one part per flow with a sig.
    assert '`<g data-part="flow-${key}" data-sig=' in PANEL[PANEL.index("    if (L.neon) {"):PANEL.index("    if (L.neon) {") + 400]


def test_charger_card_on_the_overview():
    # The Simple view draws every charger's card; the Overview one card per
    # charger in its place (v0.104.0, overview.js).
    assert PANEL.count("${this._chargerCards(t, devices)}") == 1
    assert 'if (kind === "charger") return this._chargerCard(t, device);' in PANEL
    # Force charging is the charger's own boost switch and numbers.
    card = between(PANEL, "  _chargerCard(t, d) {", "  _chargerCards(t, devices) {")
    force = between(PANEL, "  _forceBox(t, d) {", "  _chargeBadge(t, d, info, color) {")
    # v0.109.0: a toggle, no Start / Stop button.
    assert 'this._switchButton(id("switch", "boost"), e.boost, "amber")' in force
    assert "cc-go" not in PANEL
    assert "${this._forceBox(t, d)}" in card
    assert 'id("number", "boost_amps")' in card and 'id("number", "boost_target")' in card
    assert "callService" not in card


def test_old_force_and_boost_schedule_are_gone():
    for gone in ('["switch", "force"]', '"boost_schedule"', '"force_auto_off"', '"boost_start"',
                 'id("switch", "force")'):
        assert gone not in PANEL


def test_main_mode_is_gone():
    """v0.73.0: no main mode AI / Manual and no Manual card."""
    for gone in ("powerpilot_main_mode", "_mainModeCard", "_manualCard", "_manual()", "mainModes"):
        assert gone not in PANEL


def test_house_heading_has_no_price_level_and_shows_the_sell_price():
    """v0.73.0: no "Cheap now" in the 3D house heading; sell price under."""
    body = between(PANEL, "  _isoPrice(t) {", "  _isoWidth(")
    assert "priceNow" not in body and "lvl-" not in body
    assert "export_price" in body and "t.iso.sell" in body
    assert 'in: "laddar"' in PANEL and 'out: "laddar ur"' in PANEL


def test_one_energy_statistics_card_with_cost_tiles():
    """v0.73.0: "Bought and sold" merged into Energy statistics."""
    assert "_gridValueCard" not in PANEL and "_gridDayCard" not in PANEL
    assert 'if (kind === "energy") return this._flowCard(t, true, true);' in PANEL
    start = PANEL.index("  _costTiles(t, house) {")
    tiles = PANEL[start:PANEL.index("  _flowCard(t, nav", start)]
    assert "c.cost" in tiles and "c.paid" in tiles and "a.has_battery" in tiles


def test_charger_card_has_a_mode_badge():
    badge = between(PANEL, "  _chargeBadge(t, d, info, color) {", "  _chargerCards(t, devices) {")
    for key in ("b.stopped", "b.read", "b.force", "b.solar", "b.byPlan", "b.plan", "b.prices", "b.off"):
        assert key in badge
    assert 'off: "Laddning: Av"' in PANEL


def test_3d_battery_box_shows_power_big():
    """v0.74.0: power as the value, what it does and the level under it."""
    house = between(PANEL, "    // The home battery, filled to its level.", "    // The heat pump's outdoor unit.")
    assert "label(L.labels.battery, t.battery, this._power(battery)," in house
    assert "`${this._num(s.soc, 0)} %`," not in house


def test_automation_card_stacks_on_a_phone():
    card = between(PANEL, "  _autoCard(t, devices) {", "  _solarValueCard(t) {")
    assert '<small class="state-line">${state}</small>' in card
    assert ".auto-row .device-name .shadow { display: table;" in PANEL
    assert ".auto-row .device-row > .device-state { display: none; }" in PANEL


def test_charger_line_says_what_happens():
    assert "plannedCharging" not in PANEL and "evPlanned" not in PANEL
    line = between(PANEL, "  _chargerLine(t, d, inList = false) {", "  _simpleDevicesCard(t, devices) {")
    for key in ("p.evCharging", "p.evAt", "p.evNoCar", "p.evWaiting", "this._carName(t, pa.car)", "charged_today"):
        assert key in line
    assert 'evNoCar: "ej ansluten"' in PANEL and 'evWaiting: "väntar"' in PANEL and 'evAt: "Laddar {when}"' in PANEL
    run = between(PANEL, "  _plannedRun(t, d) {", "  _autoModeEntity(d) {")
    assert "this._chargerLine(t, d, true)" in run
    assert 'if (d.type === "ev_charger") return this._chargerLine(t, d);' in PANEL


def test_battery_covers_ev_only_when_it_applies():
    tab = between(PANEL, "  _settingsTab(t, devices = this._devices()) {", "  _notifyCard(t) {")
    assert 'mode.state !== "read" && !this._inverter()' in tab
    assert 'types.includes("battery") && types.includes("ev_charger")' in tab


def test_3d_battery_level_always_shown():
    """v0.74.1: the level also while resting, with the device's as fallback."""
    house = between(PANEL, "    // The home battery, filled to its level.", "    // The heat pump's outdoor unit.")
    assert "t.iso.in" in house and "L.iso && s.soc !== null" not in house
    assert "st.attributes.level" in house


def test_house_heading_price_coloured_without_words():
    body = between(PANEL, "  _isoPrice(t) {", "  _isoWidth(")
    assert "this._priceTone(price, false, spot)" in body and "priceNow" not in body
    tone = PANEL[PANEL.index("  _priceTone(price, quarter = false, spot = false) {"):]
    assert '"p-cheap"' in tone[:600] and '"p-dear"' in tone[:600]
    assert ".iso-price b.p-cheap, .price-now b.p-cheap" in PANEL


def test_no_cheap_words_with_the_price():
    """v0.74.1: cheap is a matter of opinion; colour only, also in Simple."""
    for gone in ("_priceLevelLine", "Billigt nu", "Cheap now", "nextCheap", "price-level"):
        assert gone not in PANEL
    assert "const tone = this._priceTone(price, !!quarter && this._hasPrice(price.attributes.quarter_price), this._spotMode());" in PANEL
    assert '<div class="price-now"><b class="${tone}">' in PANEL


def test_price_now_coloured_against_the_whole_day():
    """v0.84.0: the colour comes from the price sensor's day level (the
    quarter's in the 15 min view), not the hours ahead."""
    tone = PANEL[PANEL.index("  _priceTone(price, quarter = false, spot = false) {"):]
    tone = tone[:tone.index("\n  }\n")]
    assert "a.quarter_level" in tone and "a.level" in tone
    assert "attributes.hours" not in tone


def test_house_picture_shows_a_solar_strip():
    """v0.81.0: produced today against the forecast, tomorrow's forecast
    and the solar meters' total under the picture (was one line in the
    heading, v0.76.0); every house style."""
    heading = between(PANEL, "  _isoPrice(t) {", "  _solarStrip(t, a) {")
    assert "_isoSolar" not in PANEL and "forecast_today_kwh" not in heading
    strip = between(PANEL, "  _solarStrip(t, a) {", "  _isoWidth(")
    assert '"forecast_today_kwh"' in strip and '"forecast_tomorrow_kwh"' in strip
    assert 'sum("energy_kwh", true)' in strip and 'x.type === "solar"' in strip
    assert "a.solar_today" in strip and "day.self_use_kwh" in strip and "day.export_kwh" in strip
    assert 'data-part="solar-strip"' in strip and "sol-bar" in strip
    assert PANEL.count("${this._solarStrip(t, a)}") == 1  # the 3D card only since v0.84.0
    assert 'madeToday: "Producerat i dag"' in PANEL and 'total: "Totalt producerat"' in PANEL
    assert 'madeToday: "Produced today"' in PANEL and 'forecastTomorrow: "Forecast tomorrow"' in PANEL


def test_solar_forecasts_shown_are_the_learnt_ones():
    """v0.94.5: the page never shows the raw solar forecast (user): every
    forecast goes through _solarForecast, no "forecast X kWh" line under
    the learnt figure."""
    fix = PANEL[PANEL.index("  _solarForecast(raw, day) {"):]
    fix = fix[:fix.index("\n  }\n")]
    assert "solar_learning" in fix and "_raw`" in fix and "_corrected`" in fix and "L.enabled" in fix
    strip = between(PANEL, "  _solarStrip(t, a) {", "  _isoWidth(")
    assert 'this._solarForecast(sum("forecast_today_kwh"), "today")' in strip
    assert 'this._solarForecast(sum("forecast_tomorrow_kwh"), "tomorrow")' in strip
    assert "tomorrow_corrected" not in strip
    assert 'raw: "forecast {kwh}"' not in PANEL and 'raw: "prognos {kwh}"' not in PANEL
    assert "s.raw" not in PANEL and "solarLearn.raw" not in PANEL
    for line in PANEL.splitlines():
        if "forecast_today_kwh" in line or "forecast_tomorrow_kwh" in line:
            assert "_solarForecast(" in line or "sum(" in line, line


def test_battery_level_in_the_house_picture():
    """v0.83.0: the battery's level as a gauge and a bar in its label."""
    gauge = between(PANEL, "function levelGauge(", "const ISO_PYLON")
    assert "if (dir !== 0 && !o.still)" in gauge and "clipPath" in gauge
    neon = between(PANEL, "  _neonArt(s) {", "  _neonCar(")
    assert "levelGauge(" in neon and "still: !move" in neon
    assert "levelGauge(" in between(PANEL, "  _isoArt(s, dark) {", "  _neonArt(s) {")
    chip = between(PANEL, "  _isoChip(", "  _isoChargerChip(")
    assert "level = null" in chip and "levelColor(level)" in chip
    house = between(PANEL, "  _houseCard(t, house, devices) {", "  _isoCard(")
    assert house.count('COLORS.battery, true, s.soc);') == 1 and "s.batDir = dir;" in house
    # The art is drawn again per percent and on a new direction.
    assert "Math.round(s.soc)}|${s.batDir || 0}" in PANEL
    assert "const LEVEL_LOW = 15;" in PANEL


def test_monthly_report_card_and_simple_line():
    """v0.85.0: the monthly report (on the Reports tab since v0.93.0), one
    line in Simple."""
    assert 'const MONTH = "sensor.powerpilot_month_saving";' in PANEL
    assert "body = this._monthCard(t) ||" in PANEL and "${this._simpleMonthCard(t)}" in PANEL
    card = between(PANEL, "  _monthCard(t) {", "  // The Simple view's one line (v0.85.0).")
    assert "data-month-step" in card and "data-month-view" in card and "callService" not in card
    # v0.89.0: the days as a calendar (Month) and the months (Year).
    assert "data-month-day" in card and "data-month-go" in card and "data-month-select" not in card
    assert 'viewYear: "Year"' in PANEL and 'viewYear: "År"' in PANEL
    assert 'legendLost: "cost more than without PowerPilot"' in PANEL
    assert 'type: "powerpilot/month"' in PANEL
    # A mouse leaving a price chart takes its readout back to now.
    wire = between(PANEL, "  _wire(devices) {", "  _selected(cols, unit, fallback) {")
    assert 'chart.addEventListener("pointerleave"' in wire and 'ev.pointerType !== "mouse"' in wire
    assert "home: fallback" in PANEL
    assert 'title: "Monthly report"' in PANEL and 'title: "Månadsrapport"' in PANEL
    assert '"monthly_report", "health"]' in PANEL


def test_solar_learning_card_and_weather():
    """v0.85.0: the solar tab's forecast against outcome, the weather."""
    assert 'const SOLAR_LEARNING = "switch.powerpilot_solar_learning";' in PANEL
    assert "this._solarValueCard(t) + this._solarLearnCard(t);" in PANEL
    assert "SOLAR_LEARNING," in between(PANEL, "  _settingIds(hass, devices) {", "  _deviceLiveIds(d) {")
    # v0.99.0: the weather in the plan is part of the battery's plan card.
    assert "_weatherCard" not in PANEL
    plan = between(PANEL, "  _batteryPlanCard(t) {", "  _deviceTab(t, devices, device) {")
    assert "w.ahead" in plan and "w.slope" in plan
    assert "this._tempLine(t, price, hourCols)" in PANEL
    assert '["switch", "eco_cold_limit"], ["number", "eco_min_outdoor"]' in PANEL


def test_price_charts_share_a_fixed_axis():
    """v0.88.0: every price chart is drawn from 0 to the ceiling, raised in
    whole steps only by a higher price; Today and Tomorrow share it."""
    assert 'const CEILING = "number.powerpilot_price_chart_ceiling";' in PANEL
    scale = between(PANEL, "  _priceScale(cols, scaleCols = cols) {", "  _barStyle(scale, price) {")
    assert "chartScale(known.concat(prices(scaleCols))" in scale
    assert '"raised"' in scale and "▲" in scale
    # No more min-to-max axis.
    assert "18 + ((v - min) / (max - min)) * 82" not in PANEL
    # Every chart goes through the one scale; Today and Tomorrow together.
    assert "this._priceScale(cols, cols.concat(other))" in PANEL
    assert "this._priceScale(cols, all)" in PANEL
    assert PANEL.count('style="height:${h}%"') == 0
    # The Settings card and the redraw list.
    assert "${this._ceilingCard(t)}" in PANEL
    assert "RESOLUTION, CEILING, GREEN_LINE,\n      PRICE_BASIS, SPOT_CEILING, SPOT_GREEN_LINE, COVERS_EV" in PANEL
    assert 'ceilingTitle: "Price chart"' in PANEL and 'ceilingTitle: "Prisgraf"' in PANEL
    cards = (Path(__file__).parent.parent / "custom_components" / "powerpilot" / "frontend"
             / "powerpilot-cards.js").read_text(encoding="utf-8")
    assert cards.count("...CHART_IDS]") == 4


def test_chart_scale_math():
    """The pure axis, run in node where it is installed."""
    import json
    import re
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    func = re.search(r"const DEFAULT_CEILING[\s\S]*?\n}\n", PANEL).group(0)
    cases = [([0.5, 2.1], 3), ([0.5, 3.4], 3), ([-0.2, 1], 3), ([0.4, 7.2], 3), ([50, 410], 300), ([], 3)]
    script = func + f"console.log(JSON.stringify({json.dumps(cases)}.map(([v, c]) => {{" \
        "const r = chartScale(v, c); return [r.top, r.floor, r.raised, r.lines]; })));"
    out = json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out == [
        [3, 0, False, [0, 1, 2, 3]],
        [4, 0, True, [0, 1, 2, 3, 4]],
        [3, -0.5, False, [0, 1, 2, 3]],
        [8, 0, True, [0, 2, 4, 6, 8]],
        [500, 0, True, [0, 100, 200, 300, 400, 500]],
        [3, 0, False, [0, 1, 2, 3]],
    ]


def test_price_charts_green_line():
    """v0.90.0: a green line at the user's price across every price chart
    (0 = none), drawn over the bars; a line above the ceiling lifts it."""
    assert 'const GREEN_LINE = "number.powerpilot_price_chart_green_line";' in PANEL
    scale = between(PANEL, "  _priceScale(cols, scaleCols = cols) {", "  _barStyle(scale, price) {")
    assert "const green = this._greenLine();" in scale
    assert "Math.max(base, green)" in scale
    assert 'class="np-gridline green"' in scale
    # The grey whole-kr line under the green one is left out.
    assert "!near(v)" in scale
    assert ".np-gridline.green {" in PANEL
    # Settings → Price chart, the stepper may step it, "Off" at 0.
    card = between(PANEL, "  _ceilingCard(t) {", "  _debugCard(t) {")
    assert 'id: green, key: "greenLine"' in card and "offAtZero: true" in card
    assert "[CEILING, GREEN_LINE, SPOT_CEILING, SPOT_GREEN_LINE].includes(entityId)" in PANEL
    assert 'greenLine: "Green line at"' in PANEL and 'greenLine: "Grön linje vid"' in PANEL
    assert 'greenLineOff: "Off"' in PANEL and 'greenLineOff: "Av"' in PANEL


def test_no_redraw_while_a_finger_drags_a_price_chart():
    """v0.90.1: a redraw replaced the chart under the finger after HOLD_MS
    (3 s) and the drag stopped; now redraws wait while a finger drags."""
    assert "const DRAG_HOLD_MS = 60000;" in PANEL
    held = between(PANEL, "  _held() {", "  // The listeners of what was just drawn")
    assert "now - this._drag < DRAG_HOLD_MS" in held and "now - this._pointer < HOLD_MS" in held
    # Both the full redraw and the live patch ask the same question.
    assert PANEL.count("if (this._held())") == 3
    wire = between(PANEL, "    // v0.65.3: drag a finger along the chart", "      // v0.89.0: a mouse leaving the chart")
    assert "this._drag = Date.now();" in wire and "this._drag = 0;" in wire
    # A finger lifted anywhere (or the drag cancelled) lets the page catch up.
    release = between(PANEL, "    this._release = () => {", "    // v0.19.1: an open dropdown")
    assert "this._drag = 0;" in release and "this._catchUp();" in release


def test_a_lifted_finger_takes_the_readout_back_to_now():
    """v0.105.0: like a mouse leaving; only a quick tap stays."""
    assert "const TAP_MS = 400;" in PANEL and "const TAP_MOVE_PX = 10;" in PANEL
    stop = between(PANEL, "      const stop = (ev) => {", "      // The click a browser may send")
    assert "if (read) goHome();" in stop and 'ev.type === "pointercancel"' in stop
    wire = between(PANEL, "  _wire(devices) {", "  _fitReadouts() {")
    assert 'if (ev.pointerType === "mouse") goHome();' in wire


def test_eco_line_always_in_the_price_readout():
    """v0.90.1: a heat pump's Eco line stays in every readout, grey without Eco."""
    lanes = between(PANEL, "  _chartLanes(t, cols) {", "  // A column's lane marks")
    assert 'l.kind === "eco" || l.hours.get(at(c)) > 0' in lanes and "off: !(" in lanes
    readout = between(PANEL, "  _readout(t, col, unit) {", "  // Why there are no prices")
    assert 'class="dev-mark off"' in readout and "col.ecoShown" in readout
    assert "c.ecoShown = true" in PANEL
    assert ".dev-mark.off {" in PANEL


def test_readouts_keep_their_tallest_height():
    """v0.91.1: reading another hour or day never moves the chart."""
    wire = between(PANEL, "  _wire(devices) {", "  _fitReadouts() {")
    assert "this._fitReadouts();" in wire
    fit = PANEL[PANEL.index("  _fitReadouts() {"):]
    fit = fit[:fit.index("\n  }\n") + 4]
    assert "[data-readout]" in fit and "[data-month-readout]" in fit
    assert "this._readout(t, null, unit)" in fit and "this._monthReadout(t, i)" in fit
    assert "node.style.minHeight" in fit and "ResizeObserver" in fit


def test_overview_reports_and_settings_layout():
    """v0.93.0: the Overview keeps the house (with the main fuse under the
    picture), the chargers, energy statistics, plan against outcome, the
    price and the devices; the monthly report has its own Reports tab and
    the automation card opens Settings."""
    body = PANEL[PANEL.index("    } else if (device || this._tab === \"devices\") {"):PANEL.index("    // The EV Smart Charger design (v0.25.0")]
    assert "this._overviewBody(t, house, price, plan, devices)" in body
    # v0.104.0: the standard Overview is the default layout.
    default = between(PANEL, "function overviewDefault(devices) {", "// Every card the Overview")
    order = ['"house"', "`charger:${d.slug}`", '"energy"', '"outcome"', '"price"', '"devices"']
    places = [default.index(name) for name in order]
    assert places == sorted(places)
    card = between(PANEL, "  _overviewCard(t, item, house, price, plan, devices) {", "  // A card's name")
    for call in ("_houseCard(", "_chargerCard(", "_flowCard(", "_outcomeCard(", "_priceCard(", "_devicesCard("):
        assert call in card
    for gone in ("_monthCard(", "_fuseCard(", "_autoCard("):
        assert gone not in body and gone not in card
    assert "_fuseCard(" not in PANEL
    tabs = between(PANEL, "  _tabList(devices) {", "  _tabDevice(devices) {")
    assert "tabs.push({ id: \"reports\" });\n    tabs.push({ id: \"settings\" });" in tabs
    assert 'this._tab === "reports" && !this._simple()' in PANEL
    assert 'reports: "Reports"' in PANEL and 'reports: "Rapporter"' in PANEL
    settings = between(PANEL, "  _settingsTab(t, devices = this._devices()) {", "  _notifyCard(t) {")
    assert "general: () => `${this._autoCard(t, devices)}${this._viewCard(t)}" in settings
    # The report form holds redraws on its own tab.
    assert 'this._report.open && this._tab === "reports"' in PANEL


def test_main_fuse_row_under_the_house_picture():
    """v0.93.0: the main fuse is a row in the house card, not a card; the
    room is per phase; not in Simple (the dashboard house card: only with show_fuse)."""
    iso = between(PANEL, "  _isoCard(t, a, s, flows, labels, others, style) {", "  _isoPrice(t) {")
    assert "${this._fuseRow(t)}" in iso
    row = between(PANEL, "  _fuseRow(t, always = false, head = true) {", "  _loadBalanceCard(t) {")
    assert 'data-part="fuse-row"' in row and "this._simple()" in row
    assert "this._fuseOrder(t, a)" in row
    # v0.99.0: no line for what the chargers can get (v0.98.0); the
    # battery's self-balancing note behind the (i), the legend always shown.
    assert "roomOne" not in PANEL and "roomMany" not in PANEL and "room_a" not in row
    assert "perPhase" not in PANEL and "Fritt utrymme" not in PANEL
    assert '<p class="muted small xp">${f.battery}</p>' in row
    assert '<div class="np-legend">' in row


def test_neon_dark_only_behind_the_picture():
    """v0.93.1: the neon card follows the theme; the dark stage is the
    picture's own."""
    text = panel_text()
    assert ".neon-card .scene.iso {" in text and ".card.neon-card {" not in text


def test_health_line_on_top_of_the_overview():
    """v0.118.0: only while something is wrong, Advanced only; a tap opens
    Settings → Maintenance."""
    body = between(PANEL, "  _overviewBody(t, house, price, plan, devices) {", "  _overviewCard(")
    assert body.index("_overviewEditor") < body.index("this._healthLine(t)") < body.index("_overviewLayout(devices)")
    line = between(PANEL, "  _healthLine(t) {", "  _healthRow(t, f) {")
    assert 'if (!findings.length) return "";' in line
    assert 'this._setupGroup = "maintenance";' in line
    assert 'lineOne: "1 sak att kolla"' in PANEL and 'line: "{n} saker att kolla"' in PANEL
    assert PANEL.count("_healthLine(t)") == 2
