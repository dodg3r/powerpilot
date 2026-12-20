"""Learning from the inverter's own AI (pure, v0.69.0).

With the battery strategy "Inverter's own AI" the manufacturer's AI runs the
battery and PowerPilot only reads it (no plan shown, no plan notices). In
the background PowerPilot still plans the battery, with the PowerPilot
strategy the user compares the inverter's mode with, and after every hour
it works out what that plan would have given on the same hour.

Inverters name their modes differently, so the user makes **profiles**: a
free name (the mode's name in the inverter app, e.g. "Profit Max" or
"Self-consumption") and the PowerPilot strategy it is compared with. The
lessons are kept per profile, so switching the inverter's mode does not mix
them.

Per finished hour (``lesson``):

- what the inverter's AI did (from the battery level, else its meter) and
  PowerPilot's hour-start decision replayed from the same level on the same
  house use, solar and prices (``replay_hour``);
- ``gain``: how many kr (money) the inverter's AI did better (+) or worse
  (−) than PowerPilot's decision, the energy left in the battery counted at
  the day's median buy price after losses.

``summarize`` adds the lessons of the active profile up per pattern (the
inverter charged when PowerPilot did not, sold, held back, ...), the clock
hours they happen at and the hours with quarter prices; ``suggest`` turns
clear patterns into setting changes (min price spread, max cycles, wear
cost, strategy) that the user may apply. Nothing changes by itself; with too
few hours it says so (``needs_data``).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
import math
import re
import statistics

from .planner import (
    REASON_CYCLES,
    STRATEGY_BALANCED,
    STRATEGY_PROFIT,
    STRATEGY_SELF_USE,
    BatterySpec,
)
from .values import iso_time as _when, number as _num

# The strategies a profile may be compared with.
PROFILE_STRATEGIES = (STRATEGY_SELF_USE, STRATEGY_BALANCED, STRATEGY_PROFIT)
DEFAULT_PROFILE_NAME = "Profit Max"
DEFAULT_PROFILE_STRATEGY = STRATEGY_PROFIT
MAX_PROFILES = 8
MAX_NAME = 40

KEEP_DAYS = 60          # lessons kept per profile
MIN_HOURS = 48          # hours on today's settings before a suggestion
MIN_DAYS = 3
MIN_SECONDS = 3000      # an hour measured shorter than this teaches nothing
MOVE_KWH = 0.2          # below this the battery counts as resting
BETTER_KR = 0.05        # an hour counts as better / worse from this
SUGGEST_KR = 2.0        # a pattern must be worth this much
SUGGEST_HOURS = 4
SUGGEST_SHARE = 0.6     # of its hours on the same side

UP, DOWN, REST, SELL = "up", "down", "rest", "sell"
_ACTION_DIRECTION = {
    "charge": UP, "solar": UP, "discharge": DOWN, "sell": SELL, "idle": REST,
}

# What the inverter's AI did against PowerPilot, first match wins.
PATTERN_SOLD = "sold"                    # it sold, PowerPilot would not
PATTERN_SKIPPED_SELL = "skipped_sell"    # PowerPilot would sell, it did not
PATTERN_CHARGED = "charged"              # it charged, PowerPilot would not
PATTERN_SKIPPED_CHARGE = "skipped_charge"
PATTERN_DISCHARGED = "discharged"        # it covered the house, PowerPilot held
PATTERN_HELD = "held"                    # it held, PowerPilot would discharge

SETTING_MIN_SPREAD = "min_spread"
SETTING_MAX_CYCLES = "max_cycles"
SETTING_WEAR_COST = "wear_cost"
SETTING_STRATEGY = "strategy"



# ---------- one hour ----------


@dataclass(frozen=True)
class HourFacts:
    """A finished hour as measured, and PowerPilot's decision for it."""

    start: datetime
    price: float
    sell: float
    house_kwh: float            # the house's use, chargers included
    solar_kwh: float
    soc_start: float | None     # percent
    soc_end: float | None
    grid_kwh: float | None      # net: + bought, − sold
    battery_kwh: float | None   # the battery's meter: + charged, − discharged
    action: str | None          # PowerPilot's hour-start decision
    reason: str | None = None
    planned_kwh: float | None = None  # the decision's stored kWh
    quarters: bool = False      # the hour had quarter prices
    seconds: float = 3600.0
    # Per quarter as measured (v0.71.0, ``quarter_outcome.learning_parts``):
    # (house kWh, solar kWh, grid kWh net, buy, sell). With them both sides
    # are costed quarter by quarter: the inverter's AI on the grid it really
    # used, PowerPilot's decision spread over the quarters.
    parts: tuple | None = None


def _eta(spec: BatterySpec) -> float:
    return math.sqrt(max(0.5, min(1.0, spec.efficiency)))


def flows(house: float, solar: float, stored: float, eta: float, sell: bool = False) -> tuple[float, float]:
    """(bought, sold) kWh for an hour with ``stored`` kWh into (+) or out of
    (−) the battery; a selling hour sells what the house does not take."""
    need = max(0.0, house - solar)
    surplus = max(0.0, solar - house)
    if stored >= 0:
        drawn = stored / eta
        from_solar = min(surplus, drawn)
        return need + drawn - from_solar, surplus - from_solar
    delivered = -stored * eta
    extra = max(0.0, delivered - need) if sell else 0.0
    return max(0.0, need - delivered), surplus + extra


def ai_stored(h: HourFacts, spec: BatterySpec) -> float | None:
    """kWh the inverter's AI put into (+) or took out of (−) the battery:
    from its level, else from its meter."""
    if h.soc_start is not None and h.soc_end is not None and spec.capacity_kwh > 0:
        return (h.soc_end - h.soc_start) / 100 * spec.capacity_kwh
    if h.battery_kwh is not None:
        eta = _eta(spec)
        return h.battery_kwh * (eta if h.battery_kwh > 0 else 1 / eta)
    return None


def ai_direction(h: HourFacts, stored: float | None) -> str | None:
    if stored is None:
        return None
    if stored > MOVE_KWH:
        return UP
    if stored < -MOVE_KWH:
        # It sold when it exported more than the solar left over.
        surplus = max(0.0, h.solar_kwh - h.house_kwh)
        if h.grid_kwh is not None and -h.grid_kwh > surplus + MOVE_KWH:
            return SELL
        return DOWN
    return REST


def replay_hour(h: HourFacts, spec: BatterySpec) -> tuple[float, bool] | None:
    """PowerPilot's decision on the hour as it really ran, from the
    battery's real level at its start: (stored kWh, sells). None without a
    decision or a level."""
    if h.action not in _ACTION_DIRECTION or h.soc_start is None or spec.capacity_kwh <= 0:
        return None
    eta = _eta(spec)
    level = spec.capacity_kwh * h.soc_start / 100
    lo = spec.capacity_kwh * spec.min_soc / 100
    hi = spec.capacity_kwh * spec.max_soc / 100
    room, avail = max(0.0, hi - level), max(0.0, level - lo)
    need = max(0.0, h.house_kwh - h.solar_kwh)
    surplus = max(0.0, h.solar_kwh - h.house_kwh)
    planned = abs(h.planned_kwh) if h.planned_kwh is not None else None
    if h.action == "charge":
        want = planned if planned and planned > MOVE_KWH else spec.charge_kw
        return min(room, spec.charge_kw, want), False
    if h.action == "solar":
        return min(room, spec.charge_kw, surplus * eta), False
    if h.action == "discharge":
        return -min(avail, spec.discharge_kw, need / eta), False
    if h.action == "sell":
        want = planned if planned and planned > MOVE_KWH else spec.discharge_kw
        return -min(avail, spec.discharge_kw, want), True
    return 0.0, False


def quarter_costs(
    parts: tuple, action: str | None, pp_stored: float, eta: float, pp_sells: bool
) -> tuple[float, float]:
    """(inverter AI's cost, PowerPilot's cost) of an hour, quarter by quarter
    (v0.71.0). The AI's is the grid it really used at each quarter's price
    (a ten-minute charge counts at its own quarter); PowerPilot's decision
    is spread over the quarters: covering the house by each quarter's need,
    solar charging by each quarter's surplus, the rest evenly."""
    if action == "discharge":
        weights = [max(0.0, house - solar) for house, solar, *_ in parts]
    elif action == "solar":
        weights = [max(0.0, solar - house) for house, solar, *_ in parts]
    else:
        weights = []
    total = sum(weights)
    if total <= 0:
        weights, total = [1.0] * len(parts), float(len(parts))
    ai_cost = pp_cost = 0.0
    for (house, solar, grid, buy, sell), w in zip(parts, weights):
        ai_cost += max(0.0, grid) * buy - max(0.0, -grid) * sell
        bought, sold = flows(house, solar, pp_stored * w / total, eta, pp_sells)
        pp_cost += bought * buy - sold * sell
    return ai_cost, pp_cost


def pattern(pp: str | None, ai: str | None) -> str | None:
    """What the inverter's AI did against PowerPilot, None when the same."""
    if pp is None or ai is None or pp == ai:
        return None
    if ai == SELL:
        return PATTERN_SOLD
    if pp == SELL:
        return PATTERN_SKIPPED_SELL
    if ai == UP:
        return PATTERN_CHARGED
    if pp == UP:
        return PATTERN_SKIPPED_CHARGE
    if ai == DOWN:
        return PATTERN_DISCHARGED
    return PATTERN_HELD


def settings_key(spec: BatterySpec) -> list:
    """The settings a lesson was learnt on (the compared strategy included)."""
    return [
        spec.strategy, round(spec.min_spread, 3), round(spec.max_cycles, 2),
        round(spec.wear_cost, 3),
    ]


def lesson(h: HourFacts, spec: BatterySpec, stored_value: float) -> dict | None:
    """One hour's lesson (plain data), None when the hour teaches nothing
    (no decision, no level, measured too short). ``spec`` is the battery
    with the compared strategy; ``stored_value`` what a kWh left in the
    battery is worth (the day's median buy price after losses)."""
    if h.seconds < MIN_SECONDS:
        return None
    stored = ai_stored(h, spec)
    replay = replay_hour(h, spec)
    if stored is None or replay is None:
        return None
    pp_stored, pp_sells = replay
    eta = _eta(spec)
    ai = ai_direction(h, stored)
    pp = _ACTION_DIRECTION.get(h.action)
    if pp in (UP, DOWN, SELL) and abs(pp_stored) <= MOVE_KWH:
        pp = REST  # full / empty: the decision could not move it
    if h.parts:
        ai_cost, pp_cost = quarter_costs(h.parts, h.action, pp_stored, eta, pp_sells)
    else:
        ai_bought, ai_sold = flows(h.house_kwh, h.solar_kwh, stored, eta, ai == SELL)
        pp_bought, pp_sold = flows(h.house_kwh, h.solar_kwh, pp_stored, eta, pp_sells)
        ai_cost = ai_bought * h.price - ai_sold * h.sell
        pp_cost = pp_bought * h.price - pp_sold * h.sell
    gain = (pp_cost - ai_cost) + (stored - pp_stored) * stored_value
    return {
        "start": h.start.isoformat(),
        "price": round(h.price, 4),
        "sell": round(h.sell, 4),
        "q": bool(h.quarters),
        "pp": pp,
        "reason": h.reason,
        "ai": ai,
        "pp_kwh": round(pp_stored, 3),
        "ai_kwh": round(stored, 3),
        "ai_cost": round(ai_cost, 4),
        "pp_cost": round(pp_cost, 4),
        "gain": round(gain, 4),
        "set": settings_key(spec),
    }


def stored_value(prices: dict[datetime, float], day: date, local, fallback: float, efficiency: float) -> float:
    """What a kWh left in the battery is worth: the day's median buy price
    after the losses out of it. ``local`` turns a start into local time."""
    values = [p for s, p in prices.items() if local(s).date() == day and p is not None]
    median = statistics.median(values) if values else fallback
    return median * math.sqrt(max(0.5, min(1.0, efficiency)))


# ---------- profiles and their lessons ----------


def _clean_name(value) -> str | None:
    if not isinstance(value, str):
        return None
    name = re.sub(r"\s+", " ", value).strip()[:MAX_NAME]
    return name or None


class InverterLearning:
    """The user's inverter profiles, the active one and each one's lessons.
    Kept in the history store (``history.py``)."""

    def __init__(self) -> None:
        self.profiles: list[dict] = []
        self.active: str | None = None
        self.lessons: dict[str, list[dict]] = {}
        self._next = 1
        self.version = 0  # moves on every change, for the page

    # -- profiles --

    def ensure_default(self) -> None:
        """One profile when there is none (the first time the strategy is
        picked)."""
        if not self.profiles:
            self.add_profile(DEFAULT_PROFILE_NAME, DEFAULT_PROFILE_STRATEGY)

    def profile(self, profile_id: str | None = None) -> dict | None:
        wanted = profile_id or self.active
        return next((p for p in self.profiles if p["id"] == wanted), None)

    @property
    def active_profile(self) -> dict | None:
        return self.profile(self.active) or (self.profiles[0] if self.profiles else None)

    @property
    def names(self) -> list[str]:
        return [p["name"] for p in self.profiles]

    def add_profile(self, name, strategy=DEFAULT_PROFILE_STRATEGY) -> dict:
        name = _clean_name(name)
        if name is None:
            raise ValueError("name")
        if len(self.profiles) >= MAX_PROFILES:
            raise ValueError("too_many")
        if any(p["name"].casefold() == name.casefold() for p in self.profiles):
            raise ValueError("name_taken")
        if strategy not in PROFILE_STRATEGIES:
            raise ValueError("strategy")
        while any(p["id"] == f"p{self._next}" for p in self.profiles):
            self._next += 1
        profile = {"id": f"p{self._next}", "name": name, "strategy": strategy}
        self._next += 1
        self.profiles.append(profile)
        if self.active is None or self.profile(self.active) is None:
            self.active = profile["id"]
        self.version += 1
        return profile

    def update_profile(self, profile_id: str, name=None, strategy=None) -> dict:
        profile = self.profile(profile_id)
        if profile is None:
            raise ValueError("not_found")
        if name is not None:
            clean = _clean_name(name)
            if clean is None:
                raise ValueError("name")
            if any(
                p["name"].casefold() == clean.casefold() and p["id"] != profile_id
                for p in self.profiles
            ):
                raise ValueError("name_taken")
            profile["name"] = clean
        if strategy is not None:
            if strategy not in PROFILE_STRATEGIES:
                raise ValueError("strategy")
            profile["strategy"] = strategy
        self.version += 1
        return profile

    def remove_profile(self, profile_id: str) -> None:
        """A profile and its lessons go; the last one can not."""
        if self.profile(profile_id) is None:
            raise ValueError("not_found")
        if len(self.profiles) <= 1:
            raise ValueError("last")
        self.profiles = [p for p in self.profiles if p["id"] != profile_id]
        self.lessons.pop(profile_id, None)
        if self.active == profile_id:
            self.active = self.profiles[0]["id"]
        self.version += 1

    def select(self, profile_id: str) -> bool:
        """The inverter now runs this profile's mode; True when it changed."""
        if self.profile(profile_id) is None or profile_id == self.active:
            return False
        self.active = profile_id
        self.version += 1
        return True

    def select_name(self, name: str) -> bool:
        profile = next((p for p in self.profiles if p["name"] == name), None)
        return bool(profile) and self.select(profile["id"])

    # -- lessons --

    def add(self, item: dict | None, profile_id: str | None = None) -> bool:
        """A finished hour's lesson for the active profile (once per hour)."""
        profile = self.profile(profile_id) if profile_id else self.active_profile
        if not item or profile is None:
            return False
        items = self.lessons.setdefault(profile["id"], [])
        items[:] = [x for x in items if x.get("start") != item.get("start")]
        items.append(item)
        start = _when(item.get("start"))
        if start is not None:
            cutoff = start - timedelta(days=KEEP_DAYS)
            items[:] = [x for x in items if (_when(x.get("start")) or start) >= cutoff]
        items.sort(key=lambda x: x.get("start") or "")
        self.version += 1
        return True

    def items(self, profile_id: str | None = None) -> list[dict]:
        profile = self.profile(profile_id) if profile_id else self.active_profile
        return list(self.lessons.get(profile["id"], [])) if profile else []

    def wipe(self, cut: date | None, local) -> int:
        """Lessons before the local day ``cut`` (all without it) go; the
        profiles stay. Returns how many went."""
        gone = 0
        for key, items in self.lessons.items():
            kept = [
                x for x in items
                if cut is not None
                and (_when(x.get("start")) is not None)
                and local(_when(x["start"])).date() >= cut
            ]
            gone += len(items) - len(kept)
            self.lessons[key] = kept
        if gone:
            self.version += 1
        return gone

    # -- storage --

    def dump(self) -> dict:
        return {
            "profiles": [dict(p) for p in self.profiles],
            "active": self.active,
            "next": self._next,
            "lessons": {k: list(v) for k, v in self.lessons.items() if v},
        }

    def load(self, data) -> None:
        if not isinstance(data, dict):
            return
        profiles = []
        for p in data.get("profiles") or []:
            if not isinstance(p, dict):
                continue
            name = _clean_name(p.get("name"))
            pid = p.get("id")
            if not name or not isinstance(pid, str) or any(x["id"] == pid for x in profiles):
                continue
            strategy = p.get("strategy")
            if strategy not in PROFILE_STRATEGIES:
                strategy = DEFAULT_PROFILE_STRATEGY
            profiles.append({"id": pid, "name": name, "strategy": strategy})
        if not profiles:
            return
        self.profiles = profiles[:MAX_PROFILES]
        active = data.get("active")
        self.active = active if self.profile(active) else (profiles[0]["id"] if profiles else None)
        nxt = data.get("next")
        self._next = int(nxt) if isinstance(nxt, int) and nxt > 0 else len(profiles) + 1
        ids = {p["id"] for p in self.profiles}
        lessons = data.get("lessons") or {}
        self.lessons = {
            k: [x for x in v if isinstance(x, dict) and _when(x.get("start"))]
            for k, v in lessons.items()
            if k in ids and isinstance(v, list)
        } if isinstance(lessons, dict) else {}
        self.version += 1


# ---------- adding up ----------


def _days(items: list[dict]) -> int:
    return len({str(x.get("start"))[:10] for x in items})


def patterns_of(items: list[dict]) -> list[dict]:
    """Per pattern: hours, kr the inverter's AI did better (+) / worse (−)
    in total, hours better / worse, the clock hours it happens most and
    the hours with quarter prices. Largest amount first."""
    acc: dict[str, list[dict]] = defaultdict(list)
    for x in items:
        key = pattern(x.get("pp"), x.get("ai"))
        if key:
            acc[key].append(x)
    out = []
    for key, rows in acc.items():
        gains = [_num(r.get("gain")) or 0.0 for r in rows]
        clock = Counter(
            _when(r["start"]).hour for r in rows if _when(r.get("start")) is not None
        )
        out.append({
            "pattern": key,
            "hours": len(rows),
            "kr": round(sum(gains), 2),
            "better": sum(g >= BETTER_KR for g in gains),
            "worse": sum(g <= -BETTER_KR for g in gains),
            "clock_hours": [h for h, _ in clock.most_common(3)],
            "quarter_hours": sum(bool(r.get("q")) for r in rows),
            "reasons": dict(Counter(r.get("reason") for r in rows if r.get("reason")).most_common(3)),
        })
    out.sort(key=lambda p: abs(p["kr"]), reverse=True)
    return out


def suggest(items: list[dict], spec: BatterySpec) -> list[dict]:
    """Setting changes the lessons on today's settings point to, at most
    one per setting (the largest amount wins). ``spec`` has the compared
    strategy."""
    found: list[dict] = []
    for p in patterns_of(items):
        if p["hours"] < SUGGEST_HOURS or p["kr"] < SUGGEST_KR:
            continue
        if p["better"] < SUGGEST_SHARE * p["hours"]:
            continue
        key = p["pattern"]
        new = None
        if key == PATTERN_SOLD:
            if not spec.sells:
                new = (SETTING_STRATEGY, spec.strategy, STRATEGY_PROFIT)
            elif spec.wear_cost > 0:
                new = (SETTING_WEAR_COST, spec.wear_cost, max(0.0, round(spec.wear_cost - 0.05, 2)))
        elif key == PATTERN_SKIPPED_SELL and spec.sells:
            new = (SETTING_WEAR_COST, spec.wear_cost, round(spec.wear_cost + 0.05, 2))
        elif key == PATTERN_CHARGED:
            cycles = p["reasons"].get(REASON_CYCLES, 0)
            if spec.max_cycles > 0 and cycles >= p["hours"] / 2:
                new = (SETTING_MAX_CYCLES, spec.max_cycles, round(spec.max_cycles + 0.5, 1))
            elif spec.min_spread > 0:
                new = (SETTING_MIN_SPREAD, spec.min_spread, max(0.0, round(spec.min_spread - 0.05, 2)))
        elif key == PATTERN_SKIPPED_CHARGE:
            new = (SETTING_MIN_SPREAD, spec.min_spread, round(spec.min_spread + 0.05, 2))
        if new is None or new[1] == new[2]:
            continue
        found.append({
            "setting": new[0], "current": new[1], "value": new[2],
            "pattern": key, "kr": p["kr"], "hours": p["hours"],
        })
    best: dict[str, dict] = {}
    for s in found:
        if s["setting"] not in best or s["kr"] > best[s["setting"]]["kr"]:
            best[s["setting"]] = s
    return sorted(best.values(), key=lambda s: s["kr"], reverse=True)


_SPEC_FIELDS = {
    SETTING_MIN_SPREAD: "min_spread",
    SETTING_MAX_CYCLES: "max_cycles",
    SETTING_WEAR_COST: "wear_cost",
    SETTING_STRATEGY: "strategy",
}


def _enough(items: list[dict]) -> bool:
    return len(items) >= MIN_HOURS and _days(items) >= MIN_DAYS


def points_back(items: list[dict], spec: BatterySpec, s: dict) -> bool:
    """Do the lessons learnt on the suggested value point back to today's
    value, by more money (v0.100.0)? Then today's value is the better one
    and suggesting the change would only flip the setting to and fro
    (0.25 → 0.20 → 0.25 …): the other value's lessons, once Applied, at
    once suggest the way back."""
    field = _SPEC_FIELDS.get(s["setting"])
    if field is None:
        return False
    there = replace(spec, **{field: s["value"]})
    learnt = [x for x in items if x.get("set") == settings_key(there)]
    if not _enough(learnt):
        return False
    return any(
        b["setting"] == s["setting"] and _same(b["value"], s["current"]) and b["kr"] > s["kr"]
        for b in suggest(learnt, there)
    )


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-6
    return a == b


def suggestions(items: list[dict], spec: BatterySpec) -> list[dict]:
    """``suggest`` on the lessons of today's settings, without the changes
    whose own lessons point back here by more money (``points_back``)."""
    current = [x for x in items if x.get("set") == settings_key(spec)]
    if not _enough(current):
        return []
    return [s for s in suggest(current, spec) if not points_back(items, spec, s)]


def summarize(learning: InverterLearning, spec: BatterySpec, active: bool, today: str | None = None) -> dict:
    """What the page shows: the profiles, the active profile's lessons added
    up, and suggestions once there are enough hours on today's settings.
    ``spec`` is the battery with the active profile's strategy; ``active``
    whether PowerPilot learns now (the strategy is the inverter's AI)."""
    profile = learning.active_profile
    items = learning.items()
    current = [x for x in items if x.get("set") == settings_key(spec)]
    gains = [_num(x.get("gain")) or 0.0 for x in items]
    same = sum(1 for x in items if x.get("pp") == x.get("ai"))
    todays = [x for x in items if today and str(x.get("start", ""))[:10] == today]
    enough = _enough(current)
    return {
        "learning": active,
        "profiles": [
            {**p, "hours": len(learning.lessons.get(p["id"], []))} for p in learning.profiles
        ],
        "profile": profile["id"] if profile else None,
        "profile_name": profile["name"] if profile else None,
        "strategy": profile["strategy"] if profile else None,
        "hours": len(items),
        "days": _days(items),
        "gain_kr": round(sum(gains), 2),
        "same_share": round(same / len(items), 3) if items else None,
        "today_hours": len(todays),
        "today_gain_kr": round(sum(_num(x.get("gain")) or 0.0 for x in todays), 2),
        "patterns": patterns_of(items),
        "current_hours": len(current),
        "current_days": _days(current),
        "need_hours": MIN_HOURS,
        "need_days": MIN_DAYS,
        "state": "ready" if enough else "needs_data",
        "suggestions": suggestions(items, spec),
        "version": learning.version,
    }
