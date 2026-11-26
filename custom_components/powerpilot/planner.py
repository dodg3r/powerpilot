"""Home battery planner (shadow mode: it plans, it never commands).

For the hours ahead it decides, per hour, whether the battery should charge
from the grid, charge from the sun, discharge to the house or rest, so that
the cost of the electricity the house buys is as low as possible.

Method: dynamic programming over the battery's stored energy in small steps.
For every hour and energy level the cheapest way to the end of the horizon is
found backwards; the plan is then read forwards from the current level.
Energy left at the end is valued at the median price of the horizon, so the
planner neither empties the battery just because the horizon ends nor fills
it from the grid at the end for an unknown tomorrow.

Assumptions (kept simple on purpose):
- Discharging only covers the house's own use; energy is never sold.
- Solar beyond what the house uses can charge the battery for free; what is
  left is exported and not valued.
- The house use per hour is an estimate given by the caller (per clock hour
  from its history, see ``load_profile.py``).

Everything here is pure so it can be tested without Home Assistant.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import math

ACTION_IDLE = "idle"
ACTION_CHARGE = "charge"        # from the grid
ACTION_SOLAR = "solar"          # from solar surplus
ACTION_DISCHARGE = "discharge"  # to the house

REASON_CHEAP = "cheap_hour"
REASON_SOLAR = "solar_surplus"
REASON_EXPENSIVE = "expensive_hour"
REASON_HOLD = "hold"
REASON_EMPTY = "battery_low"
REASON_FULL = "battery_full"

# Below this change per hour (kWh) the battery counts as resting.
_IDLE_KWH = 0.05


@dataclass(frozen=True)
class BatterySpec:
    capacity_kwh: float
    max_kw: float
    min_soc: float = 10.0       # percent
    max_soc: float = 100.0      # percent
    efficiency: float = 0.9     # round trip


@dataclass(frozen=True)
class PlanHour:
    start: datetime
    price: float          # total price per kWh
    load_kwh: float       # what the house uses this hour
    solar_kwh: float = 0.0


@dataclass(frozen=True)
class PlannedHour:
    start: datetime
    action: str
    reason: str
    soc_start: float      # percent
    soc_end: float        # percent
    grid_kwh: float       # bought from the grid this hour with the plan
    battery_kwh: float    # + charged into the battery, - taken out


def _leftover_price(hours: list[PlanHour]) -> float:
    """What a kWh left in the battery at the end is worth (median price)."""
    ordered = sorted(h.price for h in hours)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _hour_cost(
    hour: PlanHour, delta: float, eta_in: float, eta_out: float
) -> tuple[float, float, float]:
    """(cost, grid kWh, grid kWh used for charging) for a change of ``delta``."""
    need = max(0.0, hour.load_kwh - hour.solar_kwh)
    surplus = max(0.0, hour.solar_kwh - hour.load_kwh)
    if delta >= 0:
        drawn = delta / eta_in
        from_solar = min(surplus, drawn)
        from_grid = drawn - from_solar
        grid = need + from_grid
        return hour.price * grid, grid, from_grid
    delivered = -delta * eta_out
    grid = max(0.0, need - delivered)
    return hour.price * grid, grid, 0.0


def plan_battery(
    hours: list[PlanHour],
    soc_pct: float,
    spec: BatterySpec,
    steps: int = 40,
) -> list[PlannedHour]:
    """The cheapest plan from the current state of charge over ``hours``."""
    if not hours or spec.capacity_kwh <= 0 or spec.max_kw <= 0:
        return []
    step = spec.capacity_kwh / steps
    lo = math.ceil(spec.min_soc / 100 * steps - 1e-9)
    hi = math.floor(spec.max_soc / 100 * steps + 1e-9)
    hi = max(lo, min(steps, hi))
    levels = range(lo, hi + 1)
    reach = max(1, int(spec.max_kw / step + 1e-9))  # levels per hour
    eta = max(0.5, min(1.0, spec.efficiency))
    eta_in = eta_out = math.sqrt(eta)

    leftover = _leftover_price(hours)
    n = len(hours)
    # value[h][i]: cheapest cost from hour h with level i (minus what is left)
    value = [dict.fromkeys(levels, 0.0) for _ in range(n + 1)]
    for i in levels:
        value[n][i] = -(i - lo) * step * eta_out * leftover
    choice: list[dict[int, int]] = [{} for _ in range(n)]
    for h in range(n - 1, -1, -1):
        hour = hours[h]
        for i in levels:
            best_cost, best_j = math.inf, i
            for j in range(max(lo, i - reach), min(hi, i + reach) + 1):
                cost, _grid, _charge = _hour_cost(hour, (j - i) * step, eta_in, eta_out)
                total = cost + value[h + 1][j]
                # Ties: prefer resting, then the smaller change.
                if total < best_cost - 1e-9 or (
                    abs(total - best_cost) <= 1e-9 and abs(j - i) < abs(best_j - i)
                ):
                    best_cost, best_j = total, j
            value[h][i] = best_cost
            choice[h][i] = best_j

    start = int(round(max(0.0, min(100.0, soc_pct)) / 100 * steps))
    level = min(hi, max(lo, start))
    plan: list[PlannedHour] = []
    for h, hour in enumerate(hours):
        nxt = choice[h][level]
        delta = (nxt - level) * step
        _cost, grid, from_grid = _hour_cost(hour, delta, eta_in, eta_out)
        action, reason = _label(delta, delta / eta_in if delta > 0 else 0.0, from_grid, nxt, lo, hi)
        plan.append(
            PlannedHour(
                start=hour.start,
                action=action,
                reason=reason,
                soc_start=round(level / steps * 100, 1),
                soc_end=round(nxt / steps * 100, 1),
                grid_kwh=round(grid, 3),
                battery_kwh=round(delta, 3),
            )
        )
        level = nxt
    return plan


def _label(
    delta: float, drawn: float, from_grid: float, level: int, lo: int, hi: int
) -> tuple[str, str]:
    if delta > _IDLE_KWH:
        # A mixed hour is named after the source that gives the most.
        if from_grid > drawn - from_grid:
            return ACTION_CHARGE, REASON_CHEAP
        return ACTION_SOLAR, REASON_SOLAR
    if delta < -_IDLE_KWH:
        return ACTION_DISCHARGE, REASON_EXPENSIVE
    if level <= lo:
        return ACTION_IDLE, REASON_EMPTY
    if level >= hi:
        return ACTION_IDLE, REASON_FULL
    return ACTION_IDLE, REASON_HOLD


def distribute_solar(
    total_kwh: float | None,
    sunrise: datetime | None,
    sunset: datetime | None,
    hour_starts: list[datetime],
) -> dict[datetime, float]:
    """Spread a day's solar forecast over its daylight hours (sine shape)."""
    if not total_kwh or total_kwh <= 0 or sunrise is None or sunset is None:
        return {}
    day = (sunset - sunrise).total_seconds()
    if day <= 0:
        return {}

    def weight(start: datetime) -> float:
        middle = (start - sunrise).total_seconds() + 1800
        if middle <= 0 or middle >= day:
            return 0.0
        return math.sin(math.pi * middle / day)

    # Normalise over the whole day, so a partial day keeps its share.
    first = sunrise.replace(minute=0, second=0, microsecond=0)
    whole_day = sum(weight(first + timedelta(hours=k)) for k in range(0, 26))
    if whole_day <= 0:
        return {}
    return {
        start: round(total_kwh * weight(start) / whole_day, 3)
        for start in hour_starts
        if weight(start) > 0
    }


def plan_saving(
    hours: list[PlanHour], plan: list[PlannedHour], spec: BatterySpec
) -> float | None:
    """What the plan saves against leaving the battery alone, in money.

    The energy the battery holds more (or less) at the end counts at the
    median price, the same way the planner values it.
    """
    if not hours or len(plan) != len(hours):
        return None
    base = sum(h.price * max(0.0, h.load_kwh - h.solar_kwh) for h in hours)
    cost = sum(h.price * p.grid_kwh for h, p in zip(hours, plan))
    stored = (plan[-1].soc_end - plan[0].soc_start) / 100 * spec.capacity_kwh
    eta_out = math.sqrt(max(0.5, min(1.0, spec.efficiency)))
    return round(base - cost + stored * eta_out * _leftover_price(hours), 2)


# Average battery / grid power (W) that counts as doing something in an hour.
_ACTUAL_W = 200.0


def classify_actual(
    battery_w_avg: float | None, grid_w_avg: float | None = None
) -> str | None:
    """What the battery really did in an hour, from its average power."""
    if battery_w_avg is None:
        return None
    if battery_w_avg > _ACTUAL_W:
        if grid_w_avg is not None and grid_w_avg < _ACTUAL_W:
            return ACTION_SOLAR
        return ACTION_CHARGE
    if battery_w_avg < -_ACTUAL_W:
        return ACTION_DISCHARGE
    return ACTION_IDLE
