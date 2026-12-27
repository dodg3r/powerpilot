"""The dashboard cards and their editors."""
from __future__ import annotations

import pytest

from .conftest import DESKTOP, PHONE

DEVICES = ("pump", "charger", "car", "battery", "solar")
BELOW = ["schedule", "plan", "force", "week", "value"]
CARDS = {
    "heat pump": ("powerpilot-heat-pump-card", {}),
    "charge plan": ("powerpilot-charge-plan-card", {}),
    "charge plan, chart only": ("powerpilot-charge-plan-card", {"chart_only": True}),
    "energy": ("powerpilot-energy-card", {}),
    "price": ("powerpilot-price-card", {"show_plan": True}),
    "price, 15 min spot": ("powerpilot-price-card", {"resolution": "quarter", "price_basis": "spot"}),
    "price, two days": ("powerpilot-price-card", {"two_days": True, "cheapest_hours": 5}),
    "house": ("powerpilot-house-card", {"show_fuse": True}),
    "house, iso": ("powerpilot-house-card", {"style": "iso"}),
    "fuse": ("powerpilot-fuse-card", {}),
    **{f"device {slug}": ("powerpilot-device-card", {"device": slug, "below": BELOW}) for slug in DEVICES},
    **{f"whole {slug}": ("powerpilot-device-card", {"device": slug, "whole": True}) for slug in DEVICES},
}
TYPES = sorted({tag for tag, _ in CARDS.values()})


@pytest.mark.parametrize("view", ["advanced", "simple"])
@pytest.mark.parametrize("width", [DESKTOP, PHONE])
def test_every_card_draws(show, width, view):
    shown = show([[tag, config] for tag, config in CARDS.values()], width=width, view=view)
    shown.check()
    assert shown.page.evaluate("tooWide()") == []
    empty = shown.page.evaluate("""() => home.shown
      .map((card, i) => [i, card.shadowRoot.querySelectorAll(".card, .hero").length, card.getBoundingClientRect().height])
      .filter(([, parts, height]) => !parts || height < 60)""")
    assert [list(CARDS)[number] for number, *_ in empty] == []


@pytest.mark.parametrize("language", ["sv", "en"])
def test_every_editor_draws(show, language):
    shown = show([[f"{tag}-editor", {}] for tag in TYPES], language=language)
    shown.check()
    fields = shown.page.evaluate(
        "home.shown.map((n) => n.shadowRoot.querySelectorAll('select, input').length)")
    assert all(fields), dict(zip(TYPES, fields))


def test_an_editor_changes_its_card(show):
    shown = show([["powerpilot-device-card-editor", {}]])
    page = shown.page
    page.evaluate("""() => { window.changed = [];
      home.shown[0].addEventListener("config-changed", (ev) => window.changed.push(ev.detail.config)); }""")
    page.locator('select[data-key="device"]').select_option("battery")
    page.locator('input[data-key="whole"]').check()
    assert page.evaluate("window.changed.at(-1)") == {"device": "battery", "whole": True}
    shown.check()


def test_cards_are_offered_in_the_card_picker(show):
    shown = show([["powerpilot-price-card", {}]])
    offered = shown.page.evaluate("window.customCards.map((c) => c.type)")
    assert sorted(offered) == TYPES


def test_cards_in_a_small_house(show):
    """A card without its device says so and never breaks the dashboard."""
    shown = show([[tag, {}] for tag in TYPES], house="small")
    shown.check()


def test_a_tap_on_a_device_opens_its_tab(show):
    shown = show([["powerpilot-device-card", {"device": "battery"}]])
    shown.page.locator('[data-open-device="battery"]').click(position={"x": 5, "y": 5})
    shown.check()
    assert shown.page.evaluate("location.pathname") == "/powerpilot"
    assert shown.page.evaluate("localStorage.getItem('powerpilot-device')") == "battery"
