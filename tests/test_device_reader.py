"""Reading an EV charger, solar, the home battery, a car or another device."""
from __future__ import annotations

from custom_components.powerpilot.const import (
    CONF_BATTERY_INVERT,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_CAR_BATTERY,
    CONF_CAR_CONNECTION,
    CONF_CAR_LOCATION,
    CONF_CAR_SOC,
    CONF_CAR_SOC_LIMIT,
    CONF_CHARGER_CURRENTS,
    CONF_CHARGER_STATUS,
    CONF_CHARGING_POWER_L2,
    CONF_CHARGING_POWER_L3,
    CONF_DEVICE_POWER,
    CONF_DEVICE_TYPE,
    CONF_SOLAR_FORECAST_TODAY,
    CONF_SOLAR_POWER,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_CAR,
    DEVICE_TYPE_EV_CHARGER,
    DEVICE_TYPE_SOLAR,
)
from custom_components.powerpilot.device_reader import DeviceReader

KW = {"unit_of_measurement": "kW"}
W = {"unit_of_measurement": "W"}


async def test_charger_adds_l2_l3_and_reads_its_status(hass):
    hass.states.async_set("sensor.l1", "2.3", KW)
    hass.states.async_set("sensor.l2", "2300", W)
    hass.states.async_set("sensor.l3", "2300", W)
    hass.states.async_set("sensor.status", "charging")
    reader = DeviceReader(hass, {
        CONF_DEVICE_TYPE: DEVICE_TYPE_EV_CHARGER,
        CONF_DEVICE_POWER: "sensor.l1",
        CONF_CHARGING_POWER_L2: "sensor.l2",
        CONF_CHARGING_POWER_L3: "sensor.l3",
        CONF_CHARGER_STATUS: "sensor.status",
    })
    snap = reader.read(now=0.0)
    assert snap.power_w == 6900.0 and snap.power_source == "sensor"
    assert snap.phase_power_w == [2300.0, 2300.0, 2300.0]
    assert snap.phase_currents == [10.0, 10.0, 10.0]
    assert snap.charger_status == "charging"
    assert reader.live_power_w() == 6900.0
    assert set(reader.entities()) >= {"sensor.l1", "sensor.l2", "sensor.l3", "sensor.status"}


async def test_charger_phase_attributes_and_one_current_sensor(hass):
    hass.states.async_set("sensor.power", "4600", {**W, "l1": 2300, "l2": 2300, "l3": 0})
    hass.states.async_set("sensor.current", "8")
    reader = DeviceReader(hass, {
        CONF_DEVICE_TYPE: DEVICE_TYPE_EV_CHARGER,
        CONF_DEVICE_POWER: "sensor.power",
        CONF_CHARGER_CURRENTS[0]: "sensor.current",
    })
    snap = reader.read(now=0.0)
    assert snap.phase_power_w == [2300.0, 2300.0, 0.0]
    # The power per phase wins over one current sensor without phases.
    assert snap.phase_currents == [10.0, 10.0, 0.0]


async def test_battery_sign_flip_and_level(hass):
    hass.states.async_set("sensor.bat", "1500", W)
    hass.states.async_set("sensor.soc", "64")
    config = {
        CONF_DEVICE_TYPE: DEVICE_TYPE_BATTERY,
        CONF_BATTERY_POWER: "sensor.bat",
        CONF_BATTERY_SOC: "sensor.soc",
    }
    assert DeviceReader(hass, config).read().power_w == 1500.0
    snap = DeviceReader(hass, {**config, CONF_BATTERY_INVERT: True}).read()
    assert snap.power_w == -1500.0 and snap.level == 64.0
    # The house view reads the battery from the house, not live per device.
    assert DeviceReader(hass, config).live_power_w() is None


async def test_solar_power_and_summed_forecasts(hass):
    hass.states.async_set("sensor.pv", "3.2", KW)
    hass.states.async_set("sensor.fc_east", "10.5")
    hass.states.async_set("sensor.fc_west", "4.5")
    reader = DeviceReader(hass, {
        CONF_DEVICE_TYPE: DEVICE_TYPE_SOLAR,
        CONF_SOLAR_POWER: "sensor.pv",
        CONF_SOLAR_FORECAST_TODAY: ["sensor.fc_east", "sensor.fc_west"],
    })
    snap = reader.read(now=0.0)
    assert snap.power_w == 3200.0
    assert snap.forecast_today_kwh == 15.0
    assert reader.live_power_w() is None


async def test_car_level_limit_and_home(hass):
    hass.states.async_set("sensor.car_soc", "55")
    hass.states.async_set("number.car_limit", "16", {"unit_of_measurement": "A"})
    hass.states.async_set("device_tracker.car", "home")
    hass.states.async_set("binary_sensor.car_plug", "on")
    config = {
        CONF_DEVICE_TYPE: DEVICE_TYPE_CAR,
        CONF_CAR_SOC: "sensor.car_soc",
        CONF_CAR_SOC_LIMIT: "number.car_limit",
        CONF_CAR_LOCATION: "device_tracker.car",
        CONF_CAR_CONNECTION: "binary_sensor.car_plug",
        CONF_CAR_BATTERY: "not a number",
    }
    snap = DeviceReader(hass, config).read()
    assert snap.level == 55.0
    # A limit in A is a current, not a level.
    assert snap.limit is None
    assert snap.capacity_kwh > 0
    assert snap.location == "home" and snap.matches
    hass.states.async_set("number.car_limit", "80", {"unit_of_measurement": "%"})
    assert DeviceReader(hass, config).read().limit == 80.0


async def test_other_device_without_sensors(hass):
    reader = DeviceReader(hass, {CONF_DEVICE_TYPE: "other"})
    snap = reader.read(now=0.0)
    assert snap.power_w is None
    assert reader.live_power_w() is None
    assert reader.entities() == []
