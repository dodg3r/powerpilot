"""One hour of the home battery's readings (pure, no Home Assistant).

``HourAverage`` gathers what the battery planner reads while an hour runs:
time-weighted mean powers, the energy meters' increases, the level at the
first reading, the prices seen and the same per quarter
(``quarter_outcome.QuarterMeter``). ``BatteryPlanner._close_hour`` turns it
into the hour's outcome.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from .energy_meters import PARTS as METER_PARTS, choose, power_parts
from .quarter_outcome import QuarterMeter

if TYPE_CHECKING:
    from .house import HouseSnapshot


@dataclass
class HourAverage:
    """Time-weighted averages of one hour's readings."""

    start: datetime
    seconds: float = 0.0
    battery: float = 0.0
    grid: float = 0.0
    house: float = 0.0
    ev: float = 0.0
    battery_s: float = 0.0
    grid_s: float = 0.0
    house_s: float = 0.0
    ev_s: float = 0.0
    temp: float = 0.0
    temp_s: float = 0.0
    # The hour's buy and sell price as seen while it ran (v0.49.0): the
    # price read at midnight only holds the new day, so the hour 23-24 used
    # to close without its price.
    price: float | None = None
    sell: float | None = None
    # The battery level at the hour's first reading (v0.49.0).
    soc_start: float | None = None
    # Energy meters (v0.52.0): kWh per part this hour (energy_meters.PARTS),
    # and the power per part (W·s) they replace.
    meter: dict = field(default_factory=dict)
    part_ws: dict = field(default_factory=dict)
    # The same per quarter, charging and discharging each on its own
    # (v0.71.0, ``quarter_outcome.py``).
    quarters: QuarterMeter | None = None
    # Each quarter's buy and sell price as seen while it ran.
    qbuy: list = field(default_factory=lambda: [None] * 4)
    qsell: list = field(default_factory=lambda: [None] * 4)

    def __post_init__(self) -> None:
        if self.quarters is None:
            self.quarters = QuarterMeter(self.start)

    def add(
        self,
        house: HouseSnapshot,
        seconds: float,
        ev_w: float | None = None,
        temp_c: float | None = None,
        at: datetime | None = None,
    ) -> None:
        self.seconds += seconds
        if self.soc_start is None and house.battery_soc is not None:
            self.soc_start = float(house.battery_soc)
        if temp_c is not None:
            self.temp += temp_c * seconds
            self.temp_s += seconds
        if ev_w is not None:
            self.ev += ev_w * seconds
            self.ev_s += seconds
        parts = power_parts(
            {
                "solar": house.solar_w,
                "battery": house.battery_w,
                "import": None if house.grid_w is None else max(0.0, house.grid_w),
                "export": None if house.grid_w is None else max(0.0, -house.grid_w),
            }
        )
        for part, w in parts.items():
            if w is not None:
                self.part_ws[part] = self.part_ws.get(part, 0.0) + w * seconds
        if at is not None:
            self.quarters.add_power(at, seconds, parts, house.battery_soc)
        if house.battery_w is not None:
            self.battery += house.battery_w * seconds
            self.battery_s += seconds
        if house.grid_w is not None:
            self.grid += house.grid_w * seconds
            self.grid_s += seconds
        if house.house_w is not None:
            self.house += house.house_w * seconds
            self.house_s += seconds

    @staticmethod
    def _avg(total: float, seconds: float) -> float | None:
        return total / seconds if seconds > 0 else None

    @property
    def battery_w(self) -> float | None:
        return self._avg(self.battery, self.battery_s)

    @property
    def grid_w(self) -> float | None:
        return self._avg(self.grid, self.grid_s)

    def add_kwh(self, meter_kwh: dict | None, at: datetime | None = None) -> None:
        """Energy meters' increases (kWh per part, v0.52.0)."""
        if at is not None:
            self.quarters.add_kwh(at, meter_kwh)
        for part, kwh in (meter_kwh or {}).items():
            if part in METER_PARTS and isinstance(kwh, (int, float)) and not isinstance(kwh, bool):
                self.meter[part] = self.meter.get(part, 0.0) + max(0.0, float(kwh))

    def metered(self) -> dict | None:
        """The hour's energy with the meters winning (``energy_meters.choose``),
        None without any meter or time."""
        if not self.meter or self.seconds <= 0:
            return None
        power = {k: v / 3_600_000 for k, v in self.part_ws.items()}
        return choose(power, self.meter)

    def metered_w(self, key: str) -> float | None:
        """A metered amount as the hour's mean power (W)."""
        energy = self.metered()
        if energy is None or energy.get(key) is None:
            return None
        return energy[key] * 3_600_000 / self.seconds

    def measured(self) -> tuple[float | None, float | None]:
        """The hour's mean battery and grid power (W), the energy meters
        winning over the power where set (v0.52.0)."""
        energy = self.metered()
        battery_w, grid_w = self.battery_w, self.grid_w
        if energy is not None:
            if energy["battery"] is not None and (
                "charge" in energy["metered"] or "discharge" in energy["metered"]
            ):
                battery_w = energy["battery"] * 3_600_000 / self.seconds
            if "import" in energy["metered"] or "export" in energy["metered"]:
                net = (energy["import"] or 0.0) - (energy["export"] or 0.0)
                grid_w = net * 3_600_000 / self.seconds
        return battery_w, grid_w

    def quarter_prices(self, price: float | None, sell: float | None) -> list:
        """Each quarter's (buy, sell) as seen while it ran, else the hour's."""
        return [
            (
                self.qbuy[k] if self.qbuy[k] is not None else price,
                self.qsell[k] if self.qsell[k] is not None else sell,
            )
            for k in range(4)
        ]

    def stored_kwh(self, soc_end: float | None, capacity_kwh: float) -> float | None:
        """The energy the battery gained (+) or lost (−) in the hour, from its
        level at the first reading and at the end (v0.49.0)."""
        if self.soc_start is None or soc_end is None or capacity_kwh <= 0:
            return None
        return (float(soc_end) - self.soc_start) / 100 * capacity_kwh

    @property
    def house_w(self) -> float | None:
        return self._avg(self.house, self.house_s)

    @property
    def temp_c(self) -> float | None:
        return self._avg(self.temp, self.temp_s)

    @property
    def base_w(self) -> float | None:
        """The house without the planned EV chargers (what the profile learns)."""
        house = self.metered_w("house")
        if house is None:
            house = self.house_w
        ev = self._avg(self.ev, self.ev_s)
        if house is None or ev is None:
            return house
        return max(0.0, house - ev)
