"""v0.86.0: PowerPilot's data files survive removing and adding the
integration (fixed names, adoption, versions)."""
from __future__ import annotations

from datetime import timedelta
import json
import os

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powerpilot import data_files
from custom_components.powerpilot.const import (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
    CONF_BATTERY_SOC,
    CONF_GRID_POWER,
    CONF_PRICE_SENSOR,
    DOMAIN,
)
from custom_components.powerpilot.data_files import (
    DAYS,
    HISTORY,
    NewerFile,
    backup_name,
    legacy_key,
    migrate,
    other_legacy,
    pick_legacy,
    store_key,
)


def test_names():
    assert store_key(HISTORY) == "powerpilot.history"
    assert store_key(DAYS) == "powerpilot.days"
    assert legacy_key(HISTORY, "abc") == "powerpilot.abc.history"
    assert backup_name("powerpilot.history", 2) == "powerpilot.history.v2.bak"
    assert backup_name("powerpilot.days", "broken") == "powerpilot.days.broken.bak"


def test_pick_legacy_prefers_own_then_newest():
    files = {
        "powerpilot.old1.history": 10.0,
        "powerpilot.old2.history": 30.0,
        "powerpilot.old2.days": 40.0,
        "powerpilot.me.history": 5.0,
        "powerpilot.history": 50.0,          # the new name is no old file
        "powerpilot.old3.history.v2.bak": 99.0,
        "core.config_entries": 1.0,
    }
    assert pick_legacy(files, HISTORY, "me") == "powerpilot.me.history"
    assert pick_legacy(files, HISTORY, "new") == "powerpilot.old2.history"
    assert pick_legacy(files, DAYS, "new") == "powerpilot.old2.days"
    assert pick_legacy({"core.restore_state": 1.0}, HISTORY, "x") is None
    assert other_legacy(files, HISTORY, "powerpilot.old2.history") == [
        "powerpilot.me.history", "powerpilot.old1.history",
    ]


def test_migrate_steps_and_newer(monkeypatch):
    assert migrate(HISTORY, 1, {"a": 1}) == {"a": 1}
    with pytest.raises(NewerFile):
        migrate(HISTORY, 99, {})
    # A future layout change: version 1 -> 2 renames a key.
    monkeypatch.setitem(data_files.VERSIONS, HISTORY, 2)
    monkeypatch.setitem(
        data_files.MIGRATIONS, HISTORY, {1: lambda d: {"b": d.get("a")}}
    )
    assert migrate(HISTORY, 1, {"a": 5}) == {"b": 5}
    assert migrate(HISTORY, 2, {"b": 6}) == {"b": 6}


def _entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
                            data={"name": "PowerPilot", CONF_GRID_POWER: "sensor.grid"})
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    entry.add_to_hass(hass)
    return entry


def _grid_day(today: str) -> dict:
    return {"days": {"grid": {"day": today, "self_use_kwh": 4.5, "export_kwh": 2.0,
                              "self_use_value": 9.0, "export_value": 1.0}}}


async def test_update_adopts_own_file_under_the_new_name(hass, hass_storage):
    from homeassistant.util import dt as dt_util

    entry = _entry(hass)
    old = f"{DOMAIN}.{entry.entry_id}.history"
    hass_storage[old] = {"version": 1, "key": old,
                         "data": _grid_day(dt_util.now().date().isoformat())}
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["grid_today"]["import_kwh"] == 4.5
    assert "powerpilot.history" in hass_storage
    assert old not in hass_storage


async def test_reinstall_adopts_the_file_an_earlier_entry_left(hass, hass_storage):
    """The integration removed and added again: the new entry finds the
    newest file of an earlier one in .storage."""
    from homeassistant.util import dt as dt_util

    entry = _entry(hass)
    folder = hass.config.path(".storage")
    os.makedirs(folder, exist_ok=True)
    for name, data in (
        ("powerpilot.gone1.history", {}),
        ("powerpilot.gone2.history", _grid_day(dt_util.now().date().isoformat())),
    ):
        hass_storage[name] = {"version": 1, "key": name, "data": data}
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            json.dump(hass_storage[name], f)
    old_time = os.path.getmtime(os.path.join(folder, "powerpilot.gone2.history")) - 60
    os.utime(os.path.join(folder, "powerpilot.gone1.history"), (old_time, old_time))
    try:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        house = hass.states.get("sensor.powerpilot_house")
        assert house.attributes["grid_today"]["import_kwh"] == 4.5
        assert "powerpilot.gone2.history" not in hass_storage
        assert "powerpilot.gone1.history" in hass_storage   # left alone
    finally:
        for name in ("powerpilot.gone1.history", "powerpilot.gone2.history"):
            if os.path.exists(os.path.join(folder, name)):
                os.remove(os.path.join(folder, name))


async def test_newer_file_is_read_and_kept(hass, hass_storage, caplog):
    from homeassistant.util import dt as dt_util

    entry = _entry(hass)
    hass_storage["powerpilot.history"] = {
        "version": 99, "key": "powerpilot.history",
        "data": {**_grid_day(dt_util.now().date().isoformat()), "future": True},
    }
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    house = hass.states.get("sensor.powerpilot_house")
    assert house.attributes["grid_today"]["import_kwh"] == 4.5
    assert "newer PowerPilot" in caplog.text


async def test_battery_learning_lives_in_the_history_file(hass, hass_storage):
    """v0.86.0: the planner's load profile and battery cost come back from
    the history file, not only from the plan sensor's restored state."""
    from .test_sensor import _price_state

    _price_state(hass)
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "50")
    profile = {"average_kw": 1.7, "hours": [1.0 + h / 10 for h in range(24)], "counts": [5] * 24}
    hass_storage["powerpilot.history"] = {
        "version": 1, "key": "powerpilot.history",
        "data": {"planner": {"load_profile": profile, "history": [], "days": [],
                             "hour_plan": None, "battery_cost_per_kwh": 0.83}},
    }
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid", CONF_BATTERY_SOC: "sensor.soc",
        CONF_PRICE_SENSOR: "sensor.nordpool", CONF_BATTERY_CAPACITY: 10,
        CONF_BATTERY_MAX_CHARGE: 3, CONF_BATTERY_MAX_DISCHARGE: 5,
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub.planner_restored
    assert hub.planner.cost_avg == pytest.approx(0.83)
    assert hub.planner.load.average_kw == pytest.approx(1.7)
    dumped = hub._history_data()["planner"]
    assert dumped["battery_cost_per_kwh"] == pytest.approx(0.83)
    assert dumped["load_profile"]["average_kw"] == pytest.approx(1.7)
