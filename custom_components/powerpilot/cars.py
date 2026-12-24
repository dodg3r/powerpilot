"""Cars and the car chosen on each charger (pure, no Home Assistant, v0.17.0).

Brought in from EV Smart Charger's car profiles (v2.31.0-v2.37.0):

- A car is a device with its own level, charge limit and battery size.
  The guest profile (``GUEST_CAR``, no sensors) always exists.
- Each EV charger has an active car (a select). An unknown name falls back
  to the first car, the guest when there is none.
- Automatic selection: a car that maps a location (device_tracker /
  person) and / or a connection sensor "matches" when every mapped one
  holds (location ``home``, connection ``connected`` / ``on`` / ...). Only
  the edge not matching -> matching acts, only when exactly one car
  arrives at once, and the first reading after a start is only recorded,
  so a manual choice is not undone. Nothing changes when no car matches.
- With one charger the arriving car always becomes its car (as in EV
  Smart Charger). With several, it goes to the first charger whose active
  car is not itself home and plugged in.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .const import (
    CAR_CONNECTED_STATES,
    CAR_LOCATION_HOME_STATES,
    GUEST_CAR,
    RESERVED_CAR_NAMES,
)

CAR_STATUS_CONNECTED = "connected"   # home and plugged in
CAR_STATUS_HOME = "home"
CAR_STATUS_AWAY = "away"
CAR_STATUS_UNKNOWN = "unknown"
NO_READING = frozenset({"", "none", "unknown", "unavailable"})


def norm(value) -> str:
    return str(value if value is not None else "").strip().casefold().replace(" ", "_")


def is_reserved(name: str) -> bool:
    return norm(name) in {norm(n) for n in RESERVED_CAR_NAMES}


def car_status(location: str | None, connection: str | None,
               has_location: bool, has_connection: bool) -> str:
    """Where the car is, from its location and connection states."""
    home = norm(location) in CAR_LOCATION_HOME_STATES if has_location else None
    plugged = norm(connection) in CAR_CONNECTED_STATES if has_connection else None
    if home is None and plugged is None:
        return CAR_STATUS_UNKNOWN
    if home is False:
        return CAR_STATUS_AWAY
    if plugged:
        return CAR_STATUS_CONNECTED
    return CAR_STATUS_HOME if home else CAR_STATUS_UNKNOWN


def car_matches(location: str | None, connection: str | None,
                has_location: bool, has_connection: bool) -> bool:
    """Every mapped condition holds (and at least one is mapped)."""
    if not has_location and not has_connection:
        return False
    if has_location and norm(location) not in CAR_LOCATION_HOME_STATES:
        return False
    if has_connection and norm(connection) not in CAR_CONNECTED_STATES:
        return False
    return True


def match_known(location: str | None, connection: str | None,
                has_location: bool, has_connection: bool) -> bool | None:
    """``car_matches``, None while a mapped sensor has no reading and none
    that has one says no (v0.122.0): then nothing is known of the car."""
    silent = False
    for value, mapped, good in (
        (location, has_location, CAR_LOCATION_HOME_STATES),
        (connection, has_connection, CAR_CONNECTED_STATES),
    ):
        if not mapped:
            continue
        if norm(value) in NO_READING:
            silent = True
        elif norm(value) not in good:
            return False
    return None if silent else has_location or has_connection


def resolve_active(choice: str | None, car_names: list[str]) -> str:
    """The active profile: the choice when it is a car or the guest, else
    the first car, else the guest."""
    if isinstance(choice, str) and is_reserved(choice):
        return GUEST_CAR
    if choice in car_names:
        return choice
    return car_names[0] if car_names else GUEST_CAR


def car_options(car_names: list[str]) -> list[str]:
    """The select's options: the guest first, then the cars."""
    return [GUEST_CAR, *car_names]


@dataclass
class CarAutoSelect:
    """Remembers which cars matched, to act only on an arrival."""

    matched: dict[str, bool] = field(default_factory=dict)
    started: bool = False

    def arrivals(self, matches: dict[str, bool | None], unplugged: bool = False) -> str | None:
        """The one car that just arrived, or None (none, several, or the
        first reading after a start). A car whose sensors are silent (None,
        v0.122.0) stays as it was, so a dropout is no departure and its end
        no arrival; ``unplugged``: no charger has a car, so it has left."""
        arrived = [
            name for name, now in matches.items()
            if now and not self.matched.get(name, False)
        ]
        self.matched = {
            name: bool(now) if now is not None
            else self.matched.get(name, False) and not unplugged
            for name, now in matches.items()
        }
        if not self.started:
            self.started = True
            return None
        return arrived[0] if len(arrived) == 1 else None

    def dump(self) -> dict:
        return dict(self.matched)

    def load(self, data) -> None:
        if isinstance(data, dict):
            self.matched = {str(k): v is True for k, v in data.items()}


def pick_charger(
    car: str, chargers: list[tuple[str, str]], matches: dict[str, bool]
) -> str | None:
    """The charger (slug) the arriving car goes to: None when it already is
    the active car on one; else the first whose active car is not itself
    home and plugged in."""
    if any(active == car for _, active in chargers):
        return None
    if len(chargers) == 1:
        return chargers[0][0]    # one charger: the last car that arrived
    for slug, active in chargers:
        if not matches.get(active, False):
            return slug
    return None
