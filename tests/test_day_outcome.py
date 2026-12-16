"""Plan against outcome for the whole house per day (v0.92.0)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import DOMAIN
from custom_components.powerpilot.day_history import DayLog, clean_hour, merge_hours
from custom_components.powerpilot.day_outcome import (
    KIND_EV,
    KIND_HEAT_PUMP,
    DeviceHours,
    clean_devices,
    merge_devices,
    summarize,
    without_plan,
)
from custom_components.powerpilot.history_wipe import wipe_day_log

from .test_ev_integration import _select, _setup

TZ = timezone(timedelta(hours=1))
H0 = datetime(2026, 12, 15, 10, 0, tzinfo=TZ)


def test_device_hours_measure_the_hour_and_keep_its_plan():
    meter = DeviceHours()
    reading = {
        "garage": {"kind": KIND_EV, "power_w": 7200.0, "plan_kwh": 7.2},
        "pump": {"kind": KIND_HEAT_PUMP, "power_w": 1000.0, "plan_eco": True, "eco": True},
        "car": {"kind": "car", "power_w": 1.0},
    }
    assert meter.add(H0, H0, reading) is None
    for minute in range(1, 61):
        now = H0 + timedelta(minutes=minute)
        hour = H0 + timedelta(hours=1) if minute == 60 else H0
        later = dict(reading)
        # The plan changes during the hour: the hour keeps the first.
        later["garage"] = {**reading["garage"], "plan_kwh": 1.0}
        # Eco off for the last 20 minutes.
        later["pump"] = {**reading["pump"], "eco": minute <= 40}
        done = meter.add(now, hour, later)
    start, devices = done
    assert start == H0
    assert set(devices) == {"garage", "pump"}
    assert devices["garage"]["plan_kwh"] == 7.2
    assert abs(devices["garage"]["kwh"] - 7.2) < 0.01
    assert devices["pump"]["plan_eco"] is True
    assert abs(devices["pump"]["eco"] - 40 / 60) < 0.01


def test_no_power_is_no_energy():
    meter = DeviceHours()
    meter.add(H0, H0, {"g": {"kind": KIND_EV, "power_w": None, "plan_kwh": None}})
    meter.add(H0 + timedelta(minutes=5), H0, {"g": {"kind": KIND_EV, "power_w": None}})
    assert meter.finish() == {"g": {"kind": KIND_EV, "kwh": None, "plan_kwh": None, "plan_eco": None, "eco": None}}


def test_devices_in_the_day_log():
    record = clean_hour({"price": 1.0, "devices": {
        "g": {"kind": KIND_EV, "kwh": 2.0, "plan_kwh": 3.0}, "x": {"kind": "nope"}, 5: {},
    }})
    assert record["devices"] == {"g": {"kind": KIND_EV, "kwh": 2.0, "plan_kwh": 3.0, "plan_eco": None, "eco": None}}
    assert clean_devices("nope") is None
    # A restart in the middle of the hour: the energy added up, the plan kept.
    merged = merge_hours(
        {"devices": {"g": {"kind": KIND_EV, "kwh": 1.0, "plan_kwh": 3.0}}},
        {"devices": {"g": {"kind": KIND_EV, "kwh": 0.5, "plan_kwh": 0.0}}},
    )
    assert merged["devices"]["g"]["kwh"] == 1.5 and merged["devices"]["g"]["plan_kwh"] == 3.0
    assert merge_devices(None, None) is None
    log = DayLog()
    log.add(H0, {"price": 1.0, "devices": {"g": {"kind": KIND_EV, "kwh": 2.0, "plan_kwh": 3.0}}})
    assert log.hours(H0.date())[H0]["devices"]["g"]["kwh"] == 2.0


def test_delete_history_plan_also_takes_the_devices_plan():
    days = {"2026-12-15": {H0.isoformat(): {"price": 1.0, "devices": {
        "g": {"kind": KIND_EV, "kwh": 2.0, "plan_kwh": 3.0},
        "p": {"kind": KIND_HEAT_PUMP, "kwh": 1.0, "plan_eco": True, "eco": 1.0},
    }}}}
    out, changed = wipe_day_log(days, None, measured=False, plan=True)
    assert changed == 1
    devices = out["2026-12-15"][H0.isoformat()]["devices"]
    assert devices["g"]["plan_kwh"] is None and devices["g"]["kwh"] == 2.0
    assert devices["p"]["plan_eco"] is None and devices["p"]["eco"] == 1.0
    assert without_plan(None) is None


def _hour(**kw):
    base = {"price": 2.0}
    base.update(kw)
    return base


def test_summarize_the_day():
    hours = {
        H0: _hour(saving_planned=1.0, saving_actual=0.6, plan_solar_kwh=3.0, solar_kwh=1.5,
                  plan_load_kwh=1.0, house_kwh=9.0, devices={
                      "g": {"kind": KIND_EV, "kwh": 7.0, "plan_kwh": 0.0},
                      "p": {"kind": KIND_HEAT_PUMP, "kwh": 1.0, "plan_eco": True, "eco": 0.2},
                  }),
        H0 + timedelta(hours=1): _hour(price=1.0, saving_planned=0.5, saving_actual=0.5,
                                       plan_solar_kwh=2.0, solar_kwh=2.0, plan_load_kwh=1.0, house_kwh=1.0, devices={
                                           "g": {"kind": KIND_EV, "kwh": 0.0, "plan_kwh": 7.0},
                                           "p": {"kind": KIND_HEAT_PUMP, "kwh": 1.0, "plan_eco": False, "eco": 1.0},
                                       }),
    }
    out = summarize(hours, {"g": "Garage", "p": "Pump"})
    assert out["hours"] == 2
    assert out["battery"] == {"planned": 1.5, "actual": 1.1, "hours": 2}
    assert out["solar"] == {"planned": 5.0, "actual": 3.5, "money": -3.0}
    # The charger with a plan is left out of the house use.
    assert out["house"] == {"planned": 2.0, "actual": 3.0, "money": -2.0}
    garage = next(d for d in out["devices"] if d["slug"] == "g")
    assert garage["kwh"] == 7.0 and garage["planned_kwh"] == 7.0
    assert garage["cost"] == 14.0 and garage["planned_cost"] == 7.0
    pump = next(d for d in out["devices"] if d["slug"] == "p")
    assert (pump["eco_planned"], pump["eco_held"], pump["eco_missed"], pump["eco_extra"]) == (1, 1, 1, 1)
    codes = [r["code"] for r in out["reasons"]]
    # The largest effect in money first, Eco last.
    assert codes == ["ev_moved", "solar_less", "house_more", "eco_missed", "eco_extra"]
    assert out["reasons"][0] == {"code": "ev_moved", "slug": "g", "name": "Garage", "money": -7.0}


def test_summarize_without_plans():
    out = summarize({H0: _hour(house_kwh=1.0, solar_kwh=2.0)})
    assert out == {"hours": 1, "battery": None, "solar": None, "house": None, "devices": [], "reasons": []}
    assert summarize({})["hours"] == 0


async def test_outcome_over_the_websocket_and_charger_readings(hass, hass_ws_client):
    entry = await _setup(hass)
    hub = hass.data[DOMAIN][entry.entry_id]
    await _select(hass, "select.powerpilot_garage_mode", "shadow")
    readings = hub._device_readings(dt_util.now().replace(minute=0, second=0, microsecond=0))
    assert readings["garage"]["kind"] == KIND_EV
    assert readings["garage"]["plan_kwh"] is not None  # Shadow plans
    assert "volvo" not in readings
    yesterday = dt_util.now().date() - timedelta(days=1)
    start = dt_util.start_of_local_day(yesterday) + timedelta(hours=3)
    hub.day_log.add(dt_util.as_local(start), {
        "price": 1.0, "house_kwh": 8.0, "plan_load_kwh": 1.0, "seconds": 3600,
        "devices": {"garage": {"kind": KIND_EV, "kwh": 7.0, "plan_kwh": 7.0}},
    })
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/outcome", "date": yesterday.isoformat()})
    msg = await client.receive_json()
    assert msg["success"], msg
    result = msg["result"]
    assert result["hours"] == 1 and result["today"] is False
    assert result["devices"][0]["name"] == "Garage"
    assert result["house"] == {"planned": 1.0, "actual": 1.0, "money": 0.0}
    assert result["reasons"] == []
    await client.send_json({"id": 2, "type": "powerpilot/outcome", "date": "nope"})
    assert not (await client.receive_json())["success"]


async def test_a_finished_hour_keeps_the_devices(hass):
    entry = await _setup(hass)
    hub = hass.data[DOMAIN][entry.entry_id]
    await _select(hass, "select.powerpilot_garage_mode", "shadow")
    hass.states.async_set("sensor.ev_power", "3600", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    hour = dt_util.start_of_local_day(dt_util.now().date() - timedelta(days=1)) + timedelta(hours=5)
    hub._hour_meter = type(hub._hour_meter)()
    hub._device_hours = DeviceHours()
    for minute in range(0, 61):
        now = hour + timedelta(minutes=minute)
        hub._update_day_log(now, hour + timedelta(hours=minute // 60), {})
    record = hub.day_log.hours(dt_util.as_local(hour).date())[dt_util.as_local(hour)]
    garage = record["devices"]["garage"]
    assert garage["kind"] == KIND_EV
    assert abs(garage["kwh"] - 3.6) < 0.01
