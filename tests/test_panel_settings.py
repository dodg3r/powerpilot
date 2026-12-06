"""The Settings tab of the panel."""
from __future__ import annotations

from pathlib import Path

PANEL = (Path(__file__).parent.parent / "custom_components" / "powerpilot" / "frontend"
         / "powerpilot-panel.js").read_text(encoding="utf-8")


def test_recent_notices_keep_their_scroll_position():
    """v0.74.2: a redraw does not send the notice list back to the top."""
    assert '<div class="notice-list" data-keep-scroll="notices">' in PANEL
    render = PANEL[PANEL.index("  _render() {"):PANEL.index("  _wire(devices) {")]
    saved = render.index('querySelectorAll("[data-keep-scroll]")')
    drawn = render.index("this.shadowRoot.innerHTML = `")
    restored = render.index('querySelectorAll("[data-keep-scroll]")', drawn)
    assert saved < drawn < restored
    assert "el.scrollTop = top" in render
