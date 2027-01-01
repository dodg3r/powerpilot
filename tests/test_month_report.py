"""What PowerPilot saved per month, per device (v0.85.0)."""
from __future__ import annotations

from datetime import date

from custom_components.powerpilot.month_report import (
    KIND_EV,
    KIND_HEAT_PUMP,
    SavingsLedger,
    month_days,
    month_summary,
    months_offered,
    notice_due,
    previous_month,
)
from custom_components.powerpilot.notices import EVENT_MONTHLY_REPORT, Notifier


def _hour(saving=None, solar_load=0.0, solar_grid=0.0):
    return {
        "price": 2.0, "sell": 1.0, "saving_actual": saving,
        "import_kwh": 0.0 if solar_load else 1.0, "export_kwh": solar_grid,
        "solar_kwh": solar_load + solar_grid,
        "house_kwh": solar_load or 1.0, "battery_kwh": 0.0,
    }


def _ledger():
    ledger = SavingsLedger()
    ledger.add(date(2026, 11, 3), "garage", KIND_EV, 40.0, kwh=30.0)
    ledger.add(date(2026, 11, 3), "pump", KIND_HEAT_PUMP, 1.5)
    ledger.add(date(2026, 11, 4), "pump", KIND_HEAT_PUMP, 2.0, shadow=True)
    ledger.add(date(2026, 10, 30), "garage", KIND_EV, 99.0)
    return ledger


def test_month_days_and_months():
    assert len(month_days("2026-02")) == 28
    assert month_days("bad") == []
    assert previous_month(date(2026, 1, 1)) == "2025-12"
    assert months_offered(date(2026, 12, 8), "2026-10-05") == ["2026-12", "2026-11", "2026-10"]
    assert len(months_offered(date(2026, 12, 8), "2020-01-01")) == 12


def test_summary_adds_the_battery_devices_and_solar():
    records = {
        date(2026, 11, 3): [_hour(5.0, solar_load=2.0, solar_grid=1.0), _hour(-1.0)],
        date(2026, 11, 4): [_hour(3.0)],
    }
    out = month_summary("2026-11", records, _ledger(), {"garage": "Garage", "pump": "Pump"},
                        date(2026, 12, 8))
    assert out["battery"] == 7.0
    assert [d["slug"] for d in out["devices"]] == ["garage", "pump"]
    assert out["devices"][0]["saving"] == 40.0 and out["devices"][0]["kwh"] == 30.0
    assert out["devices"][1]["saving"] == 1.5 and out["devices"][1]["shadow"] == 2.0
    # Shadow and solar are not in the total.
    assert out["total"] == 48.5
    assert out["solar_value"] == 2.0 * 2.0 + 1.0 * 1.0
    assert out["since"] == "2026-11-03"
    assert out["complete"]
    assert out["days"][2] == {
        "date": "2026-11-03", "total": 4.0 + 40.0 + 1.5, "seen": True,
        "battery": 4.0, "devices": {"garage": 40.0, "pump": 1.5},
    }
    # A day with only Shadow counted is seen, its saving 0.
    assert out["days"][3]["seen"] and out["days"][3]["devices"] == {"pump": 0.0}
    assert out["days"][0] == {"date": "2026-11-01", "total": 0.0, "seen": False,
                              "battery": None, "devices": {}}


def test_no_battery_no_solar():
    out = month_summary("2026-11", {}, SavingsLedger(), today=date(2026, 11, 20),
                        has_battery=False, has_solar=False)
    assert out["battery"] is None and out["solar_value"] is None
    assert out["total"] == 0.0 and out["since"] is None and not out["complete"]
    assert len(out["days"]) == 20
    assert all(d["battery"] is None and not d["seen"] for d in out["days"])


def test_ledger_round_trip_and_wipe():
    ledger = _ledger()
    ledger.reported = "2026-10"
    other = SavingsLedger()
    other.load(ledger.dump())
    assert other.days == ledger.days and other.reported == "2026-10"
    assert other.wipe(date(2026, 11, 1)) == 1
    assert other.first_day == "2026-11-03"
    assert other.wipe() == 2


def test_notice_once_on_the_first_from_eight():
    assert notice_due(date(2026, 12, 1), 7, None) is None
    assert notice_due(date(2026, 12, 1), 8, None) == "2026-11"
    assert notice_due(date(2026, 12, 1), 20, "2026-11") is None
    assert notice_due(date(2026, 12, 2), 9, None) is None


def test_notice_text():
    records = {date(2026, 11, 3): [_hour(5.0, solar_load=2.0)]}
    report = month_summary("2026-11", records, _ledger(), {"garage": "Garage", "pump": "Pump"},
                           date(2026, 12, 1))
    sv = Notifier("sv").monthly_report(report)
    assert sv.event == EVENT_MONTHLY_REPORT
    assert sv.title == "November 2026: PowerPilot sparade 46 kr"
    assert "Hembatteri 5 kr" in sv.message and "Garage 40 kr" in sv.message
    assert "Pump 2 kr (uppskattat)" in sv.message
    assert "Pump hade sparat 2 kr (Skugga)" in sv.message
    assert "Solelen var värd 4 kr." in sv.message
    en = Notifier("en").monthly_report({"month": "2026-11", "total": 0, "devices": []})
    assert en.message == "Nothing to count yet."


# ---------- In Home Assistant ----------

from datetime import datetime, timedelta  # noqa: E402

from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from homeassistant.util import dt as dt_util  # noqa: E402

from custom_components.powerpilot.const import (  # noqa: E402
    CONF_CHARGER_STATUS,
    CONF_DEVICE_POWER,
    CONF_DEVICES,
    CONF_GRID_POWER,
    CONF_HP_RUNNING,
    DOMAIN,
)
from custom_components.powerpilot.ev_saving import EvSession  # noqa: E402


async def _setup(hass, data):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return hass.data[DOMAIN][entry.entry_id]


async def test_month_over_the_websocket_and_the_sensor(hass, hass_ws_client):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hub = await _setup(hass, {"name": "PowerPilot", CONF_GRID_POWER: "sensor.grid"})
    today = dt_util.now().date()
    hub.savings.add(today, "garage", KIND_EV, 12.0, kwh=10.0)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/month"})
    msg = await client.receive_json()
    assert msg["success"], msg
    report = msg["result"]
    assert report["month"] == f"{today.year:04d}-{today.month:02d}"
    assert report["devices"][0]["saving"] == 12.0
    assert report["total"] == 12.0
    assert report["months"][0] == report["month"]
    await client.send_json({"id": 2, "type": "powerpilot/month", "month": "nope"})
    assert not (await client.receive_json())["success"]
    assert hass.states.get("sensor.powerpilot_month_saving") is not None


async def test_the_monthly_notice_goes_once_on_the_first(hass):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hub = await _setup(hass, {"name": "PowerPilot", CONF_GRID_POWER: "sensor.grid"})
    first = dt_util.as_local(dt_util.now()).replace(day=1, hour=9, minute=0)
    last_month = (first - timedelta(days=3)).date()
    hub.savings.add(last_month, "garage", KIND_EV, 30.0)
    # Run on a 1st, the setup above has already looked (with nothing counted).
    hub.savings.reported = None
    hub._send_month_notice(first)
    events = [n for n in hub.recent_notices.dump() if n["event"] == "monthly_report"]
    assert len(events) == 1 and "30" in events[0]["title"]
    hub._send_month_notice(first + timedelta(hours=1))
    assert len([n for n in hub.recent_notices.dump() if n["event"] == "monthly_report"]) == 1
    assert hub.savings.reported == previous_month(first.date())
    assert hub._history_data()["savings"]["reported"] == hub.savings.reported


async def test_an_ev_session_in_control_is_booked_when_it_ends(hass):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.ev_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.ev_status", "disconnected")
    hub = await _setup(hass, {
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid",
        CONF_DEVICES: [{
            "name": "Garage", "type": "ev_charger", "slug": "garage",
            CONF_DEVICE_POWER: "sensor.ev_power", CONF_CHARGER_STATUS: "sensor.ev_status",
        }],
    })
    device = hub.ev_chargers[0]
    now = dt_util.as_local(dt_util.now())
    plug = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=4)
    # The day log's hours: the evening dear, the night cheap.
    for k in range(4):
        start = plug + timedelta(hours=k)
        hub.day_log.add(start, {"price": 3.0 if k < 2 else 1.0, "sell": 0.5,
                                "export_kwh": 0.0, "solar_kwh": 0.0, "seconds": 3600})
    session = EvSession()
    session.begin(plug)
    session.hours = {(plug + timedelta(hours=3)).isoformat(): 10.0}
    session.controlled = True
    hub._end_session(device, session, now)
    entry = hub.savings.days[now.date().isoformat()]["garage"]
    # At once: 10 kWh at 11 kW in the first hour at 3.0; as it was at 1.0.
    assert entry["kind"] == KIND_EV and entry["saving"] == 20.0 and entry["kwh"] == 10.0
    # Read / Shadow sessions are not booked.
    hub.savings.days.clear()
    session.begin(plug)
    session.hours = {(plug + timedelta(hours=3)).isoformat(): 10.0}
    hub._end_session(device, session, now)
    assert hub.savings.days == {}
    # The plug edge starts a session (the charger's status words).
    hass.states.async_set("sensor.ev_status", "charging")
    await hass.async_block_till_done()
    hub.refresh()
    assert hub.ev_sessions["garage"].active or not device.connected


async def test_eco_estimate_is_booked_per_hour(hass):
    hass.states.async_set("switch.hp", "on")
    hub = await _setup(hass, {"name": "PowerPilot", CONF_HP_RUNNING: "switch.hp"})
    pump = hub.heat_pumps[0]
    pump.settings.mode = "shadow"
    eco = datetime(2026, 11, 3, 17, tzinfo=dt_util.DEFAULT_TIME_ZONE)
    pump.eco_seen = {eco}
    hub._book_eco_hour(eco, 4.0)                       # 0.2 kWh less at 4 kr
    hub._book_eco_hour(eco + timedelta(hours=1), 1.0)  # 0.5 kWh more at 1 kr
    entry = hub.savings.days["2026-11-03"][pump.slug]
    assert entry["kind"] == KIND_HEAT_PUMP
    assert entry["saving"] == 0.0
    assert round(entry["shadow"], 2) == round(0.2 * 4.0 - 0.5 * 1.0, 2)
