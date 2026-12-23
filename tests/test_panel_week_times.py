"""The weekly planners' times: picked, held and typed, and a run that passes
midnight."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from .panel_source import FRONTEND, between, panel_text

PANEL = panel_text()
NODE = shutil.which("node")


def _core(tmp_path, expression: str):
    core = tmp_path / "core.mjs"
    core.write_text((FRONTEND / "panel" / "core.js").read_text(encoding="utf-8"), encoding="utf-8")
    main = tmp_path / "main.mjs"
    main.write_text(
        f"import * as C from './core.mjs';\nconsole.log(JSON.stringify({expression}));", encoding="utf-8"
    )
    out = subprocess.run([NODE, str(main)], capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_a_typed_time_is_the_nearest_quarter(tmp_path):
    cases = {
        "14:00": "14:00", "14": "14:00", "9": "09:00", "930": "09:30", "1430": "14:30",
        "14.05": "14:00", "14:08": "14:15", "14:53": "15:00", " 7:10 ": "07:15",
        "00:00:00": "00:00",
        # Never into the next day, which would be this day's first minute.
        "23:59": "23:45",
        "24:00": "", "12:60": "", "": "", "--:--": "", "abc": "",
    }
    got = _core(tmp_path, f"{json.dumps(list(cases))}.map(C.quarterTime)")
    assert dict(zip(cases, got)) == cases


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_a_run_that_passes_midnight(tmp_path):
    pairs = [["06:00", "22:00"], ["20:00", "04:00"], ["20:00", "00:00"], ["08:00", "08:00"], ["00:00", "00:00"]]
    got = _core(tmp_path, f"{json.dumps(pairs)}.map(([a, b]) => C.passesMidnight(a, b))")
    assert got == ["", "next", "midnight", "next", "midnight"]


def test_only_the_stop_time_has_the_line_under_it():
    week = between(PANEL, "  _hpWeekCard(t, d) {", "  _hpChart(")
    assert week.count("next(day)") == 1
    assert 'midnight: "midnatt"' in PANEL and 'midnight: "midnight"' in PANEL


def test_times_change_only_powerpilots_own_selects():
    """Every way to set a time ends in _selectOption, which checks that the
    entity is PowerPilot's own and offers the option."""
    times = between(PANEL, "  async _setTime(ent, value) {", "  // ``spec``: title, sub")
    assert "this._selectOption(ent, value)" in times
    assert "callService" not in times


def test_every_device_has_a_dot():
    assert "cdot none" not in PANEL
    assert "return this._deviceColor(d) || DEVICE_COLORS[d.type] || DEVICE_COLORS.other;" in PANEL
