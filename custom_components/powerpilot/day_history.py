"""History per day: browse back day by day (pure, v0.24.0).

Two sources make up a past day:

- PowerPilot's own day log: every finished hour is kept with what it cost
  and what the battery planned and did (``HourMeter`` measures the hour,
  ``DayLog`` keeps the last ``DAYS_KEPT`` days). It exists from v0.24.0 on.
- Home Assistant's long-term statistics: hourly means of the price sensor,
  the house sensor and the mapped meters, kept by Home Assistant for as
  long as it keeps statistics. They reach back before v0.24.0, so older
  days can be shown too (``stats_hours``). Bought and sold are estimated
  from the hourly means there.

``build_day`` puts one day together: the day log's hour wins where it
covers at least half the hour, else the statistics' hour.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo

from .day_outcome import clean_devices, merge_devices
from .energy_meters import PARTS as METER_PARTS, choose
from .energy_flow import FLOW_KEYS, HOUR_FLOW_KEYS, FlowMeter, day_flows, hour_flows
from .planner import classify_actual
from .price import PriceSettings, price_level
from .values import number as _number, rounded as _round, stat_time as _stat_time

DAYS_KEPT = 365
DAY_LOG_VERSION = 1
# A gap between two readings counts at most this long (Home Assistant down).
MAX_GAP_SECONDS = 120.0
# The day log's hour wins over the statistics from this much of the hour.
MIN_LOG_SECONDS = 1800.0

QUARTER_LOG_KEYS = ("q_price", "q_sell", "q_flows")

# Copied from the battery planner's history entry (v0.64.0).
PLAN_BASIS_KEYS = (
    "planned_kwh", "plan_soc_start", "plan_load_kwh", "plan_solar_kwh",
    # v0.91.0: the battery's planned kWh to the house and sold.
    "plan_house_kwh", "plan_sold_kwh",
)

# Measured per hour: power in W integrated to kWh.
FLOWS = ("import", "export", "solar", "house", "battery")
# The keys of a finished hour.
HOUR_KEYS = (
    "price", "spot", "sell", "import_kwh", "export_kwh", "import_cost", "export_value",
    "solar_kwh", "house_kwh", "battery_kwh", "soc", "planned", "planned_reason",
    "actual", "saving_planned", "saving_actual", "seconds",
    # Where the energy went, split per 5 minutes (v0.46.0, energy_flow.py).
    *HOUR_FLOW_KEYS,
    # 1 once corrected from the long-term statistics (v0.53.0, lts_backfill.py).
    "lts",
    # What the battery plan's hour-start decision planned and was made on
    # (v0.64.0, ``planner.hour_start_plan``): the battery's kWh, the level
    # then and the house use and solar it counted on. ``tools/battery_compare.py``
    # reads them to tell a decision from a forecast that missed.
    *PLAN_BASIS_KEYS,
    # What the battery did per quarter (v0.71.0, ``quarter_outcome.py``):
    # the word per quarter, charged and discharged kWh (gross) and moving
    # the other way inside the hour.
    *("actual_q", "charged_kwh", "discharged_kwh", "also"),
    # Each EV charger's and heat pump's energy, its plan for the hour and
    # Eco held (v0.92.0, ``day_outcome.DeviceHours``).
    "devices",
    # Per quarter of the hour (v0.102.0), for comparing decisions per
    # quarter (``tools/battery_compare.py``): the buy and sell price the
    # quarter had and its 5-minute split added up (kWh per path in
    # ``energy_flow.FLOW_KEYS`` order; None for a quarter not measured).
    *QUARTER_LOG_KEYS,
    # The hour's mean outdoor temperature (v0.118.0, ``eco_learning.py``).
    "outdoor_c",
)
# Copied from the battery planner's history entry with the outcome (v0.71.0).
QUARTER_KEYS = ("actual_q", "charged_kwh", "discharged_kwh", "also")
TOTAL_KEYS = (
    "import_kwh", "import_cost", "export_kwh", "export_value",
    "solar_kwh", "house_kwh", "saving_planned", "saving_actual",
)





@dataclass
class HourMeter:
    """Measures the hour in progress from the readings the hub takes.

    ``add`` returns the finished hour (a dict of ``HOUR_KEYS``) once a
    reading falls in a new hour, else None. A gap between two readings is
    split at the hour's end, and counts at most ``MAX_GAP_SECONDS``.
    """

    start: datetime | None = None
    price: float | None = None
    # What a sold kWh earns this hour: the spot price before v0.40.0, the
    # sell price (spot + grid benefit) since. The key stays ``spot``.
    spot: float | None = None
    ws: dict = field(default_factory=lambda: {k: 0.0 for k in FLOWS})
    seen: dict = field(default_factory=lambda: {k: 0.0 for k in FLOWS})
    # The battery's power split into charging and discharging (W·s, v0.52.0),
    # so a meter for one direction can replace just that direction.
    battery_dir: dict = field(default_factory=lambda: {"charge": 0.0, "discharge": 0.0})
    import_cost: float = 0.0
    export_value: float = 0.0
    soc: float | None = None
    seconds: float = 0.0
    # From the energy meters (grid v0.33.0; solar and the battery's charged /
    # discharged meters v0.52.0): kWh this hour per part, None while the
    # meter gave nothing. They win over the power's figures.
    meter_kwh: dict = field(default_factory=lambda: {k: None for k in METER_PARTS})
    meter_money: dict = field(default_factory=lambda: {"import": 0.0, "export": 0.0})
    # Where the energy went, split per 5 minutes (v0.46.0).
    flows: FlowMeter = field(default_factory=FlowMeter)
    # The outdoor temperature over the hour (°C·s) and for how long.
    temp_s: float = 0.0
    temp_seconds: float = 0.0
    _last: datetime | None = None
    _values: dict = field(default_factory=dict)

    # The quarter hour's prices (v0.65.0), set on each ``add``.
    rate: float | None = None
    spot_rate: float | None = None
    # Each quarter's buy / sell price as first seen in it (v0.102.0).
    q_price: list = field(default_factory=lambda: [None] * 4)
    q_sell: list = field(default_factory=lambda: [None] * 4)

    @property
    def _buy_rate(self) -> float | None:
        return self.rate if self.rate is not None else self.price

    @property
    def _sell_rate(self) -> float | None:
        return self.spot_rate if self.spot_rate is not None else self.spot

    @property
    def has_meter(self) -> bool:
        return any(v is not None for v in self.meter_kwh.values())

    def add_kwh(
        self,
        import_kwh: float | None,
        export_kwh: float | None,
        others: dict | None = None,
        at: datetime | None = None,
    ) -> None:
        """Energy meters' increases in this hour (call after ``add``):
        the grid's and (v0.52.0) ``others`` (``solar`` / ``charge`` /
        ``discharge``). With ``at`` they also go to the 5-minute split."""
        for key, kwh, price in (
            ("import", import_kwh, self._buy_rate), ("export", export_kwh, self._sell_rate)
        ):
            if kwh is None:
                continue
            kwh = max(0.0, kwh)
            self.meter_kwh[key] = (self.meter_kwh[key] or 0.0) + kwh
            if price is not None:
                self.meter_money[key] += kwh * price
        for key, kwh in (others or {}).items():
            if key in ("solar", "charge", "discharge") and _number(kwh) is not None:
                self.meter_kwh[key] = (self.meter_kwh[key] or 0.0) + max(0.0, kwh)
        if at is not None:
            parts = {"import": import_kwh, "export": export_kwh, **(others or {})}
            self.flows.add_kwh(at, {k: v for k, v in parts.items() if v is not None})

    def add(
        self,
        now: datetime,
        hour: datetime,
        values: dict,
        price: float | None,
        spot: float | None,
        soc: float | None = None,
        price_now: float | None = None,
        spot_now: float | None = None,
    ) -> dict | None:
        """``values``: W per flow (import / export >= 0, solar, house,
        battery + = charging) and the ``outdoor`` temperature (°C), None
        where not measured. ``price_now`` /
        ``spot_now`` (v0.65.0): the quarter hour's buy / sell price, which
        the energy bought / sold from now on costs / earns (the hour's
        prices when not given)."""
        done = None
        if self.start is None:
            self._reset(hour, price, spot)
        elif hour != self.start:
            end = self.start + timedelta(hours=1)
            if self._last is not None and self._last < end <= now:
                self._count(
                    min(MAX_GAP_SECONDS, (end - self._last).total_seconds()), self._last
                )
            done = self.finish()
            self._reset(hour, price, spot)
            self._last = hour if self._last is not None and now >= hour else None
        if self._last is not None:
            self._count(
                min(MAX_GAP_SECONDS, max(0.0, (now - self._last).total_seconds())), self._last
            )
        self._last = now
        self._values = dict(values)
        if self.price is None:
            self.price = price
        if self.spot is None:
            self.spot = spot
        self.rate = price_now if price_now is not None else self.price
        self.spot_rate = spot_now if spot_now is not None else self.spot
        k = quarter_index(self.start, now)
        if k is not None:
            if self.q_price[k] is None:
                self.q_price[k] = self._buy_rate
            if self.q_sell[k] is None:
                self.q_sell[k] = self._sell_rate
        if soc is not None:
            self.soc = soc
        return done

    def _reset(self, hour: datetime, price: float | None, spot: float | None) -> None:
        self.start, self.price, self.spot = hour, price, spot
        self.rate = self.spot_rate = None
        self.q_price, self.q_sell = [None] * 4, [None] * 4
        self.ws = {k: 0.0 for k in FLOWS}
        self.seen = {k: 0.0 for k in FLOWS}
        self.battery_dir = {"charge": 0.0, "discharge": 0.0}
        self.import_cost = self.export_value = 0.0
        self.soc = None
        self.seconds = 0.0
        self.meter_kwh = {k: None for k in METER_PARTS}
        self.meter_money = {"import": 0.0, "export": 0.0}
        self.flows = FlowMeter()
        self.temp_s = self.temp_seconds = 0.0

    def _count(self, seconds: float, at: datetime | None = None) -> None:
        """The readings held for ``seconds`` (from ``at``)."""
        if seconds <= 0 or not self._values:
            return
        self.seconds += seconds
        if at is not None:
            self.flows.count(at, seconds, self._values)
        temp = _number(self._values.get("outdoor"))
        if temp is not None:
            self.temp_s += temp * seconds
            self.temp_seconds += seconds
        for key in FLOWS:
            w = _number(self._values.get(key))
            if w is None:
                continue
            if key in ("import", "export"):
                w = max(0.0, w)
            self.ws[key] += w * seconds
            self.seen[key] += seconds
            if key == "battery":
                self.battery_dir["charge" if w > 0 else "discharge"] += abs(w) * seconds
        imp = max(0.0, _number(self._values.get("import")) or 0.0) * seconds / 3_600_000
        exp = max(0.0, _number(self._values.get("export")) or 0.0) * seconds / 3_600_000
        if self._buy_rate is not None:
            self.import_cost += imp * self._buy_rate
        if self._sell_rate is not None:
            self.export_value += exp * self._sell_rate

    def finish(self) -> dict:
        """The hour so far as a finished hour."""
        kwh = {
            k: (self.ws[k] / 3_600_000 if self.seen[k] > 0 else None) for k in FLOWS
        }
        battery_w = self.ws["battery"] / self.seen["battery"] if self.seen["battery"] else None
        grid_w = None
        if self.seen["import"]:
            grid_w = (self.ws["import"] - self.ws["export"]) / self.seen["import"]
        import_cost = self.import_cost if kwh["import"] is not None else None
        export_value = self.export_value if kwh["export"] is not None else None
        # The energy meters win over the integrated power (v0.33.0).
        if self.meter_kwh["import"] is not None:
            kwh["import"] = self.meter_kwh["import"]
            import_cost = self.meter_money["import"] if self.price is not None else None
        if self.meter_kwh["export"] is not None:
            kwh["export"] = self.meter_kwh["export"]
            export_value = self.meter_money["export"] if self.spot is not None else None
        if grid_w is None and self.seconds > 0 and self.meter_kwh["import"] is not None:
            # Only meters: the hour's mean net power from them.
            net = self.meter_kwh["import"] - (self.meter_kwh["export"] or 0.0)
            grid_w = net * 3_600_000 / self.seconds
        # Solar and the battery from their meters (v0.52.0); the house use
        # then follows from the parts, so it adds up with them.
        if any(self.meter_kwh[k] is not None for k in METER_PARTS):
            seen_battery = self.seen["battery"] > 0
            power = {
                "solar": kwh["solar"],
                "charge": self.battery_dir["charge"] / 3_600_000 if seen_battery else None,
                "discharge": self.battery_dir["discharge"] / 3_600_000 if seen_battery else None,
                "import": kwh["import"],
                "export": kwh["export"],
            }
            chosen = choose(power, self.meter_kwh)
            if self.meter_kwh["solar"] is not None:
                kwh["solar"] = chosen["solar"]
            if self.meter_kwh["charge"] is not None or self.meter_kwh["discharge"] is not None:
                kwh["battery"] = chosen["battery"]
                if self.seconds > 0 and chosen["battery"] is not None:
                    battery_w = chosen["battery"] * 3_600_000 / self.seconds
            if chosen["house"] is not None:
                kwh["house"] = chosen["house"]
        flows = self.flows.total()
        quarters = self.flows.quarters()
        flow_part = {
            key: (_round(flows[key[5:]]) if flows is not None else None)
            for key in HOUR_FLOW_KEYS
        }
        return {
            "price": self.price,
            "spot": self.spot,
            "sell": self.spot,
            "import_kwh": _round(kwh["import"]),
            "export_kwh": _round(kwh["export"]),
            "import_cost": _round(import_cost),
            "export_value": _round(export_value),
            "solar_kwh": _round(kwh["solar"]),
            "house_kwh": _round(kwh["house"]),
            "battery_kwh": _round(kwh["battery"]),
            "soc": self.soc,
            "planned": None,
            "planned_reason": None,
            "actual": classify_actual(battery_w, grid_w),
            "saving_planned": None,
            "saving_actual": None,
            "seconds": round(self.seconds),
            **flow_part,
            "q_price": _prices4(self.q_price),
            "q_sell": _prices4(self.q_sell),
            "q_flows": quarters if quarters and any(q is not None for q in quarters) else None,
            "outdoor_c": round(self.temp_s / self.temp_seconds, 1) if self.temp_seconds else None,
        }


def quarter_index(start: datetime | None, now: datetime) -> int | None:
    """The quarter (0-3) of the hour from ``start`` that ``now`` falls in."""
    if start is None:
        return None
    seconds = (now - start).total_seconds()
    if seconds < 0 or seconds >= 3600:
        return None
    return int(seconds // 900)


def _prices4(values: list) -> list | None:
    if not any(v is not None for v in values):
        return None
    return [None if v is None else round(float(v), 4) for v in values]


def _clean4(value, item):
    if not isinstance(value, list) or len(value) != 4:
        return None
    out = [item(v) for v in value]
    return out if any(v is not None for v in out) else None


def _flows7(value):
    if not isinstance(value, list) or len(value) != len(HOUR_FLOW_KEYS):
        return None
    out = [_number(v) for v in value]
    return None if any(v is None for v in out) else out


def merge_quarters(old: dict, new: dict, out: dict) -> None:
    """A restart inside the hour (v0.102.0): the quarters' kWh added up,
    each quarter's price from the part that has it."""
    for key in ("q_price", "q_sell"):
        a, b = old.get(key), new.get(key)
        if isinstance(a, list) and isinstance(b, list) and len(a) == len(b) == 4:
            out[key] = [y if y is not None else x for x, y in zip(a, b)]
    a, b = old.get("q_flows"), new.get("q_flows")
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b) == 4:
        out["q_flows"] = [
            x if y is None else y if x is None else [round(i + j, 4) for i, j in zip(x, y)]
            for x, y in zip(a, b)
        ]


def add_plan(record: dict, plan_hour: dict | None) -> dict:
    """The battery planner's view of the same hour (its ``history`` entry):
    what was planned, what it did and the saving."""
    if not isinstance(plan_hour, dict):
        return record
    out = dict(record)
    for key in (
        "planned", "planned_reason", "actual", "saving_planned", "saving_actual",
        *PLAN_BASIS_KEYS, *QUARTER_KEYS,
    ):
        if plan_hour.get(key) is not None:
            out[key] = plan_hour[key]
    if out.get("soc") is None and _number(plan_hour.get("soc")) is not None:
        out["soc"] = plan_hour["soc"]
    return out


def clean_also(value) -> dict | None:
    """``quarter_outcome.also_moved``'s value as kept, else None."""
    if not isinstance(value, dict) or not isinstance(value.get("action"), str):
        return None
    kwh = _number(value.get("kwh"))
    quarters = value.get("quarters")
    if kwh is None or not isinstance(quarters, list):
        return None
    return {
        "action": value["action"],
        "kwh": kwh,
        "quarters": [int(k) for k in quarters if isinstance(k, int) and 0 <= k < 4],
    }


def clean_hour(value) -> dict | None:
    if not isinstance(value, dict):
        return None
    out = {}
    for key in HOUR_KEYS:
        v = value.get(key)
        if key in ("planned", "planned_reason", "actual"):
            out[key] = v if isinstance(v, str) else None
        elif key == "actual_q":
            out[key] = (
                [a if isinstance(a, str) else None for a in v][:4]
                if isinstance(v, list) else None
            )
        elif key == "also":
            out[key] = clean_also(v)
        elif key == "devices":
            out[key] = clean_devices(v)
        elif key in ("q_price", "q_sell"):
            out[key] = _clean4(v, _number)
        elif key == "q_flows":
            out[key] = _clean4(v, _flows7)
        else:
            out[key] = _number(v)
    return out


SUMMED_KEYS = (
    "import_kwh", "export_kwh", "import_cost", "export_value",
    "solar_kwh", "house_kwh", "battery_kwh", "seconds", *HOUR_FLOW_KEYS,
)


def _with_flows(record: dict) -> dict:
    """The hour with flow_* keys split on its hourly amounts (v0.52.0)."""
    flows, _kind = hour_flows(record)
    if flows is None:
        return record
    out = dict(record)
    for key, path in zip(HOUR_FLOW_KEYS, FLOW_KEYS):
        out[key] = round(flows[path], 3)
    return out


def merge_hours(old: dict | None, new: dict) -> dict:
    """The same hour measured in two parts (a restart in the middle): the
    amounts are added up, the rest is taken from the later part where known."""
    if not isinstance(old, dict):
        return new
    old_flows = [_number(old.get(k)) for k in HOUR_FLOW_KEYS]
    new_flows = [_number(new.get(k)) for k in HOUR_FLOW_KEYS]
    if all(v is None for v in old_flows) and any(v is not None for v in new_flows):
        # The part before a restart has no 5-minute split of its own (v0.52.0):
        # split it on its amounts, else only the new part's flows would be
        # kept and the hour's first part would go missing from the flows.
        old = _with_flows(old)
    elif all(v is None for v in new_flows) and any(v is not None for v in old_flows):
        new = _with_flows(new)
    out = dict(old)
    for key, value in new.items():
        if key == "devices":
            out[key] = merge_devices(old.get(key), value)
        elif key in SUMMED_KEYS:
            a, b = _number(old.get(key)), _number(value)
            out[key] = None if a is None and b is None else round((a or 0.0) + (b or 0.0), 3)
        elif value is not None:
            out[key] = value
    merge_quarters(old, new, out)
    return out


@dataclass
class DayLog:
    """The finished hours per local day: ``{"2026-11-27": {start_iso: hour}}``."""

    days: dict = field(default_factory=dict)

    def add(self, start: datetime, record: dict) -> None:
        """``start`` is the hour's local start."""
        hours = self.days.setdefault(start.date().isoformat(), {})
        key = start.isoformat()
        hours[key] = merge_hours(hours.get(key), record)

    def prune(self, today: date, keep: int = DAYS_KEPT) -> None:
        first = (today - timedelta(days=keep - 1)).isoformat()
        self.days = {d: h for d, h in self.days.items() if d >= first}

    def hours(self, day: date) -> dict[datetime, dict]:
        out = {}
        for start, record in (self.days.get(day.isoformat()) or {}).items():
            try:
                when = datetime.fromisoformat(start)
            except (TypeError, ValueError):
                continue
            out[when] = record
        return out

    @property
    def first_day(self) -> str | None:
        return min(self.days) if self.days else None

    def dump(self) -> dict:
        return {"days": self.days}

    @classmethod
    def load(cls, data, today: date, keep: int = DAYS_KEPT) -> DayLog:
        log = cls()
        if not isinstance(data, dict) or not isinstance(data.get("days"), dict):
            return log
        for day, hours in data["days"].items():
            if not isinstance(day, str) or not isinstance(hours, dict):
                continue
            try:
                date.fromisoformat(day)
            except ValueError:
                continue
            kept = {s: h for s, h in ((s, clean_hour(h)) for s, h in hours.items()) if h}
            if kept:
                log.days[day] = kept
        log.prune(today, keep)
        return log


def day_starts(day: date, tz: tzinfo) -> list[datetime]:
    """The local starts of every hour of a day (23 or 25 at a clock change)."""
    start = datetime(day.year, day.month, day.day, tzinfo=tz).astimezone(timezone.utc)
    starts = []
    moment = start
    while True:
        local = moment.astimezone(tz)
        if local.date() != day:
            break
        starts.append(local)
        moment += timedelta(hours=1)
    return starts


@dataclass
class StatIds:
    """The statistic ids (entity ids) a day is read from."""

    price: str | None = None
    house: str | None = None
    grid: str | None = None
    grid_export: str | None = None
    grid_invert: bool = False
    solar: list[str] = field(default_factory=list)
    battery: str | None = None
    battery_invert: bool = False
    # The grid's energy meters (v0.33.0), read as hourly sums.
    import_energy: str | None = None
    export_energy: str | None = None
    # Solar's and the battery's energy meters (v0.52.0): solar only when
    # every solar device has one.
    solar_energy: list[str] = field(default_factory=list)
    charge_energy: str | None = None
    discharge_energy: str | None = None

    def energy(self) -> list[str]:
        ids = (self.import_energy, self.export_energy, self.charge_energy,
               self.discharge_energy, *self.solar_energy)
        return sorted({i for i in ids if i})

    def all(self) -> list[str]:
        ids = [self.price, self.house, self.grid, self.grid_export, self.battery, *self.solar]
        return sorted({i for i in ids if i})



def _means(rows) -> dict[datetime, float]:
    out = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        when = _stat_time(row.get("start"))
        mean = _number(row.get("mean"))
        if when is not None and mean is not None:
            out[when] = mean
    return out


def stats_hours(
    starts: list[datetime],
    rows: dict,
    ids: StatIds,
    settings: PriceSettings,
    energy: dict[str, dict[datetime, float]] | None = None,
) -> dict[datetime, dict]:
    """Hours from Home Assistant's hourly means (powers in W). ``energy``
    (v0.33.0): kWh per hour (UTC start) from the grid's energy meters,
    keys ``import`` / ``export``; they win over the estimate from the
    power's means. ``settings`` (v0.40.0): the price parts; the spot price
    comes back from the buy price and sold energy earns the sell price
    (``starts`` are local times)."""
    means = {key: _means(value) for key, value in (rows or {}).items()}
    energy = energy or {}

    def mean(entity: str | None, start: datetime) -> float | None:
        if not entity:
            return None
        return means.get(entity, {}).get(start.astimezone(timezone.utc))

    out = {}
    for start in starts:
        price = mean(ids.price, start)
        grid = mean(ids.grid, start)
        export = mean(ids.grid_export, start)
        net = None
        if grid is not None:
            net = -grid if ids.grid_invert else grid
            if ids.grid_export:
                net = abs(net) - abs(export) if export is not None else net
        solar_parts = [mean(s, start) for s in ids.solar]
        solar = sum(v for v in solar_parts if v is not None) if any(
            v is not None for v in solar_parts
        ) else None
        battery = mean(ids.battery, start)
        if battery is not None and ids.battery_invert:
            battery = -battery
        house = mean(ids.house, start)
        utc = start.astimezone(timezone.utc)
        meter_imp = (energy.get("import") or {}).get(utc)
        meter_exp = (energy.get("export") or {}).get(utc)
        # Solar's and the battery's meters win over the power's means (v0.52.0).
        meter_solar = (energy.get("solar") or {}).get(utc)
        meter_charge = (energy.get("charge") or {}).get(utc)
        meter_discharge = (energy.get("discharge") or {}).get(utc)
        if all(v is None for v in (
            price, net, solar, battery, house, meter_imp, meter_exp,
            meter_solar, meter_charge, meter_discharge,
        )):
            continue
        spot = settings.spot_from_buy(price, start)
        sell = settings.sell(spot, start) if spot is not None else None
        imp = max(0.0, net) / 1000 if net is not None else None
        exp = max(0.0, -net) / 1000 if net is not None else None
        if meter_imp is not None:
            imp = meter_imp
        if meter_exp is not None:
            exp = meter_exp
        if net is None and meter_imp is not None:
            net = (meter_imp - (meter_exp or 0.0)) * 1000
        metered = any(v is not None for v in (
            meter_imp, meter_exp, meter_solar, meter_charge, meter_discharge,
        ))
        if metered:
            power = {
                "solar": solar / 1000 if solar is not None else None,
                "charge": max(0.0, battery) / 1000 if battery is not None else None,
                "discharge": max(0.0, -battery) / 1000 if battery is not None else None,
                "import": imp,
                "export": exp,
            }
            chosen = choose(power, {
                "solar": meter_solar, "charge": meter_charge, "discharge": meter_discharge,
                "import": meter_imp, "export": meter_exp,
            })
            if meter_solar is not None:
                solar = chosen["solar"] * 1000
            if (meter_charge is not None or meter_discharge is not None) and chosen["battery"] is not None:
                battery = chosen["battery"] * 1000
            if chosen["house"] is not None:
                house = chosen["house"] * 1000
        out[start] = {
            "price": _round(price, 4),
            "spot": _round(spot, 4),
            "sell": _round(sell, 4),
            "import_kwh": _round(imp),
            "export_kwh": _round(exp),
            "import_cost": _round(imp * price) if imp is not None and price is not None else None,
            "export_value": _round(exp * sell) if exp is not None and sell is not None else None,
            "solar_kwh": _round(solar / 1000) if solar is not None else None,
            "house_kwh": _round(house / 1000) if house is not None else None,
            "battery_kwh": _round(battery / 1000) if battery is not None else None,
            "soc": None,
            "planned": None,
            "actual": classify_actual(battery, net),
            "saving_planned": None,
            "saving_actual": None,
            "seconds": None,
        }
    return out


def build_day(
    day: date,
    starts: list[datetime],
    log_hours: dict[datetime, dict],
    stat_hours: dict[datetime, dict],
) -> dict:
    """One day for the page: every hour (the log's where it covers at least
    half the hour, else the statistics'), each hour's price level and the
    day's totals."""
    hours = []
    sources = set()
    log_by_utc = {s.astimezone(timezone.utc): h for s, h in log_hours.items()}
    stat_by_utc = {s.astimezone(timezone.utc): h for s, h in stat_hours.items()}
    for start in starts:
        key = start.astimezone(timezone.utc)
        log = log_by_utc.get(key)
        stat = stat_by_utc.get(key)
        record, source = None, None
        if log is not None and ((log.get("seconds") or 0) >= MIN_LOG_SECONDS or stat is None):
            record, source = dict(log), "log"
            if stat is not None:
                # The statistics fill what the log did not measure.
                for k, v in stat.items():
                    if record.get(k) is None and v is not None:
                        record[k] = v
        elif stat is not None:
            record, source = dict(stat), "stats"
            if log is not None:
                # A short log hour still knows what the battery planned.
                for k in ("planned", "planned_reason", "saving_planned", "soc", *PLAN_BASIS_KEYS):
                    if log.get(k) is not None:
                        record[k] = log[k]
        if record is None:
            hours.append({"start": start.isoformat(), "price": None, "source": None})
            continue
        sources.add(source)
        record.pop("seconds", None)
        record.pop("lts", None)
        hours.append({"start": start.isoformat(), **record, "source": source})
    prices = [h["price"] for h in hours if _number(h.get("price")) is not None]
    for h in hours:
        if _number(h.get("price")) is not None:
            h["level"] = price_level(h["price"], prices)
    totals = {}
    for key in TOTAL_KEYS:
        values = [h[key] for h in hours if _number(h.get(key)) is not None]
        totals[key] = round(sum(values), 3) if values else None
    totals["price_min"] = min(prices) if prices else None
    totals["price_max"] = max(prices) if prices else None
    totals["price_avg"] = round(sum(prices) / len(prices), 4) if prices else None
    imp, cost = totals["import_kwh"], totals["import_cost"]
    totals["price_paid"] = round(cost / imp, 4) if imp and cost is not None else None
    if len(sources) > 1:
        source = "mixed"
    else:
        source = next(iter(sources), None)
    return {
        "date": day.isoformat(), "hours": hours, "totals": totals, "source": source,
        # Where the energy went (v0.46.0): the energy statistics chart.
        "flows": day_flows(hours),
    }
