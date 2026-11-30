"""An EV charger's statuses and how Control drives it (pure, v0.17.0).

Brought in from EV Smart Charger (``power_model`` status classifiers and
``charger_controller``):

- Status words of Tuya, OCPP and other wallboxes: no car, charge complete,
  an open session (charging or paused by the car / charger), unavailable.
  An unknown word counts as "car connected, not complete" (safe side).
- Models: ``generic`` (1 A steps, a lower current is set live) and ``tuya``
  (6, 8, 10, 13, 16, 20, 24, 32 A; a lower current while charging goes
  stop -> set -> start).
- On / off with a switch, or with start / stop buttons. A button has no
  state: the pressed state counts for 60 s, then the session status, then
  the measured power. No start press while a session is open and no stop
  press when none is open and nothing draws (the charger rejects those),
  unless the opposite button was pressed within 60 s.
- A higher current at most every 30 s; a lower current or a stop at once.
- No command is repeated while the charger has not caught up yet (v0.47.0,
  EV Smart Charger v2.53.2 / v2.26.0): a stop or a current already sent
  less than 30 s ago and a start sent less than 60 s ago are not sent
  again. An OCPP switch that keeps reading "on" after a stop was otherwise
  stopped again on every meter update.
- A frozen charger current (v0.47.0, EV Smart Charger v2.53.2): OCPP
  leaves the charger's current at its last value after a session. With
  the switch reading off and the measured power at or below 200 W the
  charger's current counts as 0 (``charger_current_counts``).

``control_steps`` returns the steps the hub carries out: ``("call", domain,
service, data)`` or ``("sleep", seconds)``.
"""
from __future__ import annotations

from dataclasses import dataclass

from .const import CHARGER_MODEL_TUYA, TUYA_AMP_LEVELS

BUTTON_SETTLE_S = 60.0      # a pressed button's state counts this long
RAISE_INTERVAL_S = 30.0     # a higher current at most this often
STOP_DELAY_S = 5.0          # Tuya: after the stop, before the new current
SET_DELAY_S = 1.0           # Tuya: after the new current, before the start
DRAWING_W = 200.0           # above this the car draws
RESEND_STOP_S = 30.0        # a stop is not sent again within this time
RESEND_START_S = 60.0       # a start is not sent again within this time
RESEND_CURRENT_S = 30.0     # the same current is not sent again within this time

_DISCONNECTED = frozenset({
    "charger_free", "available", "disconnected", "unplugged", "not_connected",
    "no_car", "no_vehicle", "car_not_connected",
})
_COMPLETE = frozenset({
    "charger_end", "charged", "complete", "completed", "finished", "finishing",
    "full", "charge_complete", "charging_complete",
})
_SESSION_OPEN = frozenset({
    "charger_charging", "charging", "suspended_ev", "suspendedev",
    "suspended_evse", "suspendedevse",
})
_SESSION_IDLE = frozenset({"preparing", "idle", "finishing", "available"})
_UNAVAILABLE = frozenset({"", "none", "unknown", "unavailable"})


def _key(status) -> str:
    return str(status if status is not None else "").strip().lower().replace(" ", "_").replace("-", "_")


def is_unavailable(status) -> bool:
    return _key(status) in _UNAVAILABLE


def is_disconnected(status) -> bool:
    """The status clearly says no car is plugged in."""
    return _key(status) in _DISCONNECTED


def is_complete(status) -> bool:
    return _key(status) in _COMPLETE


def is_session_open(status) -> bool:
    """A session is open (drawing, or paused by the car or the charger)."""
    key = _key(status)
    return key in _SESSION_OPEN or key.replace("_", "") in _SESSION_OPEN


_ACTIVE = frozenset({"charger_charging", "charging"})


def is_active_charging(status) -> bool:
    """The status says the car is charging (not paused, v0.47.0)."""
    return _key(status) in _ACTIVE


def is_evse_paused(status) -> bool:
    """The charger itself holds the session (OCPP SuspendedEVSE)."""
    return _key(status).replace("_", "") == "suspendedevse"


def is_session_closed(status) -> bool:
    """The status clearly says no session is open (unknown: False)."""
    key = _key(status)
    if key in _UNAVAILABLE:
        return False
    return key in _SESSION_IDLE or is_disconnected(status) or is_complete(status)


def car_connected(status, has_status: bool) -> bool:
    """A car is plugged in: without a status sensor PowerPilot assumes so;
    an unavailable status is not a car (EV Smart Charger v2.36.1)."""
    if not has_status:
        return True
    if is_unavailable(status):
        return False
    return not is_disconnected(status)


def amp_levels(model: str, min_a: int, max_a: int) -> list[int]:
    """The currents the charger takes, from the lowest to the highest."""
    if model == CHARGER_MODEL_TUYA:
        levels = [a for a in TUYA_AMP_LEVELS if min_a <= a <= max_a]
        return levels or [min_a]
    return list(range(min_a, max_a + 1))


def level_at_or_below(amps: float, levels: list[int]) -> int:
    """The highest level not above ``amps``, 0 below the lowest."""
    fit = [a for a in levels if a <= amps + 1e-6]
    return max(fit) if fit else 0


@dataclass
class ChargerState:
    """What PowerPilot knows about the charger right now."""

    switch: str | None = None           # switch entity (wins over buttons)
    start_button: str | None = None
    stop_button: str | None = None
    current: str | None = None          # number / input_number / select
    switch_on: bool | None = None       # the switch's state
    current_a: float | None = None      # the current setting's value
    status: str | None = None
    power_w: float | None = None

    @property
    def uses_buttons(self) -> bool:
        return not self.switch and bool(self.start_button and self.stop_button)


@dataclass
class ChargerMemory:
    """What Control remembers between rounds (monotonic seconds)."""

    commanded_on: bool | None = None
    commanded_at: float | None = None
    raised_at: float | None = None
    sent_a: int | None = None
    # v0.47.0: when the last switch start / stop and current were sent.
    on_sent_at: float | None = None
    off_sent_at: float | None = None
    current_sent_at: float | None = None

    def recent(self, on: bool, now: float) -> bool:
        return (
            self.commanded_on is on
            and self.commanded_at is not None
            and now - self.commanded_at < BUTTON_SETTLE_S
        )


def is_on(state: ChargerState, memory: ChargerMemory, now: float) -> bool:
    """Is the charger on (switch state, or the button rules)."""
    if not state.uses_buttons:
        return bool(state.switch_on)
    if memory.commanded_at is not None and now - memory.commanded_at < BUTTON_SETTLE_S:
        return bool(memory.commanded_on)
    if is_session_open(state.status):
        return True
    if state.status is not None or state.power_w is not None:
        return (state.power_w or 0.0) > DRAWING_W
    return bool(memory.commanded_on)


def _domain(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


def set_current_call(entity_id: str, amps: int) -> tuple:
    domain = _domain(entity_id)
    if domain in ("select", "input_select"):
        return ("call", domain, "select_option", {"entity_id": entity_id, "option": str(amps)})
    return ("call", domain, "set_value", {"entity_id": entity_id, "value": amps})


def _on_steps(state: ChargerState, memory: ChargerMemory, now: float, force: bool = False) -> list:
    if state.uses_buttons:
        if not force and is_session_open(state.status) and not memory.recent(False, now):
            return []            # a session is open: the charger rejects a start
        memory.commanded_on, memory.commanded_at = True, now
        return [("call", _domain(state.start_button), "press", {"entity_id": state.start_button})]
    if state.switch:
        if not force and memory.on_sent_at is not None and now - memory.on_sent_at < RESEND_START_S:
            return []            # sent recently: wait for the charger
        memory.on_sent_at, memory.off_sent_at = now, None
        return [("call", _domain(state.switch), "turn_on", {"entity_id": state.switch})]
    return []


def _off_steps(state: ChargerState, memory: ChargerMemory, now: float, force: bool = False) -> list:
    if state.uses_buttons:
        if (
            not memory.recent(True, now)
            and is_session_closed(state.status)
            and (state.power_w or 0.0) <= DRAWING_W
        ):
            return []            # nothing to stop: the charger rejects a stop
        memory.commanded_on, memory.commanded_at = False, now
        return [("call", _domain(state.stop_button), "press", {"entity_id": state.stop_button})]
    if state.switch:
        if not force and memory.off_sent_at is not None and now - memory.off_sent_at < RESEND_STOP_S:
            return []            # sent recently: wait for the charger
        memory.off_sent_at, memory.on_sent_at = now, None
        return [("call", _domain(state.switch), "turn_off", {"entity_id": state.switch})]
    return []


def control_steps(
    target_a: int,
    state: ChargerState,
    memory: ChargerMemory,
    model: str,
    now: float,
) -> list:
    """The steps that bring the charger to ``target_a`` (0 = stop)."""
    on = is_on(state, memory, now)
    if target_a <= 0:
        return _off_steps(state, memory, now) if on else []
    steps: list = []
    current = state.current_a if state.current_a is not None else memory.sent_a
    differs = state.current is not None and (current is None or round(current) != target_a)
    lower = current is not None and target_a < current
    resent = (
        memory.sent_a == target_a and memory.current_sent_at is not None
        and now - memory.current_sent_at < RESEND_CURRENT_S
    )
    if differs and resent:
        differs = False          # just sent: wait for the charger to show it
    if differs:
        if lower and on and model == CHARGER_MODEL_TUYA:
            # Tuya: a lower current while charging is stop -> set -> start.
            steps += _off_steps(state, memory, now, force=True)
            steps.append(("sleep", STOP_DELAY_S))
            steps.append(set_current_call(state.current, target_a))
            steps.append(("sleep", SET_DELAY_S))
            steps += _on_steps(state, memory, now, force=True)
            memory.sent_a, memory.current_sent_at = target_a, now
            return steps
        raise_ok = (
            lower or not on or memory.raised_at is None
            or now - memory.raised_at >= RAISE_INTERVAL_S
        )
        if raise_ok:
            steps.append(set_current_call(state.current, target_a))
            memory.sent_a, memory.current_sent_at = target_a, now
            if not lower:
                memory.raised_at = now
    if not on:
        steps += _on_steps(state, memory, now)
    return steps


def charger_current_counts(
    measured: list[float] | None, power_w: float | None, switch_on: bool | None
) -> list[float] | None:
    """The charger's measured current per phase as the main fuse counts it
    (v0.47.0): zero when the switch reads off and the measured power is at
    or below ``DRAWING_W`` (a frozen OCPP current after a session). Without
    a switch or a power reading the measured current counts as it is."""
    if measured is None:
        return None
    if switch_on is False and power_w is not None and power_w <= DRAWING_W:
        return [0.0 for _ in measured]
    return measured


# Charged today (v0.18.0, EV Smart Charger v2.44.0): the charger's power
# integrated every few seconds; a longer gap counts at most this long.
CHARGED_TODAY_INTERVAL_SECONDS = 10
CHARGED_TODAY_MAX_GAP_SECONDS = 50


class ChargedToday:
    """Energy the charger delivered today (kWh), from its power."""

    def __init__(self, day: str | None = None, kwh: float = 0.0) -> None:
        self.day = day
        self.kwh = kwh
        self._last: float | None = None

    def add(self, power_w: float | None, now: float, day: str) -> float:
        """One reading at ``now`` (seconds); a new day starts at 0."""
        if day != self.day:
            self.day, self.kwh = day, 0.0
        if self._last is not None:
            gap = min(max(0.0, now - self._last), CHARGED_TODAY_MAX_GAP_SECONDS)
            self.kwh += max(0.0, power_w or 0.0) * gap / 3_600_000
        self._last = now
        return round(self.kwh, 3)

    def add_kwh(self, kwh: float | None, now: float, day: str) -> float:
        """An energy meter's increase (v0.52.0): with a meter the charger's
        energy is counted from it, not from the power."""
        if day != self.day:
            self.day, self.kwh = day, 0.0
        if kwh is not None:
            self.kwh += max(0.0, kwh)
        self._last = now
        return round(self.kwh, 3)
