"""House flows: sign conventions and consumption."""
from __future__ import annotations

from custom_components.powerpilot.const import (
    CONF_BATTERY_INVERT,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_GRID_EXPORT,
    CONF_GRID_INVERT,
    CONF_GRID_POWER,
    CONF_SOLAR_POWER,
)
from custom_components.powerpilot.house import (
    HouseReader,
    HouseSnapshot,
    describe,
    flow_direction,
    house_consumption_w,
    net_grid_w,
)


def test_net_grid():
    assert net_grid_w(500, None, False) == 500
    assert net_grid_w(500, None, True) == -500
    assert net_grid_w(0, 800, False) == -800
    assert net_grid_w(300, 0, False) == 300
    assert net_grid_w(None, 800, False) is None


def test_house_consumption():
    # 4 kW sun, selling 1 kW, battery charging 1 kW -> house 2 kW
    assert house_consumption_w(-1000, 4000, 1000) == 2000
    # night: buying 1.5 kW, battery discharging 0.5 kW -> house 2 kW
    assert house_consumption_w(1500, None, -500) == 2000
    assert house_consumption_w(None, 4000, 0) is None
    assert house_consumption_w(-5000, 1000, 0) == 0


def test_flow_direction():
    assert flow_direction(None) == 0
    assert flow_direction(10) == 0
    assert flow_direction(500) == 1
    assert flow_direction(-500) == -1


def test_describe():
    snap = lambda g, s, b: HouseSnapshot(g, s, b, None, None)  # noqa: E731
    assert describe(snap(None, 1000, 0)) == "no_grid"
    assert describe(snap(-800, 4000, 0)) == "solar_export"
    assert describe(snap(0, 3000, 1500)) == "solar_battery"
    assert describe(snap(0, 2000, 0)) == "solar_covers"
    assert describe(snap(0, 0, -1500)) == "battery_covers"
    assert describe(snap(3000, 0, 2000)) == "grid_battery"
    assert describe(snap(1200, 0, 0)) == "grid"


def test_describe_follows_the_largest_source():
    snap = lambda g, s, b: HouseSnapshot(g, s, b, None, None)  # noqa: E731
    # v0.15.1: 40 W of sun while the battery gives 2 kW is the battery.
    assert describe(snap(10, 40, -2000)) == "battery_covers"
    assert describe(snap(0, 800, -2000)) == "battery_solar"
    assert describe(snap(900, 0, -2000)) == "battery_grid"
    assert describe(snap(-1000, 0, -3000)) == "battery_export"
    assert describe(snap(0, 2000, -800)) == "solar_battery_help"
    assert describe(snap(1000, 2000, 0)) == "solar_grid"
    assert describe(snap(2000, 800, 0)) == "grid_solar"
    assert describe(snap(2000, 0, -800)) == "grid_battery_help"
    # A small second source is not named.
    assert describe(snap(100, 2000, 0)) == "solar_covers"


def test_describe_grid_deadband():
    snap = lambda g, s, b: HouseSnapshot(g, s, b, None, None)  # noqa: E731
    # The grid rarely sits at 0: under 50 W it neither buys nor sells.
    assert describe(snap(-40, 2000, 0)) == "solar_covers"
    assert describe(snap(-60, 2000, 0)) == "solar_export"
    assert describe(snap(40, 0, -1500)) == "battery_covers"


async def test_reader_normalises(hass):
    hass.states.async_set("sensor.grid", "-0.8", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.solar", "4200", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.batt", "-900", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "76")
    reader = HouseReader(hass, {
        CONF_GRID_POWER: "sensor.grid",
        CONF_SOLAR_POWER: "sensor.solar",
        CONF_BATTERY_POWER: "sensor.batt",
        CONF_BATTERY_INVERT: True,  # sensor reports + = discharging
        CONF_BATTERY_SOC: "sensor.soc",
    })
    snap = reader.read()
    assert snap.grid_w == -800
    assert snap.solar_w == 4200
    assert snap.battery_w == 900
    assert snap.battery_soc == 76
    assert snap.house_w == 2500


async def test_reader_export_sensor_and_invert(hass):
    hass.states.async_set("sensor.imp", "0")
    hass.states.async_set("sensor.exp", "1200")
    snap = HouseReader(hass, {
        CONF_GRID_POWER: "sensor.imp", CONF_GRID_EXPORT: "sensor.exp"
    }).read()
    assert snap.grid_w == -1200
    hass.states.async_set("sensor.net", "700")
    snap = HouseReader(hass, {CONF_GRID_POWER: "sensor.net", CONF_GRID_INVERT: True}).read()
    assert snap.grid_w == -700


async def test_reader_adds_up_several_solar_devices(hass):
    """Several solar devices (v0.13.0): their power is summed."""
    hass.states.async_set("sensor.grid", "0")
    hass.states.async_set("sensor.roof", "2.0", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.garage", "500", {"unit_of_measurement": "W"})
    reader = HouseReader(hass, {
        CONF_GRID_POWER: "sensor.grid",
        CONF_SOLAR_POWER: ["sensor.roof", "sensor.garage", "sensor.missing"],
    })
    assert reader.read().solar_w == 2500
    assert "sensor.garage" in reader.entities()


async def test_reader_battery_total_or_l1(hass):
    """v0.29.0: the battery power is L1 when L2 and L3 are set (summed);
    the separate phase sensors of v0.18.0-v0.28.0 sit beside a total."""
    for entity, value in (("sensor.b1", "1000"), ("sensor.b2", "1100"), ("sensor.b3", "1200")):
        hass.states.async_set(entity, value, {"unit_of_measurement": "W"})
    config = {
        "battery_power": "sensor.b1",
        "battery_phase_power_l2": "sensor.b2",
        "battery_phase_power_l3": "sensor.b3",
    }
    assert HouseReader(hass, config).read().battery_w == 3300
    legacy = {**config, "battery_phase_power_l1": "sensor.b1"}
    assert HouseReader(hass, legacy).read().battery_w == 1000
