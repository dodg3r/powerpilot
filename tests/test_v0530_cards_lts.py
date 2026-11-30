"""v0.53.0: dashboard cards, and hours corrected from the energy meters'
long-term statistics."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from unittest.mock import patch

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import (
    CONF_GRID_EXPORT_ENERGY,
    CONF_GRID_IMPORT_ENERGY,
    CONF_GRID_POWER,
    DOMAIN,
    VERSION,
)
from custom_components.powerpilot.day_history import DayLog, build_day, clean_hour
from custom_components.powerpilot.energy_flow import FLOW_KEYS, HOUR_FLOW_KEYS
from custom_components.powerpilot.lts_backfill import (
    FULL_SECONDS,
    apply_lts,
    fit_flows,
    hours_to_check,
    lts_parts,
    needs_backfill,
)
from custom_components.powerpilot.savings import correct_actual

ROOT = Path(__file__).parent.parent / "custom_components" / "powerpilot"
UTC = timezone.utc


def _close(a, b, tol=0.002):
    return a is not None and abs(a - b) <= tol


def _sums(flows: dict) -> dict:
    return {
        "solar": flows["solar_battery"] + flows["solar_load"] + flows["solar_grid"],
        "charge": flows["solar_battery"] + flows["grid_battery"],
        "discharge": flows["battery_load"] + flows["battery_grid"],
        "import": flows["grid_load"] + flows["grid_battery"],
        "export": flows["solar_grid"] + flows["battery_grid"],
    }


# ---------- which hours ----------


def test_needs_backfill():
    assert needs_backfill(None)
    assert needs_backfill({"seconds": 1200})
    assert not needs_backfill({"seconds": FULL_SECONDS})
    assert not needs_backfill({"seconds": 1200, "lts": 1.0})


def test_hours_to_check_waits_and_skips_whole_hours():
    now = datetime(2026, 11, 30, 12, 5, tzinfo=UTC)
    log = {
        datetime(2026, 11, 30, 9, tzinfo=UTC): {"seconds": 3600},
        datetime(2026, 11, 30, 10, tzinfo=UTC): {"seconds": 900},
    }
    hours = hours_to_check(now, log, current_hour=datetime(2026, 11, 30, 12, tzinfo=UTC), lookback=4)
    # 08 missing, 09 whole, 10 short; 11 ended only 5 minutes ago.
    assert hours == [datetime(2026, 11, 30, 8, tzinfo=UTC), datetime(2026, 11, 30, 10, tzinfo=UTC)]
    later = datetime(2026, 11, 30, 12, 12, tzinfo=UTC)
    assert datetime(2026, 11, 30, 11, tzinfo=UTC) in hours_to_check(later, log, lookback=4)


# ---------- the split scaled to the totals ----------


def test_fit_flows_keeps_shape_and_meets_totals():
    seed = {k: 0.0 for k in FLOW_KEYS}
    seed.update(solar_load=0.4, solar_battery=0.2, grid_load=0.3, battery_load=0.1)
    totals = {"solar": 1.2, "charge": 0.4, "discharge": 0.2, "import": 0.6, "export": 0.0}
    out = fit_flows(seed, totals)
    got = _sums(out)
    for part, want in totals.items():
        assert _close(got[part], want), (part, got[part], want)
    # The shape is kept: solar still goes to the house twice as much as to
    # the battery, nothing goes to the grid.
    assert out["solar_grid"] == 0.0 and out["battery_grid"] == 0.0
    assert out["solar_load"] > out["solar_battery"]


def test_fit_flows_finds_a_path_the_seed_never_saw():
    seed = {k: 0.0 for k in FLOW_KEYS}
    seed.update(grid_load=0.5)
    out = fit_flows(seed, {"solar": 0.3, "charge": 0.0, "discharge": 0.0, "import": 0.5, "export": 0.0})
    assert _close(out["solar_load"], 0.3) and _close(out["grid_load"], 0.5)


def test_fit_flows_falls_back_when_totals_do_not_add_up():
    out = fit_flows({}, {"solar": 0.0, "charge": 2.0, "discharge": 0.0, "import": 0.5, "export": 0.0})
    assert _close(out["grid_battery"], 0.5)


# ---------- one hour corrected ----------


def test_short_hour_takes_the_statistics_totals():
    record = clean_hour({
        "price": 2.0, "sell": 0.5, "spot": 0.5, "import_kwh": 0.2, "export_kwh": 0.0,
        "import_cost": 0.4, "solar_kwh": 0.0, "house_kwh": 0.2, "battery_kwh": 0.0,
        "seconds": 1200, "flow_grid_load": 0.2,
        **{k: 0.0 for k in HOUR_FLOW_KEYS if k != "flow_grid_load"},
    })
    fixed = apply_lts(record, {"import": 1.5, "export": 0.1})
    assert fixed["import_kwh"] == 1.5 and fixed["export_kwh"] == 0.1
    assert _close(fixed["import_cost"], 3.0) and _close(fixed["export_value"], 0.05)
    assert _close(fixed["house_kwh"], 1.4)
    assert fixed["lts"] == 1.0 and fixed["seconds"] >= 3600
    assert _close(fixed["flow_grid_load"], 1.4)
    assert not needs_backfill(fixed)
    # The day log keeps the mark over a restart.
    log = DayLog.load({"days": {"2026-11-30": {"2026-11-30T10:00:00+00:00": fixed}}},
                      datetime(2026, 11, 30).date())
    assert list(log.days["2026-11-30"].values())[0]["lts"] == 1.0


def test_missing_hour_is_made_from_the_statistics():
    fixed = apply_lts(None, {"import": 0.8, "export": 0.0, "solar": 0.5}, price=1.5, sell=0.4)
    assert fixed["price"] == 1.5 and fixed["sell"] == 0.4
    assert _close(fixed["import_cost"], 1.2)
    assert _close(fixed["house_kwh"], 1.3) and fixed["solar_kwh"] == 0.5
    flows = {k: fixed[f"flow_{k}"] for k in FLOW_KEYS}
    assert _close(_sums(flows)["solar"], 0.5) and _close(_sums(flows)["import"], 0.8)
    # The page uses the corrected hour, not the estimate, and hides the mark.
    start = datetime(2026, 11, 30, 10, tzinfo=UTC)
    day = build_day(start.date(), [start], {start: fixed}, {start: {"price": 9.9}})
    assert day["hours"][0]["source"] == "log" and "lts" not in day["hours"][0]


def test_nothing_from_the_statistics_changes_nothing():
    assert apply_lts({"seconds": 10}, {"import": None}) is None
    assert lts_parts(datetime(2026, 11, 30, 10, tzinfo=UTC), {}) == {
        "solar": None, "charge": None, "discharge": None, "import": None, "export": None,
    }


def test_correct_actual_moves_the_day():
    days = [{"date": "2026-11-30", "planned": 1.0, "actual": 0.5, "hours": 3}]
    out = correct_actual(days, "2026-11-30", 0.1, 0.4)
    assert out[0]["actual"] == 0.8
    assert correct_actual(days, "2026-11-29", 0.1, 0.4) == days
    assert correct_actual(days, "2026-11-30", 0.1, None) is days


# ---------- integration ----------


async def test_hub_corrects_a_lost_hour(hass):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.imp", "100.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.exp", "10.0", {"unit_of_measurement": "kWh"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid",
        CONF_GRID_IMPORT_ENERGY: "sensor.imp", CONF_GRID_EXPORT_ENERGY: "sensor.exp",
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub.lts_meter_entities() == {"import": ["sensor.imp"], "export": ["sensor.exp"]}
    top = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    lost = top - timedelta(hours=3)

    def rows(base):
        return [
            {"start": (lost - timedelta(hours=1)).timestamp(), "sum": base},
            {"start": lost.timestamp(), "sum": base + 2.5},
        ]

    async def fake_sums(_hass, ids, start, end):
        assert set(ids) == {"sensor.imp", "sensor.exp"}
        return {"sensor.imp": rows(100.0), "sensor.exp": rows(10.0)[:1] + [
            {"start": lost.timestamp(), "sum": 10.0}]}

    with patch("custom_components.powerpilot.day_view.async_energy_sums", fake_sums):
        changed = await hub.async_backfill()
    assert changed >= 1
    local = dt_util.as_local(lost)
    record = hub.day_log.days[local.date().isoformat()][local.isoformat()]
    assert record["import_kwh"] == 2.5 and record["export_kwh"] == 0.0
    assert record["lts"] == 1.0
    # Corrected once: a second run leaves it alone.
    with patch("custom_components.powerpilot.day_view.async_energy_sums", fake_sums):
        await hub.async_backfill()
    assert hub.day_log.days[local.date().isoformat()][local.isoformat()] == record


async def test_no_meters_no_correction(hass):
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid",
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub.lts_meter_entities() == {}
    assert await hub.async_backfill() == 0


# ---------- dashboard cards ----------


def test_cards_file_reuses_the_panel():
    cards = (ROOT / "frontend" / "powerpilot-cards.js").read_text(encoding="utf-8")
    panel = (ROOT / "frontend" / "powerpilot-panel.js").read_text(encoding="utf-8")
    assert "export { PowerPilotPanel" in panel
    for tag in ("powerpilot-heat-pump-card", "powerpilot-charge-plan-card", "powerpilot-energy-card"):
        assert f'"{tag}"' in cards
        assert f'"{tag}-editor"' in cards
    assert "window.customCards" in cards
    assert "getConfigElement" in cards and "getStubConfig" in cards
    # Display only: a card never calls a service.
    assert "callService" not in cards


def test_cards_url_and_version():
    from custom_components.powerpilot import cards_url

    url = cards_url("abcd1234", "0f0f0f0f")
    assert url == f"/powerpilot_static/powerpilot-cards.js?v={VERSION}&h=abcd1234&c=0f0f0f0f"
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == VERSION == "0.53.0"
