"""One past day over the websocket (v0.24.0)."""
from __future__ import annotations

from datetime import timedelta

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import CONF_GRID_POWER, DOMAIN


async def _setup(hass, data):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_day_from_the_day_log(hass, hass_ws_client):
    hass.states.async_set("sensor.grid", "1000", {"unit_of_measurement": "W"})
    entry = await _setup(hass, {"name": "PowerPilot", CONF_GRID_POWER: "sensor.grid"})
    hub = hass.data[DOMAIN][entry.entry_id]
    yesterday = dt_util.now().date() - timedelta(days=1)
    start = dt_util.start_of_local_day(yesterday) + timedelta(hours=8)
    hub.day_log.add(
        dt_util.as_local(start),
        {"price": 2.0, "import_kwh": 1.5, "import_cost": 3.0, "export_kwh": 0.0,
         "export_value": 0.0, "seconds": 3600},
    )

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/day", "date": yesterday.isoformat()})
    msg = await client.receive_json()
    assert msg["success"], msg
    day = msg["result"]
    assert day["date"] == yesterday.isoformat()
    assert day["today"] is False
    assert day["has_grid"] is True
    assert day["source"] == "log"
    assert day["totals"]["import_kwh"] == 1.5
    assert day["totals"]["import_cost"] == 3.0
    assert day["first_log_day"] == yesterday.isoformat()
    hours = [h for h in day["hours"] if h["source"]]
    assert len(hours) == 1 and hours[0]["price"] == 2.0

    await client.send_json({"id": 2, "type": "powerpilot/day", "date": "nope"})
    msg = await client.receive_json()
    assert not msg["success"]


async def test_day_with_only_a_price_sensor_is_empty_not_an_error(hass, hass_ws_client):
    await _setup(hass, {"name": "PowerPilot"})
    client = await hass_ws_client(hass)
    day = (dt_util.now().date() - timedelta(days=3)).isoformat()
    await client.send_json({"id": 1, "type": "powerpilot/day", "date": day})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["source"] is None
    assert msg["result"]["has_grid"] is False
    assert len(msg["result"]["hours"]) in (23, 24, 25)


async def test_the_hub_logs_a_finished_hour(hass):
    hass.states.async_set("sensor.grid", "2000", {"unit_of_measurement": "W"})
    entry = await _setup(hass, {"name": "PowerPilot", CONF_GRID_POWER: "sensor.grid"})
    hub = hass.data[DOMAIN][entry.entry_id]
    meter = hub._hour_meter
    assert meter.start is not None
    # Pretend the hour in progress started an hour ago and close it.
    first = meter.start - timedelta(hours=1)
    meter.start = first
    meter._last = first + timedelta(minutes=59)
    hub.refresh()
    hours = hub.day_log.hours(first.date())
    assert first in hours
    assert hours[first]["import_kwh"] is not None


async def test_recent_notices(hass, hass_ws_client):
    """v0.27.0: the latest notices, newest first."""
    from custom_components.powerpilot.notices import Notice

    entry = await _setup(hass, {"name": "PowerPilot"})
    hub = hass.data[DOMAIN][entry.entry_id]
    now = dt_util.now()
    hub.recent_notices.add(now - timedelta(minutes=5), Notice("battery_plan", "Battery: rest", "A"), True)
    hub.recent_notices.add(now, Notice("hard_trip", "Main fuse", "B"), False)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/notices"})
    msg = await client.receive_json()
    assert msg["success"], msg
    titles = [n["title"] for n in msg["result"]["notices"]]
    assert titles == ["Main fuse", "Battery: rest"]
    assert msg["result"]["notices"][0]["sent"] is False
    assert msg["result"]["phones"] == 0


async def test_bought_and_sold_from_energy_meters(hass):
    """v0.33.0: the grid's energy meters count bought and sold today."""
    from custom_components.powerpilot.const import (
        CONF_GRID_EXPORT_ENERGY,
        CONF_GRID_IMPORT_ENERGY,
    )

    hass.states.async_set("sensor.grid_in", "1000.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.grid_out", "200000", {"unit_of_measurement": "Wh"})
    entry = await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_IMPORT_ENERGY: "sensor.grid_in",
        CONF_GRID_EXPORT_ENERGY: "sensor.grid_out",
    })
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub.has_grid_meter
    hass.states.async_set("sensor.grid_in", "1001.5", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.grid_out", "200500", {"unit_of_measurement": "Wh"})
    await hass.async_block_till_done()
    hub.refresh()
    await hass.async_block_till_done()
    today = hub.grid_day.as_dict()
    assert today["import_kwh"] == 1.5
    assert today["export_kwh"] == 0.5
    assert today["source"] == "meter"
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["has_grid"] is True
    assert house.attributes["grid_today"]["import_kwh"] == 1.5
    assert hub._hour_meter.meter_kwh["import"] == 1.5
