"""What the energy in the home battery cost (v0.58.0, pure).

Plan against outcome adds to each day the energy the battery holds more or
less at its end (v0.49.0). Before v0.58.0 that energy counted at what the
day's own charging cost per kWh, or at the day's average price on a day
that did not charge. Energy charged cheaply on Sunday night and used on
Monday then counted on Monday at Monday's (dear) average price, which ate
most of Monday's saving, while Sunday looked like a loss.

Now PowerPilot keeps a running average cost per kWh of the energy in the
battery, across days:

- charging mixes into the average: grid energy at the buy price, solar
  energy at the sell price it gave up (``savings.charge_split``);
- discharging takes energy out at the average, so the average stays;
- the battery never has to be empty for this to work.

An hour's battery energy is then worth ``stored_after * avg_after -
stored_before * avg_before`` (``hour_value``): about what its charging cost
in an hour that charges, and minus the used energy at the average in an hour
that discharges. The hours of a day add up to the day's value.
"""
from __future__ import annotations

from typing import Any


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def cost_after(
    avg: float | None,
    stored_before_kwh: float | None,
    charge_kwh: float,
    charge_cost: float,
    fallback: float | None = None,
) -> float | None:
    """The average cost per kWh in the battery after an hour.

    ``avg`` is the average before the hour (None when not known yet: the
    hour's charging price, else ``fallback``, starts it). ``stored_before_kwh``
    is the energy in the battery when the hour began; ``charge_kwh`` /
    ``charge_cost`` what charging took in the hour and what it cost.
    """
    charged = max(0.0, _number(charge_kwh) or 0.0)
    cost = max(0.0, _number(charge_cost) or 0.0)
    if avg is None:
        if charged > 0:
            return cost / charged
        return fallback
    if charged <= 0:
        return avg
    before = max(0.0, _number(stored_before_kwh) or 0.0)
    return (before * avg + cost) / (before + charged)


def hour_value(
    avg_before: float | None,
    avg_after: float | None,
    stored_before_kwh: float | None,
    stored_after_kwh: float | None,
) -> float | None:
    """What the change of the battery's energy in an hour is worth: the
    energy after at the average after, less the energy before at the
    average before. None when something is not known."""
    if None in (avg_before, avg_after, stored_before_kwh, stored_after_kwh):
        return None
    return float(stored_after_kwh) * float(avg_after) - float(stored_before_kwh) * float(avg_before)


def clean_cost(value: Any) -> float | None:
    """A kept average read back after a restart, or None."""
    number = _number(value)
    if number is None or number < 0:
        return None
    return number


def seed_from_days(days: list[dict] | None) -> float | None:
    """A starting average after an update from a version without one: the
    latest day's charging price (``carry_price``), else None."""
    for day in reversed(days or []):
        if isinstance(day, dict):
            price = clean_cost(day.get("carry_price"))
            if price is not None:
                return price
    return None


def soc_energy(soc_before: Any, soc_after: Any, capacity_kwh: Any) -> float | None:
    """The energy the battery gained (+) or lost (-) between two levels (%)."""
    before, after, capacity = _number(soc_before), _number(soc_after), _number(capacity_kwh)
    if before is None or after is None or capacity is None or capacity <= 0:
        return None
    return (after - before) / 100 * capacity


def battery_from_stored(stored_kwh: float | None, efficiency: float) -> float | None:
    """The battery's own energy (+ charged, - discharged, as its meters see
    it) from the change of its stored energy: charging stores less than it
    takes, discharging gives less than it uses (half the round-trip loss
    each way)."""
    if stored_kwh is None:
        return None
    eta = max(0.5, min(1.0, float(efficiency))) ** 0.5
    if stored_kwh >= 0:
        return stored_kwh / eta
    return stored_kwh * eta
