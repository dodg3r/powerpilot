"""Plan against outcome per day (pure, no Home Assistant).

For every finished hour two amounts are kept:

- planned: what the plan counted on saving that hour (from the plan made
  for the hour), None when no plan was made (read mode, no prices, ...).
- actual: what the battery really saved, from the meters: the grid cost the
  house would have had without the battery minus the real grid cost. Export
  earns the hour's sell price (v0.40.0; not valued before), the same way the
  planner sees it.

The hours are summed per calendar day and the last days are kept.

Energy left in the battery (v0.49.0): an hour that charges from the grid for
tomorrow costs today and saves tomorrow, so a day that ends fuller than it
began looked dear (and one that ends emptier cheap). Each day therefore also
sums how much energy the battery gained or lost in its hours, measured
(``stored_kwh``) and planned (``stored_kwh_plan``, from the plan each hour
began with), and values it at what the day's charging cost per kWh
(``carry_price``: the grid part at the buy price, the solar part at the sell
price it gave up; the day's average price when it did not charge). That
value is ``stored_value`` / ``stored_value_plan``; ``planned`` and ``actual``
stay the bare hour sums and the page adds the two.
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
    *,
    stored_kwh: float | None = None,
    stored_kwh_plan: float | None = None,
    charge_kwh: float = 0.0,
    charge_cost: float = 0.0,
    price: float | None = None,
) -> list[dict]:
    """Add one finished hour to its day (``day`` is an ISO date).

    ``stored_kwh``: the energy the battery gained (+) or lost (-) in the
    hour, ``stored_kwh_plan`` what the plan for the hour counted on;
    ``charge_kwh`` / ``charge_cost`` what charging the battery cost in the
    hour, ``price`` the hour's buy price (v0.49.0).
    """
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
    _add_carry(entry, stored_kwh, stored_kwh_plan, charge_kwh, charge_cost, price)
    days.sort(key=lambda d: d["date"])
    return days[-keep:]


def correct_actual(
    days: list[dict], day: str, old: float | None, new: float | None
) -> list[dict]:
    """An hour's measured saving corrected afterwards (v0.53.0: from the
    long-term statistics): the day's ``actual`` moves by ``new - old``.
    Nothing changes when the day is not kept or ``new`` is unknown."""
    if new is None:
        return days
    days = [dict(d) for d in days if isinstance(d, dict) and isinstance(d.get("date"), str)]
    entry = next((d for d in days if d["date"] == day), None)
    if entry is None:
        return days
    entry["actual"] = round((_number_or_none(entry.get("actual")) or 0.0) + new - (old or 0.0), 3)
    return days


_CARRY_KEYS = (
    "stored_kwh", "stored_kwh_plan", "charge_kwh", "charge_cost", "price_sum", "price_hours",
)
# Below this much charging in a day its cost per kWh says little: the
# day's average price is used.
_MIN_CHARGE_KWH = 0.5


def _add_carry(
    entry: dict,
    stored_kwh: float | None,
    stored_kwh_plan: float | None,
    charge_kwh: float,
    charge_cost: float,
    price: float | None,
) -> None:
    """Sum the hour's battery energy into its day and value it (v0.49.0)."""
    if stored_kwh is None:
        return
    if stored_kwh_plan is None:
        # No plan for the hour: the plan side follows what happened, so the
        # hour changes neither side's difference.
        stored_kwh_plan = stored_kwh
    add = {
        "stored_kwh": stored_kwh,
        "stored_kwh_plan": stored_kwh_plan,
        "charge_kwh": max(0.0, charge_kwh or 0.0),
        "charge_cost": max(0.0, charge_cost or 0.0) if (charge_kwh or 0.0) > 0 else 0.0,
        "price_sum": price if price is not None else 0.0,
        "price_hours": 1 if price is not None else 0,
    }
    for key, value in add.items():
        entry[key] = round((_number_or_none(entry.get(key)) or 0.0) + value, 4)
    price_now = carry_price(entry)
    entry["carry_price"] = None if price_now is None else round(price_now, 4)
    for key, side in (("stored_value", "stored_kwh"), ("stored_value_plan", "stored_kwh_plan")):
        entry[key] = None if price_now is None else round(entry[side] * price_now, 3)


def carry_price(entry: dict) -> float | None:
    """What a kWh in the battery counts as worth for a day (v0.49.0)."""
    charged = _number_or_none(entry.get("charge_kwh")) or 0.0
    if charged >= _MIN_CHARGE_KWH:
        return (_number_or_none(entry.get("charge_cost")) or 0.0) / charged
    hours = _number_or_none(entry.get("price_hours")) or 0.0
    if hours > 0:
        return (_number_or_none(entry.get("price_sum")) or 0.0) / hours
    return None


def charge_split(
    battery_kwh: float | None,
    grid_kwh: float | None,
    price: float | None,
    sell: float | None,
) -> tuple[float, float]:
    """What charging the battery took in an hour and what it cost (v0.49.0).

    ``battery_kwh`` + = charging, ``grid_kwh`` + = import. The grid's import
    (at most the charging) is bought at ``price``; the rest came from solar
    and costs the sale it gave up (``sell``).
    """
    if battery_kwh is None or battery_kwh <= 0 or price is None:
        return 0.0, 0.0
    from_grid = min(battery_kwh, max(0.0, grid_kwh or 0.0))
    from_solar = battery_kwh - from_grid
    return battery_kwh, from_grid * price + from_solar * (sell or 0.0)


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
                **{
                    key: _number_or_none(d.get(key))
                    for key in (*_CARRY_KEYS, "carry_price", "stored_value", "stored_value_plan")
                    if _number_or_none(d.get(key)) is not None
                },
            }
        )
    days.sort(key=lambda d: d["date"])
    return days[-keep:]


def _number_or_none(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)
