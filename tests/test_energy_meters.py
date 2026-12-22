"""v0.52.0: energy meters win over power sensors, heat pump Eco apart from
the pump's run state, and the restart hour keeps its first part."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.battery_hour import HourAverage
from custom_components.powerpilot.charger import ChargedToday
from custom_components.powerpilot.const import (
    CONF_BATTERY_CHARGE_ENERGY,
    CONF_BATTERY_DISCHARGE_ENERGY,
    CONF_BATTERY_POWER,
    CONF_DEVICE_ENERGY,
    CONF_DEVICES,
    CONF_GRID_POWER,
    CONF_HP_ECO,
    CONF_HP_RUNNING,
    CONF_SOLAR_POWER,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_KEYS,
    DOMAIN,
)
from custom_components.powerpilot.day_history import (
    HourMeter,
    StatIds,
    merge_hours,
    stats_hours,
)
from custom_components.powerpilot.energy_flow import FlowMeter, flow_worth, hour_flows
from custom_components.powerpilot.energy_meters import MeterSet, choose, power_parts
from custom_components.powerpilot.house import HouseSnapshot
from custom_components.powerpilot.price import PriceSettings
from custom_components.powerpilot.solar_surplus import HourlyLoad
from .panel_source import panel_text

TZ = timezone.utc
H10 = datetime(2026, 11, 30, 10, 0, tzinfo=TZ)
ROOT = Path(__file__).parent.parent / "custom_components" / "powerpilot"


def _close(a, b, tol=0.005):
    return a is not None and abs(a - b) <= tol


# ---------- energy_meters ----------


def test_meter_set_sums_devices_and_needs_a_start():
    meters = MeterSet()
    today = date(2026, 11, 30)
    assert meters.step({"sensor.a": 10.0, "sensor.b": 5.0}, today) is None
    assert meters.step({"sensor.a": 10.5, "sensor.b": 5.25}, today) == 0.75
    assert meters.step({"sensor.a": 10.5, "sensor.b": None}, today) == 0.0
    # A meter no longer set is forgotten.
    meters.step({"sensor.a": 11.0}, today)
    assert set(meters.meters) == {"sensor.a"}
    copy = MeterSet()
    copy.load(meters.dump(), today)
    assert _close(copy.step({"sensor.a": 11.2}, today), 0.2, 1e-9)
    other = MeterSet()
    other.load(meters.dump(), today + timedelta(days=1))
    assert other.meters == {}


def test_choose_takes_the_meter_and_works_out_the_house():
    power = {"solar": 0.0025, "charge": 0.0, "discharge": 1.0, "import": 2.0, "export": 0.0}
    out = choose(power, {"solar": 0.21})
    assert out["solar"] == 0.21
    assert out["metered"] == ["solar"]
    assert _close(out["house"], 0.21 + 2.0 + 1.0)
    assert out["battery"] == -1.0
    # Only one battery direction metered: the other keeps its power.
    out = choose({"charge": 0.4, "discharge": 0.1}, {"discharge": 0.3})
    assert _close(out["battery"], 0.1)
    assert out["house"] is None  # no grid
    assert power_parts({"battery": -500, "import": 100, "export": None, "solar": None}) == {
        "solar": None, "charge": 0.0, "discharge": 500.0, "import": 100.0, "export": None,
    }


# ---------- the 5-minute split ----------


def test_flow_meter_takes_the_solar_meter_over_the_power():
    meter = FlowMeter()
    # The solar power sensor says almost nothing, the meter 0.2 kWh.
    meter.count(H10, 300, {"solar": 30, "battery": 0, "import": 0, "export": 0})
    meter.add_kwh(H10 + timedelta(minutes=4), {"solar": 0.2})
    total = meter.total()
    assert _close(total["solar_load"], 0.2)
    assert _close(total["grid_load"], 0.0)


def test_flow_meter_with_only_grid_meters_counts_solar_power_too():
    meter = FlowMeter()
    meter.count(H10, 300, {"solar": 1200, "battery": 0, "import": None, "export": None})
    assert meter.total() is None
    meter.add_kwh(H10 + timedelta(minutes=2), {"import": 0.3, "export": 0.0})
    total = meter.total()
    assert _close(total["solar_load"], 0.1)
    assert _close(total["grid_load"], 0.3)


def test_hour_meter_solar_and_battery_meters_win():
    meter = HourMeter()
    vals = {"import": 1000, "export": 0, "solar": 10, "house": 1010, "battery": 0}
    for s in range(0, 3600, 60):
        now = H10 + timedelta(seconds=s)
        meter.add(now, H10, vals, 2.0, 1.0)
        meter.add_kwh(None, None, {"solar": 0.5 / 60, "discharge": 0.25 / 60}, at=now)
    done = meter.add(H10 + timedelta(hours=1), H10 + timedelta(hours=1), vals, 2.0, 1.0)
    assert _close(done["solar_kwh"], 0.5, 0.02)
    assert _close(done["battery_kwh"], -0.25, 0.02)
    # The house follows the parts: 1.0 bought + 0.5 solar + 0.25 battery.
    assert _close(done["house_kwh"], 1.75, 0.03)
    assert _close(done["flow_solar_load"], 0.5, 0.02)
    assert _close(done["flow_battery_load"], 0.25, 0.02)


def test_hour_meter_grid_meters_go_to_the_split():
    meter = HourMeter()
    vals = {"import": 100, "export": 0, "solar": 0, "house": 100, "battery": 0}
    for s in range(0, 3600, 60):
        now = H10 + timedelta(seconds=s)
        meter.add(now, H10, vals, 2.0, 1.0)
        meter.add_kwh(2.0 / 60, 0.0, at=now)
    done = meter.add(H10 + timedelta(hours=1), H10 + timedelta(hours=1), vals, 2.0, 1.0)
    assert _close(done["import_kwh"], 2.0, 0.04)
    assert _close(done["flow_grid_load"], 2.0, 0.04)
    assert _close(done["house_kwh"], 2.0, 0.04)


def test_flow_worth_prices_each_hour():
    hours = [
        {"price": 2.0, "sell": 1.0, "flow_solar_load": 1.0, "flow_solar_battery": 0.5,
         "flow_solar_grid": 2.0, "flow_battery_load": 0.4, "flow_battery_grid": 0.1},
        {"price": 1.0, "spot": 0.5, "import_kwh": 1.0, "export_kwh": 0.0, "solar_kwh": 0.5},
        {"import_kwh": None},
    ]
    out = flow_worth(hours)
    assert out["solar"] == {
        "self_use_kwh": 2.0, "export_kwh": 2.0, "self_use_value": 3.5, "export_value": 2.0,
    }
    assert out["battery"]["self_use_kwh"] == 0.4
    assert out["battery"]["export_value"] == 0.1
    assert flow_worth([{"import_kwh": None}]) is None


# ---------- restart hour (merge_hours) ----------


def test_restart_hour_keeps_its_first_part_in_the_flows():
    old = {"import_kwh": 1.0, "export_kwh": 0.0, "solar_kwh": 0.0, "battery_kwh": -0.5}
    new = {"import_kwh": 0.5, "export_kwh": 0.0, "solar_kwh": 0.0, "battery_kwh": 0.0,
           "flow_grid_load": 0.5, "flow_battery_load": 0.0}
    merged = merge_hours(old, new)
    assert merged["flow_grid_load"] == 1.5
    assert merged["flow_battery_load"] == 0.5
    flows, kind = hour_flows(merged)
    assert kind == "5min" and _close(flows["grid_load"], 1.5)
    # The other way round: the new part without its own split.
    merged = merge_hours(new, old)
    assert merged["flow_grid_load"] == 1.5


# ---------- the battery plan's hour ----------


def test_battery_plan_hour_uses_the_meters():
    hour = HourAverage(H10)
    snap = HouseSnapshot(
        grid_w=1000.0, solar_w=0.0, battery_w=0.0, battery_soc=50.0, house_w=1000.0,
    )
    for _ in range(60):
        hour.add(snap, 60.0)
    assert hour.metered() is None
    hour.add_kwh({"discharge": 1.0, "import": 1.0})
    energy = hour.metered()
    assert energy["battery"] == -1.0
    assert _close(hour.metered_w("house"), 2000.0, 1.0)
    assert _close(hour.base_w, 2000.0, 1.0)


# ---------- house use learnt without a battery plan ----------


def test_hourly_load_learns_from_the_meters():
    load = HourlyLoad()
    parts = {"solar": 0.0, "charge": 0.0, "discharge": 0.0, "import": 500.0, "export": 0.0}
    for m in range(0, 60):
        load.add(H10 + timedelta(minutes=m), H10, 500.0, None,
                 parts_w=parts, meter_kwh={"solar": 1.0 / 60})
    load.add(H10 + timedelta(hours=1), H10 + timedelta(hours=1), 500.0, None)
    # 0.5 kWh bought + 1.0 kWh solar from the meter (the power said 0).
    assert _close(load.profile.estimate(10), 1.5, 0.05)


# ---------- EV charger ----------


def test_charged_today_from_the_meter():
    counter = ChargedToday()
    assert counter.add_kwh(None, 0.0, "2026-11-30") == 0.0
    assert counter.add_kwh(1.25, 10.0, "2026-11-30") == 1.25
    assert counter.add_kwh(0.5, 20.0, "2026-12-01") == 0.5


# ---------- past days from the statistics ----------


def test_stats_hours_take_the_solar_and_battery_meters():
    start = datetime(2026, 11, 29, 10, 0, tzinfo=TZ)
    rows = {
        "sensor.price": [{"start": start, "mean": 2.0}],
        "sensor.grid": [{"start": start, "mean": 1000.0}],
        "sensor.pv": [{"start": start, "mean": 5.0}],
    }
    ids = StatIds(price="sensor.price", grid="sensor.grid", solar=["sensor.pv"],
                  solar_energy=["sensor.pv_energy"], discharge_energy="sensor.dis")
    assert ids.energy() == ["sensor.dis", "sensor.pv_energy"]
    hours = stats_hours([start], rows, ids, PriceSettings(), {
        "solar": {start: 0.4}, "discharge": {start: 0.6},
    })
    hour = hours[start]
    assert hour["solar_kwh"] == 0.4
    assert hour["battery_kwh"] == -0.6
    assert _close(hour["house_kwh"], 1.0 + 0.4 + 0.6)


# ---------- texts ----------


def _json(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def test_heat_pump_states_name_the_pump_and_eco_apart():
    for path in ("strings.json", "translations/en.json", "translations/sv.json"):
        states = _json(path)["entity"]["sensor"]["heat_pump_status"]["state"]
        assert set(states) == {"on", "off", "eco", "eco_off", "unknown"}
        # Eco standing still names the pump as stopped, Eco as on.
        assert "Eco" in states["eco_off"] and states["eco_off"].split(" · ")[0] == states["off"]
        assert states["eco"].split(" · ")[0] == states["on"]
    sv = _json("translations/sv.json")["entity"]["sensor"]["heat_pump_status"]["state"]
    assert sv["eco_off"] == "Pump står still · Eco på"


def test_battery_meter_fields_have_texts():
    keys = DEVICE_TYPE_KEYS[DEVICE_TYPE_BATTERY]
    assert CONF_BATTERY_CHARGE_ENERGY in keys and CONF_BATTERY_DISCHARGE_ENERGY in keys
    for path in ("strings.json", "translations/en.json", "translations/sv.json"):
        data = _json(path)
        for flow in ("config", "options"):
            step = data[flow]["step"]["device_battery"]
            assert CONF_BATTERY_CHARGE_ENERGY in step["data"]
            assert CONF_BATTERY_DISCHARGE_ENERGY in step["data_description"]


def test_panel_separates_pump_and_eco():
    panel = panel_text()
    assert "_hpParts(status, eco)" in panel
    # v0.117.0: no Eco reading with the control type On / off only.
    assert 'const ecoOn = eco === "hidden" ? null' in panel
    assert "this._hpParts(pump.status, this._ecoShown(pump))" in panel
    assert "d.status, d.eco)" not in panel
    assert 'eco_off: "Eco · Av"' not in panel
    assert 'eco_off: "Pump står still · Eco på"' in panel
    # The energy statistics boxes are filled by their bands at both ends.
    assert "w0" in panel and "w1" in panel


# ---------- integration ----------


async def _setup(hass, data):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_heat_pump_status_keeps_its_state_and_has_eco(hass):
    hass.states.async_set("binary_sensor.hp", "off")
    hass.states.async_set("binary_sensor.eco", "on")
    await _setup(hass, {
        "name": "PowerPilot", CONF_HP_RUNNING: "binary_sensor.hp", CONF_HP_ECO: "binary_sensor.eco",
    })
    status = hass.states.get("sensor.powerpilot_heat_pump_status")
    assert status.state == "eco_off"
    assert status.attributes["eco"] is True
    assert status.attributes["running"] is False
    house = hass.states.get("sensor.powerpilot_house")
    (pump,) = [d for d in house.attributes["devices"] if d["type"] == "heat_pump"]
    assert pump["eco"] is True


async def test_solar_and_battery_meters_are_read(hass):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.roof", "3", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.roof_energy", "100.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.bat", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.bat_in", "50000", {"unit_of_measurement": "Wh"})
    hass.states.async_set("sensor.bat_out", "40.0", {"unit_of_measurement": "kWh"})
    entry = await _setup(hass, {
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        "house_devices_moved": True,
        CONF_DEVICES: [
            {"name": "Roof", "type": "solar", "slug": "roof",
             CONF_SOLAR_POWER: "sensor.roof", CONF_DEVICE_ENERGY: "sensor.roof_energy"},
            {"name": "Battery", "type": "battery", "slug": "battery",
             CONF_BATTERY_POWER: "sensor.bat",
             CONF_BATTERY_CHARGE_ENERGY: "sensor.bat_in",
             CONF_BATTERY_DISCHARGE_ENERGY: "sensor.bat_out"},
        ],
    })
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub.energy_meter_entities() == {
        "solar": ["sensor.roof_energy"], "charge": ["sensor.bat_in"], "discharge": ["sensor.bat_out"],
    }
    assert hub.battery_metered
    hass.states.async_set("sensor.roof_energy", "100.2", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    hub.refresh()
    hass.states.async_set("sensor.bat_out", "40.3", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    hub.refresh()
    meter = hub._hour_meter
    assert _close(meter.meter_kwh["solar"], 0.2, 0.001)
    assert _close(meter.meter_kwh["discharge"], 0.3, 0.001)
    flows = hub.flows_today
    assert flows is not None
    assert _close(flows["flows"]["solar_load"], 0.2, 0.01)
    assert _close(flows["flows"]["battery_load"], 0.3, 0.01)
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["has_solar"] is True
    data = hub._history_data()
    assert "sensor.roof_energy" in data["energy_meters"]["solar"]
