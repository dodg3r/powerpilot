"""Plan against outcome per day (pure, no Home Assistant).

For every finished hour two amounts are kept:

- planned: what the plan counted on saving that hour (from the plan made
  for the hour), None when no plan was made (read mode, no prices, ...).
- actual: what the battery really saved, from the meters: the grid cost the
  house would have had without the battery minus the real grid cost. Export
  earns the hour's sell price (v0.40.0; not valued before), the same way the
  planner sees it.

The hours are summed per calendar day and the last days are kept.
"""
from __future__ import annotations

DAYS_KEPT = 30


def actual_saving(
    price: float | None,
    grid_kwh: float | None,
    battery_kwh: float | None,
    sell: float | None = None,
) -> float | None:
    """What the battery saved in an hour.

    ``grid_kwh``: net grid energy, + = import. ``battery_kwh``: + = charging.
    Without the battery the grid would have seen ``grid - battery``. Bought
    energy costs ``price``, sold energy earns ``sell`` (v0.40.0, None = 0).
    """
    if price is None or grid_kwh is None or battery_kwh is None:
        return None
    earn = sell or 0.0

    def cost(net: float) -> float:
        return price * max(0.0, net) - earn * max(0.0, -net)

    return cost(grid_kwh - battery_kwh) - cost(grid_kwh)


def planned_saving(
    price: float,
    load_kwh: float,
    solar_kwh: float,
    grid_kwh: float,
    sell: float = 0.0,
    export_without_kwh: float = 0.0,
    export_kwh: float = 0.0,
) -> float:
    """What the plan counts on saving in an hour (grid it avoids buying,
    less the sales it gives up by storing solar, v0.40.0)."""
    need = max(0.0, load_kwh - solar_kwh)
    return price * (need - grid_kwh) - sell * (export_without_kwh - export_kwh)


def add_hour(
    days: list[dict],
    day: str,
    planned: float | None,
    actual: float | None,
    keep: int = DAYS_KEPT,
) -> list[dict]:
    """Add one finished hour to its day (``day`` is an ISO date)."""
    days = [dict(d) for d in days if isinstance(d, dict) and isinstance(d.get("date"), str)]
    entry = next((d for d in days if d["date"] == day), None)
    if entry is None:
        entry = {"date": day, "planned": None, "actual": None, "hours": 0}
        days.append(entry)
    if planned is not None:
        entry["planned"] = round((entry.get("planned") or 0.0) + planned, 3)
    if actual is not None:
        entry["actual"] = round((entry.get("actual") or 0.0) + actual, 3)
    entry["hours"] = int(entry.get("hours") or 0) + 1
    days.sort(key=lambda d: d["date"])
    return days[-keep:]


def clean_days(value, keep: int = DAYS_KEPT) -> list[dict]:
    """Days kept by the sensor over a restart, with bad entries left out."""
    if not isinstance(value, list):
        return []
    days = []
    for d in value:
        if not isinstance(d, dict) or not isinstance(d.get("date"), str):
            continue
        days.append(
            {
                "date": d["date"],
                "planned": _number_or_none(d.get("planned")),
                "actual": _number_or_none(d.get("actual")),
                "hours": int(d["hours"]) if _number_or_none(d.get("hours")) is not None else 0,
            }
        )
    days.sort(key=lambda d: d["date"])
    return days[-keep:]


def _number_or_none(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)
