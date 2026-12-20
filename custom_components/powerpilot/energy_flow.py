"""Energy flow split for the energy statistics chart (pure, v0.46.0).

The meters say how much the solar panels made, how much the home battery
charged and discharged and how much was bought and sold, but not where each
kWh went. This module estimates it, like the inverter apps do (Sigenergy's
"Estimated split · 5-minute data"):

- Every ``BUCKET_SECONDS`` (5 minutes) the energy of each meter is summed
  (``FlowMeter``), then split over the paths (``split``) in a fixed order:
  the house takes solar first, then the battery, then the grid; the battery
  charges from what solar has left, then from the grid; what is sold is
  solar's leftover first, then the battery's.
- A day is the sum of its hours' splits (``day_flows``). An hour without
  its own 5-minute split (from before v0.46.0, or from Home Assistant's
  statistics) is split on its hourly amounts.

Paths that cannot happen (grid to grid, battery to battery) are not kept.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from .values import number as _num

BUCKET_SECONDS = 300

# source_target
FLOW_KEYS = (
    "solar_battery", "solar_load", "solar_grid",
    "battery_load", "battery_grid",
    "grid_load", "grid_battery",
)
# The keys the flows have in a day log hour.
HOUR_FLOW_KEYS = tuple(f"flow_{k}" for k in FLOW_KEYS)
# What a bucket sums (W·s).
PARTS = ("solar", "charge", "discharge", "import", "export")

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)



def split(
    solar: float, charge: float, discharge: float, imported: float, exported: float
) -> dict[str, float]:
    """Split energy (any unit, all >= 0) over the paths.

    The house use is what is left over: solar + bought + discharged - sold
    - charged (never below zero).
    """
    solar, charge, discharge = max(0.0, solar), max(0.0, charge), max(0.0, discharge)
    imported, exported = max(0.0, imported), max(0.0, exported)
    load = max(0.0, solar + imported + discharge - exported - charge)
    out = {k: 0.0 for k in FLOW_KEYS}

    def take(key: str, have: float, need: float) -> tuple[float, float]:
        amount = min(have, need)
        out[key] += amount
        return have - amount, need - amount

    solar, load = take("solar_load", solar, load)
    discharge, load = take("battery_load", discharge, load)
    imported, load = take("grid_load", imported, load)
    solar, charge = take("solar_battery", solar, charge)
    imported, charge = take("grid_battery", imported, charge)
    solar, exported = take("solar_grid", solar, exported)
    discharge, exported = take("battery_grid", discharge, exported)
    return out


def parts_from_power(values: dict) -> dict[str, float] | None:
    """W per part from the readings (``solar``, ``battery`` + = charging,
    ``import`` / ``export`` >= 0). None without the grid: the house use
    cannot be told then."""
    imported, exported = _num(values.get("import")), _num(values.get("export"))
    if imported is None and exported is None:
        return None
    battery = _num(values.get("battery")) or 0.0
    return {
        "solar": max(0.0, _num(values.get("solar")) or 0.0),
        "charge": max(0.0, battery),
        "discharge": max(0.0, -battery),
        "import": max(0.0, imported or 0.0),
        "export": max(0.0, exported or 0.0),
    }


def _bucket_of(moment: datetime) -> datetime:
    seconds = (moment - _EPOCH).total_seconds()
    return _EPOCH + timedelta(seconds=(seconds // BUCKET_SECONDS) * BUCKET_SECONDS)


@dataclass
class FlowMeter:
    """Sums each part per 5-minute bucket and splits each bucket as it
    closes. ``count`` is told that ``values`` held from ``at`` for
    ``seconds``; ``total`` gives the kWh per path so far (the open bucket
    split as it is)."""

    kwh: dict = field(default_factory=lambda: {k: 0.0 for k in FLOW_KEYS})
    bucket: datetime | None = None
    ws: dict = field(default_factory=lambda: {k: 0.0 for k in PARTS})
    seen: bool = False
    # Energy meters' increases in the open bucket (v0.52.0, kWh per part):
    # a part a meter gave something for counts the meter, not the power.
    meter: dict = field(default_factory=dict)
    # The closed buckets' split per quarter of the hour (v0.102.0): the
    # quarter (0-3) → kWh per path.
    quarter: dict = field(default_factory=dict)

    def count(self, at: datetime, seconds: float, values: dict) -> None:
        if seconds <= 0:
            return
        parts = parts_from_power(values)
        has_grid = parts is not None
        if parts is None:
            # No grid power: the other parts still count, for a grid that
            # only has energy meters (v0.52.0).
            parts = parts_from_power({**values, "import": 0.0, "export": 0.0})
        at = at.astimezone(timezone.utc)
        end = at + timedelta(seconds=seconds)
        while at < end:
            bucket = _bucket_of(at)
            if self.bucket is not None and bucket != self.bucket:
                self._close()
            self.bucket = bucket
            stop = min(end, bucket + timedelta(seconds=BUCKET_SECONDS))
            part = (stop - at).total_seconds()
            for key in PARTS:
                self.ws[key] += parts[key] * part
            if has_grid:
                self.seen = True
            at = stop

    def add_kwh(self, at: datetime, meter_kwh: dict) -> None:
        """Energy meters' increases (kWh per part) at ``at``: they go to
        the bucket ``at`` falls in and win over the power there (v0.52.0)."""
        parts = {k: v for k, v in (meter_kwh or {}).items() if k in PARTS and _num(v) is not None}
        if not parts:
            return
        bucket = _bucket_of(at.astimezone(timezone.utc))
        if self.bucket is not None and bucket != self.bucket:
            if bucket < self.bucket:
                bucket = self.bucket  # late: the open bucket takes it
            else:
                self._close()
        self.bucket = bucket
        for key, kwh in parts.items():
            self.meter[key] = self.meter.get(key, 0.0) + max(0.0, float(kwh))
        if "import" in parts or "export" in parts:
            self.seen = True

    def _close(self) -> None:
        q = self.quarter.setdefault(
            self.bucket.minute // 15 if self.bucket is not None else 0,
            {k: 0.0 for k in FLOW_KEYS},
        )
        for key, ws in self._split_open().items():
            self.kwh[key] += ws
            q[key] += ws
        self.ws = {k: 0.0 for k in PARTS}
        self.meter = {}

    def _split_open(self) -> dict[str, float]:
        w = {k: self.ws[k] for k in PARTS}
        for key, kwh in self.meter.items():
            w[key] = kwh * 3_600_000
        flows = split(w["solar"], w["charge"], w["discharge"], w["import"], w["export"])
        return {k: v / 3_600_000 for k, v in flows.items()}

    def quarters(self) -> list[list[float] | None] | None:
        """kWh per path (``FLOW_KEYS`` order) per quarter of the hour so far
        (v0.102.0), None for a quarter nothing was counted in; None when
        nothing with a grid was counted."""
        if not self.seen:
            return None
        acc = {k: dict(v) for k, v in self.quarter.items()}
        if self.bucket is not None:
            q = acc.setdefault(self.bucket.minute // 15, {k: 0.0 for k in FLOW_KEYS})
            for key, kwh in self._split_open().items():
                q[key] += kwh
        return [
            [round(acc[i][k], 4) for k in FLOW_KEYS] if i in acc else None
            for i in range(4)
        ]

    def total(self) -> dict[str, float] | None:
        """kWh per path so far; None when nothing with a grid was counted."""
        if not self.seen:
            return None
        open_part = self._split_open()
        return {k: self.kwh[k] + open_part[k] for k in FLOW_KEYS}


def hour_flows(record: dict) -> tuple[dict[str, float] | None, str | None]:
    """An hour's flows and how they were split: ``5min`` (its own buckets)
    or ``hour`` (split on the hour's amounts). (None, None) without the
    grid's amounts."""
    own = [_num(record.get(k)) for k in HOUR_FLOW_KEYS]
    if any(v is not None for v in own):
        return {k: v or 0.0 for k, v in zip(FLOW_KEYS, own)}, "5min"
    imported, exported = _num(record.get("import_kwh")), _num(record.get("export_kwh"))
    if imported is None and exported is None:
        return None, None
    battery = _num(record.get("battery_kwh")) or 0.0
    flows = split(
        _num(record.get("solar_kwh")) or 0.0,
        max(0.0, battery), max(0.0, -battery),
        imported or 0.0, exported or 0.0,
    )
    return flows, "hour"


def day_flows(records) -> dict | None:
    """A day's flows from its hours: ``{"flows": {path: kWh}, "data":
    "5min" | "hour" | "mixed"}``; None when no hour has the grid's amounts."""
    total = {k: 0.0 for k in FLOW_KEYS}
    kinds = set()
    for record in records or []:
        if not isinstance(record, dict):
            continue
        flows, kind = hour_flows(record)
        if flows is None:
            continue
        kinds.add(kind)
        for k in FLOW_KEYS:
            total[k] += flows[k]
    if not kinds:
        return None
    return {
        "flows": {k: round(v, 3) for k, v in total.items()},
        "data": kinds.pop() if len(kinds) == 1 else "mixed",
    }


def flow_worth(records) -> dict | None:
    """Solar and battery used at home and sold, with their worth, from the
    hours' flows (v0.52.0): each hour at its own buy price (used at home)
    and sell price (sold). So the "used at home today" figures follow the
    energy meters where they are set, like the energy statistics.

    ``{"solar": {...}, "battery": {...}}`` in ``SolarDay.as_dict``'s shape;
    None when no hour has the grid's amounts."""
    worth = {
        side: {"self_use_kwh": 0.0, "export_kwh": 0.0, "self_use_value": 0.0, "export_value": 0.0}
        for side in ("solar", "battery")
    }
    found = False
    for record in records or []:
        if not isinstance(record, dict):
            continue
        flows, _kind = hour_flows(record)
        if flows is None:
            continue
        found = True
        price = _num(record.get("price"))
        sell = _num(record.get("sell"))
        if sell is None:
            sell = _num(record.get("spot"))
        parts = {
            "solar": (flows["solar_load"] + flows["solar_battery"], flows["solar_grid"]),
            "battery": (flows["battery_load"], flows["battery_grid"]),
        }
        for side, (used, sold) in parts.items():
            w = worth[side]
            w["self_use_kwh"] += used
            w["export_kwh"] += sold
            if price is not None:
                w["self_use_value"] += used * price
            if sell is not None:
                w["export_value"] += sold * sell
    if not found:
        return None
    return {side: {k: round(v, 2) for k, v in w.items()} for side, w in worth.items()}
