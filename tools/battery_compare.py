#!/usr/bin/env python3
"""Compare PowerPilot's battery decisions with what the battery really did.

A test tool, not part of the integration (Home Assistant never loads it).
While the battery's own AI (or the user) runs the battery and PowerPilot only
plans it (Shadow), PowerPilot's day log keeps, for every finished hour, the
plan's decision from when the hour began and what the battery really did.
This tool reads that log for a period (e.g. a month) and writes:

- ``report.html``: an overview to look at (sv / en).
- ``report.json``: every hour and every figure, for a program or Claude.
- ``report.md``: the same findings as text, with the definitions spelled out,
  written so a reader without this code can act on them.

Three ways to run the same hours are compared, all on the house use, solar
and prices that really happened:

1. ``actual``: what the battery (its own AI) really did, from the meters.
2. ``powerpilot``: PowerPilot's hour-start decisions replayed on a simulated
   battery that starts at the same level (``replay``). The decisions were
   made from the real battery's level, not the simulated one, so this is an
   estimate.
3. ``hindsight``: the best plan possible knowing every hour in advance
   (PowerPilot's own planner over the whole period). Nobody can reach it;
   it is the yardstick, and per hour the referee of who was right.

Money: cost = bought × buy price − sold × sell price. Each way's saving is
against no battery at all; the energy the battery holds more (or less) at
the end than at the start counts at the period's median buy price after
losses, the same for all three.

Usage::

    python3 tools/battery_compare.py /config/.storage/powerpilot.days \\
        --month 2026-11 --capacity 24 --charge-kw 12 --discharge-kw 12

Without ``--capacity`` / ``--charge-kw`` / ``--discharge-kw`` they are
estimated from the log (stated in the report).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import html
import importlib.util
import json
import math
from pathlib import Path
import statistics
import sys

_HERE = Path(__file__).resolve().parent
_PLANNER = _HERE.parent / "custom_components" / "powerpilot" / "planner.py"


def _load_planner():
    """PowerPilot's planner (pure, no Home Assistant needed)."""
    spec = importlib.util.spec_from_file_location("powerpilot_planner", _PLANNER)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


planner = _load_planner()

UP, DOWN, REST = "up", "down", "rest"
DIRECTION = {
    "charge": UP, "solar": UP, "discharge": DOWN, "sell": DOWN, "idle": REST,
}
# Below this stored change per hour (kWh) a simulated battery rests.
IDLE_KWH = 0.05


def _num(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return float(value)


# --------------------------------------------------------------------------
# Reading the day log
# --------------------------------------------------------------------------


@dataclass
class Hour:
    start: datetime
    day: str
    price: float          # buy price per kWh
    sell: float           # what a sold kWh earns
    house: float          # house use, kWh
    solar: float          # solar produced, kWh
    imported: float
    exported: float
    cost: float           # what the hour really cost (bought − sold)
    battery_kwh: float | None   # + charged, − discharged (meter side)
    soc_start: float | None
    soc_end: float | None
    planned: str | None
    planned_reason: str | None
    actual: str | None
    planned_kwh: float | None = None
    plan_load: float | None = None
    plan_solar: float | None = None
    rank: int = 0         # 0 = the day's cheapest hour
    day_hours: int = 24
    # Per quarter (v0.102.0 day logs): buy, sell, house, solar, charge,
    # discharge, import, export per quarter; None for an older hour.
    quarters: list | None = None
    # What the hour really cost at its quarters' prices (the meters' money),
    # kept when ``cost`` is put on the hour's price for an hour without
    # quarters, so all three are costed alike.
    cost_real: float | None = None


# The 5-minute split's paths in the day log's order (energy_flow.FLOW_KEYS).
FLOW_PATHS = ("solar_battery", "solar_load", "solar_grid", "battery_load",
              "battery_grid", "grid_load", "grid_battery")


def quarters_of(rec: dict) -> list[dict] | None:
    """The hour's four quarters (v0.102.0 day logs): each quarter's buy and
    sell price and its kWh, from its 5-minute split scaled so the quarters
    add up to the hour's split (which the statistics may have corrected).
    None unless every quarter has its prices and its split."""
    prices, sells, flows = rec.get("q_price"), rec.get("q_sell"), rec.get("q_flows")
    if not all(isinstance(x, list) and len(x) == 4 for x in (prices, sells, flows)):
        return None
    if any(_num(v) is None for v in (*prices, *sells)):
        return None
    if any(not isinstance(f, list) or len(f) != len(FLOW_PATHS) for f in flows):
        return None
    q = [{k: max(0.0, _num(v) or 0.0) for k, v in zip(FLOW_PATHS, f)} for f in flows]
    for key in FLOW_PATHS:
        hour = _num(rec.get(f"flow_{key}"))
        have = sum(x[key] for x in q)
        if hour is not None and have > 1e-6:
            for x in q:
                x[key] *= hour / have
        elif hour is not None and hour > 1e-6:
            for x in q:
                x[key] = hour / 4
    out = []
    for buy, sell, x in zip(prices, sells, q):
        out.append({
            "buy": _num(buy), "sell": _num(sell),
            "house": x["solar_load"] + x["battery_load"] + x["grid_load"],
            "solar": x["solar_battery"] + x["solar_load"] + x["solar_grid"],
            "charge": x["solar_battery"] + x["grid_battery"],
            "discharge": x["battery_load"] + x["battery_grid"],
            "import": x["grid_load"] + x["grid_battery"],
            "export": x["solar_grid"] + x["battery_grid"],
        })
    return out


def read_days(path: str | Path) -> dict:
    """The day log ``{"2026-11-27": {start_iso: hour}}`` from Home
    Assistant's storage file (``.storage/powerpilot.days``, before v0.86.0
    ``powerpilot.<entry>.days``) or a
    plain ``{"days": ...}`` dump."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        data = data["data"]
    days = data.get("days") if isinstance(data, dict) else None
    if not isinstance(days, dict):
        raise ValueError("no day log in the file (expected data.days)")
    return days


def hours_between(
    days: dict, first: date, last: date, since: datetime | None = None
) -> tuple[list[Hour], int]:
    """The usable hours from ``first`` to ``last`` (local days, inclusive),
    and how many were left out (no price or no house use). ``since``
    (v0.65.0, local clock time) leaves out the hours before it on the first
    day, e.g. from when the battery's AI took over."""
    rows = []
    for day, hours in days.items():
        try:
            d = date.fromisoformat(day)
        except ValueError:
            continue
        if not isinstance(hours, dict) or not (first - timedelta(days=1) <= d <= last):
            continue
        for start, rec in hours.items():
            try:
                rows.append((datetime.fromisoformat(start), day, rec))
            except (TypeError, ValueError):
                continue
    rows.sort(key=lambda r: r[0])
    out: list[Hour] = []
    skipped = 0
    prev_soc: float | None = None
    prev_start: datetime | None = None
    for start, day, rec in rows:
        soc = _num(rec.get("soc"))
        in_period = first <= date.fromisoformat(day) <= last
        price, house = _num(rec.get("price")), _num(rec.get("house_kwh"))
        consecutive = prev_start is not None and start - prev_start == timedelta(hours=1)
        soc_start = prev_soc if consecutive else _num(rec.get("plan_soc_start"))
        prev_soc, prev_start = soc, start
        if not in_period:
            continue
        if since is not None and start.replace(tzinfo=None) < since:
            continue
        if price is None or house is None:
            skipped += 1
            continue
        sell = _num(rec.get("spot")) or 0.0
        imp = _num(rec.get("import_kwh")) or 0.0
        exp = _num(rec.get("export_kwh")) or 0.0
        cost_in, value_out = _num(rec.get("import_cost")), _num(rec.get("export_value"))
        cost_real = (cost_in if cost_in is not None else imp * price) - (
            value_out if value_out is not None else exp * sell
        )
        quarters = quarters_of(rec)
        # Without quarters PowerPilot and hindsight can only be costed at
        # the hour's price, so the real battery is too (v0.102.0); its own
        # gain from the quarters' prices is reported apart.
        cost = cost_real if quarters else imp * price - exp * sell
        out.append(Hour(
            start=start, day=day, price=price, sell=sell, house=max(0.0, house),
            solar=max(0.0, _num(rec.get("solar_kwh")) or 0.0),
            imported=imp, exported=exp, cost=cost,
            battery_kwh=_num(rec.get("battery_kwh")),
            soc_start=soc_start, soc_end=soc,
            planned=rec.get("planned") if isinstance(rec.get("planned"), str) else None,
            planned_reason=rec.get("planned_reason")
            if isinstance(rec.get("planned_reason"), str) else None,
            actual=rec.get("actual") if isinstance(rec.get("actual"), str) else None,
            planned_kwh=_num(rec.get("planned_kwh")),
            plan_load=_num(rec.get("plan_load_kwh")),
            plan_solar=_num(rec.get("plan_solar_kwh")),
            quarters=quarters, cost_real=cost_real,
        ))
    by_day: dict[str, list[Hour]] = defaultdict(list)
    for h in out:
        by_day[h.day].append(h)
    for hours in by_day.values():
        ordered = sorted(hours, key=lambda h: h.price)
        for i, h in enumerate(ordered):
            h.rank, h.day_hours = i, len(hours)
    return out, skipped


# --------------------------------------------------------------------------
# The battery
# --------------------------------------------------------------------------


@dataclass
class Battery:
    capacity: float
    charge_kw: float
    discharge_kw: float
    min_soc: float = 10.0
    max_soc: float = 100.0
    efficiency: float = 0.9
    estimated: list[str] = field(default_factory=list)

    @property
    def eta(self) -> float:
        return math.sqrt(max(0.5, min(1.0, self.efficiency)))

    def spec(self, strategy: str = "self_use", wear_cost: float | None = None):
        return planner.BatterySpec(
            capacity_kwh=self.capacity, max_kw=max(self.charge_kw, self.discharge_kw),
            max_charge_kw=self.charge_kw, max_discharge_kw=self.discharge_kw,
            min_soc=self.min_soc, max_soc=self.max_soc, efficiency=self.efficiency,
            strategy=strategy,
            wear_cost=planner.DEFAULT_WEAR_COST if wear_cost is None else max(0.0, wear_cost),
        )


# An hour whose battery energy contradicts its level (v0.65.0): the level
# moved at least this much (kWh) and the meters' figure is further from it
# than this, or half of it if more. Such hours (e.g. hours corrected from
# statistics whose battery sums were ~0) are left out of the comparison.
CONTRADICT_MIN_KWH = 1.0
CONTRADICT_TOLERANCE = 0.8


def contradicts(h: Hour, capacity: float) -> bool:
    """Does the hour's battery energy contradict its level change?"""
    if h.soc_start is None or h.soc_end is None or capacity <= 0:
        return False
    by_level = (h.soc_end - h.soc_start) / 100 * capacity
    if abs(by_level) < CONTRADICT_MIN_KWH:
        return False
    measured = h.battery_kwh or 0.0
    return abs(measured - by_level) > max(CONTRADICT_TOLERANCE, 0.5 * abs(by_level))


def without_contradictions(hours: list[Hour], capacity: float) -> tuple[list[Hour], list[str]]:
    """The hours whose battery energy agrees with the level, and the starts
    of those left out."""
    kept, flagged = [], []
    for h in hours:
        (flagged if contradicts(h, capacity) else kept).append(h)
    return kept, [h.start.isoformat() for h in flagged]


def estimate_battery(hours: list[Hour], capacity=None, charge_kw=None,
                     discharge_kw=None, min_soc=None, efficiency=0.9) -> Battery:
    """The battery's size and powers, from the arguments where given, else
    from the log: size from energy over level change, powers from the
    largest hour seen."""
    estimated = []
    if capacity is None:
        kwh = pct = 0.0
        for h in hours:
            if h.battery_kwh is None or h.soc_start is None or h.soc_end is None:
                continue
            d = h.soc_end - h.soc_start
            if abs(d) >= 5 and abs(h.battery_kwh) >= 0.5 and (d > 0) == (h.battery_kwh > 0):
                kwh += abs(h.battery_kwh)
                pct += abs(d)
        capacity = round(kwh / pct * 100, 1) if pct > 0 else 10.0
        estimated.append("capacity")
    ups = [h.battery_kwh for h in hours if (h.battery_kwh or 0) > 0]
    downs = [-h.battery_kwh for h in hours if (h.battery_kwh or 0) < 0]
    if charge_kw is None:
        charge_kw = round(max(ups, default=capacity / 4), 1)
        estimated.append("charge_kw")
    if discharge_kw is None:
        discharge_kw = round(max(downs, default=capacity / 4), 1)
        estimated.append("discharge_kw")
    if min_soc is None:
        socs = [h.soc_end for h in hours if h.soc_end is not None]
        min_soc = max(0.0, math.floor(min(socs, default=10.0)))
        estimated.append("min_soc")
    return Battery(capacity, max(0.1, charge_kw), max(0.1, discharge_kw),
                   min_soc=min_soc, efficiency=efficiency, estimated=estimated)


def _flows(h: Hour, stored: float, eta: float, sell: bool = False) -> tuple[float, float]:
    """(bought, sold) for the hour with ``stored`` kWh into (+) or out of (−)
    the battery."""
    return _flows_of(h.house, h.solar, stored, eta, sell)


def _flows_of(house: float, solar: float, stored: float, eta: float,
              sell: bool = False) -> tuple[float, float]:
    need = max(0.0, house - solar)
    surplus = max(0.0, solar - house)
    if stored >= 0:
        drawn = stored / eta
        from_solar = min(surplus, drawn)
        return need + drawn - from_solar, surplus - from_solar
    delivered = -stored * eta
    extra = max(0.0, delivered - need) if sell else 0.0
    return max(0.0, need - delivered), surplus + extra


def real_stored(h: Hour, bat: Battery) -> float | None:
    """What the real battery stored (+) or gave (−) in the hour: from its
    level, else from its meters."""
    if h.soc_start is not None and h.soc_end is not None:
        return (h.soc_end - h.soc_start) / 100 * bat.capacity
    if h.battery_kwh is not None:
        return h.battery_kwh * (bat.eta if h.battery_kwh > 0 else 1 / bat.eta)
    return None


def step(h: Hour, bat: Battery, level: float) -> tuple[float, bool]:
    """PowerPilot's hour-start decision carried out from ``level`` (kWh
    stored): the kWh stored (+) or taken out (−) and whether it sells. An
    hour without a decision copies what the real battery did."""
    eta = bat.eta
    lo, hi = bat.capacity * bat.min_soc / 100, bat.capacity * bat.max_soc / 100
    need = max(0.0, h.house - h.solar)
    surplus = max(0.0, h.solar - h.house)
    room, avail = max(0.0, hi - level), max(0.0, level - lo)
    action = h.planned
    if action == "charge":
        want = h.planned_kwh if (h.planned_kwh or 0) > IDLE_KWH else bat.charge_kw
        return min(room, bat.charge_kw, want), False
    if action == "solar":
        return min(room, bat.charge_kw, surplus * eta), False
    if action == "discharge":
        return -min(avail, bat.discharge_kw, need / eta), False
    if action == "sell":
        return -min(avail, bat.discharge_kw), True
    if action == "idle":
        return 0.0, False
    return max(-avail, min(room, real_stored(h, bat) or 0.0)), False


def split_stored(h: Hour, bat: Battery, stored: float, sells: bool,
                 wear_cost: float = 0.0) -> list[float]:
    """The hour's decision (``stored`` kWh) over its quarters the way
    PowerPilot carries it out (``planner.split_quarters``: charging in the
    cheapest quarters, discharging in the dearest), with each quarter's
    real house use and solar. A discharge that does not sell gives a
    quarter at most its own need; what is left goes to the other quarters
    by price."""
    qs = h.quarters
    plan_hour = planner.PlanHour(
        start=h.start, price=h.price, load_kwh=h.house, solar_kwh=h.solar,
        sell_price=h.sell, quarters=tuple((q["buy"], q["sell"], 0.25) for q in qs),
    )
    parts = planner.split_quarters(
        plan_hour, stored, bat.eta, bat.eta, sell=sells, wear_cost=wear_cost,
        charge_kw=bat.charge_kw, discharge_kw=bat.discharge_kw,
    ) or [stored / 4] * 4
    if stored >= 0 or sells:
        return parts
    room = [max(0.0, q["house"] - q["solar"]) / bat.eta for q in qs]
    cap = [min(r, bat.discharge_kw / 4) for r in room]
    want = -stored
    out = [0.0] * 4
    for k in sorted(range(4), key=lambda k: -qs[k]["buy"]):
        take = min(cap[k], want)
        out[k], want = -take, want - take
    return out


def cost_of(h: Hour, bat: Battery, stored: float, sells: bool) -> tuple[float, float]:
    """(cost, stored) of the hour with the battery storing ``stored`` kWh:
    per quarter at the quarter's prices where the hour has quarters, else at
    the hour's price. ``stored`` may come back smaller when a quarter could
    not use it."""
    if not h.quarters:
        bought, sold = _flows(h, stored, bat.eta, sells)
        return bought * h.price - sold * h.sell, stored
    total = cost = 0.0
    for q, part in zip(h.quarters, split_stored(h, bat, stored, sells)):
        bought, sold = _flows_of(q["house"], q["solar"], part, bat.eta, sells)
        cost += bought * q["buy"] - sold * q["sell"]
        total += part
    return cost, total


def replay(hours: list[Hour], bat: Battery, soc0: float) -> list[dict]:
    """PowerPilot's hour-start decisions on one simulated battery over the
    whole period from ``soc0``. Its level drifts from the real one the
    decisions were made on, so this is only a rough estimate (the report's
    figure is ``hour_by_hour``)."""
    eta = bat.eta
    level = bat.capacity * soc0 / 100
    out = []
    for h in hours:
        stored, sells = step(h, bat, level)
        bought, sold = _flows(h, stored, eta, sells)
        cost, stored = cost_of(h, bat, stored, sells)
        level += stored
        out.append({
            "stored": round(stored, 3), "soc_end": round(level / bat.capacity * 100, 1),
            "bought": round(bought, 3), "sold": round(sold, 3),
            "cost": round(cost, 4),
            "direction": _direction(stored),
        })
    return out


def hour_by_hour(hours: list[Hour], bat: Battery, value: float) -> list[dict]:
    """Each hour on its own (v0.101.1): PowerPilot's hour-start decision
    carried out from the real battery's level at the start of the hour,
    the level it was made on, against what the real battery did in the
    same hour. ``gain`` is what PowerPilot's decision would have been worth
    more (+) or less (−) in money, with the energy stored more or less
    counted at ``value`` per kWh (the same rule as the inverter learning
    in PowerPilot). An hour without a level or a decision counts as the
    real battery's (gain 0)."""
    out = []
    for h in hours:
        real = real_stored(h, bat)
        if h.soc_start is None or h.planned is None or real is None:
            out.append({"stored": real, "cost": round(h.cost, 4), "gain": 0.0,
                        "direction": _direction(real), "own": False})
            continue
        stored, sells = step(h, bat, bat.capacity * h.soc_start / 100)
        cost, stored = cost_of(h, bat, stored, sells)
        gain = (h.cost - cost) + (stored - real) * value
        out.append({"stored": round(stored, 3), "cost": round(cost, 4),
                    "gain": round(gain, 4), "direction": _direction(stored), "own": True})
    return out


def hindsight(hours: list[Hour], bat: Battery, soc0: float, strategy: str,
              wear_cost: float | None = None) -> list[dict]:
    """The best plan knowing every quarter (PowerPilot's own planner, one
    step per quarter at a quarter of the battery's power, v0.102.0): an
    hour with quarters takes their prices, house use and solar; an older
    hour is four equal quarters at the hour's price. Added up per hour."""
    steps = []
    for h in hours:
        qs = h.quarters or [
            {"buy": h.price, "sell": h.sell, "house": h.house / 4, "solar": h.solar / 4}
        ] * 4
        for k, q in enumerate(qs):
            steps.append(planner.PlanHour(
                start=h.start + timedelta(minutes=15 * k), price=q["buy"],
                load_kwh=q["house"], solar_kwh=q["solar"], sell_price=q["sell"],
            ))
    spec = bat.spec(strategy, wear_cost)
    spec = planner.BatterySpec(**{
        **spec.__dict__, "max_kw": spec.max_kw / 4,
        "max_charge_kw": bat.charge_kw / 4, "max_discharge_kw": bat.discharge_kw / 4,
    })
    # Four times the planner's levels, so a quarter's power is as fine
    # grained as an hour's.
    plan = planner.plan_battery(steps, soc0, spec, steps=4 * planner.STEPS)
    out = []
    for i, h in enumerate(hours):
        part = plan[4 * i:4 * i + 4]
        stored = sum(p.battery_kwh for p in part)
        cost = sum(p.grid_kwh * s.price - p.export_kwh * s.sell_price
                   for p, s in zip(part, steps[4 * i:4 * i + 4]))
        biggest = max(part, key=lambda p: abs(p.battery_kwh))
        direction = _direction(stored)
        out.append({
            "action": biggest.action if direction != REST else "idle",
            "reason": biggest.reason, "stored": round(stored, 3),
            "soc_end": part[-1].soc_end, "bought": round(sum(p.grid_kwh for p in part), 3),
            "sold": round(sum(p.export_kwh for p in part), 3),
            "cost": round(cost, 4), "direction": direction,
        })
    return out


def _direction(stored: float | None) -> str | None:
    if stored is None:
        return None
    if stored > IDLE_KWH:
        return UP
    if stored < -IDLE_KWH:
        return DOWN
    return REST


def no_battery_cost(h: Hour) -> float:
    if h.quarters:
        total = 0.0
        for q in h.quarters:
            bought, sold = _flows_of(q["house"], q["solar"], 0.0, 1.0)
            total += bought * q["buy"] - sold * q["sell"]
        return total
    bought, sold = _flows(h, 0.0, 1.0)
    return bought * h.price - sold * h.sell


# --------------------------------------------------------------------------
# The comparison
# --------------------------------------------------------------------------


def _verdict(pp: str | None, ai: str | None, best: str | None) -> str:
    if pp is None or ai is None or best is None:
        return "unknown"
    if pp == ai:
        return "same"
    if pp == best:
        return "powerpilot_right"
    if ai == best:
        return "ai_right"
    return "neither"


def _third(h: Hour) -> str:
    """Where the hour's price sits in its day."""
    share = h.rank / max(1, h.day_hours - 1)
    return "cheap" if share < 1 / 3 else ("dear" if share > 2 / 3 else "middle")


def _weighted(pairs) -> float | None:
    total = sum(w for _, w in pairs)
    return round(sum(p * w for p, w in pairs) / total, 3) if total > 0.05 else None


def compare(hours: list[Hour], bat: Battery, strategy: str = "self_use",
            wear_cost: float | None = None) -> dict:
    """Everything the report shows, as plain data."""
    if not hours:
        raise ValueError("no usable hours in the period")
    first_soc = next((h.soc_start for h in hours if h.soc_start is not None), None)
    if first_soc is None:
        first_soc = next((h.soc_end for h in hours if h.soc_end is not None), 50.0)
    last_soc = next((h.soc_end for h in reversed(hours) if h.soc_end is not None), first_soc)
    sim = replay(hours, bat, first_soc)
    best = hindsight(hours, bat, first_soc, strategy, wear_cost)
    value = statistics.median(h.price for h in hours) * bat.eta
    each = hour_by_hour(hours, bat, value)

    def saving(costs: list[float], soc_end: float) -> float:
        base = sum(no_battery_cost(h) for h in hours)
        stored = (soc_end - first_soc) / 100 * bat.capacity
        return round(base - sum(costs) + stored * value, 2)

    actual_saving = saving([h.cost for h in hours], last_soc)
    gains = [x["gain"] for x in each if x["own"]]
    totals = {
        "no_battery_cost": round(sum(no_battery_cost(h) for h in hours), 2),
        "actual": {"cost": round(sum(h.cost for h in hours), 2), "soc_end": last_soc,
                   "saving": actual_saving},
        # Hour by hour from the real level (v0.101.1): the actual saving
        # plus what PowerPilot's decisions would have been worth more.
        # No cost or end level of its own: each hour starts from the real
        # level, so the hours do not add up to one battery's run.
        "powerpilot": {"cost": None, "soc_end": None,
                       "saving": round(actual_saving + sum(gains), 2),
                       "gain": round(sum(gains), 2), "hours": len(gains),
                       "better_hours": sum(g >= 0.05 for g in gains),
                       "worse_hours": sum(g <= -0.05 for g in gains)},
        # The old whole-period replay on one simulated battery.
        "powerpilot_period": {"cost": round(sum(s["cost"] for s in sim), 2),
                              "soc_end": sim[-1]["soc_end"],
                              "saving": saving([s["cost"] for s in sim], sim[-1]["soc_end"])},
        "hindsight": {"cost": round(sum(b["cost"] for b in best), 2),
                      "soc_end": best[-1]["soc_end"] if best else first_soc,
                      "saving": saving([b["cost"] for b in best],
                                       best[-1]["soc_end"] if best else first_soc)},
        "soc_start": first_soc,
        "stored_value_per_kwh": round(value, 3),
        # v0.102.0: hours compared per quarter, and what the real battery
        # gained from the quarters' prices in the hours without them (its
        # meters' money against the same energy at the hour's price).
        "quarter_hours": sum(1 for h in hours if h.quarters),
        "ai_quarter_gain_without_quarters": round(sum(
            h.cost - h.cost_real for h in hours
            if not h.quarters and h.cost_real is not None), 2),
    }

    rows = []
    for h, s, b, x in zip(hours, sim, best, each):
        pp = DIRECTION.get(h.planned) if h.planned else None
        ai_stored = None
        if h.soc_start is not None and h.soc_end is not None:
            ai_stored = (h.soc_end - h.soc_start) / 100 * bat.capacity
        ai = DIRECTION.get(h.actual) if h.actual else _direction(ai_stored)
        rows.append({
            "start": h.start.isoformat(), "day": h.day, "hour": h.start.hour,
            "price": round(h.price, 4), "sell": round(h.sell, 4),
            "price_rank": h.rank, "day_hours": h.day_hours, "price_third": _third(h),
            "house_kwh": round(h.house, 3), "solar_kwh": round(h.solar, 3),
            "soc_start": h.soc_start, "soc_end": h.soc_end,
            "planned": h.planned, "planned_reason": h.planned_reason,
            "planned_kwh": h.planned_kwh, "actual": h.actual,
            "battery_kwh": h.battery_kwh,
            "plan_load_kwh": h.plan_load, "plan_solar_kwh": h.plan_solar,
            "load_error_kwh": None if h.plan_load is None else round(h.house - h.plan_load, 3),
            "solar_error_kwh": None if h.plan_solar is None else round(h.solar - h.plan_solar, 3),
            "pp_direction": pp, "ai_direction": ai, "best_direction": b["direction"],
            "best_action": b["action"], "best_reason": b["reason"],
            "verdict": _verdict(pp, ai, b["direction"]),
            "quarters": bool(h.quarters),
            "cost_actual": round(h.cost, 4), "cost_powerpilot": x["cost"],
            "pp_stored_kwh": x["stored"], "pp_gain_kr": x["gain"],
            "cost_powerpilot_period": s["cost"],
            "cost_hindsight": b["cost"], "cost_no_battery": round(no_battery_cost(h), 4),
            "sim_soc_end": s["soc_end"], "best_soc_end": b["soc_end"],
        })

    days = []
    by_day: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_day[r["day"]].append(r)
    for day, rs in sorted(by_day.items()):
        known = [r for r in rs if r["verdict"] != "unknown"]
        same = sum(r["verdict"] == "same" for r in known)
        days.append({
            "day": day, "hours": len(rs), "compared": len(known),
            "agree_share": round(same / len(known), 3) if known else None,
            "cost_actual": round(sum(r["cost_actual"] for r in rs), 2),
            "pp_gain_kr": round(sum(r["pp_gain_kr"] for r in rs), 2),
            "cost_hindsight": round(sum(r["cost_hindsight"] for r in rs), 2),
            "cost_no_battery": round(sum(r["cost_no_battery"] for r in rs), 2),
            "verdicts": dict(Counter(r["verdict"] for r in rs)),
            "soc_end_actual": rs[-1]["soc_end"], "soc_end_powerpilot": rs[-1]["sim_soc_end"],
        })

    return {
        "battery": {"capacity_kwh": bat.capacity, "charge_kw": bat.charge_kw,
                    "discharge_kw": bat.discharge_kw, "min_soc": bat.min_soc,
                    "efficiency": bat.efficiency, "estimated": bat.estimated,
                    "strategy": strategy,
                    "wear_cost": planner.DEFAULT_WEAR_COST if wear_cost is None else wear_cost},
        "period": {"first": hours[0].day, "last": hours[-1].day, "hours": len(hours),
                   "with_decision": sum(h.planned is not None for h in hours)},
        "totals": totals,
        "patterns": patterns(rows, hours, bat, sim, best),
        "days": days,
        "hours": rows,
    }


def patterns(rows: list[dict], hours: list[Hour], bat: Battery,
             sim: list[dict], best: list[dict]) -> dict:
    """What tells the two apart, for learning."""
    known = [r for r in rows if r["verdict"] != "unknown"]
    verdicts = Counter(r["verdict"] for r in known)
    pairs = Counter(
        f"{r['planned']}->{r['actual']}" for r in known if r["verdict"] != "same"
    )
    by_hour: dict[int, Counter] = defaultdict(Counter)
    for r in known:
        if r["verdict"] != "same":
            by_hour[r["hour"]][f"{r['pp_direction']}->{r['ai_direction']}"] += 1
    # Where in the day's prices each one charges / discharges (hours).
    thirds: dict[str, dict[str, Counter]] = {
        who: defaultdict(Counter) for who in ("powerpilot", "ai", "hindsight")
    }
    for r in rows:
        for who, key in (("powerpilot", "pp_direction"), ("ai", "ai_direction"),
                         ("hindsight", "best_direction")):
            if r[key]:
                thirds[who][r["price_third"]][r[key]] += 1
    # The price each one charged and discharged at (kWh-weighted).
    eta = bat.eta

    def prices_from(stored_of):
        ins, outs = [], []
        for i, h in enumerate(hours):
            stored = stored_of(i, h)
            if stored is None:
                continue
            if stored > IDLE_KWH:
                # Solar charging costs what the solar would have earned.
                from_solar = min(max(0.0, h.solar - h.house), stored / eta)
                grid = stored / eta - from_solar
                ins.append(((from_solar * h.sell + grid * h.price) / (stored / eta), stored))
            elif stored < -IDLE_KWH:
                outs.append((h.price, -stored))
        return ins, outs

    def real(_i, h):
        if h.soc_start is None or h.soc_end is None:
            return None
        return (h.soc_end - h.soc_start) / 100 * bat.capacity

    ai_in, ai_out = prices_from(real)
    pp_in, pp_out = prices_from(lambda i, _h: sim[i]["stored"])
    hs_in, hs_out = prices_from(lambda i, _h: best[i]["stored"])
    energy = {
        who: {"charged_kwh": round(sum(w for _, w in i), 2),
              "charge_price": _weighted(i),
              "discharged_kwh": round(sum(w for _, w in o), 2),
              "discharge_price": _weighted(o),
              "cycles": round(sum(w for _, w in o) / bat.capacity, 2) if bat.capacity else None}
        for who, i, o in (("ai", ai_in, ai_out), ("powerpilot_period", pp_in, pp_out),
                          ("hindsight", hs_in, hs_out))
    }
    # Average level per clock hour.
    level_by_hour: dict[str, dict[int, float]] = {}
    for who, key in (("ai", "soc_end"), ("powerpilot_period", "sim_soc_end"),
                     ("hindsight", "best_soc_end")):
        acc: dict[int, list[float]] = defaultdict(list)
        for r in rows:
            if r[key] is not None:
                acc[r["hour"]].append(r[key])
        level_by_hour[who] = {h: round(sum(v) / len(v), 1) for h, v in sorted(acc.items())}
    # Forecast errors (only hours logged from v0.64.0 on).
    load_err = [r["load_error_kwh"] for r in rows if r["load_error_kwh"] is not None]
    solar_err = [r["solar_error_kwh"] for r in rows if r["solar_error_kwh"] is not None]
    wrong = [r for r in known if r["verdict"] == "ai_right"]
    forecasts = {
        "hours": len(load_err),
        "load_bias_kwh": round(sum(load_err) / len(load_err), 3) if load_err else None,
        "load_mae_kwh": round(sum(map(abs, load_err)) / len(load_err), 3) if load_err else None,
        "solar_bias_kwh": round(sum(solar_err) / len(solar_err), 3) if solar_err else None,
        "solar_mae_kwh": round(sum(map(abs, solar_err)) / len(solar_err), 3) if solar_err else None,
        "load_mae_when_ai_right": _mae([r["load_error_kwh"] for r in wrong]),
        "solar_mae_when_ai_right": _mae([r["solar_error_kwh"] for r in wrong]),
    }
    # The days the AI beat PowerPilot's replay most (and the other way).
    by_day: dict[str, float] = defaultdict(float)
    for r in rows:
        by_day[r["day"]] -= r["pp_gain_kr"]
    ranked = sorted(by_day.items(), key=lambda kv: kv[1], reverse=True)
    return {
        "verdicts": dict(verdicts),
        "disagreements": dict(pairs.most_common()),
        "disagreements_by_hour": {h: dict(c) for h, c in sorted(by_hour.items())},
        "directions_by_price_third": {
            who: {t: dict(c) for t, c in sorted(v.items())} for who, v in thirds.items()
        },
        "energy": energy,
        "level_by_hour": level_by_hour,
        "forecasts": forecasts,
        "ai_better_days": [
            {"day": d, "kr": round(v, 2)} for d, v in ranked[:5] if v > 0.05
        ],
        "powerpilot_better_days": [
            {"day": d, "kr": round(-v, 2)} for d, v in reversed(ranked[-5:]) if v < -0.05
        ],
        "reasons_when_ai_right": dict(Counter(r["planned_reason"] for r in wrong).most_common()),
        "planned_reasons": dict(
            Counter(r["planned_reason"] for r in rows if r["planned_reason"]).most_common()
        ),
    }


def _mae(values) -> float | None:
    values = [v for v in values if v is not None]
    return round(sum(map(abs, values)) / len(values), 3) if values else None


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

TEXT = {
    "sv": {
        "title": "Batteribeslut: PowerPilot mot batteriets AI",
        "period": "Period", "hours": "timmar", "decisions": "med PowerPilot-beslut",
        "actual": "Batteriets AI (verkligt)", "powerpilot": "PowerPilots beslut (timme för timme)",
        "hindsight": "Bästa möjliga i efterhand", "no_battery": "Utan batteri",
        "saving": "Besparing mot inget batteri", "cost": "Kostnad",
        "agree": "Samma beslut", "pp_right": "PowerPilot rätt", "ai_right": "AI:n rätt",
        "neither": "Ingen rätt", "unknown": "Okänt",
        "days": "Dag för dag", "day": "Dag", "share": "Lika",
        "cells": "Varje ruta är en timme: fyllningen är vad batteriet gjorde, strecket upptill "
                 "PowerPilots beslut. Ram = olika.",
        "pairs": "Vanligaste skillnaderna (PowerPilot → batteriet)",
        "energy": "Laddat och urladdat", "charged": "Laddat kWh", "charge_price": "Pris in",
        "discharged": "Urladdat kWh", "discharge_price": "Pris ut", "cycles": "Cykler",
        "thirds": "Var i dagens priser (timmar)", "cheap": "billigaste tredjedelen",
        "middle": "mitten", "dear": "dyraste tredjedelen",
        "up": "laddar", "down": "laddar ur", "rest": "vilar",
        "better_ai": "Dagar då AI:n var bättre än PowerPilot", "better_pp": "Dagar då PowerPilot var bättre",
        "estimated": "Uppskattat från loggen (ange med argument för exakta värden)",
        "flagged": "timmar utelämnade: batteriets energi motsäger nivån",
        "battery": "Batteri", "notes": "Så läser du siffrorna",
        "note1": "Alla tre räknas på samma förbrukning, sol och priser. Energi som batteriet har mer "
                 "eller mindre av vid slutet räknas till periodens medianpris.",
        "note2": "PowerPilots beslut räknas timme för timme från batteriets verkliga nivå i "
                 "timmens början, samma nivå som beslutet togs på, mot vad batteriet gjorde samma "
                 "timme. Besparingen är batteriets plus vad PowerPilots beslut hade gett mer eller "
                 "mindre.",
        "quarters": "{q} av {n} timmar jämförs per kvart (kvartspriser och kvartsenergi loggas "
                    "från v0.102.0); resten till timpris för alla tre. I de timmarna gav de "
                    "verkliga kvartspriserna {kr} kr mer än samma energi till timpris (ingår inte ovan).",
        "gain": "PowerPilot mot AI:n", "powerpilot_period": "PowerPilot över hela perioden (grovt)", "better_h": "timmar bättre", "worse_h": "sämre",
        "note3": "Bästa möjliga i efterhand vet allt i förväg. Ingen når dit; den avgör per timme "
                 "vem som hade rätt.",
    },
    "en": {
        "title": "Battery decisions: PowerPilot against the battery's AI",
        "period": "Period", "hours": "hours", "decisions": "with a PowerPilot decision",
        "actual": "Battery's AI (actual)", "powerpilot": "PowerPilot's decisions (hour by hour)",
        "hindsight": "Best possible in hindsight", "no_battery": "Without a battery",
        "saving": "Saving against no battery", "cost": "Cost",
        "agree": "Same decision", "pp_right": "PowerPilot right", "ai_right": "AI right",
        "neither": "Neither right", "unknown": "Unknown",
        "days": "Day by day", "day": "Day", "share": "Same",
        "cells": "Each cell is an hour: the fill is what the battery did, the bar on top "
                 "PowerPilot's decision. Outlined = different.",
        "pairs": "Most common differences (PowerPilot → battery)",
        "energy": "Charged and discharged", "charged": "Charged kWh", "charge_price": "Price in",
        "discharged": "Discharged kWh", "discharge_price": "Price out", "cycles": "Cycles",
        "thirds": "Where in the day's prices (hours)", "cheap": "cheapest third",
        "middle": "middle", "dear": "dearest third",
        "up": "charges", "down": "discharges", "rest": "rests",
        "better_ai": "Days the AI beat PowerPilot", "better_pp": "Days PowerPilot beat the AI",
        "estimated": "Estimated from the log (give them as arguments for exact values)",
        "flagged": "hours left out: the battery's energy contradicts its level",
        "battery": "Battery", "notes": "How to read the figures",
        "note1": "All three are worked out on the same house use, solar and prices. Energy the "
                 "battery holds more or less of at the end counts at the period's median price.",
        "note2": "PowerPilot's decisions are worked out hour by hour from the real battery's "
                 "level at the start of the hour, the level each decision was made on, against "
                 "what the battery did in the same hour. Its saving is the battery's plus what "
                 "PowerPilot's decisions would have given more or less.",
        "quarters": "{q} of {n} hours are compared per quarter (quarter prices and energy are "
                    "logged from v0.102.0); the rest at the hour's price for all three. In those "
                    "hours the real quarter prices gave {kr} kr more than the same energy at the "
                    "hour's price (not in the figures above).",
        "gain": "PowerPilot against the AI", "powerpilot_period": "PowerPilot over the whole period (rough)", "better_h": "hours better", "worse_h": "worse",
        "note3": "Best possible in hindsight knows everything in advance. Nobody gets there; it "
                 "decides per hour who was right.",
    },
}

_COLOR = {UP: "#2e9d5b", DOWN: "#d9822b", REST: "#9aa3ad", None: "transparent"}


def _kr(v) -> str:
    return "–" if v is None else f"{v:,.2f}".replace(",", " ")


def write_html(result: dict, lang: str = "sv") -> str:
    t = TEXT[lang]
    tot, pat, per = result["totals"], result["patterns"], result["period"]
    e = html.escape
    v = pat["verdicts"]
    compared = sum(v.values()) or 1

    def tile(label, block):
        if block.get("soc_end") is not None:
            sub = f'{e(t["cost"])} {_kr(block["cost"])} kr · {block["soc_end"]} %'
        else:
            sub = (f'{e(t["gain"])} {"+" if block.get("gain", 0) >= 0 else ""}'
                   f'{_kr(block.get("gain"))} kr · {block.get("better_hours", 0)} '
                   f'{e(t["better_h"])}, {block.get("worse_hours", 0)} {e(t["worse_h"])}')
        return (f'<div class="tile"><div class="lbl">{e(label)}</div>'
                f'<div class="big">{_kr(block["saving"])} kr</div>'
                f'<div class="sub">{sub}</div></div>')

    hours_by_day: dict[str, list[dict]] = defaultdict(list)
    for r in result["hours"]:
        hours_by_day[r["day"]].append(r)
    day_rows = []
    for d in result["days"]:
        cells = []
        for r in hours_by_day[d["day"]]:
            diff = r["verdict"] not in ("same", "unknown")
            tip = (f'{r["hour"]:02d}: {r["price"]:.2f} kr · PP {r["planned"] or "–"} · '
                   f'AI {r["actual"] or "–"} · {e(t.get(r["verdict"], r["verdict"]))}')
            cells.append(
                f'<span class="c{" diff" if diff else ""}" title="{e(tip)}" '
                f'style="background:{_COLOR.get(r["ai_direction"])};'
                f'border-top-color:{_COLOR.get(r["pp_direction"])}"></span>'
            )
        share = "–" if d["agree_share"] is None else f'{round(d["agree_share"] * 100)} %'
        day_rows.append(
            f'<tr><td>{e(d["day"])}</td><td class="cells">{"".join(cells)}</td>'
            f'<td>{share}</td><td>{_kr(d["cost_actual"])}</td>'
            f'<td>{"+" if d["pp_gain_kr"] >= 0 else ""}{_kr(d["pp_gain_kr"])}</td>'
            f'<td>{_kr(d["cost_hindsight"])}</td></tr>'
        )
    pairs = "".join(f"<tr><td>{e(k)}</td><td>{n}</td></tr>"
                    for k, n in list(pat["disagreements"].items())[:10])
    energy = "".join(
        f'<tr><td>{e(t[who])}</td><td>{x["charged_kwh"]}</td><td>{_kr(x["charge_price"])}</td>'
        f'<td>{x["discharged_kwh"]}</td><td>{_kr(x["discharge_price"])}</td>'
        f'<td>{x["cycles"]}</td></tr>'
        for who, x in (("actual", pat["energy"]["ai"]),
                       ("powerpilot_period", pat["energy"]["powerpilot_period"]),
                       ("hindsight", pat["energy"]["hindsight"]))
    )
    third_rows = []
    for who, key in (("actual", "ai"), ("powerpilot", "powerpilot"), ("hindsight", "hindsight")):
        cols = []
        for third in ("cheap", "middle", "dear"):
            c = pat["directions_by_price_third"][key].get(third, {})
            cols.append(f'<td>{c.get(UP, 0)} / {c.get(DOWN, 0)} / {c.get(REST, 0)}</td>')
        third_rows.append(f'<tr><td>{e(t[who])}</td>{"".join(cols)}</tr>')
    better = lambda items: "".join(  # noqa: E731
        f"<li>{e(i['day'])}: {_kr(i['kr'])} kr</li>" for i in items) or "<li>–</li>"
    bat = result["battery"]
    est = f' <span class="sub">({e(t["estimated"])}: {", ".join(bat["estimated"])})</span>' \
        if bat["estimated"] else ""
    left_out = result["period"].get("contradictory_hours") or []
    flagged = f' · {len(left_out)} {e(t["flagged"])}' if left_out else ""
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(t["title"])}</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--fg:#1d2329;--mut:#66707a;--line:#e3e6ea}}
@media (prefers-color-scheme:dark){{:root{{--bg:#14171a;--card:#1d2125;--fg:#e8eaed;--mut:#9aa3ad;--line:#2c3237}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0;padding:16px}}
main{{max-width:1100px;margin:auto}} h1{{font-size:20px}} h2{{font-size:16px;margin:24px 0 8px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}}
.tile,.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}}
.lbl,.sub{{color:var(--mut);font-size:12px}} .big{{font-size:22px;font-weight:600}}
.scroll{{overflow-x:auto}} table{{border-collapse:collapse;width:100%}}
td,th{{padding:4px 8px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}}
.cells{{line-height:0}} .c{{display:inline-block;width:12px;height:16px;margin-right:2px;
border-top:4px solid transparent;border-radius:2px;box-sizing:border-box;opacity:.85}}
.c.diff{{outline:2px solid #c0392b;outline-offset:-1px;opacity:1}}
.bar{{display:flex;height:14px;border-radius:7px;overflow:hidden;margin:6px 0}}
.leg span{{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 12px}}
</style></head><body><main>
<h1>{e(t["title"])}</h1>
<p class="sub">{e(t["period"])}: {e(per["first"])} – {e(per["last"])} · {per["hours"]} {e(t["hours"])},
{per["with_decision"]} {e(t["decisions"])} · {e(t["battery"])} {bat["capacity_kwh"]} kWh,
{bat["charge_kw"]} / {bat["discharge_kw"]} kW, min {bat["min_soc"]} %{est}{flagged}</p>
<h2>{e(t["saving"])}</h2>
<div class="tiles">{tile(t["actual"], tot["actual"])}{tile(t["powerpilot"], tot["powerpilot"])}
{tile(t["hindsight"], tot["hindsight"])}
<div class="tile"><div class="lbl">{e(t["no_battery"])}</div>
<div class="big">{_kr(tot["no_battery_cost"])} kr</div></div></div>
<p class="sub">{e(t["quarters"].format(q=tot.get("quarter_hours", 0), n=per["hours"], kr=_kr(tot.get("ai_quarter_gain_without_quarters"))))}</p>
<h2>{e(t["agree"])}</h2><div class="card">
<div class="bar">{"".join(
    f'<div style="width:{v.get(k, 0) / compared * 100:.1f}%;background:{c}" title="{e(t[n])}"></div>'
    for k, c, n in (("same", "#2e9d5b", "agree"), ("powerpilot_right", "#3b7dd8", "pp_right"),
                    ("ai_right", "#d9822b", "ai_right"), ("neither", "#9aa3ad", "neither")))}</div>
<div class="leg sub">{"".join(
    f'<span style="background:{c}"></span>{e(t[n])} {v.get(k, 0)} h'
    for k, c, n in (("same", "#2e9d5b", "agree"), ("powerpilot_right", "#3b7dd8", "pp_right"),
                    ("ai_right", "#d9822b", "ai_right"), ("neither", "#9aa3ad", "neither")))}</div></div>
<h2>{e(t["days"])}</h2><div class="card scroll"><p class="sub">{e(t["cells"])}
<span class="leg">{"".join(f'<span style="background:{_COLOR[d]}"></span>{e(t[d])}'
                           for d in (UP, DOWN, REST))}</span></p>
<table><tr><th>{e(t["day"])}</th><th></th><th>{e(t["share"])}</th><th>{e(t["actual"])}</th>
<th>{e(t["gain"])}</th><th>{e(t["hindsight"])}</th></tr>{"".join(day_rows)}</table></div>
<h2>{e(t["pairs"])}</h2><div class="card scroll"><table>{pairs or "<tr><td>–</td></tr>"}</table></div>
<h2>{e(t["energy"])}</h2><div class="card scroll"><table><tr><th></th><th>{e(t["charged"])}</th>
<th>{e(t["charge_price"])}</th><th>{e(t["discharged"])}</th><th>{e(t["discharge_price"])}</th>
<th>{e(t["cycles"])}</th></tr>{energy}</table></div>
<h2>{e(t["thirds"])}</h2><div class="card scroll"><p class="sub">{e(t["up"])} / {e(t["down"])} / {e(t["rest"])}</p>
<table><tr><th></th><th>{e(t["cheap"])}</th><th>{e(t["middle"])}</th><th>{e(t["dear"])}</th></tr>
{"".join(third_rows)}</table></div>
<div class="tiles" style="margin-top:16px"><div class="card"><b>{e(t["better_ai"])}</b>
<ul>{better(pat["ai_better_days"])}</ul></div><div class="card"><b>{e(t["better_pp"])}</b>
<ul>{better(pat["powerpilot_better_days"])}</ul></div></div>
<h2>{e(t["notes"])}</h2><div class="card sub"><p>{e(t["note1"])}</p><p>{e(t["note2"])}</p>
<p>{e(t["note3"])}</p></div>
</main></body></html>"""


def write_markdown(result: dict) -> str:
    """The findings as text for a reader (or Claude) who will improve the
    planner: definitions first, then figures, then the hours to look at."""
    tot, pat, per, bat = result["totals"], result["patterns"], result["period"], result["battery"]
    lines = [
        f"# Battery decisions {per['first']} – {per['last']}",
        "",
        "## Definitions",
        "- `actual`: what the battery (its own AI) did, from the meters.",
        "- `powerpilot`: hour by hour. Each hour PowerPilot's hour-start decision is carried "
        "out from the real battery's level at the start of the hour (the level it was made "
        "on; charge: planned kWh or full power; solar: solar surplus only; discharge: covers "
        "the house; sell: full power; idle: nothing) and set against what the real battery "
        "did in the same hour. `gain` per hour = the real hour's cost − PowerPilot's cost + "
        "(PowerPilot's stored − the real stored) × the stored value below; saving = actual "
        "saving + the sum of gains. Hours without a level or decision count as actual.",
        "- `powerpilot_period`: the same decisions on one simulated battery over the whole "
        "period. Its level drifts from the real one the decisions were made on, so it "
        "understates PowerPilot when the real battery was kept fuller (rough only).",
        "- `hindsight`: PowerPilot's planner over the whole period with perfect knowledge "
        f"(strategy `{bat['strategy']}`). Upper bound and per-hour referee.",
        "- Direction: up = charge/solar, down = discharge/sell, rest = idle. Verdict per hour: "
        "`same` (PowerPilot and battery same direction), `powerpilot_right` / `ai_right` (only "
        "that one matched hindsight), `neither`, `unknown` (no decision).",
        "- Prices: an hour with quarters (day logs from v0.102.0: `q_price`, `q_sell`, "
        "`q_flows`) is costed per quarter for all three: the real battery by its meters, "
        "PowerPilot's hour decision split over the quarters as PowerPilot does it "
        "(`planner.split_quarters`), hindsight planned per quarter. An older hour is costed "
        "at the hour's price for all three, also the real battery.",
        "- Saving = cost without a battery − cost, plus the change in stored energy × "
        f"{tot['stored_value_per_kwh']} kr/kWh (period median buy price after losses).",
        "- Charge price: kWh-weighted price of the energy put in (solar at the sell price it "
        "would have earned, grid at the buy price). Discharge price: buy price avoided.",
        "",
        "## Setup",
        f"- Battery {bat['capacity_kwh']} kWh, charge {bat['charge_kw']} kW, discharge "
        f"{bat['discharge_kw']} kW, min {bat['min_soc']} %, round trip {bat['efficiency']}"
        + (f" (estimated: {', '.join(bat['estimated'])})" if bat["estimated"] else ""),
        f"- {per['hours']} hours, {per['with_decision']} with a PowerPilot decision; start "
        f"level {tot['soc_start']} %."
        + (f" From {per['since']}." if per.get("since") else "")
        + f" Hindsight wear cost {bat.get('wear_cost')} kr per kWh sold.",
        *([
            f"- Left out: {len(per['contradictory_hours'])} hours whose battery energy "
            "contradicts the level change (at least 1 kWh by level, the meters far from it): "
            + ", ".join(per["contradictory_hours"])
        ] if per.get("contradictory_hours") else []),
        "",
        "## Money (kr)",
        "| | cost | saving | level at end |",
        "|---|---|---|---|",
        f"| no battery | {tot['no_battery_cost']} | 0 | |",
    ]
    for key in ("actual", "powerpilot", "powerpilot_period", "hindsight"):
        b = tot[key]
        level = "–" if b["soc_end"] is None else f"{b['soc_end']} %"
        cost = "–" if b["cost"] is None else b["cost"]
        lines.append(f"| {key} | {cost} | {b['saving']} | {level} |")
    pp = tot["powerpilot"]
    lines += ["", f"PowerPilot hour by hour against the AI: {pp['gain']:+} kr over {pp['hours']} "
              f"hours ({pp['better_hours']} better, {pp['worse_hours']} worse by 0.05 kr or more).",
              "", f"Per quarter: {tot['quarter_hours']} of {per['hours']} hours have quarter "
              "prices and energy (day logs from v0.102.0) and are compared per quarter; the "
              "rest at the hour's price for all three. In those hours the real meters' money "
              f"came to {tot['ai_quarter_gain_without_quarters']:+} kr against the same energy "
              "at the hour's price (the battery's and the house's timing within the hour; not "
              "in the figures above)."]
    lines += ["", "## Verdicts (hours)", json.dumps(pat["verdicts"]), "",
              "## Disagreements (planned->actual: hours)", json.dumps(pat["disagreements"]), "",
              "## Disagreements by clock hour (pp->ai)",
              json.dumps(pat["disagreements_by_hour"]), "",
              "## Directions by price third (hours)",
              json.dumps(pat["directions_by_price_third"]), "",
              "## Energy and prices", "| | charged kWh | charge price | discharged kWh | "
              "discharge price | cycles |", "|---|---|---|---|---|---|"]
    for who, x in pat["energy"].items():
        lines.append(f"| {who} | {x['charged_kwh']} | {x['charge_price']} | "
                     f"{x['discharged_kwh']} | {x['discharge_price']} | {x['cycles']} |")
    lines += ["", "## Average level by clock hour (%)", json.dumps(pat["level_by_hour"]), "",
              "## Forecasts (hours logged from v0.64.0)", json.dumps(pat["forecasts"]), "",
              "## Planned reasons", json.dumps(pat["planned_reasons"]),
              "## Planned reasons in hours the AI was right", json.dumps(pat["reasons_when_ai_right"]),
              "", "## Days (cost kr; pp gain = PowerPilot hour by hour against the AI)",
              "| day | same | actual | pp gain | hindsight | no battery |",
              "|---|---|---|---|---|---|"]
    for d in result["days"]:
        share = "–" if d["agree_share"] is None else f"{round(d['agree_share'] * 100)} %"
        lines.append(f"| {d['day']} | {share} | {d['cost_actual']} | {d['pp_gain_kr']} | "
                     f"{d['cost_hindsight']} | {d['cost_no_battery']} |")
    worst = sorted(
        (r for r in result["hours"] if r["verdict"] == "ai_right"),
        key=lambda r: abs(r["price"] - statistics.median(x["price"] for x in result["hours"])),
        reverse=True,
    )[:25]
    lines += ["", "## Hours the AI was right, furthest from the median price",
              "| start | price | rank | soc | planned (reason) | actual | best | load err | solar err |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in worst:
        lines.append(
            f"| {r['start']} | {r['price']} | {r['price_rank']}/{r['day_hours']} | "
            f"{r['soc_start']} | {r['planned']} ({r['planned_reason']}) | {r['actual']} | "
            f"{r['best_action']} | {r['load_error_kwh']} | {r['solar_error_kwh']} |"
        )
    lines += ["", "Every hour with all fields is in report.json (`hours`)."]
    return "\n".join(lines) + "\n"


def period(args) -> tuple[date, date, datetime | None]:
    """First and last day, and (v0.65.0) the clock time to start from when
    ``--from`` gives one (``2026-12-02T09:00``)."""
    if args.month:
        first = date.fromisoformat(f"{args.month}-01")
        nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        return first, nxt - timedelta(days=1), None
    last = date.fromisoformat(args.to) if args.to else date.today() - timedelta(days=1)
    since = None
    if args.start and "T" in args.start:
        since = datetime.fromisoformat(args.start).replace(tzinfo=None)
        first = since.date()
    else:
        first = date.fromisoformat(args.start) if args.start else last - timedelta(days=29)
    return first, max(first, last), since


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("days_file", help=".storage/powerpilot.days")
    p.add_argument("--month", help="YYYY-MM (else the last 30 days)")
    p.add_argument("--from", dest="start", help="YYYY-MM-DD or YYYY-MM-DDTHH:MM")
    p.add_argument("--to", help="YYYY-MM-DD (inclusive)")
    p.add_argument("--capacity", type=float, help="battery size, kWh")
    p.add_argument("--charge-kw", type=float)
    p.add_argument("--discharge-kw", type=float)
    p.add_argument("--min-soc", type=float)
    p.add_argument("--efficiency", type=float, default=0.9, help="round trip")
    p.add_argument("--strategy", default="self_use",
                   choices=["self_use", "balanced", "profit"], help="for hindsight")
    p.add_argument("--wear-cost", type=float, default=None,
                   help="per kWh the battery sells, for hindsight (default: PowerPilot's)")
    p.add_argument("--lang", default="sv", choices=list(TEXT))
    p.add_argument("--out", default="battery-report", help="output folder")
    args = p.parse_args(argv)
    first, last, since = period(args)
    hours, skipped = hours_between(read_days(args.days_file), first, last, since)
    if not hours:
        print(f"No usable hours between {first} and {last}.", file=sys.stderr)
        return 1
    bat = estimate_battery(hours, args.capacity, args.charge_kw, args.discharge_kw,
                           args.min_soc, args.efficiency)
    hours, flagged = without_contradictions(hours, bat.capacity)
    if not hours:
        print("Every hour contradicts its battery level.", file=sys.stderr)
        return 1
    result = compare(hours, bat, args.strategy, args.wear_cost)
    result["period"]["skipped_hours"] = skipped
    result["period"]["since"] = since.isoformat(timespec="minutes") if since else None
    # Hours whose battery energy contradicts the level (v0.65.0).
    result["period"]["contradictory_hours"] = flagged
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), "utf-8")
    (out / "report.md").write_text(write_markdown(result), "utf-8")
    (out / "report.html").write_text(write_html(result, args.lang), "utf-8")
    t = result["totals"]
    print(f"{first} – {last}: saving actual {t['actual']['saving']} kr, "
          f"PowerPilot {t['powerpilot']['saving']} kr, hindsight {t['hindsight']['saving']} kr")
    print(f"Wrote {out}/report.html, report.json, report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
