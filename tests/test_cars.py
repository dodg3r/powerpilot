"""Cars and the car chosen on each charger (pure, v0.17.0)."""
from __future__ import annotations

from custom_components.powerpilot.cars import (
    CarAutoSelect,
    GUEST_WAIT_S,
    GuestPick,
    car_matches,
    car_options,
    car_status,
    level_state,
    match_known,
    pick_charger,
    resolve_active,
    surely_away,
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


def test_silent_sensors_read_unknown_not_away():
    """v0.123.0"""
    assert car_status("unavailable", "unavailable", True, True) == "unknown"
    assert car_status("unknown", "off", True, True) == "unknown"
    assert car_status("unavailable", "connected", True, True) == "connected"
    assert car_status("home", "unavailable", True, True) == "home"
    assert surely_away("not_home", True) and surely_away("Work", True)
    assert not surely_away("home", True)
    assert not surely_away("unavailable", True) and not surely_away(None, True)
    assert not surely_away("not_home", False)


def test_level_state():
    """v0.124.0"""
    assert level_state(100, None, 80) == ("full", None)
    assert level_state(90, 90, 80) == ("full", None)            # its own limit
    assert level_state(80, None, 80) == ("target", 80)
    assert level_state(85, 90, 100) is None
    assert level_state(79, None, 80) is None
    assert level_state(79, None, 80, reached=True) == ("target", 80)
    assert level_state(None, None, 80) is None and level_state(50, None, None) is None
    assert level_state(None, None, None, full=True) == ("full", None)
    # An estimate promises no full car.
    assert level_state(100, 90, 80, remembered=True) == ("target", 80)
    assert level_state(95, 90, 100, remembered=True) == ("target", 90)


def test_guest_picked_by_itself():
    pick = GuestPick()
    assert pick.update(0, False, "Volvo", True) is None
    assert pick.update(10, True, "Volvo", True) is None
    assert pick.update(10 + GUEST_WAIT_S - 1, True, "Volvo", True) is None
    assert pick.update(10 + GUEST_WAIT_S, True, "Volvo", True) == "Guest"
    assert pick.update(2000, True, "Guest", True) is None
    kept = GuestPick()
    kept.load(pick.dump())
    assert kept.update(3000, None, "Guest", True) is None       # no contact
    assert kept.update(3010, False, "Guest", True) == "Volvo"
    assert kept.update(3020, False, "Volvo", True) is None


def test_guest_not_picked():
    # Already plugged in at the start.
    pick = GuestPick()
    pick.update(0, True, "Volvo", True)
    assert pick.update(1000, True, "Volvo", True) is None
    # An own car home or silent.
    pick = GuestPick()
    pick.update(0, False, "Volvo", False)
    pick.update(10, True, "Volvo", False)
    assert pick.update(1000, True, "Volvo", True) is None
    # Another car chosen by hand after the plug-in, or after the guest.
    pick = GuestPick()
    pick.update(0, False, "Volvo", True)
    pick.update(10, True, "Volvo", True)
    pick.update(20, True, "Tesla", True)
    assert pick.update(1000, True, "Volvo", True) is None
    pick = GuestPick(plugged=True, before="Volvo")
    pick.update(0, True, "Tesla", True)
    assert pick.update(10, False, "Tesla", True) is None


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
