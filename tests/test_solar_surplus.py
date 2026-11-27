"""Solar surplus and its worth (pure, v0.15.0)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.solar_surplus import (
    DEFAULT_LOAD_KW,
    BatteryDay,
    GridDay,
    HourlyLoad,
    PowerWhileRunning,
    SolarDay,
    effective_prices,
    split_export,
    surplus_ahead,
    surplus_by_hour,
)

TZ = timezone(timedelta(hours=1))
T0 = datetime(2026, 11, 27, 10, 0, tzinfo=TZ)


def _h(i):
    return T0 + timedelta(hours=i)


def test_surplus_is_solar_minus_house_use():
    solar = {_h(0): 3.0, _h(1): 1.0, _h(2): 0.5}
    load = {_h(0): 1.2, _h(1): 1.0, _h(2): 1.5}
    assert surplus_by_hour(solar, load) == {_h(0): 1.8}


def test_effective_price_counts_the_surplus_at_the_sale_price():
    buy = {_h(0): 2.0, _h(1): 2.0, _h(2): None}
    sell = {_h(0): 0.4, _h(1): 0.4, _h(2): 0.4}
    out = effective_prices(buy, sell, {_h(0): 4.0, _h(1): 1.0}, 2.0)
    assert out[_h(0)] == 0.4           # fully covered
    assert out[_h(1)] == 1.2           # half covered: 0.5*0.4 + 0.5*2.0
    assert out[_h(2)] is None
    # No surplus: the total price.
    assert effective_prices(buy, sell, {}, 2.0)[_h(0)] == 2.0
    # A sale price above the buy price never makes the hour dearer.
    assert effective_prices({_h(0): 0.3}, {_h(0): 0.5}, {_h(0): 5.0}, 2.0)[_h(0)] == 0.3


def test_surplus_ahead_for_the_day():
    surplus = {_h(0): 2.0, _h(1): 1.0, _h(20): 5.0}
    buy = {_h(0): 2.0, _h(1): 1.0, _h(20): 1.0}
    sell = {_h(0): 0.5, _h(1): 0.2, _h(20): 0.2}
    out = surplus_ahead(surplus, buy, sell, T0.date())
    assert out == {"kwh": 3.0, "export_value": 1.2, "self_use_value": 5.0}


def test_solar_day_adds_up_and_resets_at_midnight():
    day = SolarDay()
    day.add(T0, 2000, 1000, 2.0, 0.5)
    assert day.self_use_kwh == 0.0     # the first reading only starts the clock
    day.add(T0 + timedelta(seconds=60), 2000, 1000, 2.0, 0.5)
    assert round(day.self_use_kwh, 4) == round(2 / 60, 4)
    assert round(day.export_value, 5) == round(1 / 60 * 0.5, 5)
    # A long gap counts at most two minutes.
    day.add(T0 + timedelta(hours=1), 2000, 0, 2.0, 0.5)
    assert round(day.self_use_kwh, 4) == round(2 / 60 + 2 * 2 / 60, 4)
    day.add(T0 + timedelta(days=1), 2000, 0, 2.0, 0.5)
    assert day.as_dict()["self_use_kwh"] == 0.0


def test_hourly_load_learns_each_hour():
    learn = HourlyLoad()
    hour = T0
    for k in range(0, 3600, 60):
        learn.add(hour + timedelta(seconds=k), hour, 3000, -5.0)
    learn.add(hour + timedelta(hours=1), hour + timedelta(hours=1), 3000, -5.0)
    assert round(learn.profile.estimate(10), 2) == 3.0


def test_power_while_running():
    power = PowerWhileRunning()
    assert power.kw == DEFAULT_LOAD_KW
    power.add(100, 300)                # not running
    assert not power.seen
    power.add(1800, 300)
    assert power.kw == 1.8
    power.add(2800, 300)
    assert power.kw == 1.85


def test_export_is_solar_only_above_the_house():
    # Solar 1 kW, house 1.5 kW, battery gives 2 kW, 1.5 kW goes out: all battery.
    split = split_export(-1500, 1000, -2000, 1500)
    assert split.solar_export_w == 0.0
    assert split.solar_self_use_w == 1000.0
    assert split.battery_export_w == 1500.0
    assert split.battery_home_w == 500.0


def test_export_solar_surplus_while_battery_charges():
    # Solar 5 kW, house 1 kW, battery charges 3 kW, 1 kW goes out: all solar.
    split = split_export(-1000, 5000, 3000, 1000)
    assert split.solar_export_w == 1000.0
    assert split.solar_self_use_w == 4000.0
    assert split.battery_export_w == 0.0
    assert split.battery_home_w == 0.0


def test_export_shared_by_solar_and_battery():
    # Solar 3 kW, house 1 kW, battery gives 1 kW, 3 kW out: 2 solar, 1 battery.
    split = split_export(-3000, 3000, -1000, 1000)
    assert (split.solar_export_w, split.battery_export_w) == (2000.0, 1000.0)
    assert split.battery_home_w == 0.0


def test_split_without_battery_or_solar():
    split = split_export(-800, 2000, None, 1200)
    assert split.solar_export_w == 800.0
    assert split.battery_export_w is None and split.battery_home_w is None
    nothing = split_export(None, 2000, -500, 1000)
    assert nothing.solar_export_w is None and nothing.battery_export_w is None
    no_solar = split_export(-500, None, -2000, 1500)
    assert no_solar.solar_export_w is None
    assert (no_solar.battery_export_w, no_solar.battery_home_w) == (500.0, 1500.0)


def test_battery_day_counts_like_solar_day():
    day = BatteryDay()
    day.add(T0, 1500, 500, 2.0, 0.5)
    day.add(T0 + timedelta(seconds=60), 1500, 500, 2.0, 0.5)
    assert round(day.self_use_value, 4) == round(1.5 / 60 * 2.0, 4)
    assert round(day.export_kwh, 4) == round(0.5 / 60, 4)


def test_grid_day_bought_and_sold():
    day = GridDay()
    day.add(T0, 2000, 0, 2.0, 0.5)
    day.add(T0 + timedelta(seconds=60), 2000, 0, 2.0, 0.5)
    day.add(T0 + timedelta(seconds=120), 0, 3000, 2.0, 0.5)
    d = day.as_dict()
    assert d["import_kwh"] == round(2 / 60, 2)
    assert d["import_cost"] == round(2 / 60 * 2.0, 2)
    assert d["export_kwh"] == round(3 / 60, 2)
    assert d["export_value"] == round(3 / 60 * 0.5, 2)
    # A new day starts from zero.
    day.add(T0 + timedelta(days=1), 0, 3000, 2.0, 0.5)
    assert day.as_dict()["export_kwh"] == 0.0
