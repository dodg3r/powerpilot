"""Plan against outcome for the whole house per day (v0.92.0), pure.

The home battery has had plan against outcome per hour since v0.45.0. This
adds the rest of the house, so a day's result can be told apart from its
causes:

- ``DeviceHours`` measures each EV charger and heat pump in the hour in
  progress: its energy (the power, W, over the time) and what was planned
  for it when the hour began (a charger's planned kWh, from the plan made
  when the car was plugged in, ``ev_basis.PlanBasis``; a heat pump's Eco),
  and whether a heat pump in Control really was in Eco. A finished hour is
  kept in the day log under ``devices``: ``{slug: {"kind", "kwh",
  "plan_kwh", "plan_eco", "eco"}}``, with ``"off": True`` (v0.118.0) when
  Control had turned the heat pump off for some of it and, with
  ``"plan_unknown": True`` (v0.125.0), charging planned for a car whose
  level, and so need, was not known (``plan_kwh`` is then None).
- ``summarize`` reads a day's finished hours: the battery's planned
  against measured saving, the solar and house use the battery plan
  counted on against what came (the hour-start basis, v0.64.0), each
  charger's planned kWh and cost against what it charged, each heat pump's
  Eco hours planned against held, and ``reasons``: why the day differed
  from the plan, the largest effect in money first.

``money`` is the effect on the day's result: positive is better than the
plan, negative worse. Energy a car did not take is no money gained
(v0.125.0): a charger's money is only the price difference on what it did
charge of the plan (``ev_moved``). A deviation counts from ``MIN_KWH`` (or ``MIN_MONEY``).
"""
from __future__ import annotations

from datetime import datetime
from .values import number as _number

KIND_EV = "ev_charger"
KIND_HEAT_PUMP = "heat_pump"
KINDS = (KIND_EV, KIND_HEAT_PUMP)
# The longest gap between two readings that counts (a restart is no energy).
MAX_STEP_SECONDS = 300
MIN_KWH = 0.5
MIN_MONEY = 0.5
# An Eco hour counts as held when Eco was on for at least half of it.
ECO_HELD = 0.5



class DeviceHours:
    """The chargers' and heat pumps' hour in progress."""

    def __init__(self) -> None:
        self.start: datetime | None = None
        self._last: datetime | None = None
        self._devices: dict[str, dict] = {}

    def add(self, now: datetime, hour: datetime, readings: dict[str, dict]) -> tuple[datetime, dict] | None:
        """One refresh. ``readings``: ``{slug: {"kind", "power_w",
        "plan_kwh", "plan_unknown", "plan_eco", "eco"}}``. Answers ``(start, devices)`` of
        the hour that just finished, else None."""
        finished = None
        if self.start is not None and hour != self.start:
            # The time up to the hour's end belongs to the hour that ended.
            if self._last is not None and hour > self._last:
                self._count(readings, self._seconds(self._last, hour), new=False)
            finished = (self.start, self.finish())
            self._last = hour if self._last is not None and hour > self._last else None
        if self.start != hour:
            self.start = hour
            self._devices = {}
        seconds = 0.0 if self._last is None else self._seconds(self._last, now)
        self._last = now
        self._count(readings, seconds, new=True)
        return finished

    @staticmethod
    def _seconds(since: datetime, until: datetime) -> float:
        return max(0.0, min((until - since).total_seconds(), MAX_STEP_SECONDS))

    def _count(self, readings: dict[str, dict], seconds: float, new: bool) -> None:
        for slug, reading in readings.items():
            kind = reading.get("kind")
            if kind not in KINDS:
                continue
            entry = self._devices.get(slug)
            if entry is None:
                if not new:
                    continue
                # What was planned when the hour began (or when first seen).
                entry = self._devices[slug] = {
                    "kind": kind, "kwh": 0.0, "measured": False,
                    "plan_kwh": _number(reading.get("plan_kwh")),
                    "plan_eco": reading.get("plan_eco") if isinstance(reading.get("plan_eco"), bool) else None,
                    "eco_s": 0.0, "seen_s": 0.0,
                }
            elif new and kind == KIND_EV:
                _raise_plan(entry, reading)
            if new and reading.get("plan_unknown") is True and not entry["plan_kwh"]:
                entry["plan_unknown"], entry["plan_kwh"] = True, None
            power = _number(reading.get("power_w"))
            if power is not None:
                entry["kwh"] += max(0.0, power) * seconds / 3_600_000
                entry["measured"] = True
            eco = reading.get("eco")
            if isinstance(eco, bool):
                entry["seen_s"] += seconds
                if eco:
                    entry["eco_s"] += seconds
            if reading.get("off") is True:
                entry["off"] = True

    def finish(self) -> dict:
        out = {}
        for slug, entry in self._devices.items():
            out[slug] = {
                "kind": entry["kind"],
                "kwh": round(entry["kwh"], 3) if entry["measured"] else None,
                "plan_kwh": None if entry["plan_kwh"] is None else round(entry["plan_kwh"], 3),
                "plan_eco": entry["plan_eco"],
                "eco": round(entry["eco_s"] / entry["seen_s"], 2) if entry["seen_s"] > 0 else None,
                **_flags(entry),
            }
        return out


def _flags(entry: dict) -> dict:
    """The marks an hour only carries when they are set."""
    return {k: True for k in ("off", "plan_unknown") if entry.get(k) is True}


def _raise_plan(entry: dict, later: dict) -> None:
    """A car plugged in during the hour: its plan for the hour counts, also
    when nothing was planned as the hour began."""
    planned = _number(later.get("plan_kwh"))
    if planned is not None and planned > 0 and planned > (entry.get("plan_kwh") or 0.0):
        entry["plan_kwh"] = planned
        entry.pop("plan_unknown", None)


def clean_devices(value) -> dict | None:
    """The day log's ``devices`` as kept, else None."""
    if not isinstance(value, dict):
        return None
    out = {}
    for slug, entry in value.items():
        if not isinstance(slug, str) or not isinstance(entry, dict) or entry.get("kind") not in KINDS:
            continue
        plan_eco = entry.get("plan_eco")
        out[slug] = {
            "kind": entry["kind"],
            "kwh": _number(entry.get("kwh")),
            "plan_kwh": _number(entry.get("plan_kwh")),
            "plan_eco": plan_eco if isinstance(plan_eco, bool) else None,
            "eco": _number(entry.get("eco")),
            **_flags(entry),
        }
    return out or None


def merge_devices(old, new) -> dict | None:
    """The same hour in two parts (a restart in the middle): the energy
    added up, the plan from the first part (a charger's from the later one
    when that is the larger: plugged in after the restart), Eco from the
    later one."""
    old, new = clean_devices(old) or {}, clean_devices(new) or {}
    out = dict(old)
    for slug, entry in new.items():
        before = old.get(slug)
        if before is None:
            out[slug] = entry
            continue
        kwh = None if before["kwh"] is None and entry["kwh"] is None else (before["kwh"] or 0.0) + (entry["kwh"] or 0.0)
        out[slug] = {
            **entry,
            "kwh": None if kwh is None else round(kwh, 3),
            "plan_kwh": before["plan_kwh"] if before["plan_kwh"] is not None else entry["plan_kwh"],
            "plan_eco": before["plan_eco"] if before["plan_eco"] is not None else entry["plan_eco"],
            "eco": entry["eco"] if entry["eco"] is not None else before["eco"],
            **_flags({**_flags(before), **_flags(entry)}),
        }
        if entry["kind"] == KIND_EV:
            if out[slug].get("plan_unknown") and not before["plan_kwh"]:
                out[slug]["plan_kwh"] = None
            else:
                out[slug].pop("plan_unknown", None)
            _raise_plan(out[slug], entry)
    return out or None


def without_plan(value) -> dict | None:
    """The day log's ``devices`` without what was planned (Delete history,
    the plan category)."""
    devices = clean_devices(value)
    if not devices:
        return None
    return {
        slug: {**{k: v for k, v in entry.items() if k != "plan_unknown"}, "plan_kwh": None, "plan_eco": None}
        for slug, entry in devices.items()
    }


def _add(total: dict, key: str, value: float | None) -> None:
    if value is not None:
        total[key] = total.get(key, 0.0) + value


def summarize(hours: dict[datetime, dict], names: dict[str, str] | None = None) -> dict:
    """The day's plan against outcome from its finished hours."""
    names = names or {}
    battery: dict = {}
    solar: dict = {}
    house: dict = {}
    devices: dict[str, dict] = {}
    for start in sorted(hours):
        record = hours[start] or {}
        price = _number(record.get("price"))
        planned, actual = _number(record.get("saving_planned")), _number(record.get("saving_actual"))
        if planned is not None and actual is not None:
            _add(battery, "planned", planned)
            _add(battery, "actual", actual)
            battery["hours"] = battery.get("hours", 0) + 1
        hour_devices = clean_devices(record.get("devices")) or {}
        # The battery plan's house use leaves out chargers with a plan.
        planned_ev = sum(
            d["kwh"] or 0.0 for d in hour_devices.values()
            if d["kind"] == KIND_EV and (d["plan_kwh"] is not None or d.get("plan_unknown"))
        )
        plan_solar, got_solar = _number(record.get("plan_solar_kwh")), _number(record.get("solar_kwh"))
        if plan_solar is not None and got_solar is not None:
            _add(solar, "planned", plan_solar)
            _add(solar, "actual", got_solar)
            # Less solar is bought at the hour's price (or not sold).
            _add(solar, "money", (got_solar - plan_solar) * (price or 0.0))
        plan_load, got_house = _number(record.get("plan_load_kwh")), _number(record.get("house_kwh"))
        if plan_load is not None and got_house is not None:
            used = max(0.0, got_house - planned_ev)
            _add(house, "planned", plan_load)
            _add(house, "actual", used)
            _add(house, "money", (plan_load - used) * (price or 0.0))
        for slug, entry in hour_devices.items():
            device = devices.setdefault(slug, {
                "slug": slug, "name": names.get(slug, slug), "kind": entry["kind"],
                "kwh": 0.0, "cost": 0.0, "planned_kwh": None, "planned_cost": None, "plan_unknown": False,
                "eco_planned": 0, "eco_held": 0, "eco_missed": 0, "eco_extra": 0, "eco_known": False,
            })
            kwh = entry["kwh"]
            if kwh is not None:
                device["kwh"] += kwh
                device["cost"] += kwh * (price or 0.0)
            if entry["plan_kwh"] is not None:
                device["planned_kwh"] = (device["planned_kwh"] or 0.0) + entry["plan_kwh"]
                device["planned_cost"] = (device["planned_cost"] or 0.0) + entry["plan_kwh"] * (price or 0.0)
            if entry.get("plan_unknown"):
                device["plan_unknown"] = True
            if entry["kind"] == KIND_HEAT_PUMP:
                eco = entry["eco"]
                if entry["plan_eco"]:
                    device["eco_planned"] += 1
                if eco is not None:
                    device["eco_known"] = True
                    held = eco >= ECO_HELD
                    if held:
                        device["eco_held"] += 1
                    if entry["plan_eco"] and not held:
                        device["eco_missed"] += 1
                    if held and entry["plan_eco"] is False:
                        device["eco_extra"] += 1
    reasons: list[dict] = []
    if solar:
        diff = solar["actual"] - solar["planned"]
        if abs(diff) >= MIN_KWH:
            reasons.append({
                "code": "solar_more" if diff > 0 else "solar_less",
                "kwh": round(abs(diff), 1), "money": round(solar["money"], 2),
            })
    if house:
        diff = house["actual"] - house["planned"]
        if abs(diff) >= MIN_KWH:
            reasons.append({
                "code": "house_more" if diff > 0 else "house_less",
                "kwh": round(abs(diff), 1), "money": round(house["money"], 2),
            })
    for device in devices.values():
        if device["plan_unknown"]:
            # Part of the day's need was not known: no sum to compare with.
            device["planned_kwh"] = device["planned_cost"] = None
    eco_reasons = []
    for device in devices.values():
        if device["kind"] == KIND_EV and device["planned_kwh"] is not None:
            diff = device["kwh"] - device["planned_kwh"]
            if abs(diff) >= MIN_KWH:
                reasons.append({
                    "code": "ev_more" if diff > 0 else "ev_less", "slug": device["slug"],
                    "name": device["name"], "kwh": round(abs(diff), 1),
                })
            charged = min(device["kwh"], device["planned_kwh"])
            money = 0.0
            if charged > 0:
                money = charged * (
                    device["planned_cost"] / device["planned_kwh"] - device["cost"] / device["kwh"]
                )
            if abs(money) >= MIN_MONEY:
                # At other hours than planned (the hours' prices differ).
                reasons.append({
                    "code": "ev_moved", "slug": device["slug"], "name": device["name"],
                    "money": round(money, 2),
                })
        if device["kind"] == KIND_HEAT_PUMP and device["eco_known"]:
            for code, count in (("eco_missed", device["eco_missed"]), ("eco_extra", device["eco_extra"])):
                if count:
                    eco_reasons.append({
                        "code": code, "slug": device["slug"], "name": device["name"], "hours": count,
                    })
    reasons.sort(key=lambda r: -abs(r.get("money") or 0.0))

    def rounded(part: dict, keys: tuple) -> dict | None:
        if not part:
            return None
        return {k: round(part[k], 2) if isinstance(part[k], float) else part[k] for k in keys if k in part}

    return {
        "hours": len(hours),
        "battery": rounded(battery, ("planned", "actual", "hours")),
        "solar": rounded(solar, ("planned", "actual", "money")),
        "house": rounded(house, ("planned", "actual", "money")),
        "devices": [
            {
                **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in device.items()},
            }
            for device in devices.values()
        ],
        "reasons": reasons + eco_reasons,
    }
