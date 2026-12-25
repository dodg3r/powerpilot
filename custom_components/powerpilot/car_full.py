"""Is the car on the charger full? (pure, v0.123.0)

A car can be full without saying so: a guest, a car without a level or a
car whose sensors are silent. The charger's own readings tell it then, by
the rules of the maintainer's earlier Node-RED flow:

- The car has charged and then draws nothing while it may, and

  - the status says ``charging`` for ``LOW_S`` (60 s), or
  - the car paused by itself (``SuspendedEV``) and the charger then ended
    the session (``finishing``), or
  - the car has paused by itself for ``PAUSE_S`` (10 min), or
  - the charger has said "complete" for ``DONE_S`` (60 s).

- ``SuspendedEVSE`` is the charger's own pause, never a full car, and a stop
  PowerPilot asked for (many chargers then say ``finishing``) is no end.
- The car's own level decides whenever it is read: the rules above count
  only once it is at what is wanted too, or when there is none to read.
- The flag stays when the status goes on to ``preparing`` (a Growatt THOR
  with a full car says so), over a blink of ``available``, lost contact and
  a restart. It ends when the cable is out for ``UNPLUG_S``, when the car
  draws power for ``DRAW_AGAIN_S`` or its level reads clearly lower.
- ``idle`` passes by between two statuses and says nothing.
- A charger's current can keep its last value after a session, so the car
  draws only when every known reading (power, phase currents) says so.

``holds``: no start is sent. The car is full or may turn out to be, or the
status just said ``available`` (somebody unlocked the cable, or a charger
that blinks after a full charge).

``ForceTarget`` keeps Force charging's own target reached until the target
is raised, Force charging is turned off or the car is unplugged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .charger import (
    is_active_charging,
    is_complete,
    is_disconnected,
    is_ending,
    is_ev_paused,
    is_evse_paused,
    is_passing,
    is_session_open,
    is_unavailable,
)
from .values import iso_time, number as _number

DRAW_W = 500.0          # the car charges above this
DRAW_A = 2.0            # or from this on a phase
LOW_S = 60.0
DONE_S = 60.0
PAUSE_S = 600.0
DRAW_AGAIN_S = 600.0
UNPLUG_S = 60.0
BLINK_S = 30.0          # no start this long after the status said "available"
LEVEL_ROUNDING = 1.0    # a level this far below what is wanted is there
LEVEL_MARGIN = 3.0      # a full car this far below it is not full any more


def draws(power_w: float | None, phases: list[float] | None) -> bool | None:
    """The car takes power: every known reading says so. None: unknown."""
    says = []
    if power_w is not None:
        says.append(power_w > DRAW_W)
    if phases:
        says.append(max(phases) >= DRAW_A)
    return all(says) if says else None


@dataclass
class FullWatch:
    """One charger's car: plugged in, full, and the hours it has drawn."""

    # Kept over a restart.
    plugged: bool | None = None
    full: bool = False
    charged: bool = False               # the car has drawn since it was plugged in
    deadline: datetime | None = None    # the ready time the hours count for
    hours: set[datetime] = field(default_factory=set)   # quarters since v0.128.0
    # Of this run (monotonic seconds).
    drew: bool = False                  # drawn since PowerPilot last allowed it
    paused: bool = False                # the car paused by itself after that
    pause_since: float | None = None
    low_since: float | None = None
    done_since: float | None = None
    draw_since: float | None = None
    unplug_since: float | None = None
    blink_at: float | None = None

    def _still(self) -> None:
        self.pause_since = self.low_since = self.done_since = None
        self.paused = False

    def restart(self) -> None:
        """The user wants it to charge now (Force charging turned on)."""
        self.full, self.drew, self.draw_since = False, False, None
        self._still()

    def _unplugged(self) -> None:
        self.restart()
        self.plugged, self.charged = False, False
        self.deadline, self.hours = None, set()
        self.unplug_since = None

    def update(
        self,
        now: float,
        status: str | None,
        power_w: float | None = None,
        phases: list[float] | None = None,
        *,
        allowed: bool = True,
        controlled: bool = True,
        level: float | None = None,
        wanted: float = 100.0,
    ) -> bool:
        """One reading; True when the car has just been unplugged.

        ``allowed``: the charger may charge (PowerPilot has not stopped it).
        ``controlled``: PowerPilot runs the charger. Else ``finishing`` may
        just as well be a stop by somebody else. ``level``: read from the car now
        (not a remembered one), ``wanted`` the level it charges to."""
        if status is None or is_unavailable(status):
            self.low_since = self.done_since = self.unplug_since = None
            return False
        if is_passing(status):
            return False
        if is_disconnected(status):
            self.blink_at = now
            if not self.plugged:
                self.plugged = False
                return False
            if self.unplug_since is None:
                self.unplug_since = now
            if now - self.unplug_since < UNPLUG_S:
                return False
            self._unplugged()
            return True
        self.plugged, self.unplug_since = True, None
        if level is not None and level < wanted - LEVEL_MARGIN:
            self.full = False
        below = level is not None and level < wanted - LEVEL_ROUNDING
        drawing = draws(power_w, phases)
        if drawing:
            self._still()
            self.drew = self.charged = True
            if self.draw_since is None:
                self.draw_since = now
            if self.full and now - self.draw_since >= DRAW_AGAIN_S:
                self.full = False
            return False
        self.draw_since = None
        if not allowed:
            # PowerPilot's own stop: what the charger says next is its answer.
            self.drew = False
            self._still()
            return False
        if drawing is None or self.full or not self.charged:
            return False
        if is_evse_paused(status):
            self._still()
            return False
        self._judge(now, status, controlled, below)
        return False

    def _judge(self, now: float, status: str, controlled: bool, below: bool) -> None:
        """The car has charged and draws nothing now."""
        complete = is_complete(status)
        if is_ev_paused(status):
            self.paused = True
            if self.pause_since is None:
                self.pause_since = now
        if is_active_charging(status):
            if self.low_since is None:
                self.low_since = now
        else:
            self.low_since = None
        if complete and self.drew and (controlled or not is_ending(status)):
            if self.done_since is None:
                self.done_since = now
        elif is_session_open(status):
            self.done_since = None      # else it goes on to "preparing"

        def for_(since: float | None, seconds: float) -> bool:
            return since is not None and now - since >= seconds

        self.full = not below and (
            (self.paused and complete)
            or for_(self.pause_since, PAUSE_S)
            # Just started again: a car may be slow to take power.
            or for_(self.low_since, LOW_S if self.drew else PAUSE_S)
            or for_(self.done_since, DONE_S)
        )

    def holds(self, now: float) -> bool:
        """No start is sent now (see the module's text)."""
        return self.full or any(
            since is not None and now - since < seconds
            for since, seconds in (
                (self.pause_since, PAUSE_S), (self.done_since, DONE_S), (self.blink_at, BLINK_S),
            )
        )

    def note_quarter(self, quarter: datetime, deadline: datetime | None) -> None:
        """Count a quarter hour the car draws in, per ready time."""
        if deadline != self.deadline:
            self.deadline, self.hours = deadline, set()
        if deadline is not None and self.draw_since is not None:
            self.hours.add(quarter)

    def hours_before(self, hour: datetime, deadline: datetime | None) -> int:
        """Hours already charged for this ready time, the hour now not counted."""
        if deadline is None or deadline != self.deadline:
            return 0
        return len({h.replace(minute=0) for h in self.hours if h < hour})

    def quarters_before(self, quarter: datetime, deadline: datetime | None) -> int:
        """The same in quarters (the charge plan per quarter, v0.128.0)."""
        if deadline is None or deadline != self.deadline:
            return 0
        return sum(1 for h in self.hours if h < quarter)

    def dump(self) -> dict | None:
        if self.plugged is None:
            return None
        return {
            "plugged": self.plugged,
            "full": self.full,
            "charged": self.charged,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "hours": sorted(h.isoformat() for h in self.hours),
        }

    def load(self, data) -> None:
        if not isinstance(data, dict) or not isinstance(data.get("plugged"), bool):
            return
        self.plugged = data["plugged"]
        self.full = self.plugged and data.get("full") is True
        self.charged = self.plugged and data.get("charged") is True
        self.deadline = iso_time(data.get("deadline"))
        hours = data.get("hours")
        found = (iso_time(h) for h in (hours if isinstance(hours, list) else []))
        self.hours = {h for h in found if h is not None}


@dataclass
class ForceTarget:
    """Force charging's own target, once reached."""

    target: float | None = None

    def update(self, on: bool, target: float, level: float | None) -> bool:
        """``target`` is what Force charging is set to; True once reached."""
        if not on or (self.target is not None and target > self.target):
            self.target = None
        if on and level is not None and level >= target:
            self.target = target
        return self.target is not None

    def dump(self) -> dict | None:
        return None if self.target is None else {"target": self.target}

    def load(self, data) -> None:
        if isinstance(data, dict):
            self.target = _number(data.get("target"))
