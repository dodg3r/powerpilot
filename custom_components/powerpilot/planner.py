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

Strategy (v0.43.0, ``BatterySpec.strategy``):
- ``self_use`` (Self-use First, the default and the behaviour before
  v0.43.0): discharging only covers the house's own use; the battery never
  sells to the grid.
- ``balanced`` (Balanced Energy): the battery may also discharge to the
  grid, at the hour's sell price less ``wear_cost`` per kWh it sells, but
  only while it stays at or above ``reserve_soc`` after the hour; below it
  the hour is planned as with Self-use First.
- ``profit`` (Profit Max): the battery may sell down to its lowest level;
  the plan only maximises money (still with ``wear_cost``).
  Energy the battery sends beyond what the house needs is exported; it is
  not netted against planned EV charging the battery does not cover.

Assumptions (kept simple on purpose):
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

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import math

ACTION_IDLE = "idle"
ACTION_CHARGE = "charge"        # from the grid
ACTION_SOLAR = "solar"          # from solar surplus
ACTION_DISCHARGE = "discharge"  # to the house
ACTION_SELL = "sell"            # to the grid (v0.43.0, not Self-use First)

REASON_CHEAP = "cheap_hour"
REASON_SOLAR = "solar_surplus"
REASON_EXPENSIVE = "expensive_hour"
REASON_HOLD = "hold"
REASON_EMPTY = "battery_low"
REASON_FULL = "battery_full"
REASON_CYCLES = "cycle_limit"
REASON_SELL = "sell_hour"

STRATEGY_SELF_USE = "self_use"
STRATEGY_BALANCED = "balanced"
STRATEGY_PROFIT = "profit"
# The inverter's own AI (v0.44.0, e.g. Sigenergy's): the manufacturer runs
# the battery. The battery is always in Shadow then: PowerPilot plans it as
# Self-use First (it never sells) so its decisions can be compared with
# what the inverter's AI really does, and plans the rest as before.
STRATEGY_INVERTER = "inverter"
STRATEGIES = (STRATEGY_SELF_USE, STRATEGY_BALANCED, STRATEGY_PROFIT, STRATEGY_INVERTER)

# The main mode (v0.44.0): PowerPilot AI plans; Manual leaves it to the user.
MAIN_MODE_AI = "ai"
MAIN_MODE_MANUAL = "manual"
MAIN_MODES = (MAIN_MODE_AI, MAIN_MODE_MANUAL)
DEFAULT_MAIN_MODE = MAIN_MODE_AI
REASON_MANUAL = "manual"


def no_plan_reason(main_mode: str, strategy: str) -> str | None:
    """Why the battery gets no plan from the main mode (v0.44.0), or None
    when PowerPilot plans it. Manual: the user steers. The inverter's own
    AI still gets a plan, to compare with."""
    if main_mode == MAIN_MODE_MANUAL:
        return REASON_MANUAL
    return None


def battery_mode(mode: str, strategy: str) -> str:
    """The battery's mode in effect (v0.44.0): always Shadow with the
    inverter's own AI (Read / Shadow is not offered then), else its own."""
    return "shadow" if strategy == STRATEGY_INVERTER else mode
DEFAULT_STRATEGY = STRATEGY_SELF_USE
DEFAULT_RESERVE_SOC = 50.0  # percent, Balanced Energy
DEFAULT_WEAR_COST = 0.10    # per kWh the battery sells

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
    strategy: str = DEFAULT_STRATEGY       # v0.43.0, see STRATEGIES
    reserve_soc: float = DEFAULT_RESERVE_SOC  # percent, Balanced Energy only
    wear_cost: float = DEFAULT_WEAR_COST   # per kWh sold from the battery

    @property
    def sells(self) -> bool:
        """May the battery sell to the grid (v0.43.0)."""
        return self.strategy in (STRATEGY_BALANCED, STRATEGY_PROFIT)

    @property
    def sell_floor_soc(self) -> float:
        """The lowest level (percent) the battery may sell down to."""
        if self.strategy == STRATEGY_BALANCED:
            return max(self.min_soc, self.reserve_soc)
        return self.min_soc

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
    export_kwh: float = 0.0  # sold this hour with the plan (v0.40.0)
    # Of ``export_kwh``, what the battery sells (v0.43.0, not Self-use First).
    battery_export_kwh: float = 0.0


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
    sell: bool = False,
) -> tuple[float, float, float, float]:
    """(grid kWh, grid kWh used for charging, exported kWh, of it from the
    battery) for a change of ``delta``. Without ``sell`` the battery only
    covers the house (what it sends beyond is not counted)."""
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
        return need + from_grid + ev_grid, from_grid, surplus - from_solar, 0.0
    delivered = -delta * eta_out
    sold = max(0.0, delivered - need) if sell else 0.0
    return max(0.0, need - delivered) + ev_grid, 0.0, surplus + sold, sold


def surplus_export(hour: PlanHour) -> float:
    """What the hour exports with the battery resting (v0.40.0)."""
    return _hour_flows(hour, 0.0, 1.0, 1.0)[2]


def _hour_cost(
    hour: PlanHour,
    delta: float,
    eta_in: float,
    eta_out: float,
    covers_ev: bool = False,
    sell: bool = False,
    wear_cost: float = 0.0,
) -> tuple[float, float, float]:
    """(cost, grid kWh, grid kWh used for charging) for a change of ``delta``.
    The cost is what is bought at the buy price less what is sold at the
    sell price, plus ``wear_cost`` per kWh the battery sells (v0.43.0)."""
    grid, from_grid, export, sold = _hour_flows(
        hour, delta, eta_in, eta_out, covers_ev, sell
    )
    cost = hour.price * grid - hour.sell_price * export + wear_cost * sold
    return cost, grid, from_grid


def _day_key(start: datetime):
    return start.date()


def plan_battery(
    hours: list[PlanHour],
    soc_pct: float,
    spec: BatterySpec,
    steps: int | None = None,
    discharged_today_kwh: float = 0.0,
    first_fraction: float = 1.0,
    first_action: str | None = None,
) -> list[PlannedHour]:
    """The cheapest plan from the current state of charge over ``hours``.

    ``first_fraction`` (v0.56.0) is the part of the first hour still left
    (0-1): the battery can only move that part of an hour's energy in it.
    The caller scales the first hour's energies (``remaining_hour``).
    ``first_action`` (v0.56.0) holds the first hour to one direction (the
    hour's locked decision, ``hour_lock.py``): charge / solar up, discharge
    / sell down, idle resting; where that is not possible it rests.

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
    frac = max(0.0, min(1.0, float(first_fraction)))
    first_up = max(0, int(spec.charge_kw * frac / step + 1e-9))
    first_down = max(0, int(spec.discharge_kw * frac / step + 1e-9))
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
    # With a selling strategy (v0.43.0) a second row lets the battery sell;
    # it is used for moves that end at or above the level it may sell to.
    sells = spec.sells
    wear = max(0.0, spec.wear_cost)
    floor = math.ceil(spec.sell_floor_soc / 100 * steps - 1e-9)
    costs: list[dict[int, float]] = []
    sell_costs: list[dict[int, float]] = []
    for hour in hours:
        row = {}
        sell_row = {}
        for d in range(-reach, reach + 1):
            cost, _grid, from_grid = _hour_cost(
                hour, d * step, eta_in, eta_out, spec.covers_ev
            )
            row[d] = cost + spread * from_grid
            if sells and d < 0:
                cost, _grid, _fg = _hour_cost(
                    hour, d * step, eta_in, eta_out, spec.covers_ev, True, wear
                )
                sell_row[d] = min(row[d], cost)
            else:
                sell_row[d] = row[d]
        costs.append(row)
        sell_costs.append(sell_row)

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
        sell_row = sell_costs[h]
        value: list[list[float]] = []
        picks: list[list[int]] = []
        for u in range(budget + 1):
            if last or not same_day:
                after = nxt_value[0] if not last else end_value
            vals = [0.0] * width
            pick = [0] * width
            down, up = (first_down, first_up) if h == 0 else (reach_down, reach_up)
            for i in levels:
                best_cost, best_j = math.inf, i
                lo_j = max(lo, i - down)
                if limited:
                    lo_j = max(lo_j, i - (budget - u))
                hi_j = min(hi, i + up)
                if h == 0 and first_action is not None:
                    lo_j, hi_j = _held(first_action, i, lo_j, hi_j)
                for j in range(lo_j, hi_j + 1):
                    if same_day and j < i:
                        future = nxt_value[u + i - j][j - lo]
                    elif same_day:
                        future = nxt_value[u][j - lo]
                    else:
                        future = after[j - lo]
                    total = (sell_row if j >= floor else row)[j - i] + future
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
        selling = sells and delta < 0 and nxt >= floor
        if selling:
            # Sell only where it pays this hour (same rule as the DP rows).
            plain = _hour_cost(hour, delta, eta_in, eta_out, spec.covers_ev)[0]
            sold_cost = _hour_cost(
                hour, delta, eta_in, eta_out, spec.covers_ev, True, wear
            )[0]
            selling = sold_cost < plain
        grid, from_grid, export, sold = _hour_flows(
            hour, delta, eta_in, eta_out, spec.covers_ev, selling
        )
        if limited:
            used += max(0, level - nxt)
        at_limit = limited and used >= budgets[h]
        action, reason = _label(
            delta, delta / eta_in if delta > 0 else 0.0, from_grid, nxt, lo, hi, at_limit,
            sold, -delta * eta_out if delta < 0 else 0.0,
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
                battery_export_kwh=round(sold, 3),
            )
        )
        level = nxt
    return plan


def _held(action: str, i: int, lo_j: int, hi_j: int) -> tuple[int, int]:
    """The first hour's levels when its direction is held (v0.56.0)."""
    if action in (ACTION_CHARGE, ACTION_SOLAR):
        lo_j = i + 1
    elif action in (ACTION_DISCHARGE, ACTION_SELL):
        hi_j = i - 1
    else:
        lo_j = hi_j = i
    if lo_j > hi_j:
        return i, i
    return lo_j, hi_j


def remaining_hour(hour: PlanHour, fraction: float) -> PlanHour:
    """The part of an hour still left (v0.56.0): its energies scaled to
    ``fraction`` (0-1), prices kept."""
    f = max(0.0, min(1.0, float(fraction)))
    return replace(
        hour,
        load_kwh=hour.load_kwh * f,
        solar_kwh=hour.solar_kwh * f,
        ev_kwh=hour.ev_kwh * f,
    )


def _label(
    delta: float,
    drawn: float,
    from_grid: float,
    level: int,
    lo: int,
    hi: int,
    at_limit: bool = False,
    sold: float = 0.0,
    delivered: float = 0.0,
) -> tuple[str, str]:
    if delta > _IDLE_KWH:
        # A mixed hour is named after the source that gives the most.
        if from_grid > drawn - from_grid:
            return ACTION_CHARGE, REASON_CHEAP
        return ACTION_SOLAR, REASON_SOLAR
    if delta < -_IDLE_KWH:
        # Named after where most of it goes (v0.43.0): the grid or the house.
        if sold > _IDLE_KWH and sold >= delivered - sold:
            return ACTION_SELL, REASON_SELL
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
    # Selling is discharging; the hour's average power can not tell where
    # the energy went (v0.43.0).
    ACTION_SELL: (ACTION_DISCHARGE,),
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


# What an hour's decision was made on (v0.64.0, ``hour_start_plan``).
BASIS_KEYS = ("soc_start", "load_kwh", "solar_kwh")


def hour_start_plan(
    kept: dict | None,
    hour_start: datetime,
    action: str | None,
    reason: str | None = None,
    soc: float | None = None,
    saving: float | None = None,
    battery_kwh: float | None = None,
    basis: dict | None = None,
) -> dict | None:
    """The plan's decision for an hour as it stood when the hour began
    (v0.39.0).

    Since v0.49.0 it also keeps what that plan counted on saving in the hour
    (``saving``) and the energy it would put into (+) or take out of (-) the
    battery (``battery_kwh``), so plan against outcome compares the outcome
    with the same plan as the red edge.

    The plan is made again during the hour (every 5 minutes, on new prices,
    after the battery did something off plan), so its decision for the hour
    now can change before the hour ends. An hour is judged against the
    first decision made for it: ``kept`` is returned while it belongs to
    ``hour_start``; otherwise this decision starts a new one. Without a
    decision (no prices, no level, Read) nothing is kept yet, so the first
    plan with one counts.

    ``basis`` (v0.64.0) is what the decision was made on: the level when it
    was made (``soc_start``) and the hour's house use and solar it counted
    on for the whole hour (``load_kwh`` / ``solar_kwh``), kept so a decision
    can later be told apart from a forecast that missed
    (``tools/battery_compare.py``).
    """
    key = hour_start.isoformat()
    if isinstance(kept, dict) and kept.get("start") == key and kept.get("action"):
        return kept
    if not action:
        return None
    out = {
        "start": key, "action": action, "reason": reason, "soc": soc,
        "saving": saving, "battery_kwh": battery_kwh,
    }
    for name in BASIS_KEYS:
        value = (basis or {}).get(name)
        out[name] = None if value is None else round(float(value), 3)
    return out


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

    def number(key: str) -> float | None:
        item = value.get(key)
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        return float(item)

    return {
        "start": start,
        "action": action,
        "reason": reason if isinstance(reason, str) else None,
        "soc": number("soc"),
        "saving": number("saving"),
        "battery_kwh": number("battery_kwh"),
        **{name: number(name) for name in BASIS_KEYS},
    }
