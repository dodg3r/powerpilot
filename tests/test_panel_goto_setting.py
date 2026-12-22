"""A tap on a value that is a setting goes to its group (v0.112.0)."""
from __future__ import annotations

from pathlib import Path

from .panel_source import between, panel_text

PANEL = panel_text()
CARDS = (Path(__file__).parent.parent / "custom_components" / "powerpilot" / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")


def test_groups_carry_anchors():
    assert '_group(title, body, anchor = "")' in PANEL
    assert 'data-anchor="${anchor}"' in PANEL
    assert '`, "onoff") : "";' in PANEL
    assert '${entityNote}`, "eco");' in PANEL
    assert 'this._group(g.planner, rows, "planner")' in PANEL
    assert '<p class="muted small xp">${p.note}</p>`, "priority");' in PANEL
    assert 'anchor: "week",' in PANEL
    assert 'data-anchor="${spec.anchor}"' in PANEL


def test_values_that_are_settings_go_there():
    # Heat pump plan: run hours, price limit, Eco max; Eco tile in the header.
    assert PANEL.count('this._gotoAttr(d.slug, "onoff")') == 2
    assert 'this._gotoAttr(d.slug, "eco")' in PANEL
    assert 'this._gotoAttr(device.slug, "eco")' in PANEL
    # Charge plan: ready by, target, priority (the car's); ring target.
    assert PANEL.count('this._gotoAttr(d.slug, "week")') == 2
    assert 'this._gotoAttr(car, "priority")' in PANEL
    assert 'this._gotoAttr(device.slug, "week")' in PANEL
    # Battery: usable above the lowest level.
    assert 'this._gotoAttr(device.slug, "planner")' in PANEL
    # Stats and tiles take the third item.
    assert "([label, value, go]) => `<div${go || \"\"}>" in PANEL
    assert '`<div class="tile"${go || ""}>' in PANEL


def test_the_page_scrolls_and_glows():
    attr = between(PANEL, "  _gotoAttr(slug, anchor) {", "  // v0.112.1: Home Assistant draws")
    assert "slug && !this._simple()" in attr
    show = between(PANEL, "  _showGoto() {", "  // v0.91.1: a chart's readout")
    assert 'this._scrollTo(go.anchor, reduce || go.waited ? "auto" : "smooth");' in show
    assert 'this._scrollTo(go.anchor, "auto", true), 700);' in show
    assert 'node.classList.add("goto-flash")' in show
    assert "Date.now() > go.until" in show
    assert "this._showGoto();" in PANEL
    assert "ev.stopPropagation();" in PANEL
    assert ".goto-flash { animation: goto-flash" in PANEL


def test_cards_hand_it_to_the_page():
    go = between(CARDS, "  _goSetting(slug, anchor, devices) {", "  // The card's title")
    assert "window.localStorage.setItem(GOTO_KEY, anchor)" in go and "this._openDevice(slug, devices)" in go
    # v0.114.0: what is set once is on the Settings tab.
    assert 'if (this._isSetupAnchor(anchor)) this._openPage(slug, "settings");' in go
    assert "GOTO_KEY } = await import(PANEL_URL)" in CARDS
    render = between(PANEL, "  _render() {", "    const t = this._t();")
    assert 'this._tab !== "card"' in render and "window.localStorage.removeItem(GOTO_KEY)" in render


def test_a_page_opened_from_a_card_waits_until_it_is_shown():
    # v0.112.1: Home Assistant draws a panel before it attaches it, so the
    # first draw found the group but could not scroll to it.
    show = between(PANEL, "  _showGoto() {", "  _keepFlash() {")
    assert "!this.isConnected || !node.getClientRects().length" in show
    assert "this._gotoTimer = window.setTimeout(" in show
    connected = between(PANEL, "  connectedCallback() {", "  disconnectedCallback() {")
    assert "this._showGoto();" in connected
    # The glow lasts over a redraw.
    flash = between(PANEL, "  _keepFlash() {", "  // v0.91.1: a chart's readout")
    # It scrolls the element that really scrolls, not only the window.
    scroll = between(PANEL, "  _scrollTo(anchor, behavior, onlyIfOff = false) {", "  _keepFlash() {")
    assert "/(auto|scroll|overlay)/.test(style.overflowY)" in scroll
    assert "el.getRootNode().host" in scroll and "document.scrollingElement" in scroll
    assert "node.style.animationDelay = `-${gone}ms`;" in flash
    assert "this._keepFlash();" in show


def test_priority_only_with_two_chargers_or_more():
    # v0.112.1: the priority ranks chargers at the main fuse; with one
    # charger neither the charge plan's Priority nor the car's setting shows.
    many = between(PANEL, "  _manyChargers() {", "  // A car's priority at the main fuse")
    assert '.filter((d) => d.type === "ev_charger").length > 1' in many
    assert 'const priority = this._manyChargers() ? this._priorityText(t, a) : "";' in PANEL
    assert 'if (!this._hass.states[id] || !this._manyChargers()) return "";' in PANEL
