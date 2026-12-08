"""Export and import of settings and learning (v0.87.0)."""
from __future__ import annotations

from datetime import datetime, timezone
import json

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powerpilot.const import CONF_GRID_POWER, CONF_PRICE_SENSOR, DOMAIN
from custom_components.powerpilot.data_files import DAYS, HISTORY, VERSIONS
from custom_components.powerpilot.data_transfer import (
    TransferError,
    build_export,
    check_file,
    entity_steps,
    entity_suffix,
    file_name,
    is_entity_ref,
    learning_data,
    merge_config,
    service_call,
)

NOW = datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc)


def _export(learning=True):
    return build_export(
        config={
            "name": "Old house", CONF_GRID_POWER: "sensor.old_grid", "price_vat": 25,
            "notify_services": ["mobile_app_old", "mobile_app_shared"],
            "peak_months": ["11", "12"],
            "devices": [
                {"slug": "garage", "name": "Garage", "type": "ev_charger",
                 "charger_status": "sensor.old_status", "charger_max_a": 16},
                {"slug": "solar", "name": "Solar", "type": "solar",
                 "device_power": ["sensor.shared_pv", "sensor.old_pv"]},
            ],
        },
        entities={
            "battery_min_soc": {"domain": "number", "state": "15.0"},
            "garage_mode": {"domain": "select", "state": "control"},
            "garage_quick_plan": {"domain": "switch", "state": "on"},
            "debug_log": {"domain": "switch", "state": "on"},
        },
        version="0.87.0",
        created=NOW,
        history={"hourly_load": {"x": 1}} if learning else None,
        days={"days": {"2026-12-07": {"0": {}}}} if learning else None,
        title="Old house",
    )


def test_export_holds_settings_and_learning():
    data = _export()
    assert data["format"] == "powerpilot_export" and data["parts"] == ["settings", "learning"]
    assert "name" not in data["config"]
    assert "garage_quick_plan" not in data["entities"]   # an action, not a setting
    assert data["learning"][HISTORY]["version"] == VERSIONS[HISTORY]
    assert data["learning"][DAYS]["data"]["days"]
    only = _export(learning=False)
    assert only["parts"] == ["settings"] and "learning" not in only
    assert file_name(NOW, True) == "powerpilot-settings-learning-2026-12-08.json"
    assert file_name(NOW, False) == "powerpilot-settings-2026-12-08.json"
    # The file is plain JSON.
    assert json.loads(json.dumps(data)) == data


def test_check_file():
    info = check_file(_export())
    assert info["has_learning"] and info["days"] == 1 and info["entities"] == 3
    assert info["devices"][0] == {"name": "Garage", "type": "ev_charger"}
    with pytest.raises(TransferError) as err:
        check_file({"hello": 1})
    assert err.value.code == "not_powerpilot"
    newer = _export()
    newer["format_version"] = 99
    with pytest.raises(TransferError) as err:
        check_file(newer)
    assert err.value.code == "newer_file"
    newer = _export()
    newer["learning"][HISTORY]["version"] = 99
    with pytest.raises(TransferError):
        check_file(newer)
    broken = _export()
    broken["learning"][DAYS] = {"version": 1, "data": "x"}
    with pytest.raises(TransferError):
        check_file(broken)


def test_learning_data_is_migrated():
    got = learning_data(_export())
    assert got[HISTORY] == {"hourly_load": {"x": 1}}
    assert learning_data(_export(learning=False)) == {}


def test_entity_refs():
    assert is_entity_ref("sensor.grid_power")
    assert not is_entity_ref("0.5") and not is_entity_ref("06:00") and not is_entity_ref(5)
    assert entity_suffix("abc_battery_mode", "abc") == "battery_mode"
    assert entity_suffix("other_battery_mode", "abc") is None


def test_merge_keeps_what_exists_and_this_houses_picks():
    here = {"sensor.shared_pv", "notify.mobile_app_shared"}
    current = {
        "name": "New house", CONF_GRID_POWER: "sensor.new_grid", CONF_PRICE_SENSOR: "sensor.np",
        "devices": [
            {"slug": "solar", "name": "Sol", "type": "solar", "device_power": ["sensor.new_pv"]},
            {"slug": "pump", "name": "Pump", "type": "heat_pump"},
        ],
    }
    out, missing = merge_config(current, _export()["config"], lambda r: r in here)
    assert out["name"] == "New house"                       # never from the file
    assert out[CONF_GRID_POWER] == "sensor.new_grid"         # the file's does not exist here
    assert out[CONF_PRICE_SENSOR] == "sensor.np"             # not in the file: kept
    assert out["price_vat"] == 25 and out["peak_months"] == ["11", "12"]
    assert out["notify_services"] == ["mobile_app_shared"]
    garage, solar, pump = out["devices"]
    assert garage["slug"] == "garage" and garage["charger_max_a"] == 16
    assert "charger_status" not in garage                    # to pick again
    assert solar["device_power"] == ["sensor.new_pv"]       # this house's pick
    assert solar["name"] == "Solar"
    assert pump["slug"] == "pump"                            # kept from this house
    assert missing == [{"device": "Garage", "key": "charger_status"}]


def test_merge_moving_house_keeps_everything():
    every = lambda r: True  # noqa: E731
    out, missing = merge_config({"name": "X"}, _export()["config"], every)
    assert out[CONF_GRID_POWER] == "sensor.old_grid" and missing == []
    assert out["devices"][1]["device_power"] == ["sensor.shared_pv", "sensor.old_pv"]
    assert out["notify_services"] == ["mobile_app_old", "mobile_app_shared"]


def test_entity_steps_cap_control_and_skip_bad_values():
    entities = {
        **_export()["entities"],
        "garage_quick_plan": {"domain": "switch", "state": "on"},
        "bad_number": {"domain": "number", "state": "abc"},
        "house_style": {"domain": "select", "state": "villa"},
        "gone": {"domain": "sensor", "state": "1"},
    }
    options = {"house_style": ["neon", "iso"], "garage_mode": ["read", "shadow", "control"]}
    steps = entity_steps(entities, lambda d, s: options.get(s))
    assert steps == [
        ("battery_min_soc", "number", "15.0"),
        ("debug_log", "switch", "on"),
        ("garage_mode", "select", "shadow"),
    ]
    assert service_call("number", "15.0") == ("set_value", {"value": 15.0})
    assert service_call("select", "shadow") == ("select_option", {"option": "shadow"})
    assert service_call("switch", "off") == ("turn_off", {})


# ---------- in Home Assistant ----------


def _entry(hass, title="PowerPilot"):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title=title, data={
        "name": title, CONF_GRID_POWER: "sensor.grid", "price_vat": 25,
    })
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    entry.add_to_hass(hass)
    return entry


async def test_export_then_import_round_trip(hass, hass_storage):
    from custom_components.powerpilot.data_transfer_view import (
        async_export,
        async_import,
        check_import,
    )

    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.powerpilot_simple_view_lock"}, blocking=True
    )
    exported = async_export(hass, hub, learning=True)
    assert exported["entities"]["simple_view_lock"] == {"domain": "switch", "state": "on"}
    assert "learning" in exported

    # Another house: other numbers, debug log off, a grid sensor that the
    # file does not know.
    exported["config"]["price_vat"] = 12
    exported["config"]["grid_power"] = "sensor.elsewhere"
    exported["learning"][DAYS]["data"] = {"days": {"2026-12-01": {}}}
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.powerpilot_simple_view_lock"}, blocking=True
    )
    info = check_import(hass, hub, exported)
    assert info["has_learning"] and info["missing"] == []
    result = await async_import(hass, hub, exported, {"settings", "learning"})
    await hass.async_block_till_done()
    assert result["imported"] == ["learning", "settings"]
    assert result["learning"] == [DAYS, HISTORY]
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert entry.options["price_vat"] == 12
    assert entry.options["grid_power"] == "sensor.grid"      # kept: the file's is not here
    assert hass.states.get("switch.powerpilot_simple_view_lock").state == "on"
    assert hass_storage["powerpilot.days"]["data"] == {"days": {"2026-12-01": {}}}
    # PowerPilot runs again after the import.
    assert hass.data[DOMAIN][entry.entry_id] is not hub


async def test_import_rejects_a_strange_file(hass):
    from custom_components.powerpilot.data_transfer_view import async_import

    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    with pytest.raises(TransferError):
        await async_import(hass, hub, {"format": "other"}, {"settings"})
    with pytest.raises(TransferError) as err:
        await async_import(hass, hub, _export(learning=False), set())
    assert err.value.code == "nothing"
    assert hass.data[DOMAIN][entry.entry_id] is hub          # nothing reloaded


async def test_views_for_admins_only(hass, hass_client, hass_client_no_auth, hass_read_only_access_token):
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_client()
    res = await client.get("/api/powerpilot/export?learning=1")
    assert res.status == 200
    assert "attachment" in res.headers["Content-Disposition"]
    data = await res.json()
    assert data["parts"] == ["settings", "learning"]
    res = await client.post("/api/powerpilot/import?check=1", data=json.dumps(data))
    assert res.status == 200
    assert (await res.json())["has_learning"]
    res = await client.post("/api/powerpilot/import?parts=settings", data="nonsense")
    assert res.status == 400
    reader = await hass_client_no_auth()
    auth = {"Authorization": f"Bearer {hass_read_only_access_token}"}
    assert (await reader.get("/api/powerpilot/export", headers=auth)).status == 403
    assert (await reader.post("/api/powerpilot/import", data="{}", headers=auth)).status == 403
