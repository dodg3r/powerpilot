"""The health card (v0.92.0, ``health.py``)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import (
    CONF_GRID_EXPORT_ENERGY,
    CONF_GRID_IMPORT_ENERGY,
    CONF_GRID_POWER,
    CONF_NOTIFY_SERVICES,
    CONF_PRICE_SENSOR,
    DOMAIN,
)
from custom_components.powerpilot.health import (
    STALL_KWH,
    EntityCheck,
    HealthInput,
    HealthWatch,
    MeterWatch,
    check,
    tomorrow_known,
)
from custom_components.powerpilot.notices import HEALTH_AREAS, HEALTH_TEXTS, Notifier

from .panel_source import panel_text

NOW = datetime(2026, 12, 16, 15, 0, tzinfo=timezone(timedelta(hours=1)))


def _input(**kw):
    base = {"now": NOW, "started_at": NOW - timedelta(hours=2)}
    base.update(kw)
    return HealthInput(**base)


def test_nothing_wrong():
    assert check(_input(entities=[EntityCheck("sensor.grid", "120", NOW - timedelta(minutes=1))])) == []


def test_entities_missing_and_unavailable():
    found = check(_input(entities=[
        EntityCheck("sensor.gone", None, device="garage"),
        EntityCheck("sensor.off", "unavailable", NOW - timedelta(minutes=20)),
        EntityCheck("sensor.blip", "unavailable", NOW - timedelta(minutes=3)),
        EntityCheck("sensor.none", "unknown", NOW - timedelta(minutes=30)),
        EntityCheck("sensor.none_long", "unknown", NOW - timedelta(minutes=90)),
        EntityCheck("sensor.price", "unavailable", NOW - timedelta(minutes=20), role="price"),
    ]))
    codes = [(f["code"], f["entity"], f["level"]) for f in found]
    assert ("entity_missing", "sensor.gone", "error") in codes
    assert ("entity_unavailable", "sensor.off", "warning") in codes
    assert ("entity_unavailable", "sensor.none_long", "warning") in codes
    assert ("entity_unavailable", "sensor.price", "error") in codes
    assert all(c[1] not in ("sensor.blip", "sensor.none") for c in codes)
    # Errors first.
    assert [f["level"] for f in found] == sorted((f["level"] for f in found), key=lambda x: x != "error")
    assert next(f for f in found if f["entity"] == "sensor.gone")["device"] == "garage"


def test_nothing_checked_right_after_a_start():
    found = check(_input(
        started_at=NOW - timedelta(minutes=2),
        entities=[EntityCheck("sensor.gone", None)], has_price_now=False,
    ))
    assert found == []


def test_unavailable_counts_from_the_start_at_the_latest():
    found = check(_input(
        started_at=NOW - timedelta(minutes=10),
        entities=[EntityCheck("sensor.off", "unavailable", NOW - timedelta(days=2))],
    ))
    assert found == []


def test_prices():
    assert [f["code"] for f in check(_input(price_sensor=False))] == ["no_price_sensor"]
    assert [f["code"] for f in check(_input(has_price_now=False))] == ["prices_missing"]
    assert [f["code"] for f in check(_input(has_tomorrow=False))] == ["tomorrow_missing"]
    assert check(_input(has_tomorrow=False, now=NOW.replace(hour=13))) == []


def test_weather_phones_meters_and_failures():
    found = check(_input(
        weather="weather.home", weather_hours=0, notify_missing=["mobile_app_old"],
        stalled=[{"part": "import", "entities": ["sensor.imp"], "kwh": 1.4, "since": NOW.isoformat()}],
        problems=[{"area": "ev", "error": "ValueError: x", "since": NOW.isoformat(), "last": NOW.isoformat(), "count": 3}],
    ))
    assert [f["code"] for f in found] == ["failing", "weather_no_forecast", "notify_missing", "meter_stalled"]
    assert found[2]["service"] == "notify.mobile_app_old"
    assert check(_input(weather="weather.home", weather_hours=24)) == []


def test_meter_watch():
    watch = MeterWatch()
    meters = {"import": ["sensor.imp"], "solar": []}
    t = NOW
    watch.step(t, {"import": 3000.0}, {"import": 0.0}, meters)
    for _ in range(30):  # 3 kW for 30 minutes with a meter standing still
        t += timedelta(minutes=1)
        watch.step(t, {"import": 3000.0}, {"import": 0.0}, meters)
    [stalled] = watch.stalled(meters)
    assert stalled["part"] == "import" and stalled["kwh"] >= STALL_KWH
    assert stalled["entities"] == ["sensor.imp"]
    # The meter moves: the count starts again.
    t += timedelta(minutes=1)
    watch.step(t, {"import": 3000.0}, {"import": 0.05}, meters)
    assert watch.stalled(meters) == []
    # A long gap (a restart) is no energy.
    watch.step(t + timedelta(hours=5), {"import": 3000.0}, {"import": 0.0}, meters)
    assert watch.stalled(meters) == []
    # A meter that is not read is not held against it.
    for _ in range(60):
        t += timedelta(minutes=1)
        watch.step(t, {"import": 3000.0}, {"import": None}, meters)
    assert watch.stalled(meters) == []


def test_tomorrow_known():
    starts = [NOW + timedelta(hours=h) for h in range(5)]
    assert not tomorrow_known(starts, NOW, lambda d: d)
    assert tomorrow_known(starts + [NOW + timedelta(hours=12)], NOW, lambda d: d)


async def test_health_over_the_websocket(hass, hass_ws_client):
    hass.states.async_set("sensor.grid", "1000", {"unit_of_measurement": "W"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid", CONF_PRICE_SENSOR: "sensor.nordpool",
        CONF_GRID_IMPORT_ENERGY: "sensor.gone_meter", CONF_NOTIFY_SERVICES: ["mobile_app_gone"],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    hub.started_at = dt_util.now() - timedelta(hours=1)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/health"})
    msg = await client.receive_json()
    assert msg["success"], msg
    found = {(f["code"], f.get("entity") or f.get("service")) for f in msg["result"]["findings"]}
    assert ("entity_missing", "sensor.nordpool") in found
    assert ("entity_missing", "sensor.gone_meter") in found
    assert ("prices_missing", None) in found
    assert ("notify_missing", "notify.mobile_app_gone") in found
    assert ("entity_missing", "sensor.grid") not in found


async def test_heat_pump_in_control_without_its_entity(hass):
    """v0.115.0: told in the health card, per what Control should switch."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot",
        "devices": [{"type": "heat_pump", "name": "Pump", "slug": "pump"}],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    device = hub.heat_pumps[0]

    def codes():
        return {f["code"] for f in hub.health() if f.get("device") == device.slug}

    device.settings.eco_expensive = True
    device.settings.mode = "shadow"
    device.settings.control_type = "both"
    assert codes() == set()
    device.settings.mode = "control"
    assert codes() == {"no_power_entity", "no_eco_entity"}
    device.settings.control_type = "eco"
    assert codes() == {"no_eco_entity"}
    device.settings.eco_expensive = False
    assert codes() == set()
    device.settings.control_type = "onoff"
    assert codes() == {"no_power_entity"}
    device.config["heat_pump_power_control"] = "switch.pump"
    assert "no_power_entity" not in codes()


def test_health_watch_tells_a_fault_once():
    """v0.118.0: held for two minutes, told once, again only when it was
    gone for ten and came back; warnings never."""
    red = {"code": "entity_missing", "level": "error", "entity": "sensor.a", "count": 1}
    orange = {"code": "tomorrow_missing", "level": "warning"}
    watch = HealthWatch()
    assert watch.step([red], 0, 1) == []            # still starting
    assert watch.step([red, orange], 60, 6) == []
    assert watch.step([], 120, 7) == []             # a blink starts over
    assert watch.step([red], 180, 8) == []
    assert watch.step([{**red, "count": 9}], 300, 10) == [{**red, "count": 9}]
    assert watch.step([red], 360, 11) == []
    assert watch.step([], 600, 15) == []
    assert watch.step([red], 900, 20) == []         # away five minutes: the same
    assert watch.step([], 1600, 32) == []
    assert watch.step([red], 1700, 34) == []
    assert watch.step([red], 1820, 36) == [red]     # it came back


def test_health_watch_over_a_restart():
    red = {"code": "failing", "level": "error", "area": "ev"}
    watch = HealthWatch()
    watch.step([red], 0, 10)
    assert watch.step([red], 200, 13) == [red]
    after = HealthWatch()
    after.load(watch.dump())
    assert after.step([], 0, 6) == []
    assert after.step([red], 1000, 20) == [] and after.step([red], 1200, 24) == []
    gone = HealthWatch()
    gone.load(watch.dump())
    gone.step([], 0, 70)
    gone.step([red], 60, 71)
    assert gone.step([red], 200, 74) == [red]
    gone.load("nonsense")


async def test_notice_when_the_health_turns_red(hass, monkeypatch):
    """v0.118.0: the notice names the fault, once."""
    clock = {"t": 10_000.0}
    monkeypatch.setattr("custom_components.powerpilot.notice_control.time.monotonic", lambda: clock["t"])
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", "notify_services": ["mobile_app_phone"],
        "devices": [{"type": "heat_pump", "name": "Pump", "slug": "pump"}],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hass.states.get("switch.powerpilot_notify_health").state == "on"
    hub.started_at -= timedelta(minutes=30)
    hub.heat_pumps[0].settings.mode = "control"
    for _ in range(6):
        clock["t"] += 61
        hub.refresh()
    await hass.async_block_till_done()
    assert [c.data["title"] for c in calls] == ["Something is wrong"]
    assert calls[0].data["message"].startswith("Pump: no Eco entity is picked.")
    assert hub._history_data()["health"] == ["no_eco_entity||pump|"]


def test_health_notice_names_every_part_like_the_page():
    text = panel_text()
    for lang, areas in HEALTH_AREAS.items():
        assert set(areas) == set(HEALTH_AREAS["en"])
        for key, name in areas.items():
            assert f'{key}: "{name}"' in text
    assert set(HEALTH_TEXTS["sv"]) == set(HEALTH_TEXTS["en"])
    notice = Notifier("sv").health([
        {"code": "failing", "area": "schedule:pump"},
        {"code": "failing", "area": "notify:mobile_app_x"},
        {"code": "entity_unavailable", "entity": "sensor.spot"},
        {"code": "phase_frozen", "phases": ["L1", "L2"]},
        {"code": "something_new"},
    ], {"pump": "Pumpen", "sensor.spot": "Elpris"})
    assert notice.title == "Något är fel"
    assert notice.message.startswith(
        "Schemat för Pumpen fallerar. Utskicket till notify.mobile_app_x fallerar. "
        "Prissensorn Elpris svarar inte. Huvudsäkringens mätvärde står still (L1, L2). something_new"
    )


async def test_a_wrong_unit_is_told_and_never_counted(hass):
    """v0.126.0: a power sensor picked as the sold energy meter."""
    def states(watt):
        hass.states.async_set("sensor.grid", str(watt), {"unit_of_measurement": "W"})
        hass.states.async_set("sensor.watt", str(watt), {"unit_of_measurement": "W"})

    states(20)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid",
        CONF_GRID_EXPORT_ENERGY: "sensor.watt",
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    # No meter: the grid's power counts instead.
    assert not hub.has_export_meter
    for watt in (24, 20, 25, 21, 27):
        states(watt)
        await hass.async_block_till_done()
    assert hub.grid_day.export_kwh == 0
    hub.started_at = dt_util.now() - timedelta(hours=1)
    [found] = [f for f in hub.health() if f["code"] == "wrong_unit"]
    assert found["level"] == "error" and found["entity"] == "sensor.watt"
    assert found["unit"] == "W" and found["needs"] == "kWh / Wh / MWh"
    notice = Notifier("sv").health([found], {"sensor.watt": "Effekt"})
    assert notice.message.startswith("Effekt har fel enhet (W, behöver kWh / Wh / MWh).")
    # The right sensor in its place counts as a meter.
    hass.states.async_set("sensor.watt", "20", {"unit_of_measurement": "kWh"})
    assert hub.has_export_meter
    # Both languages of the page have the text.
    assert panel_text().count("wrong_unit: [") == 2
