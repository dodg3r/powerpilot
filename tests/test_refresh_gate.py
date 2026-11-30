"""The hub refreshes at most every REFRESH_MIN_SECONDS on state changes
(v0.55.0)."""
from __future__ import annotations

from datetime import timedelta

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import (
    CONF_GRID_POWER,
    CONF_HP_RUNNING,
    CONF_SOLAR_POWER,
    DOMAIN,
)
from custom_components.powerpilot.refresh_gate import RefreshGate


def test_first_refresh_goes_at_once():
    gate = RefreshGate(2.0)
    assert gate.delay(100.0) == 0.0


def test_a_change_soon_after_waits_for_the_rest():
    gate = RefreshGate(2.0)
    gate.ran(100.0)
    assert gate.delay(100.5) == 1.5
    assert gate.delay(102.0) == 0.0
    assert gate.delay(105.0) == 0.0


def test_zero_lets_every_change_through():
    gate = RefreshGate(0)
    gate.ran(100.0)
    assert gate.delay(100.0) == 0.0


async def test_hub_takes_the_last_state_after_the_wait(hass, monkeypatch):
    monkeypatch.setattr("custom_components.powerpilot.hub.REFRESH_MIN_SECONDS", 5.0)
    hass.states.async_set("sensor.grid", "-800", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.solar", "3.0", {"unit_of_measurement": "kW"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_SOLAR_POWER: "sensor.solar",
        CONF_HP_RUNNING: None,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_house").state == "2200.0"

    # Two changes right after the setup's refresh: neither is drawn yet.
    hass.states.async_set("sensor.grid", "1000", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    hass.states.async_set("sensor.grid", "1500", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_house").state == "2200.0"

    # One refresh when the wait is over, with the last state.
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_house").state == "4500.0"
