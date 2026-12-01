"""Live values for the page over the websocket (v0.57.0)."""
from __future__ import annotations

from datetime import timedelta

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.util import dt as dt_util

from custom_components.powerpilot import live_view
from custom_components.powerpilot.const import (
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_POWER,
    CONF_DEVICES,
    CONF_GRID_POWER,
    CONF_SOLAR_POWER,
    DOMAIN,
)
from custom_components.powerpilot.house import HouseSnapshot
from custom_components.powerpilot.live import live_values


def test_live_values_from_the_house_and_devices():
    snap = HouseSnapshot(grid_w=-1200.0, solar_w=3000.0, battery_w=None, battery_soc=None, house_w=1800.0)
    values = live_values(snap, {"garage": 7200.0, "pool": None})
    assert values["grid_w"] == -1200.0
    assert values["export_w"] == 1200.0
    assert values["solar_w"] == 3000.0
    assert values["house_w"] == 1800.0
    assert values["devices"] == {"garage": 7200.0, "pool": None}
    empty = live_values(None, {})
    assert empty["grid_w"] is None and empty["export_w"] is None and empty["devices"] == {}
    assert live_values(HouseSnapshot(500.0, None, None, None, 500.0), {})["export_w"] == 0.0


async def _setup(hass, data):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_live_follows_the_meters_at_most_once_a_second(hass, hass_ws_client, monkeypatch):
    hass.states.async_set("sensor.grid", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.solar", "0.5", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.ev_power", "7.2", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.pool_energy", "50", {"unit_of_measurement": "kWh"})
    await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_SOLAR_POWER: "sensor.solar",
        CONF_DEVICES: [
            {"name": "Garage", "type": "ev_charger", "slug": "garage", CONF_DEVICE_POWER: "sensor.ev_power"},
            {"name": "Pool", "type": "other", "slug": "pool", CONF_DEVICE_ENERGY: "sensor.pool_energy"},
        ],
    })
    clock = [1000.0]
    monkeypatch.setattr(live_view.time, "monotonic", lambda: clock[0])

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/live"})
    msg = await client.receive_json()
    assert msg["success"], msg
    msg = await client.receive_json()
    first = msg["event"]
    assert first["grid_w"] == 1000.0
    assert first["solar_w"] == 500.0
    assert first["house_w"] == 1500.0
    assert first["devices"]["garage"] == 7200.0
    # No power sensor: the power from the last refresh.
    assert "pool" in first["devices"]

    # Inside the second: held, then sent once with the last value.
    hass.states.async_set("sensor.grid", "1100", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.grid", "1200", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    clock[0] += 1.0
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    msg = await client.receive_json()
    assert msg["event"]["grid_w"] == 1200.0

    # After the second: at once; the EV charger's power too.
    clock[0] += 5.0
    hass.states.async_set("sensor.ev_power", "3.6", {"unit_of_measurement": "kW"})
    await hass.async_block_till_done()
    msg = await client.receive_json()
    assert msg["event"]["devices"]["garage"] == 3600.0

    await client.send_json({"id": 2, "type": "unsubscribe_events", "subscription": 1})
    msg = await client.receive_json()
    assert msg["success"], msg


async def test_live_without_powerpilot_is_an_error(hass, hass_ws_client):
    from custom_components.powerpilot.day_view import async_register

    async_register(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/live"})
    msg = await client.receive_json()
    assert not msg["success"]
