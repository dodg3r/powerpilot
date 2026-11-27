"""Cars and the car chosen on each charger (pure, v0.17.0)."""
from __future__ import annotations

from custom_components.powerpilot.cars import (
    CarAutoSelect,
    car_matches,
    car_options,
    car_status,
    pick_charger,
    resolve_active,
)


def test_status_and_match():
    assert car_status("home", "connected", True, True) == "connected"
    assert car_status("not_home", "connected", True, True) == "away"
    assert car_status("home", "off", True, True) == "home"
    assert car_status(None, None, False, False) == "unknown"
    assert car_matches("home", "on", True, True)
    assert car_matches("home", None, True, False)
    assert not car_matches(None, None, False, False)
    assert not car_matches("home", "disconnected", True, True)


def test_resolve_active_and_options():
    assert resolve_active("Volvo", ["Volvo", "Saab"]) == "Volvo"
    assert resolve_active("Gäst", ["Volvo"]) == "Guest"
    assert resolve_active("Gone", ["Volvo"]) == "Volvo"
    assert resolve_active("", []) == "Guest"
    assert car_options(["Volvo"]) == ["Guest", "Volvo"]


def test_auto_select_acts_on_one_arrival():
    sel = CarAutoSelect()
    assert sel.arrivals({"Volvo": True}) is None          # first reading only recorded
    assert sel.arrivals({"Volvo": True}) is None          # still matching: no edge
    assert sel.arrivals({"Volvo": False, "Saab": True}) == "Saab"
    assert sel.arrivals({"Volvo": True, "Saab": False}) == "Volvo"
    sel.arrivals({"Volvo": False, "Saab": False})
    assert sel.arrivals({"Volvo": True, "Saab": True}) is None  # two at once


def test_pick_charger():
    assert pick_charger("Volvo", [("garage", "Guest")], {}) == "garage"
    assert pick_charger("Volvo", [("garage", "Volvo")], {}) is None
    chargers = [("a", "Saab"), ("b", "Guest")]
    assert pick_charger("Volvo", chargers, {"Saab": True}) == "b"
    assert pick_charger("Volvo", chargers, {"Saab": False}) == "a"
