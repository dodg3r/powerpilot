"""v0.51.0: home battery cycles per day."""
from __future__ import annotations

from datetime import date, timedelta

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.battery_cycles import (
    average_cycles,
    cycle_days,
    cycles,
    day_discharge_kwh,
    hour_discharge_kwh,
)
from custom_components.powerpilot.const import (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_MAX_POWER,
    CONF_BATTERY_SOC,
    CONF_GRID_POWER,
    CONF_HP_RUNNING,
    DOMAIN,
)


def test_hour_uses_the_five_minute_split():
    # Charged and discharged in the same hour: the net hides the discharge.
    hour = {"battery_kwh": 0.5, "flow_battery_load": 1.2, "flow_battery_grid": 0.3}
    assert hour_discharge_kwh(hour) == 1.5


def test_hour_falls_back_to_the_net_energy():
    assert hour_discharge_kwh({"battery_kwh": -2.0}) == 2.0
    assert hour_discharge_kwh({"battery_kwh": 1.5}) == 0.0
    assert hour_discharge_kwh({"battery_kwh": None}) is None
    assert hour_discharge_kwh(None) is None
    assert hour_discharge_kwh({"flow_battery_load": None, "flow_battery_grid": None, "battery_kwh": -1}) == 1.0


def test_day_and_cycles():
    hours = [{"battery_kwh": -2.0}, {"flow_battery_load": 3.0}, {"battery_kwh": None}, {}]
    assert day_discharge_kwh(hours) == 5.0
    assert day_discharge_kwh([{}, {"battery_kwh": None}]) is None
    assert cycles(5.0, 10.0) == 0.5
    assert cycles(25.0, 10.0) == 2.5
    assert cycles(5.0, None) is None
    assert cycles(5.0, 0) is None
    assert cycles(None, 10.0) is None


def test_cycle_days_and_average():
    today = date(2026, 11, 30)
    days = {
        date(2026, 11, 28): [{"battery_kwh": -8.0}, {"battery_kwh": -4.0}],
        date(2026, 11, 29): [{"flow_battery_load": 6.0, "flow_battery_grid": 2.0}],
        date(2026, 10, 1): [{"battery_kwh": -10.0}],  # too old
    }
    out = cycle_days(days, today, [{"battery_kwh": -3.0}], 10.0)
    assert [d["date"] for d in out] == ["2026-11-28", "2026-11-29", "2026-11-30"]
    assert [d["cycles"] for d in out] == [1.2, 0.8, 0.3]
    assert out[0]["discharged_kwh"] == 12.0
    # Today is still running: only finished days count in the average.
    assert average_cycles(out, today) == 1.0
    assert average_cycles(out[-1:], today) is None


def test_cycle_days_without_size_keeps_the_energy():
    today = date(2026, 11, 30)
    out = cycle_days({}, today, [{"battery_kwh": -3.0}], None)
    assert out == [{"date": "2026-11-30", "discharged_kwh": 3.0, "cycles": None}]
    assert cycle_days({}, today, [], 10.0) == []


async def test_cycles_sensor(hass):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "50")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_BATTERY_SOC: "sensor.soc",
        CONF_BATTERY_CAPACITY: 10,
        CONF_BATTERY_MAX_POWER: 5,
        CONF_HP_RUNNING: None,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    # No price sensor (no battery plan): the size still comes from the device.
    state = hass.states.get("sensor.powerpilot_battery_cycles_today")
    assert state is not None
    assert state.attributes["capacity_kwh"] == 10
    yesterday = dt_util.now().replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=1)
    hub.day_log.add(yesterday, {"battery_kwh": -7.5})
    data = hub.battery_cycles
    assert data["capacity_kwh"] == 10
    assert data["days"][0] == {
        "date": yesterday.date().isoformat(), "discharged_kwh": 7.5, "cycles": 0.75,
    }
    assert data["average"] == 0.75
