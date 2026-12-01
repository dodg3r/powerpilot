"""How often the hub works everything out again (v0.55.0, pure).

The hub used to refresh on every state change of every mapped entity. An
inverter or a meter that updates every second made it work out every plan
and write every PowerPilot sensor (and the page draw itself again) several
times a second. ``RefreshGate`` lets a refresh through at most once per
``min_seconds``; a change inside that time gets one refresh when it is over,
so the last state is never lost.
"""
from __future__ import annotations


class RefreshGate:
    def __init__(self, min_seconds: float) -> None:
        self.min_seconds = max(0.0, float(min_seconds))
        self._last: float | None = None

    def delay(self, mono: float) -> float:
        """Seconds until a refresh may run (0 = now)."""
        if self._last is None or self.min_seconds <= 0:
            return 0.0
        return max(0.0, self.min_seconds - (mono - self._last))

    def ran(self, mono: float) -> None:
        """A refresh ran (whatever asked for it)."""
        self._last = mono
