"""The sidebar panel in modules (v0.92.0) and its new cards."""
from __future__ import annotations

import re
import shutil

import custom_components.powerpilot as integration

from .panel_source import FRONTEND, PANEL_FILES, panel_text


def test_every_part_is_loaded_with_the_panels_query():
    entry = (FRONTEND / "powerpilot-panel.js").read_text(encoding="utf-8")
    loaded = set(re.findall(r"import\(`\./(panel/[\w-]+\.js)\$\{Q\}`\)", entry))
    on_disk = {f"panel/{p.name}" for p in (FRONTEND / "panel").glob("*.js")}
    assert loaded == on_disk
    assert set(PANEL_FILES) == on_disk | {"powerpilot-panel.js"}
    assert "const Q = new URL(import.meta.url).search;" in entry
    for path in (FRONTEND / "panel").glob("*.js"):
        text = path.read_text(encoding="utf-8")
        # A part imports another part only with the same query.
        for spec in re.findall(r"import\((.+?)\)", text):
            assert "${Q}" in spec, (path.name, spec)
    # Every part's methods become the panel's own.
    assert "Object.getOwnPropertyNames(Part.prototype)" in entry
    assert "export { PowerPilotPanel, STYLE, TEXT, DEVICE_SECTIONS, GOTO_KEY };" in entry


def test_panel_hash_follows_every_part(tmp_path, monkeypatch):
    copy = tmp_path / "frontend"
    shutil.copytree(FRONTEND, copy)
    monkeypatch.setattr(integration, "FRONTEND_DIR", copy)
    before = integration._panel_hash()
    path = copy / "panel" / "month.js"
    path.write_text(path.read_text(encoding="utf-8") + "\n// changed\n", encoding="utf-8")
    assert integration._panel_hash() != before


def test_health_and_outcome_cards():
    panel = panel_text()
    assert "maintenance: () => `${this._healthCard(t)}" in panel
    default = panel[panel.index("function overviewDefault(devices) {"):]
    assert '"energy", "outcome", "price", "devices"' in default[:400]
    assert '"powerpilot/health"' in panel and '"powerpilot/outcome"' in panel
    for code in ("entity_missing", "entity_unavailable", "entity_unknown", "no_price_sensor",
                 "prices_missing", "tomorrow_missing", "weather_no_forecast", "notify_missing",
                 "meter_stalled", "failing"):
        assert panel.count(f"      {code}: [") == 2, code
    for code in ("solar_less", "solar_more", "house_more", "house_less", "ev_more", "ev_less",
                 "ev_moved", "eco_missed", "eco_extra"):
        assert panel.count(f"        {code}: \"") == 2, code
    assert 'title: "Plan mot utfall"' in panel and 'title: "Hälsa"' in panel
