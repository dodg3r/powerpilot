"""PowerPilot's own EV charging (pure, no Home Assistant, v0.16.0 / v0.17.0).

Brought in from EV Smart Charger:

- Per EV charger a mode (Read / Shadow / Control) and, since v0.17.0, the
  weekly planner: per weekday "car ready" (on / off), a ready time and a
  target level. The deadline is the ready time of the next day with car
  ready on; no such day in the coming week = no charge plan (solar only).
  With "keep weekly charging" off a day turns itself off once its ready
  time has passed (done by the hub).
- The charge plan: the energy the car misses to the day's target (capped by
  the car's own charge limit) at the night current, on the cheapest hours
  before the deadline. An hour with forecast solar surplus counts at what
  the solar would sell for. Before a sunny day (solar forecast at or above
  the threshold) the dark hours of the night before it are only a reserve.
  The plan goes live when the prices reach the deadline, or at the sunset
  before it at the latest. A car without a level (the guest) gets the 5
  cheapest hours. Target reached latches per deadline (a 1 % drop does not
  restart); raising the target re-opens it.
- v0.47.0 (EV Smart Charger v2.20.0 / v2.21.0 / v2.25.1 / v2.26.0):
  an hour where planned charging started stays planned for the rest of the
  hour (``committed``), and a running hour keeps the plan live. When the
  plan goes live without every price (the sunset fallback) hours without a
  price may be planned too, latest first, so missing prices never leave
  the car empty; right after a start without any price the plan waits
  (``startup_grace``). A running session survives a "not connected" blink
  of the charger status for 60 s (``ConnectGrace``).
- v0.48.0 (EV Smart Charger v2.8.0 / v2.10.2 / v2.11.0 / v2.36.0): a
  daily Boost schedule (``boost_schedule`` with ``boost_start`` /
  ``boost_end``; the hub turns it into ``scheduled_boost``), Stop and
  Force never on at once (turning one on turns the other off), the solar
  charging tuning (``solar_max_amps``, ``solar_drop_delay``,
  ``spike_delay``, ``import_threshold``) and ``force_auto_off`` (Force
  off when the car is unplugged; Boost always turns off then).
- v0.72.0: Boost is called Force charging (its current until its target,
  off at unplug); the old Force (the highest current, no target), Force off
  at unplug and the Boost schedule are gone. Stop and Force charging are
  never on at once. The setting keys stay ``boost`` / ``boost_amps`` /
  ``boost_target`` so the entity ids and their restored states stay.
- v0.77.0: a one-tap charge plan (``QuickPlan``, the charger's switch
  "Charge plan for tomorrow", a button until v0.79.0): tomorrow (today before 04:00) gets car ready,
  the quick ready time (10:00) and the quick target (80 %). It is a one-off:
  once its ready time has passed the day's own values come back, each only
  if nobody changed it in between. Turned off earlier, they come back at
  once.
- v0.128.0: the plan per hour or per quarter hour (``plan_step``), when the
  price sensor has quarter prices; the quarters are held together in passes
  (``charge_planner.pick_quarters``).
- In the order of EV Smart Charger: Stop charging > no car plugged in >
  Force charging (its current until its target) > a planned hour (the night current) > solar surplus (charging
  profile "solar_surplus") > idle.

The main fuse limits the current in the end (``fuse_math``, by the hub).
Shadow shows what PowerPilot would do. Only Control sends anything to the
charger, from the hub (``charger.control_steps``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import math

from .car_full import ForceTarget
from .charge_planner import (
    build_plan,
    build_quarter_plan,
    energy_needed_kwh,
    pick_cheapest,
    pick_quarters,
    quarter_of,
    quarter_prices,
    window_hours,
    window_quarters,
)
from .charger import amp_levels, level_at_or_below
from .const import CHARGER_MODEL_GENERIC, GUEST_HOURS
from .solar_charge import IMPORT_THRESHOLD_W as DEFAULT_IMPORT_THRESHOLD_W
from .solar_surplus import effective_prices
from .values import parse_time

VOLTAGE = 230.0
DEFAULT_TARGET_SOC = 80.0
DEFAULT_READY_TIME = "08:00"
DEFAULT_QUICK_TIME = "10:00"       # the one-tap charge plan (v0.77.0)
QUICK_SAME_DAY_BEFORE_HOUR = 4     # a tap before 04:00 plans for the same day
DEFAULT_NIGHT_AMPS = 16
DEFAULT_SOLAR_SKIP_KWH = 15.0
DEFAULT_PHASES = 3
DEFAULT_MIN_A = 6
DEFAULT_MAX_A = 16
DEFAULT_EFFICIENCY = 0.9
DEFAULT_SOLAR_MAX_A = 16           # EV Smart Charger v2.36.0
DEFAULT_SOLAR_DROP_DELAY_S = 30
DEFAULT_SPIKE_DELAY_S = 10         # 0 = no fast response to a sudden load
SOLAR_SKIP_MIN_HOURS = 2           # sun hours needed before the deadline
DISCONNECT_GRACE_S = 60.0          # a running session survives a blink this long
STARTUP_GRACE_S = 600.0            # no price-less plan this long after a start
OVERVIEW_HOURS = 12                # hours shown without a car-ready day

PROFILE_MANUAL = "manual"
PROFILE_SOLAR = "solar_surplus"
PROFILES = (PROFILE_MANUAL, PROFILE_SOLAR)

STEP_HOUR = "hour"                # the charge plan per hour (default)
STEP_QUARTER = "quarter"          # per quarter hour (v0.128.0)
PLAN_STEPS = (STEP_HOUR, STEP_QUARTER)

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

EV_STATE_CHARGE = "charge"        # a planned hour, Boost or Force
EV_STATE_SOLAR = "solar"          # live solar surplus
EV_STATE_IDLE = "idle"
EV_STATE_PAUSED = "paused"        # wanted to charge, the main fuse said no

REASON_READ_MODE = "read_mode"
REASON_PLANNED = "planned"
REASON_SOLAR = "solar_surplus"
REASON_TARGET = "target_reached"
REASON_WAITING = "waiting"        # planned later
REASON_WAITING_PRICES = "waiting_for_prices"
REASON_NO_SOC = "no_car_level"
REASON_NO_CAPACITY = "no_capacity"
REASON_NO_PRICES = "no_prices"
REASON_FUSE = "fuse_limit"
REASON_GUEST = "guest"            # a car without a level: the cheapest hours
REASON_NO_READY_DAY = "no_ready_day"
REASON_NO_CAR = "no_car"          # nothing plugged in (charger status)
REASON_STOPPED = "stopped"        # Stop charging is on
REASON_BOOST = "boost"
REASON_BOOST_DONE = "boost_done"  # Force charging reached its target
REASON_FULL = "full"              # the car takes no more (v0.123.0, ``car_full``)



def _clamp(value, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


@dataclass
class EvSettings:
    """An EV charger's own settings (select / number / switch entities)."""

    mode: str = "read"
    profile: str = PROFILE_SOLAR
    plan_step: str = STEP_HOUR
    night_amps: float = DEFAULT_NIGHT_AMPS
    solar_skip_kwh: float = DEFAULT_SOLAR_SKIP_KWH
    keep_weekly: bool = True
    boost: bool = False
    boost_amps: float = DEFAULT_MAX_A
    boost_target: float = DEFAULT_TARGET_SOC
    stop: bool = False
    car: str = ""                    # the active car's name (v0.17.0)
    # Solar surplus like EV Smart Charger (v0.18.0): the start offset (A)
    # and "home battery first up to" (%, 0 = off).
    solar_offset: float = 0.0
    battery_first: float = 0.0
    # v0.48.0 (EV Smart Charger): solar charging tuning.
    solar_max_amps: float = DEFAULT_SOLAR_MAX_A
    solar_drop_delay: float = DEFAULT_SOLAR_DROP_DELAY_S
    spike_delay: float = DEFAULT_SPIKE_DELAY_S
    import_threshold: float = DEFAULT_IMPORT_THRESHOLD_W
    # v0.77.0: the one-tap charge plan's ready time and target.
    quick_time: str = DEFAULT_QUICK_TIME
    quick_target: float = DEFAULT_TARGET_SOC
    ready: dict = field(default_factory=lambda: {d: False for d in DAYS})
    ready_time: dict = field(default_factory=lambda: {d: DEFAULT_READY_TIME for d in DAYS})
    target: dict = field(default_factory=lambda: {d: DEFAULT_TARGET_SOC for d in DAYS})

    _DAY_KEYS = {"ready": "ready", "time": "ready_time", "target": "target"}

    def _day_key(self, key: str) -> tuple[dict, str, str] | None:
        """("ready_monday") -> (the dict, "monday", "ready")."""
        kind, _, day = key.partition("_")
        if day in DAYS and kind in self._DAY_KEYS:
            return getattr(self, self._DAY_KEYS[kind]), day, kind
        return None

    def get(self, key: str):
        found = self._day_key(key)
        if found is not None:
            values, day, _ = found
            return values[day]
        if key.startswith("_"):
            return None
        return getattr(self, key, None)

    def set(self, key: str, value) -> bool:
        """Change one setting; True when it changed."""
        found = self._day_key(key)
        if found is not None:
            values, day, kind = found
            if kind == "ready":
                value = bool(value)
            elif kind == "time":
                if parse_time(value) is None:
                    return False
            else:
                value = _clamp(value, 0, 100)
            if values[day] == value:
                return False
            values[day] = value
            return True
        if key in ("boost_target", "quick_target"):
            value = _clamp(value, 0, 100)
        elif key in ("night_amps", "boost_amps"):
            value = _clamp(value, 1, 80)
        elif key == "solar_skip_kwh":
            value = _clamp(value, 0, 200)
        elif key == "solar_offset":
            value = _clamp(value, -4, 4)
        elif key == "battery_first":
            value = _clamp(value, 0, 100)
        elif key == "solar_max_amps":
            value = _clamp(value, 6, 32)
        elif key == "solar_drop_delay":
            value = _clamp(value, 5, 600)
        elif key == "spike_delay":
            value = _clamp(value, 0, 120)
        elif key == "import_threshold":
            value = _clamp(value, 0, 5000)
        elif key in ("keep_weekly", "boost", "stop"):
            value = bool(value)
        elif key == "profile":
            if value not in PROFILES:
                return False
        elif key == "plan_step":
            if value not in PLAN_STEPS:
                return False
        elif key == "car":
            value = str(value or "")
        elif key == "quick_time":
            if parse_time(value) is None:
                return False
        elif key != "mode":
            return False
        if getattr(self, key) == value:
            return False
        setattr(self, key, value)
        # Stop and Force charging are opposites (EV Smart Charger v2.10.2,
        # Force charging since v0.72.0): turning one on turns the other off.
        if key == "stop" and value:
            self.boost = False
        elif key == "boost" and value:
            self.stop = False
        return True


def _number(value, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


@dataclass(frozen=True)
class EvCharger:
    """Fixed facts of a charger (from the config flow) and its car's size."""

    phases: int = DEFAULT_PHASES
    min_a: int = DEFAULT_MIN_A
    max_a: int = DEFAULT_MAX_A
    capacity_kwh: float = 0.0
    efficiency: float = DEFAULT_EFFICIENCY
    model: str = CHARGER_MODEL_GENERIC

    @classmethod
    def from_values(cls, phases, min_a, max_a, capacity_kwh=0.0, model=None) -> "EvCharger":
        phases_n = 1 if int(_number(phases, DEFAULT_PHASES)) == 1 else 3
        low = int(_number(min_a, DEFAULT_MIN_A))
        high = max(low, int(_number(max_a, DEFAULT_MAX_A)))
        return cls(
            phases_n, low, high, max(0.0, float(capacity_kwh or 0.0)),
            model=model or CHARGER_MODEL_GENERIC,
        )

    @property
    def levels(self) -> list[int]:
        return amp_levels(self.model, self.min_a, self.max_a)

    def level(self, amps: float) -> int:
        """The highest current the charger takes not above ``amps``."""
        return level_at_or_below(min(amps, self.max_a), self.levels)

    def power_kw(self, amps: float) -> float:
        return round(self.phases * VOLTAGE * max(0.0, amps) / 1000, 3)

    def amps_for(self, watts: float | None) -> int:
        """The most current the given power allows, 0 below the minimum."""
        if watts is None or watts <= 0:
            return 0
        amps = math.floor(watts / (self.phases * VOLTAGE) + 1e-6)
        return self.level(amps)

    def current_for(self, watts: float | None) -> float:
        """The current per phase a charger power means (A)."""
        if watts is None or watts <= 0:
            return 0.0
        return watts / (self.phases * VOLTAGE)


def ready_deadline(day: date, settings: EvSettings, key: str, tzinfo=None) -> datetime:
    minutes = parse_time(settings.ready_time.get(key))
    if minutes is None:
        minutes = parse_time(DEFAULT_READY_TIME) or 0
    return datetime(day.year, day.month, day.day, tzinfo=tzinfo) + timedelta(minutes=minutes)


def next_deadline(now: datetime, settings: EvSettings) -> tuple[datetime | None, str | None]:
    """The next ready time of a day with car ready on (a week ahead)."""
    for offset in range(8):
        day = now.date() + timedelta(days=offset)
        key = DAYS[day.weekday()]
        deadline = ready_deadline(day, settings, key, now.tzinfo)
        if deadline > now and settings.ready[key]:
            return deadline, key
    return None, None


def passed_ready_days(last: datetime | None, now: datetime, settings: EvSettings) -> list[str]:
    """Car-ready days whose ready time passed between two rounds (for
    "keep weekly charging" off). The first round only records."""
    if last is None or now <= last:
        return []
    out: list[str] = []
    day = last.date()
    while day <= now.date():
        key = DAYS[day.weekday()]
        ready = ready_deadline(day, settings, key, now.tzinfo)
        if last < ready <= now and settings.ready[key] and key not in out:
            out.append(key)
        day += timedelta(days=1)
    return out


def solar_skip_hours(
    hours: list[datetime],
    deadline: datetime,
    sunrise: datetime | None,
    sunset_before: datetime | None,
    forecast_kwh: float | None,
    threshold_kwh: float,
) -> set[datetime]:
    """The dark hours of the night before a sunny day (only a reserve).

    ``sunrise`` is the sunny day's sunrise, ``sunset_before`` the sunset of
    the day before it, ``forecast_kwh`` that day's solar forecast."""
    if (
        threshold_kwh <= 0 or forecast_kwh is None or forecast_kwh < threshold_kwh
        or sunrise is None or deadline < sunrise + timedelta(hours=SOLAR_SKIP_MIN_HOURS)
    ):
        return set()
    out = set()
    for hour in hours:
        mid = hour + timedelta(minutes=30)
        if mid < sunrise and (sunset_before is None or mid >= sunset_before):
            out.add(hour)
    return out


def quick_plan_deadline(now: datetime, ready_time: str) -> datetime:
    """When the one-tap charge plan wants the car ready: ``ready_time``
    tomorrow, or today when tapped before 04:00 (the night before); never a
    time already passed."""
    minutes = parse_time(ready_time)
    if minutes is None:
        minutes = parse_time(DEFAULT_QUICK_TIME) or 0
    day = now.date()
    if now.hour >= QUICK_SAME_DAY_BEFORE_HOUR:
        day += timedelta(days=1)
    deadline = datetime(day.year, day.month, day.day, tzinfo=now.tzinfo) + timedelta(minutes=minutes)
    if deadline <= now:
        deadline += timedelta(days=1)
    return deadline


@dataclass
class QuickPlan:
    """The one-tap charge plan of one charger (v0.77.0): one weekday's car
    ready, ready time and target set for one deadline, and the values they
    had before, given back once the deadline has passed."""

    day: str | None = None
    deadline: datetime | None = None
    before: dict = field(default_factory=dict)    # setting key -> earlier value
    set_to: dict = field(default_factory=dict)    # setting key -> value set

    @property
    def active(self) -> bool:
        return self.day is not None and self.deadline is not None

    def start(self, now: datetime, settings: EvSettings) -> list[str]:
        """Tap: set the day; returns every setting key that changed (an
        earlier one-off for another day is given back first)."""
        deadline = quick_plan_deadline(now, settings.quick_time)
        day = DAYS[deadline.date().weekday()]
        wanted = {
            f"ready_{day}": True,
            f"time_{day}": f"{deadline.hour:02d}:{deadline.minute:02d}",
            f"target_{day}": float(settings.quick_target),
        }
        changed: list[str] = []
        if self.active and (self.day != day or self.deadline != deadline):
            changed += self.finish(settings)
        if not self.active:
            self.before = {key: settings.get(key) for key in wanted}
        for key, value in wanted.items():
            if settings.set(key, value):
                changed.append(key)
        self.day, self.deadline = day, deadline
        self.set_to = {key: settings.get(key) for key in wanted}
        return list(dict.fromkeys(changed))

    def update(self, now: datetime, settings: EvSettings) -> list[str]:
        """Each round: once the deadline has passed, give the day back."""
        if self.active and now >= self.deadline:
            return self.finish(settings)
        return []

    def finish(self, settings: EvSettings) -> list[str]:
        """Give back each value that still is what the tap set."""
        changed = [
            key
            for key, value in self.before.items()
            if key in self.set_to
            and settings.get(key) == self.set_to[key]
            and settings.set(key, value)
        ]
        self.day, self.deadline, self.before, self.set_to = None, None, {}, {}
        return changed

    def dump(self) -> dict | None:
        if not self.active:
            return None
        return {
            "day": self.day,
            "deadline": self.deadline.isoformat(),
            "before": dict(self.before),
            "set_to": dict(self.set_to),
        }

    def load(self, data) -> None:
        if not isinstance(data, dict) or data.get("day") not in DAYS:
            return
        try:
            deadline = datetime.fromisoformat(str(data.get("deadline")))
        except ValueError:
            return
        before, set_to = data.get("before"), data.get("set_to")
        if isinstance(before, dict) and isinstance(set_to, dict):
            self.day, self.deadline = data["day"], deadline
            self.before, self.set_to = dict(before), dict(set_to)


@dataclass
class SunInfo:
    """What the hub knows of the sun for the plan (all optional)."""

    sunset_before_deadline: datetime | None = None
    sunrise: datetime | None = None          # the next sunny day's sunrise
    sunset_eve: datetime | None = None       # the sunset the evening before it
    forecast_kwh: float | None = None        # that day's solar forecast


@dataclass
class TargetLatch:
    """Target reached, per deadline and target (EV Smart Charger v2.20.1)."""

    deadline: datetime | None = None
    target: float | None = None
    # Latched on the car's last known level, not a reading (v0.122.0).
    estimated: bool = False

    def clear(self) -> None:
        self.deadline, self.target = None, None
        self.estimated = False

    def update(
        self, deadline: datetime | None, target: float, soc: float | None,
        estimated: bool = False,
    ) -> bool:
        if self.deadline != deadline or (self.target is not None and target > self.target):
            self.clear()
        if self.estimated and not estimated and soc is not None and soc < target:
            self.clear()    # the car answers again and misses energy
        if deadline is not None and soc is not None and soc >= target:
            if self.deadline is None or not estimated:
                self.estimated = estimated
            self.deadline, self.target = deadline, target
        return deadline is not None and self.deadline == deadline


@dataclass
class ConnectGrace:
    """A running session survives a short "not connected" (v0.47.0, EV
    Smart Charger v2.26.0: Growatt THOR blinks "not connected")."""

    since: float | None = None

    def update(self, connected: bool, active: bool, now: float) -> bool:
        """``connected`` as read, ``active``: the charger was charging.
        Returns whether the plan treats the car as plugged in."""
        if connected:
            self.since = None
            return True
        if self.since is None:
            self.since = now
        return active and now - self.since < DISCONNECT_GRACE_S


@dataclass
class EvPlan:
    state: str | None                # None in Read mode
    reason: str
    want_a: int = 0                  # before the main fuse
    allowed_a: int = 0               # after the main fuse (set by the hub)
    planned: list[datetime] = field(default_factory=list)
    cheapest: list[datetime] = field(default_factory=list)
    unpriced: bool = False           # hours without a price are planned (v0.47.0)
    needed_kwh: float | None = None
    deadline: datetime | None = None
    ready_day: str | None = None
    target_soc: float | None = None
    hours: list[dict] = field(default_factory=list)
    power_kw: float = 0.0            # at the night current
    solar_hours: float = 0
    plan_active: bool = False
    expected_at: datetime | None = None   # when a plan waiting for prices is made
    solar_skip: bool = False
    reserve_used: bool = False
    connected: bool = True
    # What ``planned`` and ``cheapest`` count in: 60 (hours) or 15 minutes.
    step_min: int = 60

    @property
    def quarters(self) -> bool:
        return self.step_min == 15

    def planned_hours(self) -> list[datetime]:
        """The hours with planned charging in them."""
        return _hours_of(self.planned) if self.quarters else list(self.planned)

    def cheapest_hours(self) -> list[datetime]:
        return _hours_of(self.cheapest) if self.quarters else list(self.cheapest)

    def kwh_by_hour(self) -> dict[datetime, float]:
        """The planned charging per hour (kWh), the last hour only what is
        left (for the battery plan)."""
        by_slot = self.kwh_by_slot()
        if not self.quarters:
            return by_slot
        out: dict[datetime, float] = {}
        for start, kwh in by_slot.items():
            hour = start.replace(minute=0)
            out[hour] = round(out.get(hour, 0.0) + kwh, 3)
        return out

    def kwh_for_battery(self, now: datetime) -> dict[datetime, float]:
        """``kwh_by_hour`` as the battery plan reads it: it takes an hour's
        kWh as spread over the whole hour and counts the part still left of
        the hour now, but a plan per quarter holds only the quarters left."""
        out = self.kwh_by_hour()
        hour = now.replace(minute=0, second=0, microsecond=0)
        if self.quarters and hour in out:
            out[hour] = round(out[hour] * 4 / (4 - now.minute // 15), 3)
        return out

    def kwh_by_slot(self) -> dict[datetime, float]:
        """The same per planned hour or quarter, as ``planned`` counts."""
        left = self.needed_kwh
        full = self.power_kw * self.step_min / 60
        out: dict[datetime, float] = {}
        for start in self.planned:
            kwh = full if left is None else min(full, max(0.0, left))
            if kwh <= 0:
                break
            out[start] = round(kwh, 3)
            if left is not None:
                left -= kwh
        return out


def _hours_of(quarters: list[datetime]) -> list[datetime]:
    return sorted({q.replace(minute=0) for q in quarters})


# The charge plan chart shows at least this many hours (v0.33.0), the same
# window as the heat pump schedule (``heat_pump_schedule.HOURS_AHEAD``).
SHOWN_HOURS_MIN = 24
# A ready time further away than this does not stretch the chart (v0.131.0):
# a ready time six days ahead gave 154 columns without any width.
SHOWN_WINDOW_MAX = 48
# The next day's prices are published about this hour (local time).
PRICES_PUBLISHED_HOUR = 13


def plan_expected_at(
    now: datetime, deadline: datetime | None, sunset: datetime | None
) -> datetime | None:
    """About when a plan that waits for prices is made (v0.131.0): when the
    prices of the deadline's day are published, the day before it, or at the
    sunset before the deadline if that comes first. None once it has passed."""
    if deadline is None:
        return None
    # A ready time at midnight needs only the day before's prices.
    last_day = (deadline - timedelta(minutes=1)).date()
    day = last_day - timedelta(days=1)
    at = datetime(day.year, day.month, day.day, PRICES_PUBLISHED_HOUR, tzinfo=deadline.tzinfo)
    if sunset is not None and sunset < at:
        at = sunset
    return at if at > now else None


def shown_hours(
    plan_hours: list[datetime], current_hour: datetime, known: dict[datetime, float]
) -> list[datetime]:
    """The hours the charge plan shows (v0.32.0): the plan's window and every
    later hour with a known price, so a ready time does not cut the chart
    off (the page marks the ready time instead). Since v0.33.0 at least
    ``SHOWN_HOURS_MIN`` hours, like the heat pump schedule: hours whose
    price is not published yet carry no price (the page hatches them).
    Since v0.131.0 a window longer than ``SHOWN_WINDOW_MAX`` (a ready time
    days away) is left out."""
    if len(plan_hours) > SHOWN_WINDOW_MAX:
        plan_hours = []
    last = max((h for h in known if h >= current_hour), default=None)
    end = plan_hours[-1] + timedelta(hours=1) if plan_hours else current_hour
    if last is not None and last + timedelta(hours=1) > end:
        end = last + timedelta(hours=1)
    end = max(end, current_hour + timedelta(hours=SHOWN_HOURS_MIN))
    return window_hours(current_hour, end)


def _hours_without_level(
    hours: list[datetime], known: dict[datetime, float], kept: list[datetime], count: int
) -> list[datetime]:
    """The hours for a car whose need is not known: the ``count`` cheapest
    left (a started one among them), every hour left when none is."""
    if count <= 0:
        return hours
    prices = {h: known[h] for h in hours if h in known}
    return pick_cheapest(
        [h for h in hours if h in known or h in kept], prices, count, required=kept
    )


def plans_quarters(settings: EvSettings, quarters: dict | None, current_hour: datetime) -> bool:
    """The plan is per quarter hour: chosen, and there are quarter prices."""
    return settings.plan_step == STEP_QUARTER and any(
        s >= current_hour and p is not None for s, p in (quarters or {}).items()
    )


def plan_ev(
    settings: EvSettings,
    charger: EvCharger,
    now: datetime,
    current_hour: datetime,
    prices: dict[datetime, float | None],
    soc: float | None,
    *,
    surplus: dict[datetime, float] | None = None,
    sell: dict[datetime, float | None] | None = None,
    spare_w: float | None = None,
    limit: float | None = None,
    guest: bool = False,
    connected: bool = True,
    sun: SunInfo | None = None,
    latch: TargetLatch | None = None,
    solar_a: int | None = None,
    committed: set[datetime] | None = None,
    startup_grace: bool = False,
    remembered: bool = False,
    full: bool = False,
    hours_used: int = 0,
    force: ForceTarget | None = None,
    quarters: dict[datetime, float | None] | None = None,
    sell_quarters: dict[datetime, float | None] | None = None,
) -> EvPlan:
    """What the charger should do now and when it charges until the deadline.

    ``spare_w``: solar the car could take right now (what is sold plus what
    the car already takes). ``limit``: the car's own charge limit (%), which
    caps every target and counts as full. ``guest``: a car without a level
    gets the ``GUEST_HOURS`` cheapest hours, less the ``hours_used`` it has
    already charged for this ready time, and when they are used up every hour
    left until it is full (v0.123.0). ``connected``: a car is plugged
    in (charger status); without it the plan is still made, but nothing
    charges. ``solar_a``: the current solar charging wants now
    (``solar_charge.SolarCharge``, v0.18.0); without it the spare power is
    turned into a current directly. ``committed``: hours where planned
    charging started (kept planned, v0.47.0). ``startup_grace``: Home
    Assistant started a moment ago (a plan without any price waits).
    ``remembered``: ``soc`` is the car's last known level (v0.122.0).
    ``full``: the car takes no more (``car_full.FullWatch``, v0.123.0). It
    ends the charge plan and solar charging, so the charger is turned off;
    with Force charging on the charger stays available (``want_a``) and the
    car may take power again. ``force``: Force charging's reached target; the
    charger then does what it would without Force charging. ``quarters`` /
    ``sell_quarters``: the prices per quarter hour. With the setting
    ``plan_step`` on quarter the plan, ``committed`` and ``hours_used`` are
    then in quarters (v0.128.0); without quarter prices it is per hour.
    """
    if settings.mode == "read":
        return EvPlan(None, REASON_READ_MODE)
    sun = sun or SunInfo()
    cap = limit if limit is not None and 0 < limit <= 100 else 100.0
    night_a = charger.level(settings.night_amps) or charger.min_a
    power = charger.power_kw(night_a)
    known = {s: p for s, p in prices.items() if p is not None}
    effective = (
        effective_prices(known, sell or {}, surplus, power) if surplus else dict(known)
    )
    effective = {s: p for s, p in effective.items() if p is not None}
    surplus = surplus or {}
    deadline, day = next_deadline(now, settings)
    by_quarter = plans_quarters(settings, quarters, current_hour)
    result = EvPlan(EV_STATE_IDLE, REASON_WAITING, power_kw=power, connected=connected,
                    deadline=deadline, ready_day=day, step_min=15 if by_quarter else 60)
    slot, step, per_hour = current_hour, timedelta(hours=1), 1
    slot_price = effective           # what each hour or quarter really costs
    if by_quarter:
        slot, step, per_hour = quarter_of(now, current_hour), timedelta(minutes=15), 4
        slot_price = quarter_prices(known, quarters)
        if surplus:
            # The surplus as a power is the same in each quarter of its hour.
            slot_price = effective_prices(
                slot_price,
                quarter_prices({s: p for s, p in (sell or {}).items() if p is not None},
                               sell_quarters or {}),
                {h + step * k: kwh for h, kwh in surplus.items() for k in range(4)},
                power,
            )
    needed = None
    if deadline is None:
        # Overview: every hour with a known price, the cheapest marked.
        last = max((h for h in effective if h >= current_hour), default=None)
        end = max(
            (last + timedelta(hours=1)) if last else current_hour,
            current_hour + timedelta(hours=OVERVIEW_HOURS),
        )
        hours = window_hours(current_hour, end)
        if by_quarter:
            plan = build_quarter_plan(
                slots=window_quarters(slot, end), deadline=end, prices=slot_price,
                cheapest_count=GUEST_HOURS * 4, needed_kwh=None, power_kw=power,
            )
        else:
            plan = build_plan(
                window_start=current_hour, deadline=end, prices=effective,
                cheapest_count=GUEST_HOURS, needed_kwh=None, power_kw=power,
            )
        result.reason = REASON_NO_READY_DAY
        planned: list[datetime] = []
        skip: set[datetime] = set()
    else:
        target = min(settings.target[day], cap)
        result.target_soc = target
        completed = (latch or TargetLatch()).update(
            deadline, target, soc, estimated=remembered
        ) or full
        hours = window_hours(current_hour, deadline)
        skip = solar_skip_hours(
            hours, deadline, sun.sunrise, sun.sunset_eve, sun.forecast_kwh,
            settings.solar_skip_kwh,
        )
        result.solar_skip = bool(skip)
        # The plan is made whether or not the car is plugged in (v0.30.0):
        # the chosen car's level, target and ready time are known, so the
        # page, the battery plan and the plug-in notice see the charging it
        # will do. Only charging itself waits for the plug (below).
        wants = not completed
        if wants and not guest and charger.capacity_kwh > 0:
            needed = energy_needed_kwh(soc, target, charger.capacity_kwh, charger.efficiency)
        slots = window_quarters(slot, deadline) if by_quarter else hours
        kept = sorted(h for h in (committed or ()) if h in slots) if wants else []
        # The quarter before this one charged: going on is no new pass.
        running = by_quarter and slot - step in (committed or ())
        slot_skip = {s for s in slots if s.replace(minute=0) in skip} if by_quarter else skip
        if by_quarter:
            plan = build_quarter_plan(
                slots=slots, deadline=deadline, prices=slot_price,
                cheapest_count=GUEST_HOURS * 4,
                needed_kwh=needed if wants else 0.0, power_kw=power,
                running=running, committed=kept, reserve=slot_skip,
            )
        else:
            plan = build_plan(
                window_start=current_hour, deadline=deadline, prices=effective,
                cheapest_count=GUEST_HOURS,
                needed_kwh=needed if wants else 0.0,
                power_kw=power, earliest=now, allowed=set(hours) - skip, reserve=skip,
                committed=kept or None,
            )
        covered = all(h in known for h in hours)
        sunset = sun.sunset_before_deadline
        result.plan_active = bool(
            covered
            or kept
            or (sunset is not None and now >= sunset)
            or (sunset is None and deadline - now <= timedelta(hours=OVERVIEW_HOURS))
        )
        if not known and not kept and startup_grace:
            # v0.47.0 (EV Smart Charger v2.25.1): the price integration is
            # often not ready right after a start; no plan without prices.
            result.plan_active = False
        if not wants:
            planned = []
        elif needed is None:
            open_slots = [
                s for s in slots if (s not in slot_skip or s in kept) and s + step > now
            ]
            count = GUEST_HOURS * per_hour - hours_used
            if by_quarter and count > 0:
                priced = sum(1 for s in open_slots if s in slot_price or s in kept)
                planned = pick_quarters(
                    slots, slot_price, min(count, priced), power / 4,
                    running=running, committed=kept, reserve=slot_skip,
                )
            else:
                planned = _hours_without_level(
                    open_slots, known=effective, kept=kept, count=count,
                )
        elif needed <= 0:
            planned = []
        elif covered:
            planned = [s for s in plan.planned if s in slot_price or s in kept]
        else:
            # The plan went live without every price (v0.47.0, EV Smart
            # Charger v2.21.0): hours without a price may be planned too,
            # latest first, so missing prices never leave the car empty.
            planned = list(plan.planned)
            result.unpriced = any(s not in slot_price for s in planned)
        if not result.plan_active:
            planned = []
        result.reserve_used = plan.reserve_used and bool(planned)
        if completed:
            needed = 0.0
    result.planned = planned
    result.cheapest = list(plan.cheapest)
    result.needed_kwh = None if needed is None else round(needed, 2)
    sunny = [s for s in planned if surplus.get(s.replace(minute=0) if by_quarter else s, 0.0) > 0]
    result.solar_hours = len(sunny) / 4 if by_quarter else len(sunny)
    planned_hours, cheapest_hours = set(result.planned_hours()), set(result.cheapest_hours())
    slot_kwh = result.kwh_by_slot() if by_quarter else {}
    result.hours = [
        {
            "start": s.isoformat(),
            "charge": s in planned_hours,
            "cheapest": s in cheapest_hours,
            "reserve": s in skip,
            "price": known.get(s),
            "effective_price": effective.get(s),
            "surplus_kwh": surplus.get(s, 0.0),
            "after_deadline": deadline is not None and s >= deadline,
            # Each quarter's planned kWh and whether it is a cheapest one.
            **({
                "charge_q": [slot_kwh.get(s + step * k, 0.0) for k in range(4)],
                "cheapest_q": [s + step * k in plan.cheapest for k in range(4)],
            } if by_quarter else {}),
        }
        for s in shown_hours(hours, current_hour, known)
    ]
    at_limit = full or (soc is not None and soc >= cap)

    def charge(reason: str, amps: int, state: str = EV_STATE_CHARGE) -> EvPlan:
        result.state, result.reason, result.want_a = state, reason, amps
        return result

    if settings.stop:
        result.reason = REASON_STOPPED
        return result
    if not connected:
        result.reason = REASON_NO_CAR
        return result
    if settings.boost:
        boost_a = charger.level(settings.boost_amps) or charger.min_a
        to_limit = settings.boost_target >= cap     # the car itself stops there
        if full or (at_limit and to_limit and not remembered):
            # It may take power again, e.g. for heating.
            return charge(REASON_FULL, boost_a, EV_STATE_IDLE)
        if to_limit or not (force or ForceTarget()).update(True, settings.boost_target, soc):
            return charge(REASON_BOOST, boost_a)
    elif force is not None:
        force.update(False, settings.boost_target, soc)
    if slot in planned and deadline is not None and now < deadline:
        return charge(REASON_PLANNED, night_a)
    if settings.profile != PROFILE_SOLAR or at_limit:
        solar_a = 0
    elif solar_a is None:
        solar_a = charger.amps_for(spare_w)
    if solar_a:
        return charge(REASON_SOLAR, solar_a, EV_STATE_SOLAR)
    if full:
        result.reason = REASON_FULL
        return result
    if settings.boost:
        result.reason = REASON_BOOST_DONE
        return result
    if deadline is None:
        return result
    if needed == 0:
        result.reason = REASON_TARGET
    elif not known:
        result.reason = REASON_NO_PRICES
    elif not result.plan_active:
        result.reason = REASON_WAITING_PRICES
        result.expected_at = plan_expected_at(now, deadline, sun.sunset_before_deadline)
    elif guest:
        result.reason = REASON_GUEST
    elif charger.capacity_kwh <= 0:
        result.reason = REASON_NO_CAPACITY
    elif soc is None:
        result.reason = REASON_NO_SOC
    return result


def apply_ceiling(plan: EvPlan, ceiling_a: int | None, charger: EvCharger) -> EvPlan:
    """The main fuse's ceiling on what the plan wants (None: no fuse set)."""
    if plan.state is None:
        return plan
    allowed = plan.want_a if ceiling_a is None else min(plan.want_a, ceiling_a)
    allowed = level_at_or_below(allowed, charger.levels) if allowed > 0 else 0
    plan.allowed_a = allowed
    if plan.want_a > 0 and allowed == 0:
        plan.state, plan.reason = EV_STATE_PAUSED, REASON_FUSE
    return plan
