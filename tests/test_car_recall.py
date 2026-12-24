"""A car's last level from Home Assistant's history (v0.123.0). In a file of
its own: the recorder has to be set up before ``hass``."""
from __future__ import annotations

import pytest

from custom_components.powerpilot.const import CONF_CHARGER_STATUS, CONF_DEVICE_ENERGY, DOMAIN

from .test_ev_integration import PLAN, _car, _charger, _later, _setup, clock  # noqa: F401


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """conftest's, after the recorder."""
    yield


async def test_level_from_the_history_when_never_read(hass, clock):  # noqa: F811
    """The car's sensors were silent already at the update."""
    from pytest_homeassistant_custom_component.components.recorder.common import (
        async_wait_recording_done,
    )

    def energy(kwh):
        hass.states.async_set("sensor.ev_energy", str(kwh), {"unit_of_measurement": "kWh"})

    energy(100)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.tesla_soc", "66", {"unit_of_measurement": "%"})
    await hass.async_block_till_done()
    hass.states.async_set("sensor.tesla_soc", "67", {"unit_of_measurement": "%"})
    await hass.async_block_till_done()
    hass.states.async_set("sensor.tesla_soc", "unavailable")
    energy(106)
    hass.states.async_set("sensor.ev_status", "Preparing")
    await async_wait_recording_done(hass)
    entry = await _setup(hass, devices=[
        _charger(**{CONF_DEVICE_ENERGY: "sensor.ev_energy", CONF_CHARGER_STATUS: "sensor.ev_status"}),
        _car("Tesla", "tesla"),
    ])
    await async_wait_recording_done(hass)
    await _later(hass, clock, 10)
    plan = hass.states.get(PLAN).attributes
    assert plan["car"] == "Tesla" and plan["level_remembered"] is True
    # 6 kWh since: 5.4 kWh in a battery of 60 kWh.
    assert plan["level_read"] == 67 and plan["car_soc"] == 76
    memory = hass.data[DOMAIN][entry.entry_id].cars[0].car_memory
    assert memory.charged_kwh == 6
