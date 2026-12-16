"""The sidebar panel's source (v0.92.0: split in modules under frontend/panel/).

Tests that look for a text in the page read all of its files, in the order
they had as one file, so a slice from one method to the next still works.
"""
from __future__ import annotations

from pathlib import Path

FRONTEND = Path(__file__).parent.parent / "custom_components" / "powerpilot" / "frontend"
PANEL_FILES = (
    "panel/core.js", "panel/text.js", "powerpilot-panel.js", "panel/house.js",
    "panel/prices.js", "panel/settings.js", "panel/devices.js", "panel/month.js",
    "panel/device-tab.js", "panel/outcome.js", "panel/style.js",
)


def panel_text() -> str:
    """Every file of the panel, joined."""
    return "\n".join((FRONTEND / name).read_text(encoding="utf-8") for name in PANEL_FILES)
