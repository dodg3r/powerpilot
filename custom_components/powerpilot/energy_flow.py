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


def _num(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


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

    def count(self, at: datetime, seconds: float, values: dict) -> None:
        parts = parts_from_power(values)
        if parts is None or seconds <= 0:
            return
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
            self.seen = True
            at = stop

    def _close(self) -> None:
        for key, ws in self._split_open().items():
            self.kwh[key] += ws
        self.ws = {k: 0.0 for k in PARTS}

    def _split_open(self) -> dict[str, float]:
        w = self.ws
        flows = split(w["solar"], w["charge"], w["discharge"], w["import"], w["export"])
        return {k: v / 3_600_000 for k, v in flows.items()}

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
