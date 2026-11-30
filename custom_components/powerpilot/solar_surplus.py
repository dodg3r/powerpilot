"""Solar surplus and what solar is worth (pure, no Home Assistant, v0.15.0).

- Surplus per hour ahead: the solar forecast minus the house use estimate.
  Works with or without a home battery.
- Effective price per hour for a load (a heat pump): the part the surplus
  covers costs what the solar would have been sold for (the spot price),
  the rest the total price. Auto schedules pick their hours on it, so a
  sunny hour can beat a cheap night hour.
- Solar today: what the solar used at home saved (at the total price) and
  what the solar sold earned (at the spot price), from the meters.
- Export split (v0.19.0): what goes out to the grid is booked as solar only
  up to what the solar has left after the house; the rest came from the
  battery. Battery today counts the battery's own use at home and sale.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from .const import DEFAULT_HOUSE_LOAD_KW, LOAD_AVERAGE_WEIGHT
from .load_profile import LoadProfile

# A heat pump's power before PowerPilot has seen it run (kW).
DEFAULT_LOAD_KW = 2.0
# Longest gap between two readings that is still counted (seconds).
MAX_SAMPLE_SECONDS = 120.0


def surplus_by_hour(
    solar: dict[datetime, float], load: dict[datetime, float]
) -> dict[datetime, float]:
    """Solar left over after the house's own use, per hour (kWh, never < 0)."""
    out: dict[datetime, float] = {}
    for start, kwh in solar.items():
        left = float(kwh or 0.0) - float(load.get(start) or 0.0)
        if left > 0:
            out[start] = round(left, 3)
    return out


def effective_prices(
    buy: dict[datetime, float | None],
    sell: dict[datetime, float | None],
    surplus: dict[datetime, float],
    load_kw: float,
) -> dict[datetime, float | None]:
    """The price of running ``load_kw`` for each hour, counting the surplus
    it would use at the price the solar would have been sold for."""
    out: dict[datetime, float | None] = {}
    for start, price in buy.items():
        if price is None:
            out[start] = None
            continue
        spare = surplus.get(start, 0.0)
        if spare <= 0 or load_kw <= 0:
            out[start] = price
            continue
        share = min(1.0, spare / load_kw)
        value = sell.get(start)
        value = 0.0 if value is None else min(float(value), price)
        out[start] = round(share * value + (1 - share) * price, 4)
    return out


def surplus_ahead(
    surplus: dict[datetime, float],
    buy: dict[datetime, float | None],
    sell: dict[datetime, float | None],
    day: date,
) -> dict:
    """The surplus left of ``day``: kWh, worth sold and worth used at home."""
    kwh = sold = used = 0.0
    for start, spare in surplus.items():
        if start.date() != day:
            continue
        kwh += spare
        if sell.get(start) is not None:
            sold += spare * float(sell[start])
        if buy.get(start) is not None:
            used += spare * float(buy[start])
    return {
        "kwh": round(kwh, 2),
        "export_value": round(sold, 2),
        "self_use_value": round(used, 2),
    }


@dataclass
class SolarDay:
    """Solar used at home and sold so far today, with their worth."""

    day: date | None = None
    self_use_kwh: float = 0.0
    export_kwh: float = 0.0
    self_use_value: float = 0.0
    export_value: float = 0.0
    _last: datetime | None = field(default=None, repr=False)

    def add(
        self,
        now: datetime,
        self_use_w: float | None,
        export_w: float | None,
        price: float | None,
        export_price: float | None,
    ) -> None:
        self._roll(now)
        seconds = 0.0
        if self._last is not None:
            seconds = max(0.0, min(MAX_SAMPLE_SECONDS, (now - self._last).total_seconds()))
        self._last = now
        if seconds <= 0:
            return
        hours = seconds / 3600
        used = max(0.0, self_use_w or 0.0) / 1000 * hours
        sold = max(0.0, export_w or 0.0) / 1000 * hours
        self.self_use_kwh += used
        self.export_kwh += sold
        if price is not None:
            self.self_use_value += used * price
        if export_price is not None:
            self.export_value += sold * export_price

    def _roll(self, now: datetime) -> None:
        """A new day starts the counters over."""
        if self.day != now.date():
            self.day = now.date()
            self.self_use_kwh = self.export_kwh = 0.0
            self.self_use_value = self.export_value = 0.0
            self._last = None

    def add_kwh(
        self,
        now: datetime,
        self_use_kwh: float | None,
        export_kwh: float | None,
        price: float | None,
        export_price: float | None,
    ) -> None:
        """Energy counted elsewhere (an energy meter's increase, v0.33.0)."""
        self._roll(now)
        used = max(0.0, self_use_kwh or 0.0)
        sold = max(0.0, export_kwh or 0.0)
        self.self_use_kwh += used
        self.export_kwh += sold
        if price is not None:
            self.self_use_value += used * price
        if export_price is not None:
            self.export_value += sold * export_price

    def as_dict(self) -> dict:
        return {
            "self_use_kwh": round(self.self_use_kwh, 2),
            "export_kwh": round(self.export_kwh, 2),
            "self_use_value": round(self.self_use_value, 2),
            "export_value": round(self.export_value, 2),
        }


@dataclass
class EnergySplit:
    """Where solar and battery power go right now (W, never < 0)."""

    solar_self_use_w: float | None
    solar_export_w: float | None
    battery_home_w: float | None
    battery_export_w: float | None


def split_export(
    grid_w: float | None,
    solar_w: float | None,
    battery_w: float | None,
    house_w: float | None,
) -> EnergySplit:
    """Split the grid export into solar and battery (v0.19.0).

    ``grid_w`` + = import, ``battery_w`` + = charging. Solar covers the house
    first, so solar export = min(export, solar - house); what is left of the
    export came from the battery. Without a grid meter nothing is known.
    """
    if grid_w is None:
        return EnergySplit(None, None, None, None)
    export = max(0.0, -grid_w)
    solar = None if solar_w is None else max(0.0, solar_w)
    house = max(0.0, house_w or 0.0)
    solar_export = 0.0 if solar is None else min(export, max(0.0, solar - house))
    battery_export = max(0.0, export - solar_export)
    discharge = max(0.0, -(battery_w or 0.0))
    battery_export = min(battery_export, discharge) if battery_w is not None else 0.0
    return EnergySplit(
        solar_self_use_w=None if solar is None else round(max(0.0, solar - solar_export), 1),
        solar_export_w=None if solar is None else round(solar_export, 1),
        battery_home_w=None if battery_w is None else round(max(0.0, discharge - battery_export), 1),
        battery_export_w=None if battery_w is None else round(battery_export, 1),
    )


@dataclass
class BatteryDay(SolarDay):
    """The battery used at home and sold so far today, with their worth
    (v0.19.0): at home at the total price, sold at the spot price."""


@dataclass
class GridDay(SolarDay):
    """Bought and sold so far today, with their worth (v0.20.0): bought at
    the total price, sold at the spot price. Sold is one figure for the
    whole house, since the meter can not tell which source sells.

    ``source`` (v0.33.0): ``meter`` when both directions come from energy
    meters, ``mixed`` when one does, else ``power``."""

    source: str = "power"

    def as_dict(self) -> dict:
        return {
            "import_kwh": round(self.self_use_kwh, 2),
            "import_cost": round(self.self_use_value, 2),
            "export_kwh": round(self.export_kwh, 2),
            "export_value": round(self.export_value, 2),
            "source": self.source,
        }


@dataclass
class HourlyLoad:
    """Learns the house use per clock hour when there is no battery planner
    (which learns it itself): each hour's mean power into a LoadProfile."""

    profile: LoadProfile = field(
        default_factory=lambda: LoadProfile(
            average_kw=DEFAULT_HOUSE_LOAD_KW, min_weight=LOAD_AVERAGE_WEIGHT
        )
    )
    _hour: datetime | None = None
    _ws: float = 0.0
    _seconds: float = 0.0
    _temp_s: float = 0.0
    _temp_seconds: float = 0.0
    _last: datetime | None = None
    # The house use from the energy meters this hour (v0.52.0, kWh): each
    # part from its meter where one gave something, else from its power.
    _meter_kwh: float = 0.0
    _metered: bool = False

    def add(
        self,
        now: datetime,
        hour: datetime,
        house_w: float | None,
        temp_c: float | None,
        parts_w: dict | None = None,
        meter_kwh: dict | None = None,
    ) -> None:
        """``parts_w``: W per part (``energy_meters.power_parts``);
        ``meter_kwh``: the energy meters' increases since the last call."""
        if self._hour != hour:
            if self._hour is not None and self._seconds >= 600:
                temp = self._temp_s / self._temp_seconds if self._temp_seconds else None
                if self._metered:
                    kw = max(0.0, self._meter_kwh) / (self._seconds / 3600)
                else:
                    kw = self._ws / self._seconds / 1000
                self.profile.add(self._hour.hour, kw, temp)
            self._hour = hour
            self._ws = self._seconds = self._temp_s = self._temp_seconds = 0.0
            self._meter_kwh, self._metered = 0.0, False
            self._last = None
        seconds = 1.0
        if self._last is not None:
            seconds = max(0.0, min(MAX_SAMPLE_SECONDS, (now - self._last).total_seconds()))
        self._last = now
        if house_w is None or seconds <= 0:
            return
        self._ws += max(0.0, house_w) * seconds
        self._seconds += seconds
        meters = {k: v for k, v in (meter_kwh or {}).items() if v is not None}
        if meters or self._metered:
            self._metered = True
            energy = {
                k: meters[k] if k in meters
                else max(0.0, (parts_w or {}).get(k) or 0.0) * seconds / 3_600_000
                for k in ("solar", "charge", "discharge", "import", "export")
            }
            self._meter_kwh += (
                energy["solar"] + energy["import"] + energy["discharge"]
                - energy["export"] - energy["charge"]
            )
        if temp_c is not None:
            self._temp_s += temp_c * seconds
            self._temp_seconds += seconds


@dataclass
class PowerWhileRunning:
    """A load's typical power when it runs (kW), from its readings."""

    kw: float = DEFAULT_LOAD_KW
    seen: bool = False

    def add(self, power_w: float | None, running_w: float) -> None:
        if power_w is None or power_w < running_w:
            return
        kw = power_w / 1000
        self.kw = kw if not self.seen else round(0.95 * self.kw + 0.05 * kw, 3)
        self.seen = True
