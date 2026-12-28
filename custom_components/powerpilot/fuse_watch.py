"""Watches the main fuse's readings (pure, v0.113.0).

Two things the fuse math (``fuse_math``) takes on trust:

- ``BatteryBackoff``: a home battery that balances against the main fuse
  itself has its grid charging credited back, since it will lower that by
  itself. It gets ``BACKOFF_S`` to do so: a phase that stays above the fuse
  that long ends the credit, so the chargers are lowered at once. The
  credit comes back when the battery no longer charges from the grid, else
  after ``RETRY_S``. The phase must be read again after ``BACKOFF_S``, so a
  slow meter's old value is not held against the battery; without a new
  reading it counts after ``CONFIRM_MAX_S`` anyway.
- ``PhaseWatch``: a reading that never changes looks like a calm house.
  While a charger draws, a meter where no phase reports anything for
  ``METER_SILENT_S`` counts as frozen, and so does a single phase whose value has not moved for
  ``PHASE_STILL_S`` while a charger draws on it. A frozen phase has no reading: the chargers go to
  their lowest current, then stop (``FuseLimiter``). That also tests the
  meter: a healthy but steady one moves when the charger is lowered, and is
  trusted again at once and for twice as long the next time (at most
  ``MAX_PATIENCE`` times), so a coarse or slow meter soon is left alone.
  With the meter's power per phase (optional, v0.129.0) a phase is judged
  by both: a current that stands still while its power moves a little is a
  steady load, not frozen. A power that has gone ``POWER_OFF_W`` from where
  it was when the current last moved, and stays there for ``POWER_OFF_S``,
  shows that the current is frozen (after ``METER_SILENT_S``). Both still
  is as without the power.
  Without a charger drawing nothing is judged (v0.113.1): many sensors only
  report a change, so a calm house is silent too. The waits count from when
  the charger began to draw. A reading found frozen stays so until it moves.

Times are monotonic seconds. ``stamp`` is anything that changes when Home
Assistant gets a report (``State.last_reported`` where it exists, else
``last_updated``).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .fuse_math import FuseLimit
from .phases import PHASE_VOLTAGE

BACKOFF_S = 10.0            # the battery's time to lower its grid charging
CONFIRM_MAX_S = 30.0        # longest wait for a slow meter's next reading
RETRY_S = 600.0             # the battery is trusted again after this long
OVER_TOLERANCE_A = 0.5      # a battery holding the phase at the fuse is fine
CREDIT_GONE_A = 1.0         # below this the battery has let go of the grid

METER_SILENT_S = 120.0
PHASE_STILL_S = 300.0
MAX_PATIENCE = 4
POWER_OFF_W = 1.5 * PHASE_VOLTAGE   # more than a current in whole A may hide
POWER_OFF_S = 60.0          # a short peak is no proof
POWER_SETTLE_S = 15.0       # the power may follow the current this late …
POWER_LAG_S = 90.0          # … or, read seldom, with its first change by then
DRAWS_A = 1.0               # the charger draws on a phase above this


@dataclass
class BatteryBackoff:
    over_since: float | None = None
    failed_at: float | None = None

    @property
    def pending(self) -> bool:
        """A phase is above the fuse and the battery still has time."""
        return self.over_since is not None and self.failed_at is None

    def update(
        self,
        limit: FuseLimit,
        fuse_a: float,
        now: float,
        reported_at: Sequence[float | None] = (),
    ) -> bool:
        """True while the battery's charging must not be credited.
        ``limit`` is worked out with the credit; ``reported_at`` is when
        each phase was last reported."""
        if self.failed_at is not None:
            gone = limit.valid and all(r.flexible_a < CREDIT_GONE_A for r in limit.phases)
            if not gone and now - self.failed_at < RETRY_S:
                return True
            self.failed_at = self.over_since = None
        over = [
            r.phase for r in limit.phases
            if r.valid and r.flexible_a > 0
            and r.grid_current_a > fuse_a + OVER_TOLERANCE_A
        ]
        if not over:
            self.over_since = None
            return False
        if self.over_since is None:
            self.over_since = now
        waited = now - self.over_since
        if waited < BACKOFF_S:
            return False
        times = [
            reported_at[p - 1] if p <= len(reported_at) else None for p in over
        ]
        read_again = any(t is None or t - self.over_since >= BACKOFF_S for t in times)
        if not read_again and waited < CONFIRM_MAX_S:
            return False
        self.failed_at = now
        return True


@dataclass
class PhasePower:
    """One phase's power beside its current (v0.129.0)."""

    value: float | None = None
    moved_at: float | None = None   # when it last changed
    level: float | None = None      # what belongs to the current shown
    off_since: float | None = None  # away from ``level`` since
    followed: bool = False          # it has changed since the current moved

    def update(
        self, power: float | None, current_moved: bool, moved_at: float, now: float
    ) -> None:
        if current_moved:
            self.level, self.followed = None, False
        if power is None:
            self.value = self.moved_at = self.off_since = None
            return
        changed = power != self.value
        if changed:
            self.value, self.moved_at = power, now
        waited = now - moved_at
        if self.level is None or changed and (
            waited <= POWER_SETTLE_S or not self.followed and waited <= POWER_LAG_S
        ):
            self.followed = self.level is not None
            self.level = power
        if abs(power - self.level) <= POWER_OFF_W:
            self.off_since = None
        elif self.off_since is None:
            self.off_since = now

    def is_off(self, now: float) -> bool:
        return self.off_since is not None and now - self.off_since >= POWER_OFF_S


class PhaseWatch:
    def __init__(self) -> None:
        self.reported_at: list[float] = []  # when each phase was last reported
        self.silent: list[int] = []         # phases counted as frozen (1-3)
        self._stamps: list[Any] = []
        self._values: list[float | None] = []
        self._moved_at: list[float] = []
        self._draws_since: list[float | None] = []
        self._meter_silent = False
        self._meter_patience = 1
        self._patience: list[int] = []
        self._power: list[PhasePower] = []

    def update(
        self,
        stamps: Sequence[Any],
        values: Sequence[float | None],
        drawing_a: Sequence[float],
        now: float,
        powers_w: Sequence[float | None] = (),
    ) -> list[int]:
        """A stamp, the reading, the chargers' current and (where there is
        one) the meter's power per phase; returns the phases whose reading
        is frozen."""
        count = len(stamps)
        if count != len(self._stamps):
            self.__init__()
            self._stamps, self._values = list(stamps), list(values)
            self.reported_at, self._moved_at = [now] * count, [now] * count
            self._patience = [1] * count
            self._draws_since = [None] * count
            self._power = [PhasePower() for _ in range(count)]
        if not count:
            return []
        for n in range(count):
            if drawing_a[n] <= DRAWS_A:
                self._draws_since[n] = None
            elif self._draws_since[n] is None:
                self._draws_since[n] = now
        reported, was_read = False, None not in self._values
        for n in range(count):
            if stamps[n] != self._stamps[n]:
                self._stamps[n], self.reported_at[n] = stamps[n], now
                reported = True
            moved = values[n] != self._values[n]
            if moved:
                self._values[n], self._moved_at[n] = values[n], now
                if n + 1 in self.silent and not self._meter_silent:
                    self._patience[n] = min(MAX_PATIENCE, self._patience[n] * 2)
                    self.silent = [p for p in self.silent if p != n + 1]
            self._power[n].update(
                powers_w[n] if n < len(powers_w) else None, moved, self._moved_at[n], now
            )
        if self._meter_silent:
            if not reported:
                return self.silent
            # The meter is back: every phase starts over.
            self._meter_silent = False
            if was_read:            # steady, not gone
                self._meter_patience = min(MAX_PATIENCE, self._meter_patience * 2)
            self._moved_at, self.silent = [now] * count, []
        if None in values:
            # Missing already: nothing to watch until it reads again.
            self.silent = [n for n in self.silent if values[n - 1] is not None]
            return self.silent
        drawing = [t for t in self._draws_since if t is not None]
        # A power on every phase that still moves: the meter is alive.
        alive = [p.moved_at for p in self._power]
        heard = max(self.reported_at)
        if None not in alive:
            heard = max(heard, *alive)
        if drawing and (
            now - max(heard, min(drawing))
            >= METER_SILENT_S * self._meter_patience
        ):
            self._meter_silent = True
            self.silent = list(range(1, count + 1))
            return self.silent
        self.silent = [
            n + 1 for n in range(count)
            # Once frozen it stays so until it moves, also when the charger
            # has stopped.
            if n + 1 in self.silent or self._stands_still(n, now)
        ]
        return self.silent

    def _stands_still(self, n: int, now: float) -> bool:
        if self._draws_since[n] is None:
            return False
        since = max(self._moved_at[n], self._draws_since[n])
        power, patience = self._power[n], self._patience[n]
        if power.is_off(now) and now - since >= METER_SILENT_S * patience:
            return True
        if power.moved_at is not None:
            since = max(since, power.moved_at)
        return now - since >= PHASE_STILL_S * patience
