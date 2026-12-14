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

Quarter-hour prices (v0.65.0, ``PlanHour.quarters``): the plan still has
one decision per hour, but within an hour the battery charges in its
cheapest quarters and discharges in its dearest, each quarter at most a
quarter of an hour's power. A short price dip (2.65 kr 21:00-21:15 in an
hour that averages more) is then worth charging in; an hour without
quarters is planned on its hourly price as before. The house use, solar and
planned EV charging are spread evenly over the hour's quarters, so an hour
where the battery rests costs exactly as on the hourly price.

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
# the battery. Since v0.69.0 the battery is in Read then (no plan shown, no
# plan notices); in the background PowerPilot plans it with the strategy of
# the user's inverter profile and learns from what the inverter's AI did
# (``inverter_learning.py``).
STRATEGY_INVERTER = "inverter"
REASON_INVERTER = "inverter_ai"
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
    AI (v0.69.0): no plan is shown, one is made in the background to learn
    from."""
    if main_mode == MAIN_MODE_MANUAL:
        return REASON_MANUAL
    if strategy == STRATEGY_INVERTER:
        return REASON_INVERTER
    return None


def battery_mode(mode: str, strategy: str) -> str:
    """The battery's mode in effect (v0.44.0): with the inverter's own AI
    always Read since v0.69.0 (Shadow before; Read / Shadow is not offered
    then), else its own."""
    return "read" if strategy == STRATEGY_INVERTER else mode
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
    # The hour's quarters (v0.65.0): (buy price, sell price, share of an
    # hour still to plan in it), oldest first; empty = hourly price only.
    quarters: tuple = ()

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
    # The battery's kWh per quarter of the hour (v0.65.0), only for an hour
    # planned on quarter prices.
    quarter_kwh: tuple = ()


def _leftover_price(hours: list[PlanHour]) -> float:
    """What a kWh left in the battery at the end is worth (median price)."""
    ordered = sorted(h.price for h in hours)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _single_flows(
    hour: PlanHour,
    delta: float,
    eta_in: float,
    eta_out: float,
    covers_ev: bool = False,
    sell: bool = False,
) -> tuple[float, float, float, float]:
    """(grid kWh, grid kWh used for charging, exported kWh, of it from the
    battery) for a change of ``delta`` on the hour's own amounts."""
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


def quarter_parts(hour: PlanHour) -> list[tuple[PlanHour, float]]:
    """The hour's quarters as small hours of their own (v0.65.0), with the
    share of an hour each still has: the house use, solar and EV spread over
    them by that share, each with its own prices. ``[]`` without quarters."""
    if not hour.quarters:
        return []
    total = sum(max(0.0, float(q[2])) for q in hour.quarters)
    if total <= 0:
        return []
    out = []
    for buy, sell, share in hour.quarters:
        w = max(0.0, float(share)) / total
        out.append(
            (
                replace(
                    hour, price=float(buy), sell_price=float(sell),
                    load_kwh=hour.load_kwh * w, solar_kwh=hour.solar_kwh * w,
                    ev_kwh=hour.ev_kwh * w, quarters=(),
                ),
                max(0.0, float(share)),
            )
        )
    return out


def split_quarters(
    hour: PlanHour,
    delta: float,
    eta_in: float,
    eta_out: float,
    covers_ev: bool = False,
    sell: bool = False,
    wear_cost: float = 0.0,
    spread: float = 0.0,
    charge_kw: float | None = None,
    discharge_kw: float | None = None,
) -> list[float]:
    """The hour's change ``delta`` spread over its quarters (v0.65.0): when
    charging, the cheapest stored kWh first (solar surplus at its sell price,
    then the grid at its buy price plus ``spread``); when discharging, the
    most valuable first (the house's need at the buy price, then, with
    ``sell``, the grid at the sell price less ``wear_cost``). A quarter takes
    at most its share of an hour at the battery's power. ``[]`` without
    quarters."""
    parts = quarter_parts(hour)
    if not parts:
        return []
    out = [0.0] * len(parts)
    if abs(delta) <= 1e-12:
        return out
    segments: list[tuple[float, int, float]] = []  # (order key, quarter, stored kWh)
    if delta > 0:
        for k, (q, share) in enumerate(parts):
            cap = (charge_kw if charge_kw is not None else math.inf) * share
            surplus = max(0.0, q.solar_kwh - q.load_kwh)
            surplus -= min(surplus, max(0.0, q.ev_kwh))
            solar_stored = min(cap, surplus * eta_in)
            if solar_stored > 1e-12:
                segments.append((q.sell_price / eta_in, k, solar_stored))
            if cap - solar_stored > 1e-12:
                segments.append(((q.price + spread) / eta_in, k, cap - solar_stored))
        want = delta
    else:
        for k, (q, share) in enumerate(parts):
            cap = (discharge_kw if discharge_kw is not None else math.inf) * share
            need = max(0.0, q.load_kwh - q.solar_kwh) + (_ev_grid(q) if covers_ev else 0.0)
            need_stored = min(cap, max(0.0, need) / eta_out)
            if need_stored > 1e-12:
                segments.append((-q.price * eta_out, k, need_stored))
            rest = cap - need_stored
            if rest > 1e-12:
                value = (q.sell_price - wear_cost) * eta_out if sell else 0.0
                segments.append((-max(0.0, value), k, rest))
        want = -delta
    segments.sort(key=lambda seg: (seg[0], seg[1]))
    for _key, k, room in segments:
        if want <= 1e-12:
            break
        take = min(room, want)
        out[k] += take
        want -= take
    if want > 1e-9:
        # Beyond the quarters' power (only by rounding): evenly.
        for k in range(len(out)):
            out[k] += want / len(out)
    sign = 1.0 if delta > 0 else -1.0
    return [sign * v for v in out]


def _ev_grid(hour: PlanHour) -> float:
    """The car's charging that solar surplus does not cover."""
    surplus = max(0.0, hour.solar_kwh - hour.load_kwh)
    return max(0.0, hour.ev_kwh) - min(surplus, max(0.0, hour.ev_kwh))


def hour_flows(
    hour: PlanHour,
    delta: float,
    eta_in: float,
    eta_out: float,
    covers_ev: bool = False,
    sell: bool = False,
    wear_cost: float = 0.0,
    spread: float = 0.0,
    charge_kw: float | None = None,
    discharge_kw: float | None = None,
) -> tuple[float, float, float, float, float, list[float]]:
    """(grid kWh, grid kWh for charging, exported kWh, of it from the
    battery, money, battery kWh per quarter) for a change of ``delta``. The
    money is what is bought at the buy price less what is sold at the sell
    price, plus ``wear_cost`` per kWh the battery sells; with quarters
    (v0.65.0) each quarter at its own prices."""
    split = split_quarters(
        hour, delta, eta_in, eta_out, covers_ev, sell, wear_cost, spread,
        charge_kw, discharge_kw,
    )
    if not split:
        grid, from_grid, export, sold = _single_flows(
            hour, delta, eta_in, eta_out, covers_ev, sell
        )
        cost = hour.price * grid - hour.sell_price * export + wear_cost * sold
        return grid, from_grid, export, sold, cost, []
    grid = from_grid = export = sold = cost = 0.0
    for (q, _share), d in zip(quarter_parts(hour), split):
        g, fg, e, s_ = _single_flows(q, d, eta_in, eta_out, covers_ev, sell)
        grid += g
        from_grid += fg
        export += e
        sold += s_
        cost += q.price * g - q.sell_price * e + wear_cost * s_
    return grid, from_grid, export, sold, cost, split


def _hour_flows(
    hour: PlanHour,
    delta: float,
    eta_in: float,
    eta_out: float,
    covers_ev: bool = False,
    sell: bool = False,
    charge_kw: float | None = None,
    discharge_kw: float | None = None,
) -> tuple[float, float, float, float]:
    """(grid kWh, grid kWh used for charging, exported kWh, of it from the
    battery) for a change of ``delta``. Without ``sell`` the battery only
    covers the house (what it sends beyond is not counted)."""
    return hour_flows(
        hour, delta, eta_in, eta_out, covers_ev, sell,
        charge_kw=charge_kw, discharge_kw=discharge_kw,
    )[:4]


def surplus_export(hour: PlanHour) -> float:
    """What the hour exports with the battery resting (v0.40.0)."""
    return _single_flows(hour, 0.0, 1.0, 1.0)[2]


def idle_cost(hour: PlanHour) -> float:
    """What the hour costs with the battery resting (v0.65.0: per quarter
    where it has quarters)."""
    return hour_flows(hour, 0.0, 1.0, 1.0)[4]


def _hour_cost(
    hour: PlanHour,
    delta: float,
    eta_in: float,
    eta_out: float,
    covers_ev: bool = False,
    sell: bool = False,
    wear_cost: float = 0.0,
    spread: float = 0.0,
    charge_kw: float | None = None,
    discharge_kw: float | None = None,
) -> tuple[float, float, float]:
    """(cost, grid kWh, grid kWh used for charging) for a change of ``delta``.
    The cost is what is bought at the buy price less what is sold at the
    sell price, plus ``wear_cost`` per kWh the battery sells (v0.43.0)."""
    grid, from_grid, _export, _sold, cost, _split = hour_flows(
        hour, delta, eta_in, eta_out, covers_ev, sell, wear_cost, spread,
        charge_kw, discharge_kw,
    )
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
    caps = {"charge_kw": spec.charge_kw, "discharge_kw": spec.discharge_kw}
    for hour in hours:
        row = {}
        sell_row = {}
        for d in range(-reach, reach + 1):
            cost, _grid, from_grid = _hour_cost(
                hour, d * step, eta_in, eta_out, spec.covers_ev,
                spread=spread, **caps,
            )
            row[d] = cost + spread * from_grid
            if sells and d < 0:
                cost, _grid, _fg = _hour_cost(
                    hour, d * step, eta_in, eta_out, spec.covers_ev, True, wear,
                    **caps,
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
            plain = _hour_cost(
                hour, delta, eta_in, eta_out, spec.covers_ev, spread=spread, **caps
            )[0]
            sold_cost = _hour_cost(
                hour, delta, eta_in, eta_out, spec.covers_ev, True, wear, **caps
            )[0]
            selling = sold_cost < plain
        grid, from_grid, export, sold, _cost, split = hour_flows(
            hour, delta, eta_in, eta_out, spec.covers_ev, selling,
            wear if selling else 0.0, 0.0 if selling else spread, **caps,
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
                quarter_kwh=tuple(round(v, 3) for v in split),
            )
        )
        level = nxt
    return plan


def battery_to_house(planned: PlannedHour, efficiency: float = 0.9) -> float:
    """kWh the battery gives the house (and a car it covers) in a planned
    hour (v0.91.0): what it delivers less what it sells. An hour that both
    covers the house and sells is named for both in the price chart, so a
    large battery that sells most of an hour no longer looks as if the
    house got nothing."""
    if planned.battery_kwh >= 0:
        return 0.0
    eta_out = math.sqrt(max(0.5, min(1.0, efficiency)))
    delivered = -planned.battery_kwh * eta_out
    return round(max(0.0, delivered - planned.battery_export_kwh), 3)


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
        quarters=remaining_quarters(hour.quarters, f),
    )


def remaining_quarters(quarters: tuple, fraction: float) -> tuple:
    """The quarters' shares with only the last ``fraction`` of the hour left
    (v0.65.0): a past quarter keeps no share, the quarter now what is left
    of it."""
    n = len(quarters)
    if not n:
        return ()
    left_from = 1.0 - max(0.0, min(1.0, float(fraction)))
    out = []
    for k, (buy, sell, _share) in enumerate(quarters):
        lo, hi = k / n, (k + 1) / n
        out.append((buy, sell, round(max(0.0, hi - max(lo, left_from)), 6)))
    return tuple(out)


def quarter_action(planned: PlannedHour, index: int) -> tuple[str, str]:
    """The decision for one quarter of a planned hour (v0.65.0): the hour's
    own where the battery moves in that quarter, else resting."""
    if not planned.quarter_kwh or not 0 <= index < len(planned.quarter_kwh):
        return planned.action, planned.reason
    if abs(planned.quarter_kwh[index]) > _IDLE_KWH / 4:
        return planned.action, planned.reason
    if planned.action == ACTION_IDLE:
        return planned.action, planned.reason
    return ACTION_IDLE, REASON_HOLD


def quarter_windows(
    start: datetime, quarter_kwh, from_index: int = 0
) -> list[tuple[datetime, datetime]]:
    """When the battery moves in an hour planned on quarter prices (v0.67.0):
    the runs of quarters from ``from_index`` on that move, as (start, end).
    ``[]`` without quarters or where every quarter left moves (the whole
    rest of the hour needs no times)."""
    values = list(quarter_kwh or ())
    n = len(values)
    if not n:
        return []
    size = timedelta(minutes=60 // n)
    first = max(0, min(n, int(from_index)))
    moves = [abs(values[k]) > _IDLE_KWH / 4 for k in range(first, n)]
    if not any(moves) or all(moves):
        return []
    out: list[tuple[datetime, datetime]] = []
    for k in range(first, n):
        if not moves[k - first]:
            continue
        begin, end = start + size * k, start + size * (k + 1)
        if out and out[-1][1] == begin:
            out[-1] = (out[-1][0], end)
        else:
            out.append((begin, end))
    return out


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
    base = sum(idle_cost(h) for h in hours)
    cost = sum(plan_cost(h, p, spec) for h, p in zip(hours, plan))
    stored = (plan[-1].soc_end - plan[0].soc_start) / 100 * spec.capacity_kwh
    eta_out = math.sqrt(max(0.5, min(1.0, spec.efficiency)))
    return round(base - cost + stored * eta_out * _leftover_price(hours), 2)


def plan_cost(hour: PlanHour, planned: PlannedHour, spec: BatterySpec) -> float:
    """What an hour costs with the plan's decision for it: bought less sold
    (no wear). With quarters (v0.65.0) each quarter at its own prices, as
    the plan split it."""
    parts = quarter_parts(hour)
    if not planned.quarter_kwh or len(planned.quarter_kwh) != len(parts):
        return hour.price * planned.grid_kwh - hour.sell_price * planned.export_kwh
    eta = math.sqrt(max(0.5, min(1.0, spec.efficiency)))
    sell = planned.battery_export_kwh > 0
    total = 0.0
    for (q, _share), d in zip(parts, planned.quarter_kwh):
        g, _fg, e, _s = _single_flows(q, d, eta, eta, spec.covers_ev, sell)
        total += q.price * g - q.sell_price * e
    return total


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
# v0.91.0: also what the battery planned to give the house and to sell in
# the hour, so a past hour that did both is named for both.
BASIS_KEYS = ("soc_start", "load_kwh", "solar_kwh", "house_kwh", "sold_kwh")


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
