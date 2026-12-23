"""The price now: the same figure as in the charts (v0.121.0)."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from .panel_source import FRONTEND, between, panel_text

PANEL = panel_text()
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_the_hours_own_row_wins_over_the_rounded_state(tmp_path):
    """2.1347 is 2.13; the state, 2.135, would be shown as 2.14."""
    (tmp_path / "core.mjs").write_text((FRONTEND / "panel" / "core.js").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "main.mjs").write_text(
        """import { buyPriceAt } from './core.mjs';
const at = Date.parse("2026-12-23T08:00:00+01:00");
const hours = [{ start: "2026-12-23T08:00:00+01:00", price: 2.1347 }];
const p = (state, attributes = {}) => ({ state, attributes });
console.log(JSON.stringify([
  buyPriceAt(p("2.135", { hours }), at), buyPriceAt(p("2.135", { hours }), at + 3600e3),
  buyPriceAt(p("0"), at), buyPriceAt(p("unavailable"), at), buyPriceAt(p("unknown", { hours: [] }), at),
  buyPriceAt(undefined, at)]));
""", encoding="utf-8")
    out = subprocess.run([NODE, str(tmp_path / "main.mjs")], capture_output=True, text=True, check=True, timeout=60)
    assert json.loads(out.stdout) == [2.1347, 2.135, 0, None, None, None]


def test_every_price_now_uses_it():
    now = between(PANEL, "  _nowPrice(price, quarter = false) {", "  _nowPriceTag(")
    assert "return this._buyNow(price);" in now and "buyPriceAt(price, this._hourStart())" in now
    assert "const buy = this._buyNow(price);" in between(PANEL, "  _isoPrice(t) {", "  _solarStrip(t, a) {")
    assert "const buy = this._buyNow(price);" in between(PANEL, "  _solarValueCard(t) {", "  _solarSetup(t) {")
    assert "Number(price.state)" not in PANEL
