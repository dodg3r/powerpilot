"""One past day for the page (v0.24.0): ``powerpilot/day`` over the websocket.

The page asks for a date; the answer is that day's hours from PowerPilot's
day log and Home Assistant's long-term statistics (``day_history`` does the
math). Read only: nothing is written and no device is touched.

Since v0.27.0 also ``powerpilot/notices``: the latest notices, newest first.
Since v0.69.0 ``powerpilot/inverter_profiles``: add / change / remove / pick
an inverter profile (PowerPilot's own setting).

Since v0.92.0 ``powerpilot/health`` (the Settings tab's health card) and
``powerpilot/outcome`` (plan against outcome for the whole house per day).

Since v0.68.0 ``powerpilot/delete_history`` (administrators only): deletes
PowerPilot's own history (``history_wipe.py``), never a setting, a device
or Home Assistant's statistics.
"""
from __future__ import annotations

from datetime import date, timedelta
import logging

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import (
    CONF_BATTERY_INVERT,
    CONF_BATTERY_POWER,
    CONF_GRID_EXPORT,
    CONF_GRID_EXPORT_ENERGY,
    CONF_GRID_IMPORT_ENERGY,
    CONF_GRID_INVERT,
    CONF_GRID_POWER,
    CONF_SOLAR_POWER,
    DOMAIN,
)
from .day_history import DAYS_KEPT, StatIds, build_day, day_starts, stats_hours
from .devices import entity_list
from .grid_energy import energy_changes
from .history_wipe import clean_request
from .data_transfer_view import async_register as async_register_transfer
from .live_view import ws_live
from .planner import with_followed
from .price import with_spot_prices

_LOGGER = logging.getLogger(__name__)
WS_DAY = f"{DOMAIN}/day"
WS_NOTICES = f"{DOMAIN}/notices"
WS_DELETE_HISTORY = f"{DOMAIN}/delete_history"
WS_INVERTER_PROFILES = f"{DOMAIN}/inverter_profiles"
WS_MONTH = f"{DOMAIN}/month"
WS_HEALTH = f"{DOMAIN}/health"
WS_OUTCOME = f"{DOMAIN}/outcome"


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the command once per Home Assistant start."""
    data = hass.data.setdefault(DOMAIN, {})
    if data.get("_ws_registered"):
        return
    websocket_api.async_register_command(hass, ws_day)
    websocket_api.async_register_command(hass, ws_notices)
    websocket_api.async_register_command(hass, ws_delete_history)
    websocket_api.async_register_command(hass, ws_inverter_profiles)
    websocket_api.async_register_command(hass, ws_live)
    websocket_api.async_register_command(hass, ws_month)
    websocket_api.async_register_command(hass, ws_health)
    websocket_api.async_register_command(hass, ws_outcome)
    async_register_transfer(hass)
    data["_ws_registered"] = True


def _stat_ids(hass: HomeAssistant, hub) -> StatIds:
    registry = er.async_get(hass)

    def own(key: str) -> str | None:
        return registry.async_get_entity_id("sensor", DOMAIN, f"{hub.entry_id}_{key}")

    config = hub.config
    meters = hub.energy_meter_entities()
    return StatIds(
        price=own("price"),
        house=own("house"),
        grid=config.get(CONF_GRID_POWER) or None,
        grid_export=config.get(CONF_GRID_EXPORT) or None,
        grid_invert=bool(config.get(CONF_GRID_INVERT)),
        solar=entity_list(config.get(CONF_SOLAR_POWER)),
        battery=config.get(CONF_BATTERY_POWER) or None,
        battery_invert=bool(config.get(CONF_BATTERY_INVERT)),
        import_energy=config.get(CONF_GRID_IMPORT_ENERGY) or None,
        export_energy=config.get(CONF_GRID_EXPORT_ENERGY) or None,
        solar_energy=list(meters["solar"]),
        charge_energy=(meters["charge"] or [None])[0],
        discharge_energy=(meters["discharge"] or [None])[0],
    )


async def async_statistics(hass: HomeAssistant, ids: list[str], start, end) -> dict:
    """Hourly means from the recorder (powers in W); {} without it."""
    if not ids or "recorder" not in hass.config.components:
        return {}
    try:
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import (
            statistics_during_period,
        )

        return await get_instance(hass).async_add_executor_job(
            statistics_during_period,
            hass, start, end, set(ids), "hour", {"power": "W"}, {"mean"},
        ) or {}
    except Exception:  # noqa: BLE001 - statistics are a bonus, never an error
        _LOGGER.debug("Reading statistics failed", exc_info=True)
        return {}


async def async_energy_sums(hass: HomeAssistant, ids: list[str], start, end) -> dict:
    """Hourly sums of energy meters from the recorder (kWh, v0.33.0); {}
    without it."""
    if not ids or "recorder" not in hass.config.components:
        return {}
    try:
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import (
            statistics_during_period,
        )

        return await get_instance(hass).async_add_executor_job(
            statistics_during_period,
            hass, start, end, set(ids), "hour", {"energy": "kWh"}, {"sum"},
        ) or {}
    except Exception:  # noqa: BLE001 - statistics are a bonus, never an error
        _LOGGER.debug("Reading energy statistics failed", exc_info=True)
        return {}


async def async_day(hass: HomeAssistant, hub, day: date) -> dict:
    tz = dt_util.get_time_zone(hass.config.time_zone) or dt_util.DEFAULT_TIME_ZONE
    starts = day_starts(day, tz)
    ids = _stat_ids(hass, hub)
    rows = {}
    energy = {}
    if starts:
        rows = await async_statistics(
            hass, ids.all(), starts[0], starts[-1] + timedelta(hours=1)
        )
        # One hour earlier: an hour's energy is its sum less the hour before.
        sums = await async_energy_sums(
            hass, ids.energy(), starts[0] - timedelta(hours=1), starts[-1] + timedelta(hours=1)
        )
        for key, entity in (
            ("import", ids.import_energy), ("export", ids.export_energy),
            ("charge", ids.charge_energy), ("discharge", ids.discharge_energy),
        ):
            if entity and sums.get(entity):
                energy[key] = energy_changes(sums[entity])
        # Solar: every solar device's meter, summed per hour (v0.52.0).
        if ids.solar_energy and all(sums.get(e) for e in ids.solar_energy):
            total: dict = {}
            for entity in ids.solar_energy:
                for when, kwh in energy_changes(sums[entity]).items():
                    total[when] = total.get(when, 0.0) + kwh
            energy["solar"] = total
    stat_hours = stats_hours(starts, rows, ids, hub.price_settings, energy)
    result = build_day(day, starts, hub.day_log.hours(day), stat_hours)
    result["hours"] = with_spot_prices(with_followed(result.get("hours")), hub.price_settings)
    today = dt_util.now().date()
    result.update(
        {
            "today": day == today,
            "unit": hub.price_unit,
            "first_log_day": hub.day_log.first_day,
            "oldest_day": (today - timedelta(days=DAYS_KEPT - 1)).isoformat(),
            "has_grid": hub.has_grid_meter,
        }
    )
    return result


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_DAY,
        vol.Required("date"): str,
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_day(hass: HomeAssistant, connection, msg: dict) -> None:
    hubs = {k: v for k, v in hass.data.get(DOMAIN, {}).items() if not k.startswith("_")}
    hub = hubs.get(msg.get("entry_id")) if msg.get("entry_id") else next(iter(hubs.values()), None)
    if hub is None:
        connection.send_error(msg["id"], "not_found", "PowerPilot is not set up")
        return
    try:
        day = date.fromisoformat(msg["date"])
    except ValueError:
        connection.send_error(msg["id"], "invalid_format", "date must be YYYY-MM-DD")
        return
    connection.send_result(msg["id"], await async_day(hass, hub, day))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_MONTH,
        vol.Optional("month"): str,
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_month(hass: HomeAssistant, connection, msg: dict) -> None:
    """The monthly report (v0.85.0): ``month`` = "YYYY-MM", this month
    without it (``month_report.month_summary``)."""
    hubs = {k: v for k, v in hass.data.get(DOMAIN, {}).items() if not k.startswith("_")}
    hub = hubs.get(msg.get("entry_id")) if msg.get("entry_id") else next(iter(hubs.values()), None)
    if hub is None:
        connection.send_error(msg["id"], "not_found", "PowerPilot is not set up")
        return
    month = msg.get("month")
    if month is not None and (len(month) != 7 or month[4] != "-" or not month.replace("-", "").isdigit()):
        connection.send_error(msg["id"], "invalid_format", "month must be YYYY-MM")
        return
    connection.send_result(msg["id"], hub.month_report(month))


def _hub(hass: HomeAssistant, msg: dict):
    hubs = {k: v for k, v in hass.data.get(DOMAIN, {}).items() if not k.startswith("_")}
    return hubs.get(msg.get("entry_id")) if msg.get("entry_id") else next(iter(hubs.values()), None)


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_HEALTH,
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_health(hass: HomeAssistant, connection, msg: dict) -> None:
    """What is wrong now (v0.92.0, ``health.py``): the Settings tab's
    health card."""
    hub = _hub(hass, msg)
    if hub is None:
        connection.send_error(msg["id"], "not_found", "PowerPilot is not set up")
        return
    connection.send_result(msg["id"], {"findings": hub.health()})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_OUTCOME,
        vol.Required("date"): str,
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_outcome(hass: HomeAssistant, connection, msg: dict) -> None:
    """Plan against outcome for the whole house on one day (v0.92.0,
    ``day_outcome.py``): the day log's finished hours."""
    hub = _hub(hass, msg)
    if hub is None:
        connection.send_error(msg["id"], "not_found", "PowerPilot is not set up")
        return
    try:
        day = date.fromisoformat(msg["date"])
    except ValueError:
        connection.send_error(msg["id"], "invalid_format", "date must be YYYY-MM-DD")
        return
    connection.send_result(msg["id"], hub.day_outcome(day))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_NOTICES,
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_notices(hass: HomeAssistant, connection, msg: dict) -> None:
    """The latest notices of the kinds that are on (v0.27.0)."""
    hubs = {k: v for k, v in hass.data.get(DOMAIN, {}).items() if not k.startswith("_")}
    hub = hubs.get(msg.get("entry_id")) if msg.get("entry_id") else next(iter(hubs.values()), None)
    if hub is None:
        connection.send_error(msg["id"], "not_found", "PowerPilot is not set up")
        return
    connection.send_result(msg["id"], {
        "notices": hub.recent_notices.dump(),
        "phones": len(hub.notify_services),
    })


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_DELETE_HISTORY,
        vol.Required("categories"): [str],
        vol.Optional("before"): vol.Any(str, None),
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.require_admin
@callback
def ws_delete_history(hass: HomeAssistant, connection, msg: dict) -> None:
    """Delete PowerPilot's own history (v0.68.0); the page asks first."""
    hubs = {k: v for k, v in hass.data.get(DOMAIN, {}).items() if not k.startswith("_")}
    hub = hubs.get(msg.get("entry_id")) if msg.get("entry_id") else next(iter(hubs.values()), None)
    if hub is None:
        connection.send_error(msg["id"], "not_found", "PowerPilot is not set up")
        return
    try:
        categories, cut = clean_request(msg.get("categories"), msg.get("before"))
    except ValueError:
        connection.send_error(msg["id"], "invalid_format", "before must be YYYY-MM-DD")
        return
    if not categories:
        connection.send_error(msg["id"], "invalid_format", "nothing to delete")
        return
    deleted = hub.delete_history(categories, cut)
    connection.send_result(msg["id"], {
        "deleted": deleted,
        "categories": sorted(categories),
        "before": cut.isoformat() if cut else None,
    })


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_INVERTER_PROFILES,
        vol.Required("action"): vol.In(["add", "update", "remove", "select"]),
        vol.Optional("profile"): str,
        vol.Optional("name"): str,
        vol.Optional("strategy"): str,
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_inverter_profiles(hass: HomeAssistant, connection, msg: dict) -> None:
    """The user's inverter profiles (v0.69.0): a free name for a mode of the
    inverter's own AI and the PowerPilot strategy it is compared with.
    PowerPilot's own setting, not device control."""
    hubs = {k: v for k, v in hass.data.get(DOMAIN, {}).items() if not k.startswith("_")}
    hub = hubs.get(msg.get("entry_id")) if msg.get("entry_id") else next(iter(hubs.values()), None)
    if hub is None:
        connection.send_error(msg["id"], "not_found", "PowerPilot is not set up")
        return
    try:
        result = hub.inverter_profiles(
            msg["action"], msg.get("profile"), msg.get("name"), msg.get("strategy")
        )
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    connection.send_result(msg["id"], result)
