"""What PowerPilot saved per month, per device (pure, v0.85.0).

The monthly report puts together, for one calendar month:

- The home battery: the measured saving per hour that the day log already
  keeps (``saving_actual``: the hour with the battery against the same hour
  without it).
- Each EV charger in Control: what its sessions saved against charging at
  once from the plug-in (``ev_saving.py``), booked on the day the session
  ended. Kept in the ``SavingsLedger``.
- Each heat pump in Shadow or Control: Eco's estimate per hour (the house
  use Eco moves, ``heat_pump_eco.eco_load_cut``, at each hour's price),
  booked at the end of each hour. Shadow is what it would have saved and is
  not in the total.
- Solar: what the panels' energy was worth (used at home at the buy price,
  sold at the sell price, ``energy_flow.flow_worth``), shown on its own and
  never counted as PowerPilot's saving.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
import math

from .energy_flow import flow_worth

KIND_EV = "ev"
KIND_HEAT_PUMP = "heat_pump"
KINDS = (KIND_EV, KIND_HEAT_PUMP)
# Days kept in the ledger (a year and a month, for last year's month).
DAYS_KEPT = 400
# Months offered on the page.
MONTHS_SHOWN = 12
# The notice about last month goes out on the 1st from this hour.
NOTICE_HOUR = 8


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return float(value)


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def month_days(key: str) -> list[date]:
    """Every day of a month ``"YYYY-MM"`` (empty for a bad key)."""
    try:
        year, month = (int(p) for p in key.split("-"))
        first = date(year, month, 1)
    except (TypeError, ValueError):
        return []
    days = []
    day = first
    while day.month == first.month:
        days.append(day)
        day += timedelta(days=1)
    return days


def previous_month(day: date) -> str:
    return month_key(day.replace(day=1) - timedelta(days=1))


@dataclass
class SavingsLedger:
    """Savings per day and device: ``{"2026-12-08": {slug: {"kind",
    "saving", "shadow", "kwh"}}}``. ``shadow`` = what it would have saved
    (the device was in Shadow)."""

    days: dict = field(default_factory=dict)
    # The last month the notice went out for ("2026-11").
    reported: str | None = None

    def add(
        self,
        day: date,
        slug: str,
        kind: str,
        saving: float,
        shadow: bool = False,
        kwh: float | None = None,
    ) -> None:
        saving = _number(saving)
        if saving is None or kind not in KINDS:
            return
        entry = self.days.setdefault(day.isoformat(), {}).setdefault(
            slug, {"kind": kind, "saving": 0.0, "shadow": 0.0, "kwh": 0.0}
        )
        entry["kind"] = kind
        key = "shadow" if shadow else "saving"
        entry[key] = round(entry.get(key, 0.0) + saving, 4)
        if kwh is not None and _number(kwh) is not None:
            entry["kwh"] = round(entry.get("kwh", 0.0) + float(kwh), 4)

    def prune(self, today: date, keep: int = DAYS_KEPT) -> None:
        first = (today - timedelta(days=keep)).isoformat()
        self.days = {d: v for d, v in self.days.items() if d >= first}

    def wipe(self, before: date | None = None) -> int:
        """Delete all days, or the days before ``before``; how many went."""
        if before is None:
            count = len(self.days)
            self.days = {}
            return count
        cut = before.isoformat()
        kept = {d: v for d, v in self.days.items() if d >= cut}
        count = len(self.days) - len(kept)
        self.days = kept
        return count

    @property
    def first_day(self) -> str | None:
        return min(self.days) if self.days else None

    def dump(self) -> dict:
        return {"days": self.days, "reported": self.reported}

    def load(self, data) -> None:
        if not isinstance(data, dict):
            return
        self.reported = data.get("reported") if isinstance(data.get("reported"), str) else None
        for day, devices in (data.get("days") or {}).items():
            try:
                date.fromisoformat(day)
            except (TypeError, ValueError):
                continue
            if not isinstance(devices, dict):
                continue
            kept = {}
            for slug, entry in devices.items():
                if not isinstance(entry, dict) or entry.get("kind") not in KINDS:
                    continue
                kept[slug] = {
                    "kind": entry["kind"],
                    "saving": _number(entry.get("saving")) or 0.0,
                    "shadow": _number(entry.get("shadow")) or 0.0,
                    "kwh": _number(entry.get("kwh")) or 0.0,
                }
            if kept:
                self.days[day] = kept


def summarize_days(
    days: list[date],
    day_records: dict[date, list[dict]],
    ledger: SavingsLedger,
    names: dict[str, str] | None = None,
    has_battery: bool = True,
    has_solar: bool = True,
) -> dict:
    """The savings over ``days`` (any span, v0.87.0; the month report and
    the report on demand): battery, devices, solar worth, per day."""
    names = names or {}
    battery = 0.0
    battery_seen = False
    solar_records: list[dict] = []
    per_day = []
    devices: dict[str, dict] = {}
    first_seen: date | None = None
    for day in days:
        records = day_records.get(day) or []
        day_battery = 0.0
        for record in records:
            value = _number(record.get("saving_actual")) if isinstance(record, dict) else None
            if value is not None:
                day_battery += value
                battery_seen = True
        battery += day_battery
        solar_records.extend(r for r in records if isinstance(r, dict))
        day_total = day_battery
        day_devices = {}
        for slug, entry in (ledger.days.get(day.isoformat()) or {}).items():
            device = devices.setdefault(slug, {
                "slug": slug, "name": names.get(slug, slug), "kind": entry["kind"],
                "saving": 0.0, "shadow": 0.0, "kwh": 0.0,
            })
            device["saving"] += entry.get("saving", 0.0)
            device["shadow"] += entry.get("shadow", 0.0)
            device["kwh"] += entry.get("kwh", 0.0)
            day_total += entry.get("saving", 0.0)
            day_devices[slug] = round(entry.get("saving", 0.0), 2)
        seen = bool(records or ledger.days.get(day.isoformat()))
        if seen:
            first_seen = first_seen or day
        per_day.append({
            "date": day.isoformat(), "total": round(day_total, 2), "seen": seen,
            "battery": round(day_battery, 2) if records else None,
            "devices": day_devices, "records": records,
        })
    worth = flow_worth(solar_records) if has_solar else None
    solar_value = None
    if worth is not None:
        s = worth["solar"]
        solar_value = round(s["self_use_value"] + s["export_value"], 2)
    device_list = sorted(
        ({**d, "saving": round(d["saving"], 2), "shadow": round(d["shadow"], 2),
          "kwh": round(d["kwh"], 2)} for d in devices.values()),
        key=lambda d: (KINDS.index(d["kind"]), d["name"]),
    )
    battery_value = round(battery, 2) if has_battery and battery_seen else None
    total = (battery_value or 0.0) + sum(d["saving"] for d in device_list)
    return {
        "total": round(total, 2),
        "battery": battery_value,
        "devices": device_list,
        "solar_value": solar_value,
        "worth": worth,
        "per_day": per_day,
        "since": first_seen.isoformat() if first_seen else None,
    }


def month_summary(
    key: str,
    day_records: dict[date, list[dict]],
    ledger: SavingsLedger,
    names: dict[str, str] | None = None,
    today: date | None = None,
    has_battery: bool = True,
    has_solar: bool = True,
) -> dict:
    """The report for the month ``key``: ``day_records`` = the day log's
    hours per day (any days; the month's are picked). Days after ``today``
    are left out."""
    days = [d for d in month_days(key) if today is None or d <= today]
    got = summarize_days(days, day_records, ledger, names, has_battery, has_solar)
    return {
        "month": key,
        "total": got["total"],
        "battery": got["battery"],
        "devices": got["devices"],
        "solar_value": got["solar_value"],
        # Per day (v0.89.0: with its parts and whether anything was counted,
        # for the bars' readout).
        "days": [_day_entry(d, has_battery) for d in got["per_day"]],
        "since": got["since"],
        "ledger_since": ledger.first_day,
        # The whole month is over.
        "complete": bool(month_days(key)) and today is not None and month_days(key)[-1] < today,
    }


def _day_entry(day: dict, has_battery: bool) -> dict:
    """One day of the month report: its total, the battery's part (None
    without a battery or an hour logged) and each device's saving."""
    return {
        "date": day["date"], "total": day["total"], "seen": day["seen"],
        "battery": day["battery"] if has_battery else None,
        "devices": dict(day["devices"]),
    }


def months_offered(today: date, first_day: str | None) -> list[str]:
    """The months to pick on the page, newest first, back to the first day
    with data (at most ``MONTHS_SHOWN``)."""
    out = []
    day = today.replace(day=1)
    first = first_day[:7] if first_day else month_key(today)
    for _ in range(MONTHS_SHOWN):
        key = month_key(day)
        if key < first:
            break
        out.append(key)
        day = (day - timedelta(days=1)).replace(day=1)
    return out


def notice_due(now_day: date, now_hour: int, reported: str | None) -> str | None:
    """The month to report now: last month, on the 1st from
    ``NOTICE_HOUR`` (or later that day after a restart), once."""
    if now_day.day != 1 or now_hour < NOTICE_HOUR:
        return None
    month = previous_month(now_day)
    return None if reported == month else month
