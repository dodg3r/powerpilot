"""Cars and the car chosen on each charger (pure, v0.17.0)."""
from __future__ import annotations

from custom_components.powerpilot.cars import (
    CarAutoSelect,
    car_matches,
    car_options,
    car_status,
    match_known,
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


def test_silent_sensors_say_nothing_of_the_car():
    """v0.122.0: None is not "away"."""
    assert match_known("home", "connected", True, True) is True
    assert match_known("not_home", "unavailable", True, True) is False
    assert match_known("home", "unavailable", True, True) is None
    assert match_known(None, "unknown", False, True) is None
    assert match_known(None, None, False, False) is False


def test_a_dropout_is_no_departure_and_its_end_no_arrival():
    select = CarAutoSelect()
    select.arrivals({"Volvo": True, "Tesla": False})
    assert select.arrivals({"Volvo": None, "Tesla": False}) is None
    assert select.matched["Volvo"] is True
    assert select.arrivals({"Volvo": True, "Tesla": False}) is None
    # The charger says nobody is plugged in: a silent car has left, so its
    # return is an arrival.
    assert select.arrivals({"Volvo": None, "Tesla": False}, unplugged=True) is None
    assert select.matched["Volvo"] is False
    assert select.arrivals({"Volvo": True, "Tesla": False}) == "Volvo"
    # Kept over a restart.
    fresh = CarAutoSelect()
    fresh.load(select.dump())
    fresh.arrivals({"Volvo": None, "Tesla": None})
    assert fresh.matched == {"Volvo": True, "Tesla": False}
