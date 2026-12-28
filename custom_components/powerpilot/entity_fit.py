"""Which entities fit which field in the setup (pure, v0.126.0).

Any sensor could be picked in any field: a power sensor (W) picked as the
grid's export meter was read as kWh, and each of its changes counted as
energy sold. Now every field with a unit only lists what has one it can
read (``fitting``), a wrong unit is refused when the form is saved
(``wrong_picks``) and a wrong one picked before is never counted: the unit
readers (``heat_pump.power_to_w`` ...) give nothing for it and the health
card says so.

A field without a unit to go by (a charger's status, a car's connection, a
heat pump's running / Eco state: texts, on / off or any number) has no kind
here and lists its domains as before.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from .const import (
    CONF_BATTERY_CHARGE_ENERGY,
    CONF_BATTERY_DISCHARGE_ENERGY,
    CONF_BATTERY_PHASE_POWERS,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_CAR_SOC,
    CONF_CAR_SOC_LIMIT,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_CURRENTS,
    CONF_CHARGING_POWER_L2,
    CONF_CHARGING_POWER_L3,
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_POWER,
    CONF_GRID_EXPORT,
    CONF_GRID_EXPORT_ENERGY,
    CONF_GRID_IMPORT_ENERGY,
    CONF_GRID_POWER,
    CONF_HP_CURRENT,
    CONF_HP_ENERGY,
    CONF_HP_INDOOR,
    CONF_HP_OUTDOOR,
    CONF_HP_POWER,
    CONF_OUTDOOR_TEMP,
    CONF_PHASE_CURRENTS,
    CONF_PHASE_EXPORTS,
    CONF_PHASE_POWERS,
    CONF_PRICE_SENSOR,
    CONF_SOLAR_ENERGY_TODAY,
    CONF_SOLAR_POWER,
    SOLAR_FORECAST_KEYS,
    entity_list,
)
from .phases import phase_attributes
from .values import state_number

ENERGY = "energy"
POWER = "power"
CURRENT = "current"          # A, mA or kA
AMPS = "amps"                # A only: read as it is
PERCENT = "percent"
TEMPERATURE = "temperature"
PRICE = "price"

# What each kind reads, as shown to the user (compared without case).
UNITS: dict[str, tuple[str, ...]] = {
    ENERGY: ("kWh", "Wh", "MWh"),
    POWER: ("W", "kW", "MW"),
    CURRENT: ("A", "mA", "kA"),
    AMPS: ("A",),
    PERCENT: ("%",),
    TEMPERATURE: ("°C",),
    PRICE: ("…/kWh", "…/MWh"),
}
# Milli is not mega: the only units where the case tells them apart.
_MILLI = {"mW", "mWh"}

FIELD_KINDS: dict[str, str] = {
    CONF_PRICE_SENSOR: PRICE,
    **{key: ENERGY for key in (
        CONF_GRID_IMPORT_ENERGY, CONF_GRID_EXPORT_ENERGY, CONF_DEVICE_ENERGY,
        CONF_SOLAR_ENERGY_TODAY, CONF_BATTERY_CHARGE_ENERGY,
        CONF_BATTERY_DISCHARGE_ENERGY, CONF_HP_ENERGY, *SOLAR_FORECAST_KEYS,
    )},
    **{key: POWER for key in (
        CONF_GRID_POWER, CONF_GRID_EXPORT, CONF_SOLAR_POWER, CONF_BATTERY_POWER,
        *CONF_BATTERY_PHASE_POWERS, CONF_DEVICE_POWER, CONF_CHARGING_POWER_L2,
        CONF_CHARGING_POWER_L3, CONF_HP_POWER, *CONF_PHASE_POWERS, *CONF_PHASE_EXPORTS,
    )},
    CONF_HP_CURRENT: CURRENT,
    **{key: AMPS for key in (
        *CONF_PHASE_CURRENTS, *CONF_CHARGER_CURRENTS, CONF_CHARGER_CURRENT,
    )},
    **{key: PERCENT for key in (CONF_BATTERY_SOC, CONF_CAR_SOC, CONF_CAR_SOC_LIMIT)},
    **{key: TEMPERATURE for key in (CONF_OUTDOOR_TEMP, CONF_HP_INDOOR, CONF_HP_OUTDOOR)},
}

# Helpers set by hand: often without a unit.
_HELPER_DOMAINS = ("number", "input_number")
_NO_UNIT_DOMAINS = ("select", "input_select")


@dataclass(frozen=True)
class Candidate:
    """One entity as Home Assistant shows it now. ``prices``: it gives
    prices whatever its unit (a price list, the core Nord Pool)."""

    entity_id: str
    state: str | None = None
    unit: str | None = None
    attributes: dict = field(default_factory=dict)
    prices: bool = False

    @property
    def domain(self) -> str:
        return self.entity_id.split(".", 1)[0]


def _unit(unit: Any) -> str:
    return "" if unit is None else str(unit).strip()


def unit_fits(kind: str, unit: Any) -> bool | None:
    """Can ``kind`` read ``unit``? None without a unit (not known)."""
    text = _unit(unit)
    if not text:
        return None
    if kind == PRICE:
        plain = text.lower().replace(" ", "")
        return any(per in plain for per in ("/kwh", "/mwh", "/wh"))
    if text in _MILLI:
        return False
    return text.lower() in {u.lower() for u in UNITS[kind]}


def wrong_unit(kind: str, unit: Any) -> bool:
    """A unit that is known and that ``kind`` can not read."""
    return unit_fits(kind, unit) is False


def checked(value: float | None, unit: Any, kind: str) -> float | None:
    """The value as it is, None with a wrong unit."""
    return None if wrong_unit(kind, unit) else value


def is_wrong(kind: str, item: Candidate) -> bool:
    return not (kind == PRICE and item.prices) and wrong_unit(kind, item.unit)


def fits(kind: str, item: Candidate) -> bool:
    """Belongs in a field's list. Without a unit only what can not have one
    (a select), a helper, an entity that is unavailable right now and a
    sensor with L1 / L2 / L3 attributes."""
    if kind == PRICE and item.prices:
        return True
    known = unit_fits(kind, item.unit)
    if known is not None:
        return known
    if item.state == "unavailable" or item.domain in _NO_UNIT_DOMAINS:
        return True
    if kind == PERCENT or kind == AMPS:
        if item.domain in _HELPER_DOMAINS:
            return True
    if kind in (AMPS, CURRENT, POWER):
        return phase_attributes(item.attributes, state_number(item.state)) is not None
    return False


def fitting(
    key: str, domains: Iterable[str], items: Iterable[Candidate], picked: Any = None
) -> list[str] | None:
    """The entities a field lists: those that fit, and always the ones
    picked already. None: the field is not filtered by unit."""
    kind = FIELD_KINDS.get(key)
    if kind is None:
        return None
    allowed = set(domains)
    found = {i.entity_id for i in items if i.domain in allowed and fits(kind, i)}
    return sorted(found | set(entity_list(picked)))


def wrong_picks(data: dict, lookup: Callable[[str], Candidate | None]) -> list[dict]:
    """The picked entities whose unit is known and wrong: ``key``,
    ``entity``, ``unit`` and ``needs`` (the units the field reads)."""
    out = []
    for key, kind in FIELD_KINDS.items():
        for entity in entity_list(data.get(key)):
            item = lookup(entity)
            if item is not None and is_wrong(kind, item):
                out.append({
                    "key": key, "entity": entity, "unit": _unit(item.unit),
                    "needs": " / ".join(UNITS[kind]),
                })
    return out


def wrong_text(wrong: list[dict]) -> str:
    """For the form's error: every wrong pick, the same in all languages."""
    return ", ".join(f"{w['entity']}: {w['unit']} → {w['needs']}" for w in wrong)
