"""v0.50.0: each heat pump and EV charger has a colour of its own."""
from __future__ import annotations

from homeassistant.data_entry_flow import FlowResultType

from custom_components.powerpilot.const import (
    CONF_DEVICE_POWER,
    CONF_DEVICES,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
)
from custom_components.powerpilot.config_flow import device_entities_schema
from custom_components.powerpilot.device_colors import (
    COLOR_NAMES,
    PALETTE,
    assign_colors,
    free_color,
    valid_color,
)
from custom_components.powerpilot.devices import clean_device, devices_from_config

from homeassistant import config_entries

from custom_components.powerpilot.const import DOMAIN


from tests.test_config_flow import _nested


async def _to_devices(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    for _ in ("user", "price", "grid", "fuse"):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _nested(result, {})
        )
    assert result["step_id"] == "devices"
    return result


async def _add_device(hass, result, name, device_type, entities):
    flow = hass.config_entries.flow
    result = await flow.async_configure(result["flow_id"], {"action": "add"})
    result = await flow.async_configure(result["flow_id"], {"name": name, "type": device_type})
    assert result["step_id"] == f"device_{device_type}"
    return await flow.async_configure(result["flow_id"], _nested(result, entities))


def test_palette_leaves_out_the_chart_colours():
    # Purple, yellow, green, turquoise, red and the level line's blue.
    taken = {"#a371f7", "#f5a623", "#3fb950", "#2bb7c4", "#f85149", "#58a6ff", "#2fbf71"}
    assert len(COLOR_NAMES) == 6
    assert not taken & set(PALETTE.values())


def test_valid_color():
    assert valid_color("pink") == "pink"
    assert valid_color("purple") is None
    assert valid_color(None) is None


def test_free_color_takes_the_first_unused():
    assert free_color([]) == "orange"
    assert free_color([{"color": "orange"}]) == "pink"
    assert free_color([{"color": "pink"}]) == "orange"
    # The device being changed does not hold its own colour.
    assert free_color([{"color": "orange"}, {"color": "pink"}], skip=0) == "orange"
    # Every colour taken: start over.
    assert free_color([{"color": c} for c in COLOR_NAMES]) == "orange"


def test_assign_colors_in_list_order_and_only_for_marked_types():
    devices = assign_colors([
        {"type": "battery", "color": "orange"},
        {"type": "heat_pump"},
        {"type": "ev_charger", "color": "orange"},
        {"type": "ev_charger", "color": "nope"},
        {"type": "solar"},
    ])
    assert "color" not in devices[0]
    assert devices[2]["color"] == "orange"
    assert devices[1]["color"] == "pink"
    assert devices[3]["color"] == "blue"
    assert "color" not in devices[4]


def test_older_setup_gets_colours():
    stored = [
        {"name": "Värmepump", "type": "heat_pump", "slug": "vp"},
        {"name": "Garage", "type": "ev_charger", "slug": "garage"},
        {"name": "Pool", "type": "other", "slug": "pool"},
    ]
    pump, charger, pool = devices_from_config({CONF_DEVICES: stored})
    assert pump["color"] == "orange"
    assert charger["color"] == "pink"
    assert "color" not in pool


def test_kept_colour_survives_cleaning():
    device = clean_device({"name": "G", "type": "ev_charger", "slug": "g", "color": "lime"})
    assert device["color"] == "lime"
    assert "color" not in clean_device({"name": "B", "type": "other", "slug": "b", "color": "lime"})


def test_colour_field_is_last_and_starts_free():
    keys = [str(k) for k in device_entities_schema("ev_charger", None, None, "blue").schema]
    assert keys[-1] == "color"
    schema = device_entities_schema("heat_pump", {"color": "sand"}, None, "blue")
    (marker,) = [k for k in schema.schema if str(k) == "color"]
    assert marker.default() == "sand"
    assert "color" not in [str(k) for k in device_entities_schema("battery").schema]


async def test_flow_gives_free_colours_and_keeps_a_pick(hass):
    result = await _to_devices(hass)
    result = await _add_device(
        hass, result, "Värmepump", "heat_pump",
        {CONF_HP_RUNNING: "switch.hp", CONF_HP_POWER: "sensor.hp_power"},
    )
    result = await _add_device(
        hass, result, "Garage", "ev_charger", {CONF_DEVICE_POWER: "sensor.ev"}
    )
    result = await _add_device(
        hass, result, "Carport", "ev_charger", {CONF_DEVICE_POWER: "sensor.ev2", "color": "lime"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"action": "done"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    pump, garage, carport = result["data"][CONF_DEVICES]
    assert pump["color"] == "orange"
    assert garage["color"] == "pink"
    assert carport["color"] == "lime"
