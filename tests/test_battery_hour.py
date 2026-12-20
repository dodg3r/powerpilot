"""One hour of the battery's readings (``battery_hour.py``, v0.102.2)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.battery_hour import HourAverage
from custom_components.powerpilot.house import HouseSnapshot

START = datetime(2026, 12, 20, 10, tzinfo=timezone.utc)


def _hour(battery_w=2000.0, grid_w=500.0, soc=40.0) -> HourAverage:
    hour = HourAverage(START)
    for k in range(12):
        hour.add(HouseSnapshot(grid_w, 0.0, battery_w, soc, 1500.0), 300.0,
                 at=START + timedelta(minutes=5 * (k + 1)))
    return hour


def test_power_alone_gives_the_mean_powers():
    hour = _hour()
    assert hour.measured() == (2000.0, 500.0)
    assert hour.seconds == 3600.0
    assert hour.soc_start == 40.0


def test_meters_win_over_the_power():
    hour = _hour()
    hour.add_kwh({"charge": 3.0, "discharge": 0.5, "import": 1.0, "export": 0.25})
    battery_w, grid_w = hour.measured()
    assert round(battery_w) == 2500
    assert round(grid_w) == 750


def test_a_meter_of_one_side_leaves_the_other_to_the_power():
    hour = _hour()
    hour.add_kwh({"import": 2.0})
    battery_w, grid_w = hour.measured()
    assert battery_w == 2000.0
    assert round(grid_w) == 2000


def test_quarter_prices_fall_back_on_the_hour():
    hour = HourAverage(START)
    hour.qbuy[1] = 1.5
    hour.qsell[2] = 0.4
    assert hour.quarter_prices(1.0, 0.3) == [(1.0, 0.3), (1.5, 0.3), (1.0, 0.4), (1.0, 0.3)]


def test_stored_energy_from_the_level():
    hour = _hour(soc=40.0)
    assert hour.stored_kwh(60.0, 10.0) == 2.0
    assert hour.stored_kwh(None, 10.0) is None
    assert hour.stored_kwh(60.0, 0.0) is None
    assert HourAverage(START).stored_kwh(60.0, 10.0) is None
