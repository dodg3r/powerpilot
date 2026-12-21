"""The user's own Overview (v0.104.0): an edit mode on the Overview picks
which cards show and in which order, kept per Home Assistant user."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from .panel_source import FRONTEND, PANEL_FILES, between, panel_text

PANEL = panel_text()
NODE = shutil.which("node")


def _run(tmp_path, script: str):
    """Run ``script`` against panel/core.js (pure helpers) in node."""
    core = tmp_path / "core.mjs"
    core.write_text((FRONTEND / "panel" / "core.js").read_text(encoding="utf-8"), encoding="utf-8")
    main = tmp_path / "main.mjs"
    main.write_text("import * as C from './core.mjs';\n" + script, encoding="utf-8")
    out = subprocess.run([NODE, str(main)], capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout)


DEVICES = [
    {"slug": "vp", "type": "heat_pump"},
    {"slug": "box", "type": "ev_charger"},
    {"slug": "bat", "type": "battery"},
    {"slug": "car", "type": "car"},
]


def test_overview_part_is_loaded():
    assert "panel/overview.js" in PANEL_FILES
    assert "import(`./panel/overview.js${Q}`)" in PANEL


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_default_layout_is_the_standard_overview(tmp_path):
    got = _run(tmp_path, f"console.log(JSON.stringify(C.overviewLayout(null, {json.dumps(DEVICES)})));")
    assert [c["id"] for c in got] == ["house", "charger:box", "energy", "outcome", "price", "devices"]


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_saved_layout_is_made_safe(tmp_path):
    saved = [
        {"id": "price"},
        {"id": "device:vp", "below": ["week", "value", "plan"]},
        {"id": "price"},  # twice
        {"id": "device:gone", "below": ["plan"]},  # a removed device
        {"id": "charger:box"},
        {"id": "device:car", "below": ["plan"]},  # a car has no parts
        {"id": "nonsense"},
        None,
    ]
    got = _run(tmp_path, f"console.log(JSON.stringify(C.overviewLayout({json.dumps(saved)}, {json.dumps(DEVICES)})));")
    assert got == [
        {"id": "price"},
        {"id": "device:vp", "below": ["plan", "week"]},
        {"id": "charger:box"},
        {"id": "device:car", "below": []},
    ]


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_catalog_and_move(tmp_path):
    script = f"""
const cat = C.overviewCatalog({json.dumps(DEVICES)}).map((c) => c.id);
const list = [{{id: "a"}}, {{id: "b"}}, {{id: "c"}}];
console.log(JSON.stringify({{
  cat,
  up: C.overviewMove(list, 2, 1).map((x) => x.id),
  drag: C.overviewMove(list, 0, 2).map((x) => x.id),
  edge: C.overviewMove(list, 0, -1).map((x) => x.id),
}}));"""
    got = _run(tmp_path, script)
    assert got["cat"] == ["house", "energy", "outcome", "price", "devices", "month", "charger:box",
                          "device:vp", "device:box", "device:bat", "device:car"]
    assert got["up"] == ["a", "c", "b"]
    assert got["drag"] == ["b", "c", "a"]
    assert got["edge"] == ["a", "b", "c"]


def test_kept_per_user_like_the_view():
    assert 'const OVERVIEW_DATA_KEY = "powerpilot_overview";' in PANEL
    saved = between(PANEL, "  _overviewSaved() {", "  _keepOverview(user, value) {")
    assert 'type: "frontend/get_user_data", key: OVERVIEW_DATA_KEY' in saved
    assert "window.localStorage.getItem(OVERVIEW_KEY + user)" in saved
    save = between(PANEL, "  async _saveOverview(layout) {", "  _overviewLayout(devices) {")
    assert 'type: "frontend/set_user_data", key: OVERVIEW_DATA_KEY, value: layout' in save


def test_edit_mode_only_on_the_advanced_overview():
    button = between(PANEL, "  _overviewEditButton(t) {", "  // The Overview: the editor")
    assert 'this._tab !== "overview" || this._simple()' in button
    assert "${this._overviewEditButton(t)}" in PANEL
    # The Simple view keeps its fixed cards.
    simple = PANEL[PANEL.index("    } else if (this._simple()) {"):PANEL.index("    } else if (device || this._tab === \"devices\") {")]
    assert "_overviewBody" not in simple and "${this._chargerCards(t, devices)}" in simple
    # Leaving the tab leaves the edit mode.
    assert "this._ovEdit = false;" in PANEL


def test_editor_and_device_card():
    editor = between(PANEL, "  _overviewEditor(t, devices) {", "  // The editor's buttons")
    for part in ("data-ov-move=", "data-ov-remove=", "data-ov-add=", "data-ov-below=", "data-ov-reset", 'draggable="true"'):
        assert part in editor
    card = between(PANEL, "  _overviewCard(t, item, house, price, plan, devices) {", "  // A card's name")
    assert "this._deviceCard(t, device)" in card and "data-open-device" in card
    assert "this._deviceSection(t, device, key)" in card
    # No redraw while a card is dragged.
    assert "this._ovDrag !== null && this._ovDrag !== undefined" in PANEL
    # The editor changes nothing but the user's own layout.
    wire = between(PANEL, "  _wireOverview(devices) {", "\n}\n")
    assert "callService" not in wire and "callService" not in editor
    # Texts in both languages.
    assert 'title: "Customise the Overview"' in PANEL and 'title: "Anpassa översikten"' in PANEL
