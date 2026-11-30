"""Charging on solar surplus like EV Smart Charger (pure, v0.18.0).

EV Smart Charger's Solar Surplus (v2.56.0) in a form without Home
Assistant:

- What the car may take (``spare_power``): what is sold, plus what the car
  already takes, plus what the home battery charges (the car comes first),
  minus what it discharges. With "home battery first up to" (a level) the
  battery's charging stays the battery's while its level is below it (at
  100 % always).
- Hysteresis (``SolarCharge``): the surplus per phase must reach 6.5 A to
  start or raise and 5.5 A to keep charging, both moved by the start offset
  (-4 ... +4 A). Between them (the dead band) a charger at its lowest
  current keeps it, a higher current goes one level down, and a charger
  that is off starts at the lowest current once the surplus has stayed
  there for 120 s.
- Delays: a start and every raise wait until the surplus has held for 60 s
  (cloud protection), and a raise goes one level at a time. A lower current
  or a stop waits 30 s (surplus drop delay). After a stop a new start waits
  120 s.

- Waiting for the charger (v0.47.0, EV Smart Charger v2.40.0): OCPP
  readings arrive up to a minute late, so for 60 s after the charger's
  status turns to or from charging, and after each change solar charging
  makes itself, no change is made (``settle``; the surplus timers keep
  running). A stop of the charging (whoever stopped it) blocks a new start
  for 120 s and a plug-in for 30 s (``block_start``). While the charger
  itself holds the session (SuspendedEVSE) nothing changes (``hold``).

- v0.48.0 (EV Smart Charger v2.8.0 / v2.29.0 / v2.36.0): the drop delay
  is a setting (``drop_delay_s``, 30 s), solar charging has a ceiling
  (``max_a``, 16 A) and a sudden house load (oven, washing machine) gets a
  fast response: buying more than ``import_threshold_w`` for
  ``spike_delay_s`` (10 s, 0 = off) while the solar production holds
  (not a cloud: at least the production when it began less
  max(300 W, 15 %)) lowers the current in ONE step to what the import
  leaves (current - (import + 100 W) / volts), or stops below the lowest
  level. At most once per 30 s, never while waiting for the charger. The
  import the dead band allows at the lowest level (lowest level less the
  keep threshold, more with a negative start offset) is not counted.

The caller passes a monotonic time in seconds, so every rule is testable.
"""
from __future__ import annotations

from dataclasses import dataclass

VOLTAGE = 230.0
START_A = 6.5            # surplus per phase to start or raise
STOP_A = 5.5             # surplus per phase to keep charging
OFFSET_MIN = -4.0
OFFSET_MAX = 4.0
INCREASE_DELAY_S = 60.0  # a start / raise needs the surplus this long
DROP_DELAY_S = 30.0      # a lower current / stop waits this long
DEADBAND_START_S = 120.0  # dead band surplus this long starts at the lowest
RESTART_BLOCK_S = 120.0  # no new start this long after a stop
SETTLE_S = 60.0          # no change this long after a status change / own change
RECONNECT_BLOCK_S = 30.0  # no start this long after a plug-in
SPIKE_DELAY_S = 10.0     # a sudden load is answered after this long
SPIKE_MARGIN_W = 100.0   # the fast step down removes this much more
SPIKE_MIN_INTERVAL_S = 30.0
SPIKE_SOLAR_TOLERANCE_W = 300.0
SPIKE_SOLAR_TOLERANCE_RATIO = 0.15
IMPORT_THRESHOLD_W = 50.0

PENDING_START = "start"
PENDING_INCREASE = "increase"
PENDING_DECREASE = "decrease"
PENDING_STOP = "stop"
PENDING_DEADBAND = "deadband_start"
PENDING_BLOCKED = "start_block"
PENDING_SETTLE = "settle"
PENDING_HELD = "charger_paused"
PENDING_SPIKE = "spike"


@dataclass(frozen=True)
class Spare:
    """What the car may take of the solar now."""

    watts: float | None
    battery_w: float = 0.0           # + = charging
    reserved_w: float = 0.0          # battery charging kept for the battery
    battery_first: bool = False      # the battery comes first now


def battery_first_active(soc: float | None, first_soc: float | None) -> bool:
    """Home battery first up to a level (0 = off, 100 = always)."""
    limit = float(first_soc or 0.0)
    if limit <= 0:
        return False
    return limit >= 100 or (soc is not None and soc < limit)


def spare_power(
    grid_w: float | None,
    charger_w: float | None,
    battery_w: float | None = None,
    battery_soc: float | None = None,
    first_soc: float | None = None,
) -> Spare:
    """The surplus the car may take (W; negative while buying).

    ``grid_w``: + = buying. ``charger_w``: what the car takes now (it is part
    of the surplus). ``battery_w``: + = charging.
    """
    if grid_w is None:
        return Spare(None)
    battery = float(battery_w or 0.0)
    first = battery_first_active(battery_soc, first_soc)
    reserved = battery if first and battery > 0 else 0.0
    watts = -float(grid_w) + max(0.0, float(charger_w or 0.0)) + battery - reserved
    return Spare(watts, battery, reserved, first)


def _level_at_or_below(value: float, levels: list[int]) -> int:
    best = 0
    for level in levels:
        if level <= value + 1e-6:
            best = level
    return best


def _level_below(current: int, levels: list[int]) -> int:
    lower = [level for level in levels if level < current]
    return lower[-1] if lower else 0


def _level_above(current: int, levels: list[int]) -> int:
    higher = [level for level in levels if level > current]
    return higher[0] if higher else current


@dataclass(frozen=True)
class SolarDecision:
    """The current solar charging wants now and what it is waiting for."""

    amps: int
    surplus_a: float | None
    start_a: float
    stop_a: float
    target_a: int = 0                # where the surplus points
    pending: str | None = None
    pending_s: int = 0               # seconds until the pending step


class SolarCharge:
    """The solar charging state of one charger (EV Smart Charger rules)."""

    def __init__(self) -> None:
        self.amps = 0
        self._up_since: float | None = None
        self._down_since: float | None = None
        self._deadband_since: float | None = None
        self._blocked_until = 0.0
        self._settle_until = 0.0
        self._spike_since: float | None = None
        self._spike_solar: float | None = None
        self._spike_done_at: float | None = None

    def settle(self, now: float, seconds: float = SETTLE_S) -> None:
        """Make no change for ``seconds`` (the charger's readings lag)."""
        self._settle_until = max(self._settle_until, now + seconds)

    def block_start(self, now: float, seconds: float) -> None:
        """No new start for ``seconds``."""
        self._blocked_until = max(self._blocked_until, now + seconds)

    def reset(self) -> None:
        """Solar is not what charges (stop, Boost, a planned hour …)."""
        self.amps = 0
        self._up_since = self._down_since = self._deadband_since = None

    @staticmethod
    def thresholds(offset_a: float | None) -> tuple[float, float]:
        offset = max(OFFSET_MIN, min(OFFSET_MAX, float(offset_a or 0.0)))
        return START_A + offset, STOP_A + offset

    def update(
        self,
        spare_w: float | None,
        levels: list[int],
        phases: int,
        now: float,
        offset_a: float | None = 0.0,
        hold: bool = False,
        *,
        max_a: float | None = None,
        drop_delay_s: float = DROP_DELAY_S,
        grid_w: float | None = None,
        solar_w: float | None = None,
        spike_delay_s: float = SPIKE_DELAY_S,
        import_threshold_w: float = IMPORT_THRESHOLD_W,
    ) -> SolarDecision:
        start, stop = self.thresholds(offset_a)
        levels = sorted(levels)
        if max_a is not None and levels:
            # Solar charging's ceiling (v0.48.0); the lowest level stays.
            levels = [lv for lv in levels if lv <= max_a + 1e-6] or levels[:1]
        if spare_w is None or not levels:
            # No grid reading: no solar charging.
            self.reset()
            return SolarDecision(0, None, start, stop)
        surplus_a = spare_w / (max(1, phases) * VOLTAGE)
        floor = levels[0]
        current = self.amps
        if hold:
            # The charger holds the session (SuspendedEVSE): keep as is.
            self._up_since = self._down_since = self._deadband_since = None
            self._spike_since = None
            return SolarDecision(self.amps, round(surplus_a, 2), start, stop,
                                 self.amps, PENDING_HELD, 0)
        if current > 0 and current not in levels:
            # The ceiling went down: follow it at once.
            self.amps = current = _level_at_or_below(current, levels) or levels[0]
        spike = self._spike(
            now, current, levels, phases, floor, stop, surplus_a, start,
            grid_w, solar_w, spike_delay_s, import_threshold_w,
        )
        if spike is not None:
            return spike

        def settling(target: int) -> SolarDecision | None:
            """Wait for the charger before a change (timers keep running)."""
            if now < self._settle_until:
                return SolarDecision(self.amps, round(surplus_a, 2), start, stop, target,
                                     PENDING_SETTLE, max(0, int(self._settle_until - now + 0.999)))
            return None

        def changed() -> None:
            if self.amps != current:
                self.settle(now)

        def decision(pending: str | None = None, since: float | None = None,
                     delay: float = 0.0, target: int = 0) -> SolarDecision:
            left = 0
            if pending is not None and since is not None:
                left = max(0, int(delay - (now - since) + 0.999))
            return SolarDecision(self.amps, round(surplus_a, 2), start, stop,
                                 target, pending, left)

        # Where the surplus points (EV Smart Charger's three cases).
        if surplus_a >= start:
            target = max(floor, _level_at_or_below(surplus_a, levels))
            self._deadband_since = None
        elif surplus_a >= stop:
            if current == 0:
                if self._deadband_since is None:
                    self._deadband_since = now
                if now - self._deadband_since < DEADBAND_START_S:
                    self._up_since = self._down_since = None
                    return decision(PENDING_DEADBAND, self._deadband_since,
                                    DEADBAND_START_S, floor)
                target = floor
            elif current <= floor:
                target = current
            else:
                target = max(floor, _level_below(current, levels))
        else:
            target = 0
            self._deadband_since = None

        if target == current:
            self._up_since = self._down_since = None
            return decision(target=target)

        if target > current:
            self._down_since = None
            if current == 0 and now < self._blocked_until:
                self._up_since = None
                return decision(PENDING_BLOCKED, self._blocked_until - RESTART_BLOCK_S,
                                RESTART_BLOCK_S, target)
            # The dead band start has already waited its 120 s.
            waited = self._deadband_since is not None and current == 0 and target == floor
            if not waited:
                if self._up_since is None:
                    self._up_since = now
                if now - self._up_since < INCREASE_DELAY_S:
                    kind = PENDING_START if current == 0 else PENDING_INCREASE
                    return decision(kind, self._up_since, INCREASE_DELAY_S, target)
            wait = settling(target)
            if wait is not None:
                return wait
            self._up_since = None
            self._deadband_since = None
            # Start at what the surplus allows; raise one level at a time.
            self.amps = target if current == 0 else min(target, _level_above(current, levels))
            changed()
            return decision(target=target)

        # Lower or stop after the drop delay.
        self._up_since = None
        if self._down_since is None:
            self._down_since = now
        if now - self._down_since < drop_delay_s:
            kind = PENDING_STOP if target == 0 else PENDING_DECREASE
            return decision(kind, self._down_since, drop_delay_s, target)
        wait = settling(target)
        if wait is not None:
            return wait
        self._down_since = None
        if target == 0:
            self.amps = 0
            self.block_start(now, RESTART_BLOCK_S)
        else:
            self.amps = max(target, _level_below(current, levels))
        changed()
        return decision(target=target)

    def _spike(
        self, now: float, current: int, levels: list[int], phases: int,
        floor: int, stop_a: float, surplus_a: float, start_a: float,
        grid_w: float | None, solar_w: float | None,
        delay_s: float, threshold_w: float,
    ) -> SolarDecision | None:
        """The fast response to a sudden house load (v0.48.0, EV Smart
        Charger v2.8.0). Returns a decision when it acts or waits."""
        volts = max(1, phases) * VOLTAGE
        # The dead band at the lowest level lets some import through (more
        # with a negative offset, EV Smart Charger v2.29.0): not a spike.
        allowance = max(0.0, floor - stop_a) * volts
        importing = (
            current > 0 and delay_s > 0 and grid_w is not None
            and grid_w > threshold_w + allowance
        )
        if not importing:
            self._spike_since = self._spike_solar = None
            return None
        if self._spike_since is None:
            self._spike_since, self._spike_solar = now, solar_w
        left = delay_s - (now - self._spike_since)
        if left > 0:
            return SolarDecision(current, round(surplus_a, 2), start_a, stop_a, current,
                                 PENDING_SPIKE, max(0, int(left + 0.999)))
        if now < self._settle_until or (
            self._spike_done_at is not None and now - self._spike_done_at < SPIKE_MIN_INTERVAL_S
        ):
            return None
        base = self._spike_solar
        if base is not None and solar_w is not None:
            if solar_w < base - max(SPIKE_SOLAR_TOLERANCE_W, SPIKE_SOLAR_TOLERANCE_RATIO * base):
                # The sun went: a cloud, left to the normal drop delay.
                self._spike_since = self._spike_solar = None
                return None
        fit = current - (grid_w - allowance + SPIKE_MARGIN_W) / volts
        new = _level_at_or_below(fit, levels)
        self._spike_since = self._spike_solar = None
        self._spike_done_at = now
        self._up_since = self._down_since = self._deadband_since = None
        if new < floor:
            self.amps = 0
            self.block_start(now, RESTART_BLOCK_S)
        else:
            self.amps = new
        if self.amps != current:
            self.settle(now)
        return SolarDecision(self.amps, round(surplus_a, 2), start_a, stop_a, self.amps)
