"""When a heat pump would run (pure, no Home Assistant, v0.9.0).

Each heat pump has two ways to decide, like the charging in EV Smart
Charger:

- Auto: a number of run hours per calendar day, placed on the day's
  cheapest hours (total price). Since v0.15.0 an hour with forecast solar
  surplus counts at what the surplus would have been sold for, so the heat
  pump is placed on the sun when that is cheaper (``solar_surplus``). With
  the price limit on (v0.105.0) only hours under it count, so the run hours
  are the most it runs and a day may get fewer hours, or none; the hours
  only the limit stops are marked (``price_stopped``, v0.122.0).
- Manual: a start and a stop time per weekday, each day switched on or off.
  A stop at or before the start runs past midnight into the next day.

Both can be limited to "only when the outdoor temperature is below X". The
outdoor temperature now is used for every hour ahead (there is no forecast).

The schedule is only shown (Shadow and Control): nothing is sent to the
heat pump for it. Since v0.35.0 Control switches the heat pump's Eco entity
on expensive hours the home battery can not cover (``heat_pump_eco.py``);
its settings live here too.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from .heat_pump_eco import (
    DEFAULT_ECO_REBOUND_HOURS,
    DEFAULT_ECO_REBOUND_KWH,
    DEFAULT_ECO_DURING_KWH,
    DEFAULT_ECO_MAX_HOURS,
    DEFAULT_ECO_MIN_OUTDOOR_C,
)
from .heat_pump_power import CONTROL_TYPES, DEFAULT_CONTROL_TYPE
from .values import parse_time

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
SCHEDULE_AUTO = "auto"
SCHEDULE_MANUAL = "manual"
SCHEDULE_MODES = [SCHEDULE_AUTO, SCHEDULE_MANUAL]
# Start / stop times offered (every 15 minutes).
TIME_OPTIONS = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 15, 30, 45)]

DEFAULT_RUN_HOURS = 8.0
DEFAULT_MAX_OUTDOOR_C = 5.0
# Auto's price limit (v0.105.0), in the price sensor's unit.
DEFAULT_MAX_PRICE = 1.0
DEFAULT_START = "06:00"
DEFAULT_STOP = "22:00"
# Hours shown ahead when no prices reach further.
HOURS_AHEAD = 24
# At most this many hours ahead (today and tomorrow).
MAX_HOURS_AHEAD = 48

REASON_READ_MODE = "read_mode"
REASON_OUTDOOR = "outdoor_limit"
REASON_NO_PRICES = "no_prices"
REASON_PRICE = "price_limit"
REASON_AUTO = "auto"
REASON_MANUAL = "manual"



@dataclass(frozen=True)
class DaySetting:
    enabled: bool = True
    start: str = DEFAULT_START
    stop: str = DEFAULT_STOP


def _default_days() -> dict[str, DaySetting]:
    return {day: DaySetting() for day in DAYS}


@dataclass
class ScheduleSettings:
    """A heat pump's own settings (number / select / switch entities)."""

    mode: str = "read"
    schedule_mode: str = SCHEDULE_AUTO
    run_hours: float = DEFAULT_RUN_HOURS
    # Auto: only hours whose price is below ``max_price`` (v0.105.0).
    price_limit: bool = False
    max_price: float = DEFAULT_MAX_PRICE
    outdoor_limit: bool = False
    max_outdoor_c: float = DEFAULT_MAX_OUTDOOR_C
    days: dict[str, DaySetting] = field(default_factory=_default_days)
    # Eco on expensive hours the home battery can not cover (v0.35.0).
    eco_expensive: bool = True
    eco_max_hours: float = DEFAULT_ECO_MAX_HOURS
    # Less house use in the battery plan during Eco (v0.38.0) and more after
    # it, spread over some hours (v0.71.0; was less the hour after).
    eco_during_kwh: float = DEFAULT_ECO_DURING_KWH
    eco_rebound_kwh: float = DEFAULT_ECO_REBOUND_KWH
    eco_rebound_hours: float = DEFAULT_ECO_REBOUND_HOURS
    # Use what was learnt from the heat pump instead of those three
    # (v0.118.0, ``eco_learning.py``).
    eco_learn: bool = True
    # Fewer Eco hours when it is cold (v0.85.0, off by default): none at
    # ``eco_min_outdoor_c`` and colder (``heat_pump_eco.cold_eco_hours``).
    eco_cold_limit: bool = False
    eco_min_outdoor_c: float = DEFAULT_ECO_MIN_OUTDOOR_C
    # What Control controls (v0.39.0): Eco only (default), on / off only or
    # both (``heat_pump_power.py``).
    control_type: str = DEFAULT_CONTROL_TYPE

    def get(self, key: str):
        """The value behind an entity key (see ``set``)."""
        day, _, part = key.partition("_")
        if day in DAYS:
            setting = self.days[day]
            return {"enabled": setting.enabled, "start": setting.start, "stop": setting.stop}.get(part)
        return getattr(self, key, None)

    def set(self, key: str, value) -> bool:
        """Change one setting; True when it changed.

        Keys: mode, schedule_mode, run_hours, price_limit, max_price,
        outdoor_limit, max_outdoor_c,
        eco_expensive, eco_max_hours, eco_during_kwh, eco_rebound_kwh,
        eco_rebound_hours, eco_learn, eco_cold_limit, eco_min_outdoor_c, control_type,
        <day>_enabled, <day>_start, <day>_stop.
        """
        day, _, part = key.partition("_")
        if day in DAYS:
            current = self.days[day]
            if part == "enabled":
                new = replace(current, enabled=bool(value))
            elif part in ("start", "stop") and parse_time(value) is not None:
                new = replace(current, **{part: value})
            else:
                return False
            if new == current:
                return False
            self.days[day] = new
            return True
        if key in (
            "run_hours", "max_price", "max_outdoor_c", "eco_max_hours", "eco_during_kwh",
            "eco_rebound_kwh", "eco_rebound_hours", "eco_min_outdoor_c",
        ):
            value = float(value)
        elif key in ("price_limit", "outdoor_limit", "eco_expensive", "eco_learn", "eco_cold_limit"):
            value = bool(value)
        elif key == "control_type":
            if value not in CONTROL_TYPES:
                return False
        elif key not in ("mode", "schedule_mode"):
            return False
        if getattr(self, key) == value:
            return False
        setattr(self, key, value)
        return True


def manual_fraction(hour: datetime, days: dict[str, DaySetting]) -> float:
    """How much of the hour starting at ``hour`` the manual schedule runs."""
    end = hour + timedelta(hours=1)
    total = 0.0
    # A window that started the day before may run past midnight.
    for offset in (-1, 0):
        date = (hour + timedelta(days=offset)).date()
        setting = days.get(DAYS[date.weekday()])
        if setting is None or not setting.enabled:
            continue
        start, stop = parse_time(setting.start), parse_time(setting.stop)
        if start is None or stop is None:
            continue
        if stop <= start:
            stop += 24 * 60
        midnight = hour.replace(
            year=date.year, month=date.month, day=date.day, hour=0, minute=0,
            second=0, microsecond=0,
        )
        window_start = midnight + timedelta(minutes=start)
        window_end = midnight + timedelta(minutes=stop)
        overlap = (min(end, window_end) - max(hour, window_start)).total_seconds()
        if overlap > 0:
            total += overlap / 3600
    return min(1.0, round(total, 4))


def cheapest_hours(
    prices: dict[datetime, float | None], run_hours: float, below: float | None = None
) -> set[datetime]:
    """The cheapest ``run_hours`` hours of every calendar day with prices.

    Hours without a price are never picked; equal prices go to the earlier
    hour. A part of an hour (e.g. 7.5) rounds up. With ``below`` only hours
    under that price are picked, so a day may get fewer.
    """
    count = max(0, int(-(-float(run_hours) // 1)))
    by_day: dict = {}
    for start, price in prices.items():
        if price is None or (below is not None and price >= below):
            continue
        by_day.setdefault(start.date(), []).append((price, start))
    picked: set[datetime] = set()
    for hours in by_day.values():
        hours.sort(key=lambda item: (item[0], item[1]))
        picked.update(start for _, start in hours[:count])
    return picked


@dataclass(frozen=True)
class HeatPumpPlan:
    state: str | None          # "run", "off" or None (read mode)
    reason: str
    hours: list[dict]
    blocked: bool = False      # the outdoor limit stops it
    planned_hours_today: float = 0.0
    # Run hours over every hour in the plan (to the last known price, at
    # least a day) and when that horizon ends (v0.11.0).
    planned_hours: float = 0.0
    planned_until: datetime | None = None
    # Run hours placed on forecast solar surplus (v0.15.0).
    solar_hours: float = 0.0


def plan_heat_pump(
    settings: ScheduleSettings,
    current_hour: datetime,
    prices: dict[datetime, float | None],
    outdoor_c: float | None,
    effective: dict[datetime, float | None] | None = None,
    surplus: dict[datetime, float] | None = None,
) -> HeatPumpPlan:
    """Per hour from now on: would the heat pump run, and how much of it.

    ``effective``: the price per hour counting the solar surplus the heat
    pump would use (Auto picks on it); ``surplus``: kWh per hour.
    """
    surplus = surplus or {}
    if settings.mode not in ("shadow", "control"):
        return HeatPumpPlan(None, REASON_READ_MODE, [])
    last_price = max((s for s, p in prices.items() if p is not None), default=None)
    count = HOURS_AHEAD
    if last_price is not None and last_price >= current_hour:
        count = max(count, int((last_price - current_hour).total_seconds() // 3600) + 1)
    count = min(count, MAX_HOURS_AHEAD)
    hours = [current_hour + timedelta(hours=i) for i in range(count)]

    blocked = bool(
        settings.outdoor_limit
        and outdoor_c is not None
        and outdoor_c >= settings.max_outdoor_c
    )
    auto = settings.schedule_mode != SCHEDULE_MANUAL
    picked_on = prices
    if effective:
        # Only hours with a total price can be picked.
        picked_on = {s: (effective.get(s, p) if p is not None else None) for s, p in prices.items()}
    limit = settings.max_price if auto and settings.price_limit else None
    cheap = cheapest_hours(picked_on, settings.run_hours, limit) if auto else set()
    # Hours that would have run without the price limit (v0.122.0).
    stopped = cheapest_hours(picked_on, settings.run_hours) - cheap if limit is not None else set()
    rows = []
    for start in hours:
        if auto:
            run = 1.0 if start in cheap else 0.0
        else:
            run = manual_fraction(start, settings.days)
        rows.append(
            {
                "start": start.isoformat(),
                "run": 0.0 if blocked else run,
                "scheduled": run,
                "price_stopped": start in stopped,
                "price": prices.get(start),
                "surplus_kwh": surplus.get(start, 0.0),
                "effective_price": (effective or {}).get(start, prices.get(start)),
            }
        )
    today = current_hour.date()
    planned_today = sum(r["run"] for r, s in zip(rows, hours) if s.date() == today)
    if blocked:
        reason = REASON_OUTDOOR
    elif auto and not any(p is not None for p in prices.values()):
        reason = REASON_NO_PRICES
    elif current_hour in stopped:
        # Only the price limit keeps it from running now.
        reason = REASON_PRICE
    else:
        reason = REASON_AUTO if auto else REASON_MANUAL
    state = "run" if rows and rows[0]["run"] > 0 else "off"
    return HeatPumpPlan(
        state,
        reason,
        rows,
        blocked,
        round(planned_today, 2),
        round(sum(r["run"] for r in rows), 2),
        hours[-1] + timedelta(hours=1) if hours else None,
        round(sum(r["run"] for r in rows if r["surplus_kwh"] > 0), 2),
    )
