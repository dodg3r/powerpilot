"""The sidebar panel's source (v0.92.0: split in modules under frontend/panel/).

Tests that look for a text in the page read all of its files, in the order
they had as one file, so a slice from one method to the next still works.
"""
from __future__ import annotations

from pathlib import Path

FRONTEND = Path(__file__).parent.parent / "custom_components" / "powerpilot" / "frontend"
PANEL_FILES = (
    "panel/core.js", "panel/text.js", "powerpilot-panel.js", "panel/house.js",
    "panel/chart.js", "panel/prices.js", "panel/day.js", "panel/energy.js",
    "panel/settings.js", "panel/controls.js", "panel/devices.js",
    "panel/heat-pump.js", "panel/ev.js", "panel/battery.js", "panel/solar.js",
    "panel/simple.js", "panel/month.js", "panel/device-tab.js", "panel/outcome.js",
    "panel/overview.js", "panel/device-settings.js", "panel/style.js",
)


def panel_text() -> str:
    """Every file of the panel, joined."""
    return "\n".join((FRONTEND / name).read_text(encoding="utf-8") for name in PANEL_FILES)


def between(text: str, start: str, end: str) -> str:
    """``text`` from ``start`` up to ``end``, never past the end of the part
    file ``start`` is in (v0.102.2: a method's neighbour may now sit in
    another file)."""
    i = text.index(start)
    stop = text.find("\n}\n", i)
    j = text.find(end, i)
    if stop == -1:
        stop = len(text)
    return text[i:j if 0 <= j < stop else stop]
