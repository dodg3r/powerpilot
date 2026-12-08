"""Heat pump Eco on the most expensive hours of each day (v0.35.0, v0.41.0).

Pure, no Home Assistant. Eco saves electricity on the dearest hours: with
at most ``max_hours`` Eco hours per day, the heat pump (or its boiler) is set
to Eco on that many of the most expensive hours of each calendar day, with
or without a home battery and whatever the battery plan covers (v0.41.0;
before, only expensive hours the battery could not cover).

The day's hours are picked among all its known hours, the ones already past
included, so the Eco hours stay put as the day goes on (a day never gets
more than ``max_hours``).

Shadow shows the Eco hours; Control switches the entity the user picked from
the heat pump's own integration (``EcoControl``, ``eco_command``). The heat
pump's own integration stays in charge of everything else.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Iterable

from .heat_pump import _norm, is_eco_state

# Below this the house needs nothing from the battery (solar covers it).
_NEED_KWH = 0.05
DEFAULT_ECO_MAX_HOURS = 3.0
# v0.38.0: what Eco takes off the house use in the battery plan (kWh per
# hour). Eco is a saving mode (shorter run intervals, a lower setpoint), not
# off: a little less during Eco.
DEFAULT_ECO_DURING_KWH = 0.2
# v0.71.0: after Eco the house and the water are cooler and the heat pump
# runs flat out to catch up, so the hours after an Eco period use MORE
# (v0.38.0-v0.70.0 counted less the hour after, the wrong way round). The
# extra kWh in all, spread evenly over this many hours.
DEFAULT_ECO_REBOUND_KWH = 0.5
DEFAULT_ECO_REBOUND_HOURS = 1.0
MAX_ECO_REBOUND_HOURS = 6
# At least this long between two Eco periods (the battery plan may change
# its mind within an hour; v0.32.0 decided mid-hour re-planning is right).
MIN_SWITCH_SECONDS = 600.0
# v0.37.0: a command the entity does not follow within this long is sent
# again, at most RETRIES more times; then a notice.
CONFIRM_SECONDS = 120.0
RETRIES = 3
# v0.41.1: an Eco period that ends before a sent Eco shows up keeps the
# claim this long, so a late Eco is still given back.
LATE_SECONDS = CONFIRM_SECONDS * (RETRIES + 1)

# v0.85.0: "Fewer Eco hours when it is cold": the day's Eco hours shrink
# from the setting's maximum at this outdoor temperature (and warmer) down
# to none at the user's limit (and colder), on a straight line, by the
# day's mean forecast temperature.
ECO_COLD_FULL_C = 0.0
DEFAULT_ECO_MIN_OUTDOOR_C = -20.0

REASON_OFF = "off"                  # the setting is off
REASON_READ_MODE = "read_mode"
REASON_NO_PRICES = "no_prices"
REASON_DEAREST = "dearest"          # Eco now: one of the day's dearest hours
REASON_NONE_NOW = "not_now"         # Eco planned later, not now
REASON_NONE_LEFT = "none_left"      # no Eco hours ahead (max 0, or all past)

# The Eco entity (Control): switch / input_boolean: on = Eco. select /
# input_select: the option whose name contains "eco". climate: the preset
# whose name contains "eco" (``eco_command``).
_NORMAL_NAMES = ("normal", "comfort", "standard", "auto", "home", "none")


def cover_share(
    battery_kwh: float | None, load_kwh: float, solar_kwh: float, eta_out: float = 1.0
) -> float:
    """How much of what the house needs from the battery the plan gives (0-1).

    ``battery_kwh``: the plan's change of stored energy this hour (negative
    when it discharges). 1.0 when the house needs nothing from it.
    """
    need = max(0.0, float(load_kwh or 0) - float(solar_kwh or 0))
    if need <= _NEED_KWH:
        return 1.0
    given = max(0.0, -(battery_kwh or 0.0)) * eta_out
    return round(min(1.0, given / need), 3)


@dataclass(frozen=True)
class EcoHour:
    start: datetime
    price: float | None
    day: date | None = None      # the local calendar day (default: start's date)


@dataclass(frozen=True)
class EcoPlan:
    hours: frozenset             # the starts set to Eco, from the current hour on
    reason: str
    now: bool = False            # Eco in the current hour

    def is_eco(self, start: datetime) -> bool:
        return start in self.hours


def eco_count(max_hours: float | None) -> int:
    """Whole Eco hours per day (a part hour counts as a whole one)."""
    return max(0, int(-(-float(max_hours or 0) // 1)))


def cold_eco_hours(
    max_hours: float | None, mean_c: float | None, min_outdoor_c: float | None
) -> int:
    """Whole Eco hours for a day with the mean outdoor temperature
    ``mean_c`` (v0.85.0): the full count from ``ECO_COLD_FULL_C`` up, none
    at ``min_outdoor_c`` and below, in between on a straight line (rounded
    down, so a cold day never gets more than the line). Without a
    temperature or with a limit not below ``ECO_COLD_FULL_C`` the full
    count."""
    full = eco_count(max_hours)
    if mean_c is None or min_outdoor_c is None or min_outdoor_c >= ECO_COLD_FULL_C:
        return full
    if mean_c >= ECO_COLD_FULL_C:
        return full
    if mean_c <= min_outdoor_c:
        return 0
    share = (mean_c - min_outdoor_c) / (ECO_COLD_FULL_C - min_outdoor_c)
    return max(0, min(full, int(full * share + 1e-9)))


def plan_eco(
    hours: list[EcoHour],
    current_hour: datetime,
    enabled: bool,
    max_hours: float,
    off_hours: Iterable[datetime] = (),
    day_counts: dict | None = None,
) -> EcoPlan:
    """The hours the heat pump goes to Eco, from the current hour on.

    ``hours``: every known hour of the days concerned, past hours of today
    included (they keep the day's picks stable). Per calendar day the
    ``max_hours`` dearest hours are picked; ties go to the earlier hour.
    ``off_hours`` (v0.66.0): hours the heat pump is planned off (control
    type Both); Eco is only picked among the hours it runs.
    ``day_counts`` (v0.85.0): Eco hours for a day that differ from
    ``max_hours`` (fewer when it is cold, ``cold_eco_hours``).
    """
    if not enabled:
        return EcoPlan(frozenset(), REASON_OFF)
    priced = [h for h in hours if h.price is not None]
    if not any(h.start >= current_hour for h in priced):
        return EcoPlan(frozenset(), REASON_NO_PRICES)
    count = eco_count(max_hours)
    off = set(off_hours)
    by_day: dict = {}
    for h in priced:
        if h.start in off:
            continue
        by_day.setdefault(h.day or h.start.date(), []).append(h)
    picked: set[datetime] = set()
    for day, day_hours in by_day.items():
        day_hours.sort(key=lambda h: (-h.price, h.start))
        take = (day_counts or {}).get(day, count)
        picked.update(h.start for h in day_hours[:take] if h.start >= current_hour)
    now = current_hour in picked
    if now:
        reason = REASON_DEAREST
    elif picked:
        reason = REASON_NONE_NOW
    else:
        reason = REASON_NONE_LEFT
    return EcoPlan(frozenset(picked), reason, now)


def eco_load_cut(
    eco_hours: Iterable[datetime],
    during_kwh: float,
    rebound_kwh: float = 0.0,
    rebound_hours: float = DEFAULT_ECO_REBOUND_HOURS,
) -> dict[datetime, float]:
    """kWh less house use per hour start that Eco gives (v0.38.0); below
    zero = more use.

    ``during_kwh`` less on every Eco hour. ``rebound_kwh`` (v0.71.0) more
    after each Eco period, spread evenly over the ``rebound_hours`` hours
    after it (an hour that is Eco itself takes no share). Values below zero
    count as zero; at least one hour, at most ``MAX_ECO_REBOUND_HOURS``.
    """
    during = max(0.0, float(during_kwh or 0))
    rebound = max(0.0, float(rebound_kwh or 0))
    spread = int(max(1, min(MAX_ECO_REBOUND_HOURS, round(float(rebound_hours or 1)))))
    starts = set(eco_hours)
    cut: dict[datetime, float] = {}
    for start in starts:
        if during:
            cut[start] = cut.get(start, 0.0) + during
        if rebound and start + timedelta(hours=1) not in starts:
            # The last hour of an Eco period: the catch-up follows it.
            for k in range(1, spread + 1):
                at = start + timedelta(hours=k)
                if at not in starts:
                    cut[at] = cut.get(at, 0.0) - rebound / spread
    return {s: round(v, 3) for s, v in cut.items() if abs(v) > 1e-9}


def add_cuts(*cuts: dict) -> dict:
    """Several heat pumps' cuts summed per hour start."""
    total: dict = {}
    for cut in cuts:
        for start, kwh in (cut or {}).items():
            total[start] = round(total.get(start, 0.0) + kwh, 3)
    return total


# ---------- Control: switching the user's Eco entity ----------


def _pick(options: list, eco: bool, restore_to: str | None) -> str | None:
    names = [o for o in options if isinstance(o, str)]
    if eco:
        return next((o for o in names if "eco" in o.lower()), None)
    if restore_to in names and "eco" not in str(restore_to).lower():
        return restore_to
    for wanted in _NORMAL_NAMES:
        for o in names:
            if _norm(o) == wanted:
                return o
    return next((o for o in names if "eco" not in o.lower()), None)


def eco_command(
    domain: str, eco: bool, options: list | None = None, restore_to: str | None = None
) -> tuple[str, str, dict] | None:
    """(domain, service, data without entity_id) that sets Eco on / off.

    None when the entity cannot do it (no Eco option, unknown domain).
    """
    if domain in ("switch", "input_boolean"):
        return domain, "turn_on" if eco else "turn_off", {}
    if domain in ("select", "input_select"):
        option = _pick(list(options or []), eco, restore_to)
        return (domain, "select_option", {"option": option}) if option else None
    if domain == "climate":
        preset = _pick(list(options or []), eco, restore_to)
        return (domain, "set_preset_mode", {"preset_mode": preset}) if preset else None
    return None


def entity_is_eco(domain: str, state: str | None, preset: str | None = None) -> bool | None:
    """Is the Eco entity in Eco now (climate: its preset)."""
    if domain == "climate":
        return is_eco_state(preset) if preset is not None else None
    if domain in ("switch", "input_boolean"):
        text = _norm(state)
        return None if text is None else text == "on"
    return is_eco_state(state)


class EcoControl:
    """Switches the Eco entity in Control, without fighting the user.

    v0.37.0: Eco counts as set only once the entity shows it. A command the
    entity does not follow within ``CONFIRM_SECONDS`` is sent again, at most
    ``RETRIES`` more times; then PowerPilot gives up for the Eco period and
    ``failed`` is set once (the hub sends a notice). Only Eco turned off
    after the entity showed it counts as a change by hand, which is left
    alone until the Eco period ends. PowerPilot only gives back an Eco it
    set (to what the entity was before). Between two Eco periods at least
    ``MIN_SWITCH_SECONDS`` pass; giving back when Control is left goes at
    once.

    v0.41.1: PowerPilot keeps its *claim* on an Eco it sent until the entity
    is seen out of Eco again, and the claim is kept over a restart:

    - giving back is checked like setting: the entity must leave Eco within
      ``CONFIRM_SECONDS``, else the command is sent again (``RETRIES`` more
      times, then ``release_failed`` once);
    - an Eco period that ends before a sent Eco shows up keeps the claim for
      ``LATE_SECONDS``, so a late Eco is still given back;
    - after a restart (also one in the middle of giving back) the entity's
      real state decides: Eco outside the Eco hours is given back, a missing
      Eco inside them is sent again (not taken as a change by hand).

    v0.42.0 (the maintainer's decision): in Control the real state is
    corrected against the wanted one whoever set it. Eco outside the Eco
    hours is taken away also when PowerPilot did not set it (by hand, an
    automation, the heat pump itself), with the same confirmation and
    retries; Eco already on when an Eco hour starts counts as PowerPilot's.
    Eco turned off by hand during an Eco hour is still left alone until the
    period ends. ``corrects_foreign`` is off for ``PowerControl``.
    """

    corrects_foreign = True

    def __init__(self) -> None:
        self.owned = False                 # Eco set by PowerPilot and seen
        self.claimed = False               # Eco sent by PowerPilot, not given back yet
        self.restore_to: str | None = None  # the entity's state before
        self.last_at: float | None = None   # last Eco on / give back
        self.pending = False               # Eco sent, not seen yet
        self.sent_at: float | None = None
        self.tries = 0
        self.by_hand = False               # turned off by hand this period
        self.gave_up = False               # not followed this period
        self.failed = False                # gave up just now (one notice)
        self.releasing = False             # give back sent, not seen yet
        self.release_at: float | None = None
        self.release_tries = 0
        self.release_failed = False        # gave up giving back just now
        self.release_gave_up = False       # gave up; not tried again while in Eco
        self.restored = False              # claim read back after a restart

    def as_dict(self) -> dict:
        return {"owned": self.claimed, "restore_to": self.restore_to}

    def restore(self, data) -> None:
        if isinstance(data, dict):
            claimed = bool(data.get("owned"))
            self.owned = self.claimed = self.restored = claimed
            restore_to = data.get("restore_to")
            self.restore_to = restore_to if isinstance(restore_to, str) else None

    @property
    def state(self) -> str:
        """For the page: owned / pending / releasing / by_hand / failed / idle."""
        if self.releasing:
            return "releasing"
        if self.owned:
            return "owned"
        if self.pending:
            return "pending"
        if self.gave_up:
            return "failed"
        if self.by_hand:
            return "by_hand"
        return "idle"

    def step(
        self,
        active: bool,
        want: bool,
        domain: str,
        is_eco: bool | None,
        state: str | None,
        options: list | None,
        mono: float,
    ) -> tuple[str, str, dict] | None:
        """The command to send now, or None. Call it on every update."""
        self.failed = False
        self.release_failed = False
        if is_eco is False or (active and want):
            self.release_gave_up = False
        if not active or not want:
            return self._step_off(active, domain, is_eco, options, mono)
        # Eco is wanted now.
        if self.releasing:
            # A new Eco period while giving back.
            self.releasing = False
            self.release_tries = 0
            if is_eco:
                self.owned = self.claimed = True
                return None
            self._drop()
        if self.owned:
            if is_eco is False:
                if self.restored:
                    # Read back after a restart and not in Eco: set it again.
                    self._drop()
                else:
                    self._drop()
                    self.by_hand = True     # turned off by hand: leave it
                    return None
            else:
                if is_eco:
                    self.restored = False
                return None
        if self.by_hand or self.gave_up or is_eco is None:
            return None
        if self.pending:
            if is_eco:
                self.pending = False        # seen: it is ours now
                self.owned = True
                self.tries = 0
                return None
            if self.sent_at is not None and mono - self.sent_at < CONFIRM_SECONDS:
                return None
            if self.tries > RETRIES:
                self.pending = False
                self.gave_up = True
                self.failed = True
                return None
            return self._send_eco(domain, options, mono)
        if is_eco:
            if self.claimed or self.corrects_foreign:
                # A late Eco of ours, or (v0.42.0) Eco already on: taken
                # over, so it is taken away when the period ends.
                self.owned = self.claimed = True
            return None
        if self.last_at is not None and mono - self.last_at < MIN_SWITCH_SECONDS:
            return None
        self.restore_to = state
        self.tries = 0
        self.last_at = mono
        return self._send_eco(domain, options, mono)

    def _step_off(self, active, domain, is_eco, options, mono):
        """Eco not wanted (the period is over, or Control left)."""
        self.by_hand = False
        self.gave_up = False
        self.pending = False
        self.tries = 0
        if self.releasing:
            if is_eco is False:
                self._drop()                # given back and seen
                return None
            if is_eco is None:
                return None
            if self.release_at is not None and mono - self.release_at < CONFIRM_SECONDS:
                return None
            if self.release_tries > RETRIES:
                self._drop()
                self.release_failed = True
                self.release_gave_up = True
                return None
            return self._send_back(domain, options, mono)
        if not self.claimed:
            if not (self.corrects_foreign and active and is_eco is True
                    and not self.release_gave_up):
                self.owned = False
                return None
            # v0.42.0: Eco outside the Eco hours that PowerPilot did not
            # set is taken away too (back to the normal option).
            self.owned = self.claimed = True
            self.restore_to = None
        if is_eco is None:
            return None                     # unknown: decide when it is known
        if is_eco is False:
            if self.owned:
                # Seen in Eco before (or read back after a restart) and out
                # of it now: nothing to give back.
                self._drop()
                return None
            if self.sent_at is not None and mono - self.sent_at < LATE_SECONDS:
                return None                 # a sent Eco may still arrive
            self._drop()
            return None
        # In Eco, and ours.
        self.owned = True
        if active and self.last_at is not None and mono - self.last_at < MIN_SWITCH_SECONDS:
            return None                     # too soon; given back later
        return self._give_back(domain, options, mono)

    def _drop(self) -> None:
        self.owned = False
        self.claimed = False
        self.releasing = False
        self.release_tries = 0
        self.restored = False
        self.restore_to = None

    def _send_eco(self, domain: str, options: list | None, mono: float):
        command = eco_command(domain, True, options)
        if command is None:
            return None
        self.pending = True
        self.claimed = True
        self.sent_at = mono
        self.tries += 1
        return command

    def _back_command(self, domain: str, options: list | None):
        return eco_command(domain, False, options, self.restore_to)

    def _give_back(self, domain: str, options: list | None, mono: float):
        command = self._back_command(domain, options)
        self.last_at = mono
        if command is None:
            self._drop()
            return None
        self.owned = False
        self.restored = False
        self.releasing = True
        self.release_at = mono
        self.release_tries = 1
        return command

    def _send_back(self, domain: str, options: list | None, mono: float):
        command = self._back_command(domain, options)
        if command is None:
            self._drop()
            return None
        self.release_at = mono
        self.release_tries += 1
        return command
