"""What PowerPilot has learnt and counted, kept over a restart (pure, v0.22.0).

Before v0.22.0 a restart lost the house use learnt without a battery
planner, today's counters (solar used at home, the battery used at home,
bought and sold), each heat pump's power when it runs and each charger's
target-reached latch (since v0.27.0 also the latest notices, since v0.33.0
the grid energy meters' last readings). The battery planner already kept its own profile and
plan against outcome in its sensor.

``dump`` turns those objects into plain data for Home Assistant's storage
and ``load`` puts it back. A day counter is only put back on the same day;
anything broken falls back to a fresh start.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .const import DEFAULT_HOUSE_LOAD_KW, LOAD_AVERAGE_WEIGHT
from .ev_charge import TargetLatch
from .grid_energy import GridMeters
from .load_profile import LoadProfile
from .notices import RecentNotices
from .solar_surplus import HourlyLoad, PowerWhileRunning, SolarDay
from .values import iso_time as _when, number as _number

HISTORY_VERSION = 1
DAY_KEYS = ("self_use_kwh", "export_kwh", "self_use_value", "export_value")



def dump_day(day: SolarDay) -> dict | None:
    if day.day is None:
        return None
    return {"day": day.day.isoformat(), **{k: round(getattr(day, k), 4) for k in DAY_KEYS}}


def load_day(day: SolarDay, data, today: date) -> bool:
    """Today's counter back (only the same day). True if it was put back."""
    if not isinstance(data, dict) or data.get("day") != today.isoformat():
        return False
    values = {k: _number(data.get(k)) for k in DAY_KEYS}
    if any(v is None or v < 0 for v in values.values()):
        return False
    day.day = today
    for key, value in values.items():
        setattr(day, key, value)
    # The next sample starts a new interval: the restart's gap is not counted.
    day._last = None
    return True


def dump_load(load: HourlyLoad) -> dict:
    return {
        "profile": load.profile.as_dict(),
        "hour": load._hour.isoformat() if load._hour else None,
        "ws": round(load._ws, 1),
        "seconds": round(load._seconds, 1),
        "temp_s": round(load._temp_s, 1),
        "temp_seconds": round(load._temp_seconds, 1),
    }


def load_load(data) -> HourlyLoad:
    """The hub's house-use profile back; the hour in progress continues."""
    load = HourlyLoad()
    if not isinstance(data, dict):
        return load
    load.profile = LoadProfile.from_dict(
        data.get("profile"), DEFAULT_HOUSE_LOAD_KW, LOAD_AVERAGE_WEIGHT
    )
    hour = _when(data.get("hour"))
    parts = [_number(data.get(k)) for k in ("ws", "seconds", "temp_s", "temp_seconds")]
    if hour is not None and all(p is not None and p >= 0 for p in parts[:2]):
        load._hour = hour
        load._ws, load._seconds = parts[0], parts[1]
        if parts[2] is not None and parts[3] is not None and parts[3] >= 0:
            load._temp_s, load._temp_seconds = parts[2], parts[3]
    return load


def dump_running(power: PowerWhileRunning) -> dict | None:
    return {"kw": power.kw, "seen": power.seen} if power.seen else None


def load_running(power: PowerWhileRunning, data) -> None:
    if not isinstance(data, dict):
        return
    kw = _number(data.get("kw"))
    if kw is not None and kw > 0 and data.get("seen") is True:
        power.kw, power.seen = kw, True


def dump_latch(latch: TargetLatch) -> dict | None:
    if latch.deadline is None:
        return None
    out = {"deadline": latch.deadline.isoformat(), "target": latch.target}
    if latch.estimated:
        out["estimated"] = True
    return out


def load_latch(latch: TargetLatch, data) -> None:
    if not isinstance(data, dict):
        return
    deadline = _when(data.get("deadline"))
    target = _number(data.get("target"))
    if deadline is not None and target is not None:
        latch.deadline, latch.target = deadline, target
        latch.estimated = data.get("estimated") is True


@dataclass
class HistoryParts:
    """The objects that are kept (the hub hands them in)."""

    hourly_load: HourlyLoad
    days: dict[str, SolarDay]                       # solar / battery / grid
    running: dict[str, PowerWhileRunning] = field(default_factory=dict)  # slug
    latches: dict[str, TargetLatch] = field(default_factory=dict)        # slug
    notices: RecentNotices | None = None            # the latest notices (v0.27.0)
    meters: GridMeters | None = None                # grid energy meters (v0.33.0)
    # Heat pump Eco set by Control (v0.35.0), so it is given back after a
    # restart: slug -> EcoControl.
    eco: dict = field(default_factory=dict)
    # A heat pump turned off by Control (v0.39.0), so it is turned on again
    # after a restart: slug -> PowerControl.
    power: dict = field(default_factory=dict)
    # Solar and battery energy meters' last readings (v0.52.0): part ->
    # energy_meters.MeterSet.
    energy_meters: dict = field(default_factory=dict)
    # The inverter profiles and what was learnt from the inverter's own AI
    # (v0.69.0): inverter_learning.InverterLearning.
    inverter: object | None = None
    # The one-tap charge plan waiting to give a weekday back (v0.77.0):
    # slug -> ev_charge.QuickPlan.
    quick: dict = field(default_factory=dict)
    # v0.85.0: the solar forecast learnt (solar_learning.SolarLearning),
    # the savings per device (month_report.SavingsLedger) and the EV
    # charger sessions in progress (slug -> ev_saving.EvSession).
    solar_learning: object | None = None
    savings: object | None = None
    sessions: dict = field(default_factory=dict)
    # What each heat pump's Eco gives (v0.118.0): slug ->
    # eco_learning.EcoLearning.
    eco_learning: dict = field(default_factory=dict)
    # The faults the phones were told of (v0.118.0): health.HealthWatch.
    health: object | None = None
    # v0.122.0: each car's last known level (slug -> car_memory.CarMemory),
    # what each charger gave (slug -> car_memory.ChargeCounter) and which
    # cars were home and plugged in (cars.CarAutoSelect).
    cars: dict = field(default_factory=dict)
    chargers: dict = field(default_factory=dict)
    car_select: object | None = None
    # v0.123.0, per charger slug: the car on it (car_full.FullWatch), Force
    # charging's reached target (car_full.ForceTarget) and the guest picked
    # by itself (cars.GuestPick).
    full: dict = field(default_factory=dict)
    force: dict = field(default_factory=dict)
    guests: dict = field(default_factory=dict)
    # The charge plan each charger's outcome is compared with (v0.125.0):
    # slug -> ev_basis.PlanBasis.
    basis: dict = field(default_factory=dict)


def dump(parts: HistoryParts) -> dict:
    return {
        "hourly_load": dump_load(parts.hourly_load),
        "days": {k: d for k, d in ((k, dump_day(v)) for k, v in parts.days.items()) if d},
        "running": {k: d for k, d in ((k, dump_running(v)) for k, v in parts.running.items()) if d},
        "latches": {k: d for k, d in ((k, dump_latch(v)) for k, v in parts.latches.items()) if d},
        "notices": parts.notices.dump() if parts.notices is not None else [],
        "meters": parts.meters.dump() if parts.meters is not None else {},
        "eco": {k: v.as_dict() for k, v in parts.eco.items() if v.claimed},
        "power": {k: v.as_dict() for k, v in parts.power.items() if v.claimed},
        "energy_meters": {k: d for k, d in ((k, v.dump()) for k, v in parts.energy_meters.items()) if d},
        "quick": {k: d for k, d in ((k, v.dump()) for k, v in parts.quick.items()) if d},
        **({"inverter": parts.inverter.dump()} if parts.inverter is not None else {}),
        **({"solar_learning": {**parts.solar_learning.dump(), "enabled": parts.solar_learning.enabled}}
           if parts.solar_learning is not None else {}),
        **({"savings": parts.savings.dump()} if parts.savings is not None else {}),
        "sessions": {k: d for k, d in ((k, v.dump()) for k, v in parts.sessions.items()) if d},
        **({"health": parts.health.dump()} if parts.health is not None else {}),
        "eco_learning": {k: d for k, d in ((k, v.dump()) for k, v in parts.eco_learning.items()) if d},
        "cars": {k: d for k, d in ((k, v.dump()) for k, v in parts.cars.items()) if d},
        "chargers": {k: d for k, d in ((k, v.dump()) for k, v in parts.chargers.items()) if d},
        **{
            name: {k: d for k, d in ((k, v.dump()) for k, v in kept.items()) if d}
            for name, kept in (("full", parts.full), ("force", parts.force), ("guests", parts.guests),
                               ("basis", parts.basis))
        },
        **({"cars_matched": parts.car_select.dump()} if parts.car_select is not None else {}),
    }


def load(parts: HistoryParts, data, today: date) -> HourlyLoad:
    """Put the stored data back into ``parts``; returns the house-use
    learner to use (a fresh one when nothing was stored)."""
    if not isinstance(data, dict):
        return parts.hourly_load
    for key, day in parts.days.items():
        load_day(day, (data.get("days") or {}).get(key), today)
    for slug, power in parts.running.items():
        load_running(power, (data.get("running") or {}).get(slug))
    for slug, latch in parts.latches.items():
        load_latch(latch, (data.get("latches") or {}).get(slug))
    if parts.notices is not None:
        parts.notices.load(data.get("notices"))
    if parts.meters is not None:
        parts.meters.load(data.get("meters"), today)
    for key, meters in parts.energy_meters.items():
        meters.load((data.get("energy_meters") or {}).get(key), today)
    for slug, control in parts.eco.items():
        control.restore((data.get("eco") or {}).get(slug))
    for slug, control in parts.power.items():
        control.restore((data.get("power") or {}).get(slug))
    for slug, quick in parts.quick.items():
        quick.load((data.get("quick") or {}).get(slug))
    if parts.health is not None:
        parts.health.load(data.get("health"))
    for slug, learning in parts.eco_learning.items():
        learning.load((data.get("eco_learning") or {}).get(slug))
    for key, kept in (
        ("cars", parts.cars), ("chargers", parts.chargers),
        ("full", parts.full), ("force", parts.force), ("guests", parts.guests),
        ("basis", parts.basis),
    ):
        for slug, item in kept.items():
            item.load((data.get(key) or {}).get(slug))
    if parts.car_select is not None:
        parts.car_select.load(data.get("cars_matched"))
    if parts.inverter is not None and data.get("inverter"):
        parts.inverter.load(data.get("inverter"))
    if parts.solar_learning is not None and isinstance(data.get("solar_learning"), dict):
        parts.solar_learning.load(data["solar_learning"])
        parts.solar_learning.enabled = data["solar_learning"].get("enabled", True) is not False
    if parts.savings is not None:
        parts.savings.load(data.get("savings"))
    for slug, value in (data.get("sessions") or {}).items():
        from .ev_saving import EvSession

        session = parts.sessions.setdefault(slug, EvSession())
        session.load(value)
    if "hourly_load" in data:
        return load_load(data.get("hourly_load"))
    return parts.hourly_load
