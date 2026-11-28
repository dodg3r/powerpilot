"""Heat pump Eco on expensive hours the home battery cannot cover (v0.35.0).

Pure, no Home Assistant. When the home battery does not have the energy for
every expensive hour (it ran short, or the plan saves it for dearer hours),
the heat pump (or its boiler) is set to Eco during the expensive hours the
battery leaves to the grid, so less is bought at the dearest prices.

- An hour is *expensive* when its price level is ``high`` (the dearest third
  of the known hours, ``price.price_level``).
- With a home battery plan, an hour counts as *covered* when the plan lets
  the battery give at least ``COVER_SHARE`` of what the house needs from it
  (house use minus solar). Without a home battery every expensive hour is
  uncovered; a home battery that has no plan (Read) gives no Eco hours, since
  nothing is known about what it covers.
- At most ``max_hours`` Eco hours per calendar day, the dearest first.

Shadow shows the Eco hours; Control switches the entity the user picked from
the heat pump's own integration (``EcoControl``, ``eco_command``). The heat
pump's own integration stays in charge of everything else.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from .heat_pump import _norm, is_eco_state

# The battery covers an hour when it gives at least this share of what the
# house needs from it (house use minus solar).
COVER_SHARE = 0.8
# Below this the house needs nothing from the battery (solar covers it).
_NEED_KWH = 0.05
DEFAULT_ECO_MAX_HOURS = 3.0
# v0.38.0: what Eco takes off the house use in the battery plan (kWh per
# hour). Eco is a saving mode (shorter run intervals, a lower setpoint), not
# off: a little less during Eco, clearly less the hour after, while the
# house sits at the lowered setpoint.
DEFAULT_ECO_DURING_KWH = 0.2
DEFAULT_ECO_AFTER_KWH = 0.5
# At least this long between two Eco periods (the battery plan may change
# its mind within an hour; v0.32.0 decided mid-hour re-planning is right).
MIN_SWITCH_SECONDS = 600.0
# v0.37.0: a command the entity does not follow within this long is sent
# again, at most RETRIES more times; then a notice.
CONFIRM_SECONDS = 120.0
RETRIES = 3

REASON_OFF = "off"                  # the setting is off
REASON_READ_MODE = "read_mode"
REASON_NO_PRICES = "no_prices"
REASON_NO_BATTERY_PLAN = "no_battery_plan"
REASON_BATTERY_SHORT = "battery_short"   # Eco now: the battery cannot cover it
REASON_EXPENSIVE = "expensive"           # Eco now: expensive, no home battery
REASON_NONE_NOW = "not_now"              # Eco planned later, not now
REASON_NOT_NEEDED = "not_needed"         # every expensive hour is covered

# Domains the Eco entity may have (Control). switch / input_boolean: on =
# Eco. select / input_select: the option whose name contains "eco". climate:
# the preset whose name contains "eco".
ECO_CONTROL_DOMAINS = ["switch", "input_boolean", "select", "input_select", "climate"]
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
    level: str | None            # low / normal / high
    covered: float | None = None  # the battery's cover share, None = no battery


@dataclass(frozen=True)
class EcoPlan:
    hours: frozenset             # the starts set to Eco
    reason: str
    now: bool = False            # Eco in the current hour
    uncovered: int = 0           # expensive hours the battery leaves (all days)

    def is_eco(self, start: datetime) -> bool:
        return start in self.hours


def plan_eco(
    hours: list[EcoHour],
    current_hour: datetime,
    enabled: bool,
    max_hours: float,
    has_battery: bool,
    battery_planned: bool,
) -> EcoPlan:
    """The hours the heat pump goes to Eco, from the current hour on."""
    if not enabled:
        return EcoPlan(frozenset(), REASON_OFF)
    ahead = [h for h in hours if h.start >= current_hour and h.price is not None]
    if not ahead:
        return EcoPlan(frozenset(), REASON_NO_PRICES)
    if has_battery and not battery_planned:
        return EcoPlan(frozenset(), REASON_NO_BATTERY_PLAN)
    uncovered = [
        h for h in ahead
        if h.level == "high" and (
            not has_battery or h.covered is None or h.covered < COVER_SHARE
        )
    ]
    count = max(0, int(-(-float(max_hours or 0) // 1)))
    by_day: dict = {}
    for h in uncovered:
        by_day.setdefault(h.start.date(), []).append(h)
    picked: set[datetime] = set()
    for day_hours in by_day.values():
        day_hours.sort(key=lambda h: (-h.price, h.start))
        picked.update(h.start for h in day_hours[:count])
    now = current_hour in picked
    if now:
        reason = REASON_BATTERY_SHORT if has_battery else REASON_EXPENSIVE
    elif picked:
        reason = REASON_NONE_NOW
    else:
        reason = REASON_NOT_NEEDED
    return EcoPlan(frozenset(picked), reason, now, len(uncovered))


def eco_load_cut(
    eco_hours: Iterable[datetime], during_kwh: float, after_kwh: float
) -> dict[datetime, float]:
    """kWh less house use per hour start that Eco gives (v0.38.0).

    ``during_kwh`` on every Eco hour, ``after_kwh`` on the hour after each
    Eco period (an hour that is not Eco itself). Values below zero count as
    zero.
    """
    during = max(0.0, float(during_kwh or 0))
    after = max(0.0, float(after_kwh or 0))
    starts = set(eco_hours)
    cut: dict[datetime, float] = {}
    for start in starts:
        if during:
            cut[start] = cut.get(start, 0.0) + during
        nxt = start + timedelta(hours=1)
        if after and nxt not in starts:
            cut[nxt] = cut.get(nxt, 0.0) + after
    return {s: round(v, 3) for s, v in cut.items() if v > 0}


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
    """

    def __init__(self) -> None:
        self.owned = False                 # Eco set by PowerPilot and seen
        self.restore_to: str | None = None  # the entity's state before
        self.last_at: float | None = None   # last Eco on / give back
        self.pending = False               # Eco sent, not seen yet
        self.sent_at: float | None = None
        self.tries = 0
        self.by_hand = False               # turned off by hand this period
        self.gave_up = False               # not followed this period
        self.failed = False                # gave up just now (one notice)

    def as_dict(self) -> dict:
        return {"owned": self.owned, "restore_to": self.restore_to}

    def restore(self, data) -> None:
        if isinstance(data, dict):
            self.owned = bool(data.get("owned"))
            restore_to = data.get("restore_to")
            self.restore_to = restore_to if isinstance(restore_to, str) else None

    @property
    def state(self) -> str:
        """For the page: owned / pending / by_hand / failed / idle."""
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
        if not active or not want:
            # The Eco period is over (or Control left): start afresh.
            self.by_hand = False
            self.gave_up = False
            was_pending = self.pending
            self.pending = False
            self.tries = 0
            mine = self.owned or (was_pending and is_eco is True)
            if not mine:
                self.owned = False
                return None
            if is_eco is False:
                # Already off (by hand): nothing to give back.
                self.owned = False
                self.restore_to = None
                return None
            if active and self.last_at is not None and mono - self.last_at < MIN_SWITCH_SECONDS:
                self.owned = True            # too soon; given back later
                return None
            return self._give_back(domain, options, mono)
        # Eco is wanted now.
        if self.owned:
            if is_eco is False:
                self.owned = False          # turned off by hand: leave it
                self.by_hand = True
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
            return None                     # already Eco by hand: not ours
        if self.last_at is not None and mono - self.last_at < MIN_SWITCH_SECONDS:
            return None
        self.restore_to = state
        self.tries = 0
        self.last_at = mono
        return self._send_eco(domain, options, mono)

    def _send_eco(self, domain: str, options: list | None, mono: float):
        command = eco_command(domain, True, options)
        if command is None:
            return None
        self.pending = True
        self.sent_at = mono
        self.tries += 1
        return command

    def _give_back(self, domain: str, options: list | None, mono: float):
        command = eco_command(domain, False, options, self.restore_to)
        self.owned = False
        self.restore_to = None
        self.last_at = mono
        return command
