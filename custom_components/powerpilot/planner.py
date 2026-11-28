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

User limits (v0.5.0):
- Cycles per day: the energy taken out of the battery per calendar day is
  at most ``max_cycles`` × capacity. The stored energy already taken out
  today is given by the caller. The DP then also tracks the energy taken out
  so far in the day; it starts again at midnight.
- Minimum price spread: every kWh drawn from the grid to charge the battery
  costs ``min_spread`` more in the plan, so the battery only charges from the
  grid when the dearer hour it covers saves at least that much after losses.
  Solar surplus is not affected. The saving reported is still real money.

Assumptions (kept simple on purpose):
- Discharging only covers the house's own use; energy is never sold.
- Solar beyond what the house uses can charge the battery; what is left is
  exported and earns the hour's sell price (v0.40.0, ``PlanHour.sell_price``;
  0 = not valued, as before). Storing solar therefore costs the sell price
  it would have earned, so the battery only takes it when a later hour's
  buy price is worth more after losses.
- The house use per hour is an estimate given by the caller (per clock hour
  from its history, see ``load_profile.py``).
- Planned EV charging (v0.10.0, e.g. EV Smart Charger's charge plan) is an
  extra load per hour. It takes solar surplus first, then the grid. The
  battery only covers it when ``covers_ev`` is set; otherwise it never
  discharges into the car.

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
REASON_CYCLES = "cycle_limit"

# Battery levels in the plan (without and with a cycle limit).
STEPS = 40
STEPS_LIMITED = 20

# Below this change per hour (kWh) the battery counts as resting.
_IDLE_KWH = 0.05


@dataclass(frozen=True)
class BatterySpec:
    capacity_kwh: float
    max_kw: float               # used when a direction has no own limit
    min_soc: float = 10.0       # percent
    max_soc: float = 100.0      # percent
    efficiency: float = 0.9     # round trip
    max_cycles: float = 0.0     # per calendar day, 0 = no limit
    min_spread: float = 0.0     # extra cost per kWh charged from the grid
    max_charge_kw: float | None = None
    max_discharge_kw: float | None = None
    covers_ev: bool = False     # may the battery discharge into the car

    @property
    def charge_kw(self) -> float:
        return self.max_kw if self.max_charge_kw is None else self.max_charge_kw

    @property
    def discharge_kw(self) -> float:
        return self.max_kw if self.max_discharge_kw is None else self.max_discharge_kw


@dataclass(frozen=True)
class PlanHour:
    start: datetime
    price: float          # total price per kWh
    load_kwh: float       # what the house uses this hour
    solar_kwh: float = 0.0
    ev_kwh: float = 0.0   # planned EV charging this hour
    sell_price: float = 0.0  # what an exported kWh earns (v0.40.0)

    @property
    def total_load_kwh(self) -> float:
        return self.load_kwh + self.ev_kwh


@dataclass(frozen=True)
class PlannedHour:
    start: datetime
    action: str
    reason: str
    soc_start: float      # percent
    soc_end: float        # percent
    grid_kwh: float       # bought from the grid this hour with the plan
    battery_kwh: float    # + charged into the battery, - taken out
    export_kwh: float = 0.0  # solar sold this hour with the plan (v0.40.0)


def _leftover_price(hours: list[PlanHour]) -> float:
    """What a kWh left in the battery at the end is worth (median price)."""
    ordered = sorted(h.price for h in hours)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _hour_flows(
    hour: PlanHour,
    delta: float,
    eta_in: float,
    eta_out: float,
    covers_ev: bool = False,
) -> tuple[float, float, float]:
    """(grid kWh, grid kWh used for charging, exported kWh) for a change of
    ``delta``."""
    need = max(0.0, hour.load_kwh - hour.solar_kwh)
    surplus = max(0.0, hour.solar_kwh - hour.load_kwh)
    # The car takes solar surplus first, then the grid.
    ev_from_solar = min(surplus, max(0.0, hour.ev_kwh))
    surplus -= ev_from_solar
    ev_grid = max(0.0, hour.ev_kwh) - ev_from_solar
    if covers_ev:
        need += ev_grid
        ev_grid = 0.0
    if delta >= 0:
        drawn = delta / eta_in
        from_solar = min(surplus, drawn)
        from_grid = drawn - from_solar
        return need + from_grid + ev_grid, from_grid, surplus - from_solar
    delivered = -delta * eta_out
    return max(0.0, need - delivered) + ev_grid, 0.0, surplus


def surplus_export(hour: PlanHour) -> float:
    """What the hour exports with the battery resting (v0.40.0)."""
    return _hour_flows(hour, 0.0, 1.0, 1.0)[2]


def _hour_cost(
    hour: PlanHour,
    delta: float,
    eta_in: float,
    eta_out: float,
    covers_ev: bool = False,
) -> tuple[float, float, float]:
    """(cost, grid kWh, grid kWh used for charging) for a change of ``delta``.
    The cost is what is bought at the buy price less what is sold at the
    sell price."""
    grid, from_grid, export = _hour_flows(hour, delta, eta_in, eta_out, covers_ev)
    return hour.price * grid - hour.sell_price * export, grid, from_grid


def _day_key(start: datetime):
    return start.date()


def plan_battery(
    hours: list[PlanHour],
    soc_pct: float,
    spec: BatterySpec,
    steps: int | None = None,
    discharged_today_kwh: float = 0.0,
) -> list[PlannedHour]:
    """The cheapest plan from the current state of charge over ``hours``.

    ``discharged_today_kwh`` is the stored energy already taken out of the
    battery today (only used with a cycle limit). With a cycle limit the
    levels are coarser (20 instead of 40 steps), because the energy taken out
    is tracked too; this keeps one plan well under a tenth of a second.
    """
    if not hours or spec.capacity_kwh <= 0 or (
        spec.charge_kw <= 0 and spec.discharge_kw <= 0
    ):
        return []
    if steps is None:
        steps = STEPS_LIMITED if spec.max_cycles > 0 else STEPS
    step = spec.capacity_kwh / steps
    lo = math.ceil(spec.min_soc / 100 * steps - 1e-9)
    hi = math.floor(spec.max_soc / 100 * steps + 1e-9)
    hi = max(lo, min(steps, hi))
    levels = list(range(lo, hi + 1))
    # Levels per hour up (charge) and down (discharge).
    reach_up = max(0, int(spec.charge_kw / step + 1e-9))
    reach_down = max(0, int(spec.discharge_kw / step + 1e-9))
    reach = max(reach_up, reach_down)
    eta = max(0.5, min(1.0, spec.efficiency))
    eta_in = eta_out = math.sqrt(eta)
    spread = max(0.0, spec.min_spread)

    # Cycle limit: the stored energy taken out per day, in level steps.
    limited = spec.max_cycles > 0
    day_budget = int(spec.max_cycles * steps + 1e-9) if limited else 0
    first_budget = (
        max(0, day_budget - int(math.ceil(discharged_today_kwh / step - 1e-9)))
        if limited
        else 0
    )
    n = len(hours)
    days = [_day_key(h.start) for h in hours]
    new_day = [h > 0 and days[h] != days[h - 1] for h in range(n)]
    # Budget of the day each hour belongs to.
    budgets: list[int] = []
    current = first_budget
    for h in range(n):
        if new_day[h]:
            current = day_budget
        budgets.append(current)

    # Per hour, the planning cost of each change d (in steps): it does not
    # depend on the level, so it is worked out once.
    costs: list[dict[int, float]] = []
    for hour in hours:
        row = {}
        for d in range(-reach, reach + 1):
            cost, _grid, from_grid = _hour_cost(
                hour, d * step, eta_in, eta_out, spec.covers_ev
            )
            row[d] = cost + spread * from_grid
        costs.append(row)

    leftover = _leftover_price(hours)
    # value[u][i - lo]: cheapest cost from an hour at level i with u steps
    # already taken out this day (u is always 0 without a cycle limit).
    width = hi - lo + 1
    end_value = [-(i - lo) * step * eta_out * leftover for i in levels]
    nxt_value: list[list[float]] = [end_value]
    choice: list[list[list[int]]] = [[] for _ in range(n)]
    for h in range(n - 1, -1, -1):
        budget = budgets[h]
        last = h == n - 1
        same_day = limited and not last and not new_day[h + 1]
        row = costs[h]
        value: list[list[float]] = []
        picks: list[list[int]] = []
        for u in range(budget + 1):
            if last or not same_day:
                after = nxt_value[0] if not last else end_value
            vals = [0.0] * width
            pick = [0] * width
            for i in levels:
                best_cost, best_j = math.inf, i
                lo_j = max(lo, i - reach_down)
                if limited:
                    lo_j = max(lo_j, i - (budget - u))
                for j in range(lo_j, min(hi, i + reach_up) + 1):
                    if same_day and j < i:
                        future = nxt_value[u + i - j][j - lo]
                    elif same_day:
                        future = nxt_value[u][j - lo]
                    else:
                        future = after[j - lo]
                    total = row[j - i] + future
                    # Ties: prefer resting, then the smaller change.
                    if total < best_cost - 1e-9 or (
                        total <= best_cost + 1e-9 and abs(j - i) < abs(best_j - i)
                    ):
                        best_cost, best_j = total, j
                vals[i - lo] = best_cost
                pick[i - lo] = best_j
            value.append(vals)
            picks.append(pick)
        choice[h] = picks
        nxt_value = value

    start = int(round(max(0.0, min(100.0, soc_pct)) / 100 * steps))
    level = min(hi, max(lo, start))
    used = 0
    plan: list[PlannedHour] = []
    for h, hour in enumerate(hours):
        if new_day[h]:
            used = 0
        nxt = choice[h][used][level - lo]
        delta = (nxt - level) * step
        grid, from_grid, export = _hour_flows(
            hour, delta, eta_in, eta_out, spec.covers_ev
        )
        if limited:
            used += max(0, level - nxt)
        at_limit = limited and used >= budgets[h]
        action, reason = _label(
            delta, delta / eta_in if delta > 0 else 0.0, from_grid, nxt, lo, hi, at_limit
        )
        plan.append(
            PlannedHour(
                start=hour.start,
                action=action,
                reason=reason,
                soc_start=round(level / steps * 100, 1),
                soc_end=round(nxt / steps * 100, 1),
                grid_kwh=round(grid, 3),
                battery_kwh=round(delta, 3),
                export_kwh=round(export, 3),
            )
        )
        level = nxt
    return plan


def _label(
    delta: float,
    drawn: float,
    from_grid: float,
    level: int,
    lo: int,
    hi: int,
    at_limit: bool = False,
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
    if at_limit:
        return ACTION_IDLE, REASON_CYCLES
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


def shown_levels(
    plan: list[PlannedHour], soc_pct: float | None
) -> list[tuple[float, float]]:
    """Start and end level per planned hour as the chart draws them (v0.32.0).

    The planner works on a grid of levels and never below the lowest level,
    so its first hours can start above the real level (a battery at 4 %
    with a lowest level of 10 % "rests" at 10 %): the level line jumped up
    at the hour now as if the battery had charged. The real level is shown
    for the hours the plan rests from now on, and the first hour that
    changes the level starts from it.
    """
    out: list[tuple[float, float]] = []
    real = None if soc_pct is None else round(max(0.0, min(100.0, float(soc_pct))), 1)
    held = real is not None
    for p in plan:
        if held and p.soc_end == p.soc_start:
            out.append((real, real))
            continue
        out.append((real if held else p.soc_start, p.soc_end))
        held = False
    return out


def plan_saving(
    hours: list[PlanHour], plan: list[PlannedHour], spec: BatterySpec
) -> float | None:
    """What the plan saves against leaving the battery alone, in money.

    The energy the battery holds more (or less) at the end counts at the
    median price, the same way the planner values it.
    """
    if not hours or len(plan) != len(hours):
        return None
    base = sum(
        h.price * max(0.0, h.total_load_kwh - h.solar_kwh) - h.sell_price * surplus_export(h)
        for h in hours
    )
    cost = sum(h.price * p.grid_kwh - h.sell_price * p.export_kwh for h, p in zip(hours, plan))
    stored = (plan[-1].soc_end - plan[0].soc_start) / 100 * spec.capacity_kwh
    eta_out = math.sqrt(max(0.5, min(1.0, spec.efficiency)))
    return round(base - cost + stored * eta_out * _leftover_price(hours), 2)


# Average battery power (W) that counts as doing something in an hour: below
# it the battery rested (v0.30.0: 100 W, the battery notifications' limit;
# was 200 W). The grid keeps 200 W for telling solar from grid charging.
_ACTUAL_W = 100.0
_GRID_W = 200.0


def classify_actual(
    battery_w_avg: float | None, grid_w_avg: float | None = None
) -> str | None:
    """What the battery really did in an hour, from its average power."""
    if battery_w_avg is None:
        return None
    if battery_w_avg > _ACTUAL_W:
        if grid_w_avg is not None and grid_w_avg < _GRID_W:
            return ACTION_SOLAR
        return ACTION_CHARGE
    if battery_w_avg < -_ACTUAL_W:
        return ACTION_DISCHARGE
    return ACTION_IDLE


# What the battery may really do for each planned decision and still count as
# following the plan (v0.30.0, like the battery notifications): charge from
# the grid is met by any charging; charge from solar also by resting (less
# sun than forecast); cover the house by discharging; rest by resting.
_FOLLOWS: dict[str, tuple[str, ...]] = {
    ACTION_CHARGE: (ACTION_CHARGE, ACTION_SOLAR),
    ACTION_SOLAR: (ACTION_SOLAR, ACTION_CHARGE, ACTION_IDLE),
    ACTION_DISCHARGE: (ACTION_DISCHARGE,),
    ACTION_IDLE: (ACTION_IDLE,),
}


def followed_plan(
    planned: str | None, actual: str | None, planned_reason: str | None = None
) -> bool | None:
    """Did the battery do what the plan wanted in an hour; None = unknown.

    ``planned`` / ``planned_reason`` are the plan's decision when the hour
    began (v0.39.0, ``hour_start_plan``). A rest only because the plan
    expected the battery to be empty (``battery_low``) is met by covering
    the house too: the battery lasted longer than the plan counted on,
    which is what the plan wanted had it known (``lasted_longer``).
    """
    if planned not in _FOLLOWS or actual is None:
        return None
    if lasted_longer(planned, actual, planned_reason):
        return True
    return actual in _FOLLOWS[planned]


def lasted_longer(
    planned: str | None, actual: str | None, planned_reason: str | None
) -> bool:
    """The plan rested because it expected an empty battery, and the
    battery still covered the house (v0.39.0)."""
    return (
        planned == ACTION_IDLE
        and planned_reason == REASON_EMPTY
        and actual == ACTION_DISCHARGE
    )


def with_followed(hours: list[dict] | None) -> list[dict]:
    """Copies of past hours with ``followed`` from their planned / actual
    (and ``lasted_longer`` where the battery outlasted the plan)."""
    out = []
    for h in hours or []:
        if not isinstance(h, dict):
            continue
        planned, actual = h.get("planned"), h.get("actual")
        reason = h.get("planned_reason")
        out.append(
            {
                **h,
                "followed": followed_plan(planned, actual, reason),
                "lasted_longer": lasted_longer(planned, actual, reason),
            }
        )
    return out


def hour_start_plan(
    kept: dict | None,
    hour_start: datetime,
    action: str | None,
    reason: str | None = None,
    soc: float | None = None,
) -> dict | None:
    """The plan's decision for an hour as it stood when the hour began
    (v0.39.0).

    The plan is made again during the hour (every 5 minutes, on new prices,
    after the battery did something off plan), so its decision for the hour
    now can change before the hour ends. An hour is judged against the
    first decision made for it: ``kept`` is returned while it belongs to
    ``hour_start``; otherwise this decision starts a new one. Without a
    decision (no prices, no level, Read) nothing is kept yet, so the first
    plan with one counts.
    """
    key = hour_start.isoformat()
    if isinstance(kept, dict) and kept.get("start") == key and kept.get("action"):
        return kept
    if not action:
        return None
    return {"start": key, "action": action, "reason": reason, "soc": soc}


def clean_hour_plan(value) -> dict | None:
    """A kept hour-start plan read back after a restart, or None."""
    if not isinstance(value, dict):
        return None
    start, action = value.get("start"), value.get("action")
    if not isinstance(start, str) or action not in _FOLLOWS:
        return None
    try:
        datetime.fromisoformat(start)
    except ValueError:
        return None
    reason = value.get("reason")
    soc = value.get("soc")
    return {
        "start": start,
        "action": action,
        "reason": reason if isinstance(reason, str) else None,
        "soc": float(soc) if isinstance(soc, (int, float)) else None,
    }
