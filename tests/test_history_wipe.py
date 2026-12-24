"""v0.68.0: delete PowerPilot's own history (Settings, administrators)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
    CONF_BATTERY_SOC,
    CONF_DEVICE_ENERGY,
    CONF_DEVICES,
    CONF_GRID_POWER,
    CONF_PRICE_SENSOR,
    DOMAIN,
)
from custom_components.powerpilot.history_wipe import (
    CATEGORIES,
    PLAN_HOUR_KEYS,
    clean_request,
    wipe_day_log,
    wipe_days,
    wipe_timed,
)
from custom_components.powerpilot.notices import Notice

HOUR = {
    "import_kwh": 1.0, "battery_kwh": -0.5, "actual": "discharge",
    "planned": "discharge", "planned_reason": "expensive_hour",
    "saving_planned": 1.2, "saving_actual": 1.0, "planned_kwh": -0.5,
    "plan_soc_start": 60.0, "plan_load_kwh": 1.5, "plan_solar_kwh": 0.0,
}


def _log():
    return {
        "2026-11-28": {"2026-11-28T08:00:00+01:00": dict(HOUR)},
        "2026-12-02": {"2026-12-02T08:00:00+01:00": dict(HOUR),
                       "2026-12-02T09:00:00+01:00": {"import_kwh": 2.0}},
        "2026-12-03": {"2026-12-03T08:00:00+01:00": dict(HOUR)},
    }


def test_clean_request():
    assert clean_request(["plan", "nope", "notices"], None) == ({"plan", "notices"}, None)
    assert clean_request("plan", "2026-12-03") == ({"plan"}, date(2026, 12, 3))
    assert clean_request(list(CATEGORIES), "")[0] == set(CATEGORIES)
    with pytest.raises(ValueError):
        clean_request(["plan"], "3 december")


def test_plan_keeps_the_measured_hour():
    days, changed = wipe_day_log(_log(), None, measured=False, plan=True)
    assert changed == 3  # the hour without a plan is not counted
    hour = days["2026-12-02"]["2026-12-02T08:00:00+01:00"]
    assert all(hour[k] is None for k in PLAN_HOUR_KEYS)
    assert hour["import_kwh"] == 1.0 and hour["actual"] == "discharge"
    assert days["2026-12-02"]["2026-12-02T09:00:00+01:00"] == {"import_kwh": 2.0}


def test_before_a_date_keeps_that_day_and_later():
    days, changed = wipe_day_log(_log(), date(2026, 12, 3), measured=True, plan=True)
    assert sorted(days) == ["2026-12-03"]
    assert changed == 3
    assert days["2026-12-03"]["2026-12-03T08:00:00+01:00"]["planned"] == "discharge"
    days, changed = wipe_day_log(_log(), date(2026, 12, 2), measured=False, plan=True)
    assert days["2026-11-28"]["2026-11-28T08:00:00+01:00"]["planned"] is None
    assert days["2026-12-02"]["2026-12-02T08:00:00+01:00"]["planned"] == "discharge"
    assert changed == 1


def test_measured_drops_the_hours_and_nothing_asked_changes_nothing():
    days, changed = wipe_day_log(_log(), None, measured=True, plan=False)
    assert days == {} and changed == 4
    days, changed = wipe_day_log(_log(), None, measured=False, plan=False)
    assert days == _log() and changed == 0


def test_plan_days():
    days = [{"date": "2026-11-30", "planned": 1}, {"date": "2026-12-01"}, {"date": "2026-12-03"}]
    assert wipe_days(days, date(2026, 12, 1)) == (days[1:], 1)
    assert wipe_days(days, None) == ([], 3)


def test_timed_rows_by_local_day():
    tz = timezone(timedelta(hours=1))
    rows = [
        # 23:30 UTC on the 1st is the 2nd locally.
        {"start": "2026-12-01T23:30:00+00:00"},
        {"start": "2026-12-01T10:00:00+01:00"},
        {"start": "broken"},
    ]
    kept, gone = wipe_timed(rows, date(2026, 12, 2), "start", lambda d: d.astimezone(tz))
    assert kept == [rows[0], rows[2]] and gone == 1
    assert wipe_timed(rows, None, "start") == ([], 3)


# ---------- the hub and the websocket ----------


async def _setup(hass):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "50")
    hass.states.async_set("sensor.nordpool", "1.0", {"unit_of_measurement": "SEK/kWh"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot",
        CONF_GRID_POWER: "sensor.grid",
        CONF_BATTERY_SOC: "sensor.soc",
        CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_BATTERY_CAPACITY: 10,
        CONF_BATTERY_MAX_CHARGE: 3,
        CONF_BATTERY_MAX_DISCHARGE: 5,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return hass.data[DOMAIN][entry.entry_id]


def _fill(hub):
    today = dt_util.now().date()
    old = today - timedelta(days=3)
    for day in (old, today):
        start = dt_util.start_of_local_day(day) + timedelta(hours=1)
        hub.day_log.add(dt_util.as_local(start), {**HOUR, "seconds": 3600})
    planner = hub.planner
    planner._days = [{"date": old.isoformat(), "planned": 1.0, "actual": 0.5, "hours": 1},
                     {"date": today.isoformat(), "planned": 2.0, "actual": 1.5, "hours": 1}]
    old_start = dt_util.start_of_local_day(old) + timedelta(hours=1)
    planner._history = [{"start": old_start.isoformat(), "planned": "charge"}]
    planner._cost_avg = 1.8
    planner.load.add(3, 4.0)
    now = dt_util.now()
    hub.recent_notices.add(now - timedelta(days=3), Notice("battery_plan", "Old", "A"), True)
    hub.recent_notices.add(now, Notice("battery_plan", "New", "B"), True)
    return today, old


async def test_delete_before_today_over_the_websocket(hass, hass_ws_client):
    hub = await _setup(hass)
    today, old = _fill(hub)
    client = await hass_ws_client(hass)
    await client.send_json({
        "id": 1, "type": "powerpilot/delete_history",
        "categories": ["plan", "notices", "battery_cost"], "before": today.isoformat(),
    })
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["before"] == today.isoformat()
    assert msg["result"]["deleted"]["plan_days"] == 1
    # The old day keeps its measured hour without the plan; today is untouched.
    old_hour = next(iter(hub.day_log.hours(old).values()))
    assert old_hour["planned"] is None and old_hour["import_kwh"] == 1.0
    assert next(iter(hub.day_log.hours(today).values()))["planned"] == "discharge"
    assert [d["date"] for d in hub.planner._days] == [today.isoformat()]
    assert hub.planner._history == []
    assert hub.planner.cost_avg is None
    # Only the battery notices this test added: from 15:00 local time the
    # hub adds its own "Prices missing" notice (no tomorrow prices here).
    assert [n["title"] for n in hub.recent_notices.items if n["event"] == "battery_plan"] == ["New"]
    # The plan sensor's kept attributes follow.
    await hass.async_block_till_done()
    plan = hass.states.get("sensor.powerpilot_battery_plan")
    if plan is not None and "days" in plan.attributes:
        assert [d["date"] for d in plan.attributes["days"]] == [today.isoformat()]


async def test_delete_everything(hass, hass_ws_client):
    hub = await _setup(hass)
    _fill(hub)
    hub.delete_history(set(CATEGORIES), None)
    assert hub.day_log.days == {}
    assert hub.planner._days == [] and hub.planner._history == []
    assert hub.recent_notices.items == []
    assert hub.planner.snapshot.load_profile == hub.planner.load.as_dict()


async def test_todays_numbers_start_over(hass):
    """v0.126.0: a wrong amount sold stayed on the page until midnight."""
    hub = await _setup(hass)
    today = dt_util.now().date()

    def fill():
        hub.grid_day.export_kwh = hub.grid_day.export_value = 1284.0
        hub.solar_day.export_kwh = 3.0

    fill()
    # Not when today is kept, nor for another kind of history.
    hub.delete_history({"measured"}, today)
    hub.delete_history({"notices"}, None)
    assert hub.grid_day.export_value == 1284.0 and hub.today_wipes == 0
    hub.delete_history({"measured"}, None)
    assert hub.grid_day.export_value == 0 and hub.solar_day.export_kwh == 0
    assert hub.today_wipes == 1
    # The hub goes on counting from now.
    hass.states.async_set("sensor.grid", "700", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert hub.problems.active() == []
    assert hub.grid_day.export_value == 0


async def test_a_devices_energy_today_starts_over(hass):
    def meter(kwh):
        hass.states.async_set("sensor.pool", str(kwh), {"unit_of_measurement": "kWh"})

    meter(100)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot",
        CONF_DEVICES: [{"slug": "pool", "name": "Pool", "type": "other",
                        CONF_DEVICE_ENERGY: "sensor.pool"}],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]

    def today():
        return float(hass.states.get("sensor.powerpilot_pool_energy_today").state)

    meter(102)
    await hass.async_block_till_done()
    assert today() == 2.0
    hub.delete_history({"measured"}, None)
    meter(102.5)
    await hass.async_block_till_done()
    assert today() == 0.5


async def test_bad_requests_and_admins_only(hass, hass_ws_client, hass_read_only_access_token):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/delete_history", "categories": ["nope"]})
    msg = await client.receive_json()
    assert not msg["success"]
    await client.send_json({
        "id": 2, "type": "powerpilot/delete_history", "categories": ["plan"], "before": "soon",
    })
    msg = await client.receive_json()
    assert not msg["success"]
    reader = await hass_ws_client(hass, hass_read_only_access_token)
    await reader.send_json({"id": 1, "type": "powerpilot/delete_history", "categories": ["plan"]})
    msg = await reader.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "unauthorized"
