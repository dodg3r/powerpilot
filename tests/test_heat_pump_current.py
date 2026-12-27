"""A heat pump's power from a current sensor (v0.97.0)."""
from __future__ import annotations

from datetime import date

import pytest

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powerpilot import sensor as sensor_module
from custom_components.powerpilot.config_flow import (
    device_entities_schema,
    normalize_device_entities,
)
from custom_components.powerpilot.const import (
    CONF_DEVICES,
    CONF_HP_CURRENT,
    CONF_HP_ENERGY,
    CONF_HP_PHASES,
    CONF_HP_POWER,
    CONF_HP_POWER_FACTOR,
    CONF_HP_RUNNING,
    DOMAIN,
)
from custom_components.powerpilot.grid_energy import POWER_DAY_MAX_GAP_SECONDS, PowerDay
from custom_components.powerpilot.heat_pump import (
    HeatPumpReader,
    current_to_a,
    power_from_current,
)

A = {"unit_of_measurement": "A"}


def test_power_from_current_one_phase():
    # 10 A x 230 V x 0.95
    assert power_from_current(10, 1, 0.95) == pytest.approx(2185)
    assert power_from_current(10, 1, 1) == pytest.approx(2300)


def test_power_from_current_three_phases():
    # The current is per phase.
    assert power_from_current(5, 3, 0.95) == pytest.approx(3 * 230 * 5 * 0.95)
    # Each phase's own current wins when the sensor has them.
    assert power_from_current(5, 3, 1, [4, 5, 6]) == pytest.approx(15 * 230)
    # A single-phase pump takes the state, never the attributes.
    assert power_from_current(5, 1, 1, [4, 5, 6]) == pytest.approx(5 * 230)


def test_power_from_current_defaults_and_bad_values():
    assert power_from_current(None, 1, 0.95) is None
    assert power_from_current(-2, 1, 1) == 0
    # Missing or unusable settings fall back to 3 phases and 0.95.
    assert power_from_current(1, None, None) == pytest.approx(3 * 230 * 0.95)
    assert power_from_current(1, 1, 0) == pytest.approx(230 * 0.95)
    assert power_from_current(1, 1, 7) == pytest.approx(230 * 0.95)


def test_current_units():
    assert current_to_a(1500, "mA") == 1.5
    assert current_to_a(2, "A") == 2
    assert current_to_a(None, "A") is None


async def test_reader_power_from_current(hass):
    config = {
        CONF_HP_RUNNING: "switch.hp",
        CONF_HP_CURRENT: "sensor.hp_current",
        CONF_HP_PHASES: 1.0,
        CONF_HP_POWER_FACTOR: 0.95,
    }
    hass.states.async_set("switch.hp", "off")
    hass.states.async_set("sensor.hp_current", "10", A)
    reader = HeatPumpReader(hass, config)
    assert "sensor.hp_current" in reader.entities()
    snap = reader.read(now=0)
    assert snap.power_source == "current"
    assert snap.power_w == pytest.approx(2185)
    # A measured power overrides a running sensor that says off.
    assert snap.status == "on"
    assert reader.live_power_w() == pytest.approx(2185)
    hass.states.async_set("sensor.hp_current", "0.2", A)
    assert reader.read(now=10).status == "off"


async def test_power_sensor_wins_over_current(hass):
    config = {
        CONF_HP_RUNNING: "switch.hp",
        CONF_HP_POWER: "sensor.hp_power",
        CONF_HP_CURRENT: "sensor.hp_current",
        CONF_HP_PHASES: 1,
    }
    hass.states.async_set("switch.hp", "on")
    hass.states.async_set("sensor.hp_power", "1500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.hp_current", "10", A)
    reader = HeatPumpReader(hass, config)
    snap = reader.read(now=0)
    assert snap.power_source == "sensor"
    assert snap.power_w == 1500
    # Without a power reading the current takes over.
    hass.states.async_set("sensor.hp_power", "unavailable")
    assert reader.read(now=1).power_source == "current"


async def test_three_phase_current_attributes(hass):
    config = {CONF_HP_RUNNING: "switch.hp", CONF_HP_CURRENT: "sensor.hp_current",
              CONF_HP_PHASES: 3, CONF_HP_POWER_FACTOR: 1}
    hass.states.async_set("switch.hp", "on")
    hass.states.async_set("sensor.hp_current", "5", {**A, "L1": 4, "L2": 5, "L3": 6})
    snap = HeatPumpReader(hass, config).read(now=0)
    assert snap.power_w == pytest.approx(15 * 230)


def test_power_day_adds_up_the_power():
    day = PowerDay()
    today = date(2026, 12, 19)
    assert day.step(2000, 0, today) == 0
    # 2 kW held for 60 s
    assert day.step(2000, 60, today) == pytest.approx(2000 * 60 / 3_600_000, abs=1e-3)
    # A long gap counts only up to the limit.
    before = day.kwh
    day.step(0, 60 + 10_000, today)
    assert day.kwh - before == pytest.approx(2000 * POWER_DAY_MAX_GAP_SECONDS / 3_600_000)
    # A new day starts at 0.
    assert day.step(1000, 20_000, date(2026, 12, 20)) == 0


def test_power_day_over_a_restart():
    today = date(2026, 12, 19)
    day = PowerDay()
    day.step(3600, 0, today)
    day.step(3600, 100, today)
    saved = day.dump()
    back = PowerDay()
    back.load(saved, today)
    assert back.kwh == pytest.approx(0.1)
    other = PowerDay()
    other.load(saved, date(2026, 12, 20))
    assert other.kwh == 0


def test_setup_form_has_current_phases_and_power_factor():
    schema = device_entities_schema("heat_pump", {})
    # Grouped (Home Assistant 2024.7) or flat: the same fields.
    keys = []
    for key, field in schema.schema.items():
        inner = getattr(field, "schema", None)
        keys += [str(k) for k in inner.schema] if hasattr(inner, "schema") else [str(key)]
    for key in (CONF_HP_CURRENT, CONF_HP_PHASES, CONF_HP_POWER_FACTOR):
        assert key in keys
    data, errors = normalize_device_entities("heat_pump", {
        CONF_HP_RUNNING: "switch.hp", CONF_HP_CURRENT: "sensor.hp_current",
        CONF_HP_PHASES: 1, CONF_HP_POWER_FACTOR: 0.9,
    })
    assert errors == {}
    assert data[CONF_HP_CURRENT] == "sensor.hp_current"
    assert data[CONF_HP_PHASES] == 1.0
    assert data[CONF_HP_POWER_FACTOR] == 0.9


class _Clock:
    now = 1000.0

    def monotonic(self):
        return self.now


async def test_energy_today_from_current_without_meter(hass, monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(sensor_module, "time", clock)
    hass.states.async_set("switch.hp", "on")
    hass.states.async_set("sensor.hp_current", "10", A)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot",
        CONF_DEVICES: [{
            "name": "Heat pump", "type": "heat_pump", "slug": "vp",
            CONF_HP_RUNNING: "switch.hp", CONF_HP_CURRENT: "sensor.hp_current",
            CONF_HP_PHASES: 1, CONF_HP_POWER_FACTOR: 1,
        }],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerpilot_vp_power").state == "2300.0"
    status = hass.states.get("sensor.powerpilot_vp_status")
    assert status.attributes["power_source"] == "current"
    assert float(hass.states.get("sensor.powerpilot_vp_energy_today").state) == 0
    # 2.3 kW for 60 s, then the current changes.
    clock.now += 60
    hass.states.async_set("sensor.hp_current", "5", A)
    await hass.async_block_till_done()
    energy = hass.states.get("sensor.powerpilot_vp_energy_today")
    assert float(energy.state) == pytest.approx(2300 * 60 / 3_600_000, abs=1e-3)
    assert energy.attributes["from_power"] is True


async def test_energy_meter_wins_over_current(hass, monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(sensor_module, "time", clock)
    hass.states.async_set("switch.hp", "on")
    hass.states.async_set("sensor.hp_current", "10", A)
    hass.states.async_set("sensor.hp_energy", "100", {"unit_of_measurement": "kWh"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot",
        CONF_DEVICES: [{
            "name": "Heat pump", "type": "heat_pump", "slug": "vp",
            CONF_HP_RUNNING: "switch.hp", CONF_HP_CURRENT: "sensor.hp_current",
            CONF_HP_ENERGY: "sensor.hp_energy", CONF_HP_PHASES: 1,
        }],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    clock.now += 3600
    hass.states.async_set("sensor.hp_energy", "100.4", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    assert float(hass.states.get("sensor.powerpilot_vp_energy_today").state) == pytest.approx(0.4)
