"""The report on demand (v0.87.0)."""
from __future__ import annotations

from datetime import date

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.powerpilot.const import CONF_GRID_POWER, DOMAIN
from custom_components.powerpilot.month_report import KIND_EV, KIND_HEAT_PUMP, SavingsLedger
from custom_components.powerpilot.period_report import (
    MAX_DAYS,
    period_bounds,
    period_summary,
    report_csv,
    report_html,
)


def _hour(saving=None, solar=0.0, export=0.0, imported=1.0, battery=0.0):
    return {
        "price": 2.0, "sell": 1.0, "saving_actual": saving,
        "import_kwh": imported, "export_kwh": export, "import_cost": imported * 2.0,
        "export_value": export * 1.0, "solar_kwh": solar, "house_kwh": 1.0,
        "battery_kwh": battery,
    }


def _ledger():
    ledger = SavingsLedger()
    ledger.add(date(2026, 11, 3), "garage", KIND_EV, 40.0, kwh=30.0)
    ledger.add(date(2026, 11, 4), "pump", KIND_HEAT_PUMP, 1.5)
    ledger.add(date(2026, 11, 4), "pump", KIND_HEAT_PUMP, 2.0, shadow=True)
    return ledger


def test_period_bounds():
    today = date(2026, 12, 8)
    assert period_bounds("this_month", today) == (date(2026, 12, 1), today)
    assert period_bounds("last_month", today) == (date(2026, 11, 1), date(2026, 11, 30))
    assert period_bounds("custom", today, date(2026, 11, 20), date(2026, 11, 10)) == (
        date(2026, 11, 10), date(2026, 11, 20))
    assert period_bounds("custom", today, date(2026, 12, 1), date(2027, 1, 1))[1] == today
    with pytest.raises(ValueError):
        period_bounds("custom", today)
    with pytest.raises(ValueError):
        period_bounds("custom", today, date(2027, 1, 1), date(2027, 2, 1))
    with pytest.raises(ValueError):
        period_bounds("custom", today, date(2024, 1, 1), date(2026, 12, 1))
    assert MAX_DAYS == 366


def test_summary_adds_grid_solar_battery_and_devices():
    records = {
        date(2026, 11, 3): [_hour(5.0, solar=3.0, export=1.0, imported=0.0), _hour(-1.0, battery=-0.5)],
        date(2026, 11, 4): [_hour(3.0, battery=1.0, imported=2.0)],
    }
    out = period_summary(date(2026, 11, 3), date(2026, 11, 5), records, _ledger(),
                         {"garage": "Garage", "pump": "Pump"})
    assert out["start"] == "2026-11-03" and len(out["days"]) == 3
    assert out["battery"]["saving"] == 7.0
    assert out["total"] == 7.0 + 40.0 + 1.5
    assert out["grid"]["bought_kwh"] == 3.0 and out["grid"]["bought_cost"] == 6.0
    assert out["grid"]["sold_kwh"] == 1.0 and out["grid"]["net_cost"] == 5.0
    assert out["grid"]["avg_price"] == 2.0
    assert out["solar"]["produced_kwh"] == 3.0 and out["solar"]["value"] is not None
    assert out["battery"]["charged_kwh"] == 1.0 and out["battery"]["discharged_kwh"] == 0.5
    day = out["days"][0]
    assert day["devices"] == {"garage": 40.0} and day["bought_kwh"] == 1.0
    assert out["days"][2]["bought_kwh"] is None               # no data that day


def test_summary_without_battery_or_solar():
    out = period_summary(date(2026, 11, 1), date(2026, 11, 2), {}, SavingsLedger(),
                         has_battery=False, has_solar=False)
    assert out["battery"] is None and out["solar"] is None and out["grid"] is None
    assert out["total"] == 0.0 and out["since"] is None


def test_csv_in_swedish_and_english():
    records = {date(2026, 11, 3): [_hour(5.0, solar=3.0, export=1.0, imported=0.0)]}
    out = period_summary(date(2026, 11, 3), date(2026, 11, 4), records, _ledger(),
                         {"garage": "Garage; ute"})
    sv = report_csv(out, "sv", "kr", "2026-12-08 14:00")
    assert sv.startswith("﻿PowerPilot-rapport")
    assert "Sparat;Sparat totalt;46,50;kr" in sv
    assert '"Garage; ute (kr)"' in sv                      # quoted: it holds the separator
    assert "2026-11-03;45,00;5,00;40,00" in sv
    en = report_csv(out, "en-GB", "SEK", "2026-12-08 14:00")
    assert "Saved,Saved in all,46.50,SEK" in en
    assert "Bought,0.00,kWh" in en


def test_html_page_to_print():
    out = period_summary(date(2026, 11, 3), date(2026, 11, 3),
                         {date(2026, 11, 3): [_hour(5.0)]}, SavingsLedger(), {"x": "<b>"})
    page = report_html(out, "sv", "kr", "2026-12-08 14:00")
    assert page.startswith("<!DOCTYPE html>") and "Hembatteri" in page and "@media print" in page
    empty = report_html(period_summary(date(2026, 11, 3), date(2026, 11, 3), {}, SavingsLedger()),
                        "en", "kr", "x")
    assert "No data for this period." in empty


async def test_report_over_the_websocket(hass, hass_ws_client):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot",
                            data={"name": "PowerPilot", CONF_GRID_POWER: "sensor.grid"})
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "powerpilot/report", "period": "this_month",
                            "format": "csv", "language": "sv"})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["filename"].endswith(".csv")
    assert msg["result"]["content"].startswith("﻿PowerPilot-rapport")
    await client.send_json({"id": 2, "type": "powerpilot/report", "period": "custom",
                            "start": "2026-13-01", "end": "2026-11-02"})
    msg = await client.receive_json()
    assert not msg["success"]
    await client.send_json({"id": 3, "type": "powerpilot/report", "period": "last_month"})
    msg = await client.receive_json()
    assert msg["success"] and "content" not in msg["result"]
    assert "summary" in msg["result"]
