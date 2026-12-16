"""Delete PowerPilot's own history (pure, v0.68.0).

In the first weeks the plans and what was worked out from them (plan
against outcome, the saving, the battery's cost per kWh, the house-use
profile) can carry old mistakes. The Settings tab lets an administrator
delete them, all of it or only before a date, after a warning.

What can be deleted (``CATEGORIES``):

- ``plan``: plan against outcome and the saving per day, the planner's hour
  history and each logged hour's plan (decision, its basis and the saving).
  The measured hour itself stays.
- ``measured``: the logged hours themselves (bought, sold, flows, cycles).
  A past day is then built from Home Assistant's long-term statistics, which
  are right, so it shows the outcome without a plan; the last 24 hours are
  refilled from the energy meters' statistics where they exist.
- ``battery_cost``: the running average cost of the energy in the battery.
- ``load_profile``: the house use learnt per clock hour.
- ``notices``: the latest notices.

Settings, devices and Home Assistant's own statistics are never touched.
The cost and the profile have no date: they go as a whole.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Callable, Iterable

from .day_history import PLAN_BASIS_KEYS
from .day_outcome import clean_devices, without_plan

CATEGORIES = ("plan", "measured", "battery_cost", "load_profile", "notices")
# Categories a date applies to; the others go as a whole.
DATED = ("plan", "measured", "notices")
# What a logged hour keeps of the battery plan (``day_history.add_plan``).
PLAN_HOUR_KEYS = (
    "planned", "planned_reason", "saving_planned", "saving_actual", *PLAN_BASIS_KEYS,
)


def clean_request(categories, before) -> tuple[set[str], date | None]:
    """The asked categories (unknown ones left out) and the date, None for
    everything. Raises ValueError on a date that is not YYYY-MM-DD."""
    if isinstance(categories, str):
        categories = [categories]
    picked = {c for c in (categories or []) if c in CATEGORIES}
    day = None
    if before not in (None, ""):
        day = date.fromisoformat(str(before))
    return picked, day


def _before(day: str | None, cut: date | None) -> bool:
    """Is the ISO day before the cut (always, without a cut)?"""
    if cut is None:
        return True
    try:
        return date.fromisoformat(str(day)[:10]) < cut
    except ValueError:
        return False


def wipe_day_log(
    days: dict, cut: date | None, *, measured: bool, plan: bool
) -> tuple[dict, int]:
    """The day log (``{day: {start: hour}}``) without the hours before
    ``cut`` (``measured``) or without their plan (``plan``). Returns the new
    log and how many hours changed."""
    out: dict = {}
    changed = 0
    for day, hours in days.items():
        if not _before(day, cut) or not isinstance(hours, dict):
            out[day] = hours
            continue
        if measured:
            changed += len(hours)
            continue
        if not plan:
            out[day] = hours
            continue
        kept = {}
        for start, record in hours.items():
            devices = clean_devices(record.get("devices")) if isinstance(record, dict) else None
            device_plan = any(
                e["plan_kwh"] is not None or e["plan_eco"] is not None for e in (devices or {}).values()
            )
            if isinstance(record, dict) and (device_plan or any(
                record.get(k) is not None for k in PLAN_HOUR_KEYS
            )):
                record = {**record, **{k: None for k in PLAN_HOUR_KEYS}}
                if devices:
                    # The chargers' and heat pumps' plan too (v0.92.0).
                    record["devices"] = without_plan(devices)
                changed += 1
            kept[start] = record
        out[day] = kept
    return out, changed


def wipe_days(days: list[dict], cut: date | None) -> tuple[list[dict], int]:
    """Plan against outcome per day (``savings``) without the days before
    ``cut``. Returns the kept days and how many went."""
    kept = [d for d in days if not (isinstance(d, dict) and _before(d.get("date"), cut))]
    return kept, len(days) - len(kept)


def _local_day(value, local: Callable[[datetime], datetime]) -> str | None:
    try:
        when = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if when.tzinfo is not None:
        when = local(when)
    return when.date().isoformat()


def wipe_timed(
    rows: list[dict],
    cut: date | None,
    key: str,
    local: Callable[[datetime], datetime] = lambda d: d,
) -> tuple[list[dict], int]:
    """Rows with a time under ``key`` (the planner's hour history: ``start``,
    notices: ``time``) without those of a local day before ``cut``; all of
    them without a cut. A row whose time can not be read stays with a cut."""
    if cut is None:
        return [], len(rows)
    kept = []
    for row in rows:
        day = _local_day(row.get(key), local) if isinstance(row, dict) else None
        if day is None or not _before(day, cut):
            kept.append(row)
    return kept, len(rows) - len(kept)
