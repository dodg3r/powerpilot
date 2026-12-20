"""Hours corrected from Home Assistant's long-term statistics (pure, v0.53.0).

While Home Assistant is down (an update, a restart) PowerPilot measures
nothing: the hours it was down are missing from the day log, and the hour it
comes back in is short. The energy meters keep counting, so the energy used
meanwhile is booked in the hour Home Assistant came back in, not in the
hours it was used.

Home Assistant's recorder keeps an hourly sum for every energy meter. About
ten minutes after an hour ends PowerPilot reads those sums for the configured
energy meters (grid import / export, solar, the battery's charged /
discharged) and corrects every recent hour that is missing or short:

- each metered part gets the exact total from the statistics, and the money,
  the battery's net and the house use follow from it;
- the 5-minute split of where the energy went (``energy_flow``) is kept as
  measured and only scaled so its totals match the statistics
  (``fit_flows``); an hour without a split of its own is split on its
  amounts.

Only hour totals come from the statistics. Old days are left as they are:
only the last ``LOOKBACK_HOURS`` are looked at, each corrected once (``lts``).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .battery_cost import battery_from_stored, soc_energy
from .energy_flow import FLOW_KEYS, HOUR_FLOW_KEYS, split
from .energy_meters import PARTS, choose
from .values import iso_time as _when, number as _num

# Minutes after an hour's end before its statistics are read: Home
# Assistant compiles the hourly statistics just after the hour.
DELAY_MINUTES = 10
# How far back hours are corrected (the user: old days need not change).
LOOKBACK_HOURS = 24
# An hour measured at least this long counts as whole.
FULL_SECONDS = 3540
# kWh: how close the fitted split must come to the statistics' totals.
FIT_TOLERANCE = 0.001
FIT_ROUNDS = 500

# Where each path takes its energy from and where it goes, in the parts.
_SOURCES = {
    "solar": ("solar_battery", "solar_load", "solar_grid"),
    "discharge": ("battery_load", "battery_grid"),
    "import": ("grid_load", "grid_battery"),
}
_TARGETS = {
    "charge": ("solar_battery", "grid_battery"),
    "load": ("solar_load", "battery_load", "grid_load"),
    "export": ("solar_grid", "battery_grid"),
}



def _round(value: float | None, digits: int = 3) -> float | None:
    return None if value is None else round(value, digits)


def needs_backfill(record: dict | None) -> bool:
    """A missing hour, or one measured shorter than a whole hour that has
    not been corrected yet."""
    if not isinstance(record, dict):
        return True
    if record.get("lts"):
        return False
    return (_num(record.get("seconds")) or 0.0) < FULL_SECONDS


def hours_to_check(
    now: datetime,
    log_hours: dict[datetime, dict],
    current_hour: datetime | None = None,
    lookback: int = LOOKBACK_HOURS,
) -> list[datetime]:
    """The hour starts (UTC-aware, in ``now``'s zone) worth correcting:
    finished at least ``DELAY_MINUTES`` ago, within ``lookback`` hours,
    never the hour in progress, missing or short in the day log."""
    by_instant = {start: record for start, record in log_hours.items()}
    last_end = now - timedelta(minutes=DELAY_MINUTES)
    top = now.replace(minute=0, second=0, microsecond=0)
    out = []
    for back in range(lookback, 0, -1):
        start = top - timedelta(hours=back)
        if start + timedelta(hours=1) > last_end:
            continue
        if current_hour is not None and start >= current_hour:
            continue
        if needs_backfill(by_instant.get(start)):
            out.append(start)
    return out


def fit_flows(seed: dict[str, float], totals: dict[str, float]) -> dict[str, float]:
    """Scale the measured split ``seed`` (kWh per path) so its totals match
    ``totals`` (kWh per part: solar, charge, discharge, import, export).

    Iterative proportional fitting: the sources (solar, the battery's
    discharge, bought) and the targets (the battery's charge, the house,
    sold) are scaled in turn. Paths the measurement never saw get a tiny
    start, so a part only the statistics know still finds a path. When the
    totals cannot be met (they do not add up) the hour is split on its
    amounts instead."""
    t = {p: max(0.0, _num(totals.get(p)) or 0.0) for p in PARTS}
    load = t["solar"] + t["import"] + t["discharge"] - t["export"] - t["charge"]
    plain = split(t["solar"], t["charge"], t["discharge"], t["import"], t["export"])
    if load < -FIT_TOLERANCE:
        return plain
    rows = {"solar": t["solar"], "discharge": t["discharge"], "import": t["import"]}
    cols = {"charge": t["charge"], "load": max(0.0, load), "export": t["export"]}
    scale = max(1e-6, sum(rows.values()))
    cell = {
        k: max(0.0, _num(seed.get(k)) or 0.0) + 1e-4 * plain[k] + 1e-9 * scale
        for k in FLOW_KEYS
    }
    for group, target in (*((_SOURCES[k], v) for k, v in rows.items()),
                          *((_TARGETS[k], v) for k, v in cols.items())):
        if target <= 0:
            for k in group:
                cell[k] = 0.0

    def error() -> float:
        worst = 0.0
        for groups, want in ((_SOURCES, rows), (_TARGETS, cols)):
            for name, keys in groups.items():
                worst = max(worst, abs(sum(cell[k] for k in keys) - want[name]))
        return worst

    for _ in range(FIT_ROUNDS):
        for groups, want in ((_SOURCES, rows), (_TARGETS, cols)):
            for name, keys in groups.items():
                have = sum(cell[k] for k in keys)
                if have > 0:
                    factor = want[name] / have
                    for k in keys:
                        cell[k] *= factor
        if error() <= FIT_TOLERANCE / 10:
            break
    if error() > FIT_TOLERANCE:
        return plain
    return {k: (v if v >= 0.0005 else 0.0) for k, v in cell.items()}


def _flows_of(record: dict) -> dict[str, float] | None:
    own = [_num(record.get(k)) for k in HOUR_FLOW_KEYS]
    if all(v is None for v in own):
        return None
    return {k: v or 0.0 for k, v in zip(FLOW_KEYS, own)}


def _parts_of(record: dict) -> dict[str, float | None]:
    """The hour's kWh per part as the day log has it."""
    flows = _flows_of(record)
    battery = _num(record.get("battery_kwh"))
    if flows is not None:
        charge = flows["solar_battery"] + flows["grid_battery"]
        discharge = flows["battery_load"] + flows["battery_grid"]
    elif battery is not None:
        charge, discharge = max(0.0, battery), max(0.0, -battery)
    else:
        charge = discharge = None
    return {
        "solar": _num(record.get("solar_kwh")),
        "charge": charge,
        "discharge": discharge,
        "import": _num(record.get("import_kwh")),
        "export": _num(record.get("export_kwh")),
    }


def apply_lts(
    record: dict | None,
    lts: dict[str, float | None],
    price: float | None = None,
    sell: float | None = None,
) -> dict | None:
    """The hour corrected with the statistics' kWh per part (``lts``: keys of
    ``energy_meters.PARTS``, None or missing where no meter is set or the
    statistics have nothing). ``record`` is the day log's hour (None when it
    is missing); ``price`` / ``sell`` are used where it has none. None when
    the statistics give nothing for the hour."""
    meter = {p: _num((lts or {}).get(p)) for p in PARTS}
    if all(v is None for v in meter.values()):
        return None
    base = dict(record) if isinstance(record, dict) else {}
    if _num(base.get("price")) is None and price is not None:
        base["price"] = price
    if _num(base.get("spot")) is None and sell is not None:
        base["spot"] = sell
    if _num(base.get("sell")) is None and sell is not None:
        base["sell"] = sell
    old = _parts_of(base)
    chosen = choose(old, meter)
    out = dict(base)
    buy, earn = _num(out.get("price")), _num(out.get("sell"))
    if earn is None:
        earn = _num(out.get("spot"))
    if meter["import"] is not None:
        out["import_kwh"] = _round(chosen["import"])
        out["import_cost"] = _round(chosen["import"] * buy) if buy is not None else None
    if meter["export"] is not None:
        out["export_kwh"] = _round(chosen["export"])
        out["export_value"] = _round(chosen["export"] * earn) if earn is not None else None
    if meter["solar"] is not None:
        out["solar_kwh"] = _round(chosen["solar"])
    if (meter["charge"] is not None or meter["discharge"] is not None) and chosen["battery"] is not None:
        out["battery_kwh"] = _round(chosen["battery"])
    if chosen["house"] is not None:
        out["house_kwh"] = _round(chosen["house"])
    # The 5-minute split keeps its shape, scaled to the exact totals; an
    # hour without one (missing, or before v0.46.0) is split on its amounts.
    if chosen["import"] is not None or chosen["export"] is not None:
        totals = {p: chosen[p] or 0.0 for p in PARTS}
        seed = _flows_of(base) or {}
        fitted = fit_flows(seed, totals)
        for key, path in zip(HOUR_FLOW_KEYS, FLOW_KEYS):
            out[key] = round(fitted[path], 3)
    # The hour now counts as whole (the day log's hour wins over the
    # statistics' estimate on the page) and is not corrected again.
    out["seconds"] = max(_num(base.get("seconds")) or 0.0, 3600.0)
    out["lts"] = 1.0
    return out


def missing_parts(configured, lts: dict[str, float | None]) -> list[str]:
    """The configured parts (``energy_meters.PARTS``) the statistics have
    nothing for in an hour (v0.58.0): such an hour is not corrected yet, so
    a part still measured short is not taken as whole."""
    return [p for p in PARTS if p in configured and (lts or {}).get(p) is None]


def with_soc_battery(
    configured, lts: dict[str, float | None], battery_kwh: float | None
) -> dict[str, float | None]:
    """The battery's charge / discharge from its level (``battery_kwh``, +
    charged, - discharged) where its meters are set but their statistics
    have nothing for the hour (v0.58.0)."""
    out = dict(lts or {})
    if battery_kwh is None:
        return out
    wanted = [p for p in ("charge", "discharge") if p in configured]
    if not wanted or any(out.get(p) is not None for p in wanted):
        return out
    out["charge"] = round(max(0.0, battery_kwh), 4)
    out["discharge"] = round(max(0.0, -battery_kwh), 4)
    return out


# The battery's statistics against its level (v0.65.0): an hour whose
# battery meters' sums say about nothing while the level fell 14 % (seen on
# a house whose meters' statistics have gaps) is not taken as measured.
SOC_CHECK_MIN_KWH = 1.0      # the level must have moved at least this much
SOC_CHECK_TOLERANCE = 0.8    # kWh, or half of what the level says, if more


def battery_contradicts(lts: dict[str, float | None], soc_kwh: float | None) -> bool:
    """Do the battery meters' sums for an hour contradict the battery's level
    (``soc_kwh``: + charged, - discharged, from the level at both ends)?
    Only when the level moved clearly and the meters' net is far from it."""
    if soc_kwh is None or abs(soc_kwh) < SOC_CHECK_MIN_KWH:
        return False
    charge, discharge = _num((lts or {}).get("charge")), _num((lts or {}).get("discharge"))
    if charge is None and discharge is None:
        return False
    net = (charge or 0.0) - (discharge or 0.0)
    return abs(net - soc_kwh) > max(SOC_CHECK_TOLERANCE, 0.5 * abs(soc_kwh))


def soc_checked(
    configured, lts: dict[str, float | None], soc_kwh: float | None
) -> tuple[dict[str, float | None], bool]:
    """The hour's parts with the battery from its level where its meters'
    sums contradict it (``battery_contradicts``); and whether they did. The
    house use then follows from the parts in ``apply_lts``."""
    if not battery_contradicts(lts, soc_kwh):
        return dict(lts or {}), False
    out = dict(lts or {})
    for part in ("charge", "discharge"):
        if part in configured:
            out[part] = None
    return with_soc_battery(configured, out, soc_kwh), True


def lts_parts(
    start_utc: datetime, energy: dict[str, dict[datetime, float]]
) -> dict[str, float | None]:
    """The statistics' kWh per part for one hour (``energy``: per part, kWh
    per UTC hour start, from ``grid_energy.energy_changes``)."""
    return {p: (energy.get(p) or {}).get(start_utc) for p in PARTS}


# ---------- the battery from its level (v0.100.0) ----------
# A battery without energy meters is measured by its power alone, so an hour
# Home Assistant was down in part has the battery's energy for the minutes it
# ran only, while the grid meters' statistics give the whole hour: the house
# came out near 0 while the level fell 14 %. Its level at both ends of the
# hour covers the whole hour.


def level_kwh(soc_before, soc_after, capacity_kwh, efficiency: float) -> float | None:
    """The battery's own energy in an hour (+ charged, - discharged) from its
    level (%) at both ends; None without both or a size."""
    return battery_from_stored(soc_energy(soc_before, soc_after, capacity_kwh), efficiency)


def level_battery(
    configured, lts: dict[str, float | None], soc_kwh: float | None
) -> dict[str, float | None]:
    """The hour's parts with the battery's charge / discharge from its level
    (``soc_kwh``) where the battery has no energy meters: the power measured
    only part of a short or missing hour."""
    out = dict(lts or {})
    if soc_kwh is None or any(p in configured for p in ("charge", "discharge")):
        return out
    out["charge"] = round(max(0.0, soc_kwh), 4)
    out["discharge"] = round(max(0.0, -soc_kwh), 4)
    return out


def repair_hours(days: dict, capacity_kwh, efficiency: float) -> int:
    """Hours corrected from the statistics before v0.100.0 whose battery
    contradicts its level (``battery_contradicts``): the battery from the
    level, the house and the split following. ``days``: the day log's days
    (local day → local hour start → hour), changed in place. Only hours with
    the level at both ends (the hour before in the log); the grid and solar
    are kept. Returns how many changed."""
    hours = []
    for day, records in (days or {}).items():
        if not isinstance(records, dict):
            continue
        for key, record in records.items():
            when = _when(key)
            if when is not None and when.tzinfo is not None and isinstance(record, dict):
                hours.append((when, day, key, record))
    hours.sort(key=lambda h: h[0])
    changed = 0
    for (before, _d, _k, prev), (when, day, key, record) in zip(hours, hours[1:]):
        if not record.get("lts") or (when - before).total_seconds() != 3600:
            continue
        soc_kwh = level_kwh(prev.get("soc"), record.get("soc"), capacity_kwh, efficiency)
        battery = _num(record.get("battery_kwh"))
        if soc_kwh is None or battery is None:
            continue
        if not battery_contradicts(
            {"charge": max(0.0, battery), "discharge": max(0.0, -battery)}, soc_kwh
        ):
            continue
        parts = {
            "import": _num(record.get("import_kwh")),
            "export": _num(record.get("export_kwh")),
            "solar": _num(record.get("solar_kwh")),
            "charge": round(max(0.0, soc_kwh), 4),
            "discharge": round(max(0.0, -soc_kwh), 4),
        }
        fixed = apply_lts(record, parts)
        if fixed is None:
            continue
        fixed["soc_fix"] = 1.0
        days[day][key] = fixed
        changed += 1
    return changed
