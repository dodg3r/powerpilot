"""The dashboard cards (v0.53.0)."""
from __future__ import annotations

import json
from pathlib import Path

from custom_components.powerpilot.const import VERSION
from .panel_source import between, panel_text

ROOT = Path(__file__).parent.parent / "custom_components" / "powerpilot"


def test_cards_file_reuses_the_panel():
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = panel_text()
    assert "export { PowerPilotPanel" in panel
    for tag in ("powerpilot-heat-pump-card", "powerpilot-charge-plan-card", "powerpilot-energy-card",
                "powerpilot-price-card"):
        assert f'"{tag}"' in cards
        assert f'"{tag}-editor"' in cards
    assert "window.customCards" in cards
    assert "getConfigElement" in cards and "getStubConfig" in cards
    # Display only: a card never calls a service.
    assert "callService" not in cards


def test_cards_url_and_version():
    from custom_components.powerpilot import cards_url

    url = cards_url("abcd1234", "0f0f0f0f")
    assert url == f"/powerpilot_static/powerpilot-cards.js?v={VERSION}&h=abcd1234&c=0f0f0f0f"
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == VERSION


def test_cards_follow_the_theme_unless_asked():
    """v0.65.2: the cards follow the Home Assistant theme by default; the
    editor's appearance: powerpilot keeps the page's design."""
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = panel_text()
    assert '.shell.embed.ha {' in cards and "--ppx-accent: var(--primary-color" in cards
    assert 'this._config.appearance === "powerpilot" ? "" : " ha"' in cards
    assert 'data-key="appearance"' in cards
    assert "appearanceTheme" in cards and "Home Assistants tema" in cards
    # The page itself keeps its design.
    assert ".ha" not in panel.split("const STYLE")[1].split("`;")[0].replace(".shell.embed.ha", "")


def test_simple_and_advanced_view():
    """v0.66.0: the view is kept per user in the frontend's user data, the
    lock is PowerPilot's own switch and the cards can follow or pick it."""
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = panel_text()
    assert '"frontend/get_user_data"' in panel and '"frontend/set_user_data"' in panel
    assert 'const VIEW_LOCK = "switch.powerpilot_simple_view_lock"' in panel
    # The page may only switch the lock for an administrator.
    assert "(entityId === VIEW_LOCK && this._admin())" in panel
    for key in ("simple", "advanced", "lock", "lockNote"):
        assert panel.count(f"      {key}: ") >= 2
    assert 'data-key="view"' in cards and 'this._config.view === "simple"' in cards


def test_house_card():
    """v0.78.0: the Overview's house picture as a card, live like the page,
    with the house style the page's or its own."""
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = panel_text()
    assert '"powerpilot-house-card"' in cards and '"powerpilot-house-card-editor"' in cards
    house = cards.split("class PowerPilotHouseCard")[1].split("\nclass ")[0]
    assert "_wantsLive() { return true; }" in house
    assert "this._houseCard(" in house
    assert 'data-key="style"' in cards and 'const HOUSE_STYLES = ["neon", "iso"]' in cards
    # The page and the card read the style through one method.
    assert "const style = this._houseStyle();" in panel
    assert "PowerPilot huset" in cards
    # v0.84.0: only Neon glass and the 3D house; a removed style draws Neon.
    assert "_gabledArt" not in panel and "_villaPainting" not in panel
    assert 'const HOUSE_STYLE_KEYS = ["neon", "iso"];' in panel
    assert 'HOUSE_STYLE_KEYS.includes(style) ? style : "neon"' in panel


def test_charge_plan_action_line_is_short():
    """v0.78.0: "Laddare av" instead of "Ställer in laddaren på av"."""
    panel = panel_text()
    assert 'sets: "Laddare {a}",' in panel and 'sets: "Charger {a}",' in panel
    assert "Ställer in laddaren" not in panel


def test_charge_plan_card_chart_only():
    """v0.80.0: the charge plan card can show its chart alone."""
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = panel_text()
    plan = cards.split("class PowerPilotChargePlanCard")[1].split("\nclass ")[0]
    assert 'this._config.chart_only === true' in plan
    assert 'data-key="chart_only"' in cards
    assert "Bara grafen" in cards and "Chart only" in cards
    body = panel.split("  _evPlanCard(t, d, chartOnly = false) {")[1].split("\n  _evChart(")[0]
    only = body.split("if (chartOnly) {")[1].split("\n    }")[0]
    # The chart (readout and legend live in it), no stats tiles.
    assert "${chart" in only and "stats" not in only


def test_house_card_fuse_row_is_an_option():
    """v0.96.0: the house card shows the main fuse row only with show_fuse
    (off by default), then also in the Simple view, and follows the fuse
    sensor live."""
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    card = cards[cards.index("class PowerPilotHouseCard"):].split("\nclass ")[0]
    assert "this._config.show_fuse === true" in card
    assert "super._fuseRow(t, true)" in card
    assert "[FUSE]" in card
    assert 'data-key="show_fuse"' in cards
    assert "showFuse:" in cards.split("sv: {")[1]
    panel = panel_text()
    assert "_fuseRow(t, always = false, head = true)" in panel
    assert "this._simple() && !always" in panel


def test_device_card():
    """v0.103.0: any device's header from its tab as a card, with the tab's
    own cards under it on request; a tap opens the device's tab."""
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = panel_text()
    assert '"powerpilot-device-card"' in cards and '"powerpilot-device-card-editor"' in cards
    device = cards.split("class PowerPilotDeviceCard")[1].split("\nclass ")[0]
    assert "static get anyDevice() { return true; }" in device
    # The same header as the device's tab, for every type.
    assert "this._deviceCard(t, device)" in device and "data-open-device" in device
    # v0.104.0: its parts come from the panel's _deviceSection (shared with
    # the Overview's device card).
    assert "this._deviceSection(t, device, key)" in device
    section = between(panel, "  _deviceSection(t, device, key) {", "  // v0.99.0: one header")
    for call in ("this._scheduleCard(", "this._evPlanCard(", "this._batteryPlanCard(", "this._hpWeekCard(",
                 "this._weeklyPlanner(", "this._batteryValueCard(", "this._solarValueCard("):
        assert call in section
    # The weekly planner (PowerPilot's own settings) only in Advanced.
    assert 'if (key === "week") {\n      if (this._simple()) return "";' in section
    assert 'heat_pump: ["schedule", "plan", "week"]' in panel and 'solar: ["value"]' in panel
    assert "DEVICE_SECTIONS, GOTO_KEY } = await import(PANEL_URL)" in cards
    assert 'data-below="${k}"' in cards and "PowerPilot enhet" in cards
    # A narrow card stacks by its own width.
    assert "container-type: inline-size" in cards and "@container (max-width: 560px)" in cards
    # The charge plan keeps its car / level stats only without a header.
    assert "const card = !!this._config && !this._withHero;" in panel
    # Display only otherwise: the card itself calls no service.
    assert "callService" not in cards


def test_device_card_schedule_and_narrow_week():
    """v0.107.0: a heat pump's Auto / Manual on the device card (Advanced
    only, only where its schedule is used) and the weekly planner one card
    per day while the card is narrow."""
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = panel_text()
    assert 'if (key === "schedule") {' in panel
    assert 'if (this._simple() || type !== "heat_pump" || !this._hpUsesSchedule(device)) return "";' in panel
    assert 'this._segmented(this._hpId(device, "select", "schedule_mode"), h.schedules)' in panel
    assert panel.count('schedule: "Auto / Manual"') == 1 and panel.count('schedule: "Auto / Manuellt"') == 1
    narrow = cards.split("@container (max-width: 768px) {")[1].split("}\n  }")[0]
    assert ".device-card .wp-grid { display: none; }" in narrow
    assert ".device-card .wp-mobile { display: flex;" in narrow
    # The card still asks for its section's whole width.
    assert "getGridOptions() { return { columns: 12, min_columns: 6 }; }" in cards


def test_device_card_force_charging():
    """v0.108.0 / v0.109.0: a charger's Controls card from its tab (Stop
    charging and Force charging, grey like the tab) under its device card,
    after its plan; in Simple without Stop charging."""
    panel = panel_text()
    assert 'ev_charger: ["plan", "force", "week"]' in panel
    section = between(panel, "  _deviceSection(t, device, key) {", "  _deviceCard(t, device) {")
    force = section.split('if (key === "force") {')[1].split('if (key === "week")')[0]
    assert "return this._evControlsCard(t, device, !this._simple());" in force
    assert "_forceBox" not in force
    controls = between(panel, "  _evControlsCard(t, d, withStop = true) {", "  _evSettingsCard(t, d) {")
    assert 'withStop ? `' in controls and 'id("switch", "stop")' in controls
    assert 'id("switch", "boost")' in controls and 'step("boost_amps", c.currentCap, t.groups.current)' in controls
    settings = between(panel, "  _evSettingsCard(t, d) {", "  _carSetup(")
    assert "${this._evControlsCard(t, d)}" in settings
    # The Overview's charger card keeps its own coloured box.
    card = between(panel, "  _chargerCard(t, d) {", "  _chargeBadge(t, d, info, color) {")
    assert card.count("${this._forceBox(t, d)}") == 1
    assert 'plan: "Plan", force: "Controls", week:' in panel
    assert 'plan: "Plan", force: "Styrning", week:' in panel


def test_fuse_card():
    """v0.111.0: the main fuse as a device header, for stacking with the
    device cards."""
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = panel_text()
    assert '"powerpilot-fuse-card"' in cards and '"powerpilot-fuse-card-editor"' in cards
    assert "[PowerPilotFuseCard, \"fuse\"]" in cards
    card = between(cards, "class PowerPilotFuseCard", "/* ---------- the visual editor")
    assert "this._loadBalanceCard(t) || this._message(cardText(this._hass).noFuse)" in card
    assert "[HOUSE, FUSE]" in card
    fuse = between(panel, "  _loadBalanceCard(t) {", "  _fuseOrder(t, a) {")
    # The shared header, the most loaded phase, the bars without their head
    # and in Simple too.
    assert "this._hero({" in fuse and 'icon: "mdi:fuse"' in fuse
    assert "Number(p.grid_a) > Number(m.grid_a)" in fuse
    assert "this._fuseRow(t, true, false)" in fuse
    assert "load > 100" in fuse and "load >= 80" in fuse
    hero = between(panel, "  _heroCard(t, device, a, tileHtml, live = {}) {", "  _hero(o) {")
    assert "return this._hero({" in hero
    for lang in ("Load balancing lowers the chargers when needed", "Lastbalanseringen sänker laddarna vid behov",
                 "Most loaded phase {phase}", "Mest belastade fasen {phase}"):
        assert lang in panel


def test_solar_value_prices_as_tiles():
    """v0.111.0: the buy and sell price now are tiles, not a "Now:" line."""
    panel = panel_text()
    card = between(panel, "  _solarValueCard(t) {", "  _solarSetup(t) {")
    assert "tiles.push([s.useNow, this._priceText(buy, unit)], [s.sellNow, this._priceText(h.export_price, unit)])" in card
    assert card.index("s.useNow") < card.index("s.usedToday")
    assert "priceNow" not in panel
    for text in ('useNow: "Use now"', 'sellNow: "Sell now"', 'useNow: "Använda nu"', 'sellNow: "Sälja nu"'):
        assert text in panel


def test_a_redraw_keeps_the_cards_height():
    """v0.119.0: WebKit lays out the device card (a size container) without
    its content first; without the held height the dashboard jumps up."""
    entry = (ROOT / "frontend" / "powerpilot-panel.js").read_text(encoding="utf-8")
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    swap = entry.split("  _swap(html, wire) {")[1].split("\n  }\n")[0]
    hold = swap.index("this.style.minHeight = `${height}px`")
    put = swap.index("this.shadowRoot.innerHTML = html")
    laid_out = swap.index("shell.getBoundingClientRect()")
    assert hold < put < swap.index("wire();") < laid_out < swap.index('this.style.minHeight = ""')
    assert entry.count("this.shadowRoot.innerHTML =") == 1
    assert "this._swap(`" in entry and "this._swap(`" in cards


def test_plan_cards_show_the_price_now():
    """v0.119.0: the price now at the top right of every plan chart."""
    panel = panel_text()
    for title in ("e", "h", "b"):
        assert f"${{this._planHead({title}.title)}}" in panel


def test_device_card_shows_the_whole_device():
    """v0.121.0: `whole` draws the device's tab with the tab's own method,
    so the card follows the tab; Simple leaves the settings out."""
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = panel_text()
    device = between(cards, "class PowerPilotDeviceCard", "class PowerPilotFuseCard")
    assert "_whole() { return this._config.whole === true; }" in device
    assert "this._whole() ? this._deviceWhole(t, device)" in device
    # It follows what the tab follows.
    assert "this._whole() ? this._deviceTabIds(d, this._devices())" in device
    assert "if (device) return this._deviceTabIds(device, devices);" in panel
    # A value goes to its setting in the card; what is set once to the page.
    assert "this._whole() && !this._isSetupAnchor(anchor)" in device
    assert "super._goSetting(slug, anchor, devices);" in device
    simple = between(panel, "  _deviceWhole(t, device) {", "    // v0.99.0: every device tab in the same order")
    assert "if (this._simple()) {" in simple and "this._deviceSection(t, device, key)" in simple
    # The editor: the parts under the picture are picked only without it.
    assert 'data-key="whole"' in cards and "this.card.anyDevice && cfg.whole !== true" in cards
    assert 'whole: "Show the whole device"' in cards and 'whole: "Visa hela enheten"' in cards
