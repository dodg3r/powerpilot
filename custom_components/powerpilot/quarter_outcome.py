"""What the battery really did per quarter of an hour (pure, v0.71.0).

Before v0.71.0 an hour's outcome was one word from the battery's average
(net) power over the whole hour. A battery that charged for ten minutes and
covered the house for the other fifty came out as "Cover the house": the
charge vanished from the price chart, the hour's saving used the hour's net
energy at one price and the battery's cost per kWh never saw the purchase.

``QuarterMeter`` sums the battery's charging and discharging (each on its
own), the grid's import and export and the solar per quarter while the
hour runs, from the power readings and, where set, the energy meters (a
part with a meter counts the meter, as in ``energy_meters.choose``). From
that:

- ``quarter_actions``: one outcome word per quarter (``planner.classify_actual``
  on the quarter's mean power);
- ``also_moved``: the battery also moved the other way inside the hour
  (charged in a discharging hour, or the reverse), how much and in which
  quarters, for the page;
- ``quarter_saving``: the hour's saving summed quarter by quarter, each at
  its own price;
- ``quarter_charge``: what charging took in the hour and what it cost,
  quarter by quarter (gross charging, not the hour's net).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .planner import (
    ACTION_CHARGE,
    ACTION_DISCHARGE,
    ACTION_SELL,
    ACTION_SOLAR,
    classify_actual,
)
from .savings import actual_saving

QUARTERS = 4
QUARTER_SECONDS = 900.0
PARTS = ("solar", "charge", "discharge", "import", "export")
# A quarter measured shorter than this has no outcome of its own.
MIN_QUARTER_SECONDS = 300.0
# The quarter-by-quarter sums replace the hour's net only when every quarter
# was measured at least this long (a restart in the hour measured part of it).
FULL_QUARTER_SECONDS = 600.0
# Moving the other way counts from this much in the hour (kWh).
ALSO_KWH = 0.1

_UP = (ACTION_CHARGE, ACTION_SOLAR)
_DOWN = (ACTION_DISCHARGE, ACTION_SELL)


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


@dataclass
class QuarterMeter:
    """One hour's four quarters as they are measured."""

    start: datetime
    seconds: list = field(default_factory=lambda: [0.0] * QUARTERS)
    # W·s per part and quarter from the power readings.
    ws: list = field(default_factory=lambda: [{} for _ in range(QUARTERS)])
    # Energy meters' increases (kWh) per part and quarter.
    meter: list = field(default_factory=lambda: [{} for _ in range(QUARTERS)])
    # The battery level at the last reading in each quarter.
    soc: list = field(default_factory=lambda: [None] * QUARTERS)

    def _index(self, at: datetime) -> int:
        k = int((at - self.start).total_seconds() // QUARTER_SECONDS)
        return max(0, min(QUARTERS - 1, k))

    def add_power(
        self, end: datetime, seconds: float, parts: dict, soc: float | None = None
    ) -> None:
        """``parts`` (W per part, None = not measured) held for ``seconds``
        up to ``end``; the time is split over the quarters it spans (time
        before the hour goes to the first quarter, after it to the last)."""
        if seconds <= 0:
            return
        at = end - timedelta(seconds=seconds)
        while at < end:
            k = self._index(at)
            stop = end if k == QUARTERS - 1 else min(
                end, self.start + timedelta(seconds=QUARTER_SECONDS * (k + 1))
            )
            if stop <= at:  # before the hour: the first quarter takes it
                stop = min(end, self.start + timedelta(seconds=QUARTER_SECONDS))
            part = (stop - at).total_seconds()
            self.seconds[k] += part
            for name, w in (parts or {}).items():
                w = _number(w)
                if name in PARTS and w is not None:
                    self.ws[k][name] = self.ws[k].get(name, 0.0) + max(0.0, w) * part
            at = stop
        if soc is not None:
            self.soc[self._index(end - timedelta(microseconds=1))] = float(soc)

    def add_kwh(self, at: datetime, meter_kwh: dict | None) -> None:
        """Energy meters' increases (kWh per part) read at ``at``."""
        k = self._index(at - timedelta(microseconds=1))
        for name, kwh in (meter_kwh or {}).items():
            kwh = _number(kwh)
            if name in PARTS and kwh is not None:
                self.meter[k][name] = self.meter[k].get(name, 0.0) + max(0.0, kwh)

    def kwh(self) -> list[dict | None]:
        """kWh per part and quarter, the meter's for a part any quarter has
        a meter reading for, else the power's; None for a quarter measured
        shorter than ``MIN_QUARTER_SECONDS``. Each quarter also has
        ``seconds``."""
        metered = {name for q in self.meter for name in q}
        out: list[dict | None] = []
        for k in range(QUARTERS):
            if self.seconds[k] < MIN_QUARTER_SECONDS:
                out.append(None)
                continue
            q: dict = {"seconds": self.seconds[k]}
            for name in PARTS:
                if name in metered:
                    q[name] = self.meter[k].get(name, 0.0)
                elif name in self.ws[k]:
                    q[name] = self.ws[k][name] / 3_600_000
                else:
                    q[name] = None
            out.append(q)
        return out

    def full(self) -> bool:
        return all(s >= FULL_QUARTER_SECONDS for s in self.seconds)


def _net(q: dict, plus: str, minus: str) -> float | None:
    a, b = q.get(plus), q.get(minus)
    if a is None and b is None:
        return None
    return (a or 0.0) - (b or 0.0)


def quarter_actions(quarters: list[dict | None]) -> list[str | None]:
    """The outcome word per quarter, from its mean battery and grid power."""
    out = []
    for q in quarters:
        if q is None or not q.get("seconds"):
            out.append(None)
            continue
        scale = 3_600_000 / q["seconds"]
        battery = _net(q, "charge", "discharge")
        grid = _net(q, "import", "export")
        out.append(classify_actual(
            None if battery is None else battery * scale,
            None if grid is None else grid * scale,
        ))
    return out


def totals(quarters: list[dict | None]) -> tuple[float | None, float | None]:
    """(charged, discharged) kWh in the hour, gross."""
    known = [q for q in quarters if q is not None]
    if not known or all(q.get("charge") is None and q.get("discharge") is None for q in known):
        return None, None
    return (
        round(sum(q.get("charge") or 0.0 for q in known), 3),
        round(sum(q.get("discharge") or 0.0 for q in known), 3),
    )


def also_moved(
    actual: str | None, actions: list[str | None], quarters: list[dict | None]
) -> dict | None:
    """The battery also moved the other way inside the hour: ``{"action":
    "charge" / "discharge", "kwh": ..., "quarters": [k, ...]}``, None when
    not (or less than ``ALSO_KWH``)."""
    if actual is None:
        return None
    if actual in _UP:
        other, part, kinds = ACTION_DISCHARGE, "discharge", _DOWN
    else:
        other, part, kinds = ACTION_CHARGE, "charge", _UP
    picked = [k for k, a in enumerate(actions) if a in kinds]
    if not picked:
        return None
    kwh = sum((quarters[k] or {}).get(part) or 0.0 for k in picked)
    if kwh < ALSO_KWH:
        return None
    if other == ACTION_CHARGE and all(actions[k] == ACTION_SOLAR for k in picked):
        other = ACTION_SOLAR
    return {"action": other, "kwh": round(kwh, 2), "quarters": picked}


def _scaled(q: dict) -> dict:
    """A quarter's kWh as for a whole quarter (a reading gap or a restart
    measured part of it; the hour's own averages are scaled the same way)."""
    factor = QUARTER_SECONDS / q["seconds"] if q.get("seconds") else 1.0
    return {k: (v * factor if k in PARTS and v is not None else v) for k, v in q.items()}


def quarter_saving(
    quarters: list[dict | None], prices: list[tuple[float | None, float | None]]
) -> float | None:
    """The hour's saving summed per quarter, each at its own (buy, sell)
    price; None when a quarter or its price is missing."""
    total = 0.0
    for q, (buy, sell) in zip(quarters, prices):
        if q is None or buy is None:
            return None
        q = _scaled(q)
        grid = _net(q, "import", "export")
        battery = _net(q, "charge", "discharge")
        saved = actual_saving(buy, grid, battery, sell)
        if saved is None:
            return None
        total += saved
    return total


def quarter_charge(
    quarters: list[dict | None], prices: list[tuple[float | None, float | None]]
) -> tuple[float, float] | None:
    """(kWh charged, what it cost) in the hour, quarter by quarter: the
    grid's import up to the charging is bought at the quarter's price, the
    rest came from solar and costs the sale it gave up. None when a quarter
    or its price is missing."""
    kwh = cost = 0.0
    for q, (buy, sell) in zip(quarters, prices):
        if q is None or buy is None:
            return None
        q = _scaled(q)
        charge = q.get("charge") or 0.0
        if charge <= 0:
            continue
        grid = _net(q, "import", "export") or 0.0
        from_grid = min(charge, max(0.0, grid))
        kwh += charge
        cost += from_grid * buy + (charge - from_grid) * (sell or 0.0)
    return kwh, cost


def learning_parts(
    quarters: list[dict | None], prices: list[tuple[float | None, float | None]]
) -> tuple | None:
    """Per quarter (house kWh, solar kWh, grid kWh net + bought, buy price,
    sell price) for learning from the inverter's AI; None when a quarter,
    its grid or its price is missing."""
    out = []
    for q, (buy, sell) in zip(quarters, prices):
        if q is None or buy is None:
            return None
        q = _scaled(q)
        grid = _net(q, "import", "export")
        if grid is None:
            return None
        battery = _net(q, "charge", "discharge") or 0.0
        solar = q.get("solar") or 0.0
        house = max(0.0, solar + grid - battery)
        out.append((house, solar, grid, float(buy), float(sell or 0.0)))
    return tuple(out)


def history_fields(
    actual: str | None, quarters: list[dict | None], socs: list | None = None
) -> dict:
    """The keys a finished hour's history entry gets: ``actual_q`` (the
    word per quarter), ``charged_kwh`` / ``discharged_kwh`` (gross),
    ``also`` and ``soc_q`` (the level at the end of each quarter)."""
    actions = quarter_actions(quarters)
    charged, discharged = totals(quarters)
    out = {
        "actual_q": actions if any(a is not None for a in actions) else None,
        "charged_kwh": charged,
        "discharged_kwh": discharged,
        "also": also_moved(actual, actions, quarters),
    }
    if socs is not None:
        out["soc_q"] = [None if s is None else round(float(s), 1) for s in socs]
    return out
