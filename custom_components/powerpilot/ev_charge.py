"""PowerPilot's own EV charging (pure, no Home Assistant, v0.16.0).

Brought in from EV Smart Charger: per EV charger a mode (Read / Shadow /
Control), a target level and a "ready by" time. The car's missing energy
is placed on the cheapest hours before the deadline (``charge_planner``);
an hour with forecast solar surplus counts at what the solar would sell for
(``solar_surplus.effective_prices``). Outside the planned hours the car can
take live solar surplus. The main fuse limits the current in the end
(``fuse_math``), applied by the hub.

Shadow shows what PowerPilot would do. Only Control sends anything to the
charger (its current and on / off), from the hub.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import math

from .charge_planner import build_plan, energy_needed_kwh
from .solar_surplus import effective_prices

VOLTAGE = 230.0
DEFAULT_TARGET_SOC = 80.0
DEFAULT_READY_BY = "07:00"
DEFAULT_PHASES = 3
DEFAULT_MIN_A = 6
DEFAULT_MAX_A = 16
DEFAULT_EFFICIENCY = 0.9

EV_STATE_CHARGE = "charge"        # a planned (cheap) hour
EV_STATE_SOLAR = "solar"          # live solar surplus
EV_STATE_IDLE = "idle"
EV_STATE_PAUSED = "paused"        # wanted to charge, the main fuse said no

REASON_READ_MODE = "read_mode"
REASON_PLANNED = "planned"
REASON_SOLAR = "solar_surplus"
REASON_TARGET = "target_reached"
REASON_WAITING = "waiting"        # planned later
REASON_NO_SOC = "no_car_level"
REASON_NO_CAPACITY = "no_capacity"
REASON_NO_PRICES = "no_prices"
REASON_FUSE = "fuse_limit"


def parse_time(text) -> int | None:
    """Minutes after midnight for "HH:MM", or None."""
    if not isinstance(text, str):
        return None
    parts = text.strip().split(":")
    if len(parts) < 2:
        return None
    try:
        hours, minutes = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hours < 24 and 0 <= minutes < 60):
        return None
    return hours * 60 + minutes


@dataclass
class EvSettings:
    """An EV charger's own settings (select / number / switch entities)."""

    mode: str = "read"
    target_soc: float = DEFAULT_TARGET_SOC
    ready_by: str = DEFAULT_READY_BY
    solar_charging: bool = True

    def get(self, key: str):
        return getattr(self, key, None)

    def set(self, key: str, value) -> bool:
        """Change one setting; True when it changed."""
        if key == "target_soc":
            value = max(0.0, min(100.0, float(value)))
        elif key == "solar_charging":
            value = bool(value)
        elif key == "ready_by":
            if parse_time(value) is None:
                return False
        elif key != "mode":
            return False
        if getattr(self, key) == value:
            return False
        setattr(self, key, value)
        return True


def _number(value, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


@dataclass(frozen=True)
class EvCharger:
    """Fixed facts of a charger and its car (from the config flow)."""

    phases: int = DEFAULT_PHASES
    min_a: int = DEFAULT_MIN_A
    max_a: int = DEFAULT_MAX_A
    capacity_kwh: float = 0.0
    efficiency: float = DEFAULT_EFFICIENCY

    @classmethod
    def from_values(cls, phases, min_a, max_a, capacity_kwh) -> "EvCharger":
        phases_n = 1 if int(_number(phases, DEFAULT_PHASES)) == 1 else 3
        low = int(_number(min_a, DEFAULT_MIN_A))
        high = max(low, int(_number(max_a, DEFAULT_MAX_A)))
        return cls(phases_n, low, high, max(0.0, float(capacity_kwh or 0.0)))

    @property
    def levels(self) -> list[int]:
        return list(range(self.min_a, self.max_a + 1))

    def power_kw(self, amps: float) -> float:
        return round(self.phases * VOLTAGE * max(0.0, amps) / 1000, 3)

    def amps_for(self, watts: float | None) -> int:
        """The most current the given power allows, 0 below the minimum."""
        if watts is None or watts <= 0:
            return 0
        amps = int(math.floor(watts / (self.phases * VOLTAGE) + 1e-6))
        if amps < self.min_a:
            return 0
        return min(amps, self.max_a)

    def current_for(self, watts: float | None) -> float:
        """The current per phase a charger power means (A)."""
        if watts is None or watts <= 0:
            return 0.0
        return watts / (self.phases * VOLTAGE)


def deadline_after(now: datetime, ready_by: str) -> datetime:
    """The next "ready by" time after now."""
    minutes = parse_time(ready_by)
    if minutes is None:
        minutes = parse_time(DEFAULT_READY_BY) or 0
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    deadline = today + timedelta(minutes=minutes)
    if deadline <= now:
        deadline += timedelta(days=1)
    return deadline


@dataclass
class EvPlan:
    state: str | None                # None in Read mode
    reason: str
    want_a: int = 0                  # before the main fuse
    allowed_a: int = 0               # after the main fuse (set by the hub)
    planned: list[datetime] = field(default_factory=list)
    needed_kwh: float | None = None
    deadline: datetime | None = None
    hours: list[dict] = field(default_factory=list)
    power_kw: float = 0.0            # at the largest current
    solar_hours: int = 0

    def kwh_by_hour(self) -> dict[datetime, float]:
        """The planned charging per hour (kWh), the last hour only what is
        left (for the battery plan)."""
        left = self.needed_kwh
        out: dict[datetime, float] = {}
        for start in self.planned:
            kwh = self.power_kw if left is None else min(self.power_kw, max(0.0, left))
            if kwh <= 0:
                break
            out[start] = round(kwh, 3)
            if left is not None:
                left -= kwh
        return out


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
) -> EvPlan:
    """What the charger should do now and when it charges until the deadline.

    ``spare_w``: solar the car could take right now (what is sold plus what
    the car already takes).
    """
    if settings.mode == "read":
        return EvPlan(None, REASON_READ_MODE)
    deadline = deadline_after(now, settings.ready_by)
    power = charger.power_kw(charger.max_a)
    needed = (
        energy_needed_kwh(soc, settings.target_soc, charger.capacity_kwh, charger.efficiency)
        if charger.capacity_kwh > 0 else None
    )
    known = {s: p for s, p in prices.items() if p is not None}
    effective = (
        effective_prices(known, sell or {}, surplus, power) if surplus else dict(known)
    )
    effective = {s: p for s, p in effective.items() if p is not None}
    plan = build_plan(
        window_start=current_hour,
        deadline=deadline,
        prices=effective,
        cheapest_count=0,
        needed_kwh=needed,
        power_kw=power,
        earliest=now,
    )
    # Only hours with a known price are planned (an unknown hour is a guess).
    planned = [s for s in plan.planned if s in effective] if needed else []
    surplus = surplus or {}
    rows = [
        {
            "start": s.isoformat(),
            "charge": s in planned,
            "price": known.get(s),
            "effective_price": effective.get(s),
            "surplus_kwh": surplus.get(s, 0.0),
        }
        for s in plan.hours
    ]
    result = EvPlan(
        EV_STATE_IDLE,
        REASON_WAITING,
        planned=planned,
        needed_kwh=None if needed is None else round(needed, 2),
        deadline=deadline,
        hours=rows,
        power_kw=power,
        solar_hours=sum(1 for s in planned if surplus.get(s, 0.0) > 0),
    )
    full = soc is not None and soc >= 100
    if current_hour in planned and (needed or 0) > 0:
        result.state, result.reason, result.want_a = EV_STATE_CHARGE, REASON_PLANNED, charger.max_a
        return result
    solar_a = charger.amps_for(spare_w) if settings.solar_charging and not full else 0
    if solar_a:
        result.state, result.reason, result.want_a = EV_STATE_SOLAR, REASON_SOLAR, solar_a
        return result
    if charger.capacity_kwh <= 0:
        result.reason = REASON_NO_CAPACITY
    elif soc is None:
        result.reason = REASON_NO_SOC
    elif needed == 0:
        result.reason = REASON_TARGET
    elif not known:
        result.reason = REASON_NO_PRICES
    return result


def apply_ceiling(plan: EvPlan, ceiling_a: int | None, charger: EvCharger) -> EvPlan:
    """The main fuse's ceiling on what the plan wants (None: no fuse set)."""
    if plan.state is None:
        return plan
    allowed = plan.want_a if ceiling_a is None else min(plan.want_a, ceiling_a)
    if allowed < charger.min_a:
        allowed = 0
    plan.allowed_a = allowed
    if plan.want_a > 0 and allowed == 0:
        plan.state, plan.reason = EV_STATE_PAUSED, REASON_FUSE
    return plan
