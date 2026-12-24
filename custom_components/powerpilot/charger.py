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
  state: the pressed state counts until the readings confirm it (below,
  v0.63.0), then the session status, then the measured power. No start press while a session is open and no stop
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

- Start / stop buttons (v0.63.0, the maintainer's rule for chargers
  without a switch such as the Growatt THOR): a press is confirmed only by
  what the charger reports, an open session or more than 200 W for a
  start, no open session and at most 200 W for a stop. Until then the
  pressed state counts, for ``BUTTON_CONFIRM_S`` (180 s); then the press
  is tried again, at most ``BUTTON_MAX_PRESSES`` (3) times in a row, and
  after that nothing more is pressed that way (``ChargerMemory.failed``,
  the hub sends a notice) until the status changes or the other button is
  wanted. A rejected press that says the charger is already there ("already
  active", "no active transaction", "not connected"; ``rejection_state``,
  like EV Smart Charger) is logged as info and that button is not pressed
  again until the readings show it or the status changes. Switch chargers
  are not affected.

- No start press while the status says ``finishing`` (v0.123.0): such a
  charger starts only from ``preparing``.
- A full or pausing car gets no start (``control_steps(no_start=)``,
  v0.123.0, ``car_full.FullWatch.holds``).

- A stop has a backup (v0.113.0): the lowest current is set too
  (``_lower_on_stop``), so a charger that misses the stop draws little.

``control_steps`` returns the steps the hub carries out: ``("call", domain,
service, data)`` or ``("sleep", seconds)``.
"""
from __future__ import annotations

from dataclasses import dataclass

from .const import CHARGER_MODEL_TUYA, TUYA_AMP_LEVELS

BUTTON_SETTLE_S = 60.0      # the opposite button may be pressed within this
BUTTON_CONFIRM_S = 180.0    # an unconfirmed press counts this long (v0.63.0)
BUTTON_MAX_PRESSES = 3      # presses in a row without confirmation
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


def is_ev_paused(status) -> bool:
    """The car itself pauses the session (OCPP SuspendedEV)."""
    return _key(status).replace("_", "") == "suspendedev"


def is_passing(status) -> bool:
    """A word that only passes by between two others (v0.123.0)."""
    return _key(status) == "idle"


def is_ending(status) -> bool:
    """A session is being ended, by the car or by a stop (OCPP Finishing)."""
    return _key(status) == "finishing"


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
    # v0.63.0, buttons: the last press confirmed by the charger's readings,
    # unconfirmed presses in a row, given up (and the status then).
    confirmed: bool = False
    presses: int = 0
    failed: bool = False
    failed_status: str | None = None
    failed_told: bool = False
    # v0.113.0: since when a stop is wanted while the charger still runs.
    stop_since: float | None = None

    def recent(self, on: bool, now: float) -> bool:
        return (
            self.commanded_on is on
            and self.commanded_at is not None
            and now - self.commanded_at < BUTTON_SETTLE_S
        )


def _reads(state: ChargerState) -> bool | None:
    """What a button charger's readings say: on with an open session or
    more than 200 W; None without a status or power reading."""
    if state.status is None and state.power_w is None:
        return None
    return is_session_open(state.status) or (state.power_w or 0.0) > DRAWING_W


def _pending(state: ChargerState, memory: ChargerMemory, now: float) -> bool:
    """A press the charger has not confirmed yet, within its wait."""
    return (
        memory.commanded_at is not None
        and not memory.confirmed
        and _reads(state) is not memory.commanded_on
        and now - memory.commanded_at < BUTTON_CONFIRM_S
    )


def is_on(state: ChargerState, memory: ChargerMemory, now: float) -> bool:
    """Is the charger on (switch state, or the button rules)."""
    if not state.uses_buttons:
        return bool(state.switch_on)
    reads = _reads(state)
    if reads is None or _pending(state, memory, now):
        return bool(memory.commanded_on)
    return reads


def note_readings(state: ChargerState, memory: ChargerMemory) -> None:
    """Buttons (v0.63.0): a press the readings confirm resets the count;
    a new status word lets a charger that was given up be tried again."""
    if not state.uses_buttons:
        return
    if (
        memory.commanded_at is not None
        and not memory.confirmed
        and _reads(state) in (None, memory.commanded_on)
    ):
        memory.confirmed, memory.presses = True, 0
        memory.failed, memory.failed_told = False, False
    if memory.failed and state.status != memory.failed_status:
        memory.failed, memory.failed_told, memory.presses = False, False, 0


_ALREADY_ON = ("already active", "session already", "transaction is already", "already charging")
_ALREADY_OFF = ("no active transaction", "not connected", "no transaction")


# A press the charger's integration has sent but not heard back on (v0.84.0;
# an OCPP RemoteStartTransaction with no answer before the integration's
# timeout: "Command ... is still pending"). It may still take: the press
# counts as pressed and the readings (or BUTTON_CONFIRM_S) decide.
_PENDING = ("still pending", "is pending", "timed out", "timeout")


def press_pending(error: str) -> bool:
    """True when a failed press only says the charger has not answered yet
    (v0.84.0): not a rejection, not an error."""
    text = str(error).lower()
    return any(w in text for w in _PENDING)


def rejection_state(start: bool, error: str) -> bool | None:
    """A rejected press that says the charger is already where the press
    wanted it (EV Smart Charger v2.29.1 / v2.25.1 / v2.26.0): True for a
    start ("already active"), False for a stop ("no active transaction",
    "not connected"), else None. A press still pending (`press_pending`)
    is never a rejection (v0.84.0)."""
    text = str(error).lower()
    if press_pending(text):
        return None
    if start and any(w in text for w in _ALREADY_ON):
        return True
    if not start and any(w in text for w in _ALREADY_OFF):
        return False
    return None


def press_rejected(memory: ChargerMemory) -> None:
    """The charger said it is already where the press wanted it: the
    pressed state keeps counting until the readings show it, and that
    button is not pressed again (no notice) until they do or the status
    changes."""
    memory.presses = BUTTON_MAX_PRESSES
    memory.failed_told = True


def _press(state: ChargerState, memory: ChargerMemory, on: bool, now: float) -> bool:
    """Count a press; False when the presses that way are used up."""
    if memory.commanded_on is on and memory.presses > 0:
        if memory.failed or memory.presses >= BUTTON_MAX_PRESSES:
            if not memory.failed:
                memory.failed, memory.failed_status = True, state.status
            return False
        memory.presses += 1
    else:
        memory.presses = 1
        memory.failed, memory.failed_told = False, False
        memory.failed_status = None
    memory.commanded_on, memory.commanded_at, memory.confirmed = on, now, False
    return True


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
        if is_ending(state.status):
            return []            # ending a session: it starts from "preparing"
        if not _press(state, memory, True, now):
            return []            # pressed 3 times without an answer: given up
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
        if not _press(state, memory, False, now):
            return []            # pressed 3 times without an answer: given up
        return [("call", _domain(state.stop_button), "press", {"entity_id": state.stop_button})]
    if state.switch:
        if not force and memory.off_sent_at is not None and now - memory.off_sent_at < RESEND_STOP_S:
            return []            # sent recently: wait for the charger
        memory.off_sent_at, memory.on_sent_at = now, None
        return [("call", _domain(state.switch), "turn_off", {"entity_id": state.switch})]
    return []


def _lower_on_stop(
    state: ChargerState, memory: ChargerMemory, model: str, now: float,
    min_a: int | None, fuse_stop: bool, stopping: bool,
) -> list:
    """The lowest current as a backup for a stop the charger misses
    (v0.113.0): at once when the main fuse stops it, else when it still runs
    ``RESEND_STOP_S`` after the stop was wanted (an ordinary stop that takes
    leaves the current as it was)."""
    running = (
        _reads(state) is True if state.uses_buttons
        else bool(state.switch_on) or (state.power_w or 0.0) > DRAWING_W
    )
    if not running:
        memory.stop_since = None
        return []
    if memory.stop_since is None:
        memory.stop_since = now
    if min_a is None or state.current is None:
        return []
    if not fuse_stop and now - memory.stop_since < RESEND_STOP_S:
        return []
    current = state.current_a if state.current_a is not None else memory.sent_a
    if current is not None and current <= min_a:
        return []
    if (
        memory.sent_a == min_a and memory.current_sent_at is not None
        and now - memory.current_sent_at < RESEND_CURRENT_S
    ):
        return []
    memory.sent_a, memory.current_sent_at = min_a, now
    steps = [set_current_call(state.current, min_a)]
    if stopping and model == CHARGER_MODEL_TUYA:
        steps.insert(0, ("sleep", STOP_DELAY_S))
    return steps


def control_steps(
    target_a: int,
    state: ChargerState,
    memory: ChargerMemory,
    model: str,
    now: float,
    min_a: int | None = None,
    fuse_stop: bool = False,
    no_start: bool = False,
) -> list:
    """The steps that bring the charger to ``target_a`` (0 = stop). With
    ``min_a`` a stop also lowers the current (``_lower_on_stop``).
    ``no_start`` (v0.123.0): the current is still set, a charger that is off
    stays off."""
    note_readings(state, memory)
    on = is_on(state, memory, now)
    if target_a <= 0:
        steps = _off_steps(state, memory, now) if on else []
        return steps + _lower_on_stop(
            state, memory, model, now, min_a, fuse_stop, bool(steps)
        )
    memory.stop_since = None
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
            if no_start and (state.power_w or 0.0) <= DRAWING_W:
                return steps     # a full car: no stop and start for nothing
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
    if not on and not no_start:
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
    """Energy the charger delivered today (kWh), from its power, and what it
    cost (v0.72.0): each part at the buy price when it was charged. Energy
    charged while no price is known adds no cost."""

    def __init__(self, day: str | None = None, kwh: float = 0.0, cost: float = 0.0) -> None:
        self.day = day
        self.kwh = kwh
        self.cost = cost
        self._last: float | None = None

    def _new_day(self, day: str) -> None:
        if day != self.day:
            self.day, self.kwh, self.cost = day, 0.0, 0.0

    def _count(self, kwh: float, price: float | None) -> None:
        self.kwh += kwh
        if price is not None:
            self.cost += kwh * price

    def add(self, power_w: float | None, now: float, day: str, price: float | None = None) -> float:
        """One reading at ``now`` (seconds); a new day starts at 0."""
        self._new_day(day)
        if self._last is not None:
            gap = min(max(0.0, now - self._last), CHARGED_TODAY_MAX_GAP_SECONDS)
            self._count(max(0.0, power_w or 0.0) * gap / 3_600_000, price)
        self._last = now
        return round(self.kwh, 3)

    def add_kwh(self, kwh: float | None, now: float, day: str, price: float | None = None) -> float:
        """An energy meter's increase (v0.52.0): with a meter the charger's
        energy is counted from it, not from the power."""
        self._new_day(day)
        if kwh is not None:
            self._count(max(0.0, kwh), price)
        self._last = now
        return round(self.kwh, 3)
