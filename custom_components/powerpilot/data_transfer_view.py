"""Export / import and the report on demand for the page (v0.87.0).

- ``GET /api/powerpilot/export`` (``?learning=1`` for learning too) and
  ``POST /api/powerpilot/import`` (the file as the body; ``?check=1`` only
  reads it; ``?parts=settings,learning`` picks what to import): HTTP, since
  a year's day log is larger than a websocket message may be. Both for
  administrators only.
- websocket ``powerpilot/report``: the report on demand as CSV or a page to
  print (``period_report.py``).

Importing reloads PowerPilot: unload (the current files are saved and a
copy kept as ``.before_import.bak``), write the file's learning, store the
merged setup (``data_transfer.merge_config``), set up again and set the
file's setting entities (``data_transfer.entity_steps``). Only PowerPilot's
own entities are set (``number.set_value`` / ``select.select_option`` /
``switch.turn_on`` / ``switch.turn_off``); no device is touched.
"""
from __future__ import annotations

from datetime import date
import json
import logging

from aiohttp import web
import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN, VERSION
from .data_files import DAYS, HISTORY
from .data_store import new_store
from .data_transfer import (
    CONTENT_LEARNING,
    CONTENT_SETTINGS,
    MAX_BYTES,
    SETTING_DOMAINS,
    TransferError,
    build_export,
    check_file,
    entity_steps,
    entity_suffix,
    file_name,
    is_action,
    learning_data,
    merge_config,
    service_call,
)
from .period_report import (
    FORMATS,
    PERIODS,
    period_bounds,
    report_csv,
    report_html,
)

_LOGGER = logging.getLogger(__name__)
WS_REPORT = f"{DOMAIN}/report"
EXPORT_URL = "/api/powerpilot/export"
IMPORT_URL = "/api/powerpilot/import"


def _hub(hass: HomeAssistant, entry_id: str | None = None):
    hubs = {k: v for k, v in hass.data.get(DOMAIN, {}).items() if not k.startswith("_")}
    if entry_id:
        return hubs.get(entry_id)
    return next(iter(hubs.values()), None)


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the views and the command (once per start, by day_view)."""
    websocket_api.async_register_command(hass, ws_report)
    http = getattr(hass, "http", None)
    if http is not None:
        http.register_view(ExportView())
        http.register_view(ImportView())


# ---------- export ----------


def setting_entities(hass: HomeAssistant, entry_id: str) -> dict[str, dict]:
    """PowerPilot's own setting entities and their states, by suffix."""
    registry = er.async_get(hass)
    out = {}
    for item in er.async_entries_for_config_entry(registry, entry_id):
        if item.domain not in SETTING_DOMAINS:
            continue
        suffix = entity_suffix(item.unique_id, entry_id)
        if suffix is None or is_action(suffix):
            continue
        state = hass.states.get(item.entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            continue
        out[suffix] = {"domain": item.domain, "state": state.state}
    return out


def async_export(hass: HomeAssistant, hub, learning: bool) -> dict:
    entry = hass.config_entries.async_get_entry(hub.entry_id)
    config = {**entry.data, **entry.options} if entry else dict(hub.config)
    return build_export(
        config=config,
        entities=setting_entities(hass, hub.entry_id),
        version=VERSION,
        created=dt_util.now(),
        history=hub.export_history() if learning else None,
        days=hub.export_days() if learning else None,
        title=entry.title if entry else None,
    )


# ---------- import ----------


def _exists(hass: HomeAssistant):
    registry = er.async_get(hass)

    def exists(ref: str) -> bool:
        domain, _, name = ref.partition(".")
        if domain == "notify":
            return hass.services.has_service("notify", name)
        return hass.states.get(ref) is not None or registry.async_get(ref) is not None

    return exists


async def async_import(hass: HomeAssistant, hub, payload: dict, parts: set[str]) -> dict:
    """Import ``parts`` of the file into this PowerPilot (see the module)."""
    info = check_file(payload)
    entry = hass.config_entries.async_get_entry(hub.entry_id)
    if entry is None:
        raise TransferError("not_set_up", "PowerPilot is not set up")
    entry_id = entry.entry_id
    learning = learning_data(payload) if CONTENT_LEARNING in parts else {}
    new_config, missing = None, []
    if CONTENT_SETTINGS in parts:
        current = {**entry.data, **entry.options}
        new_config, missing = merge_config(current, payload.get("config") or {}, _exists(hass))
    if not learning and new_config is None:
        raise TransferError("nothing", "Nothing to import")
    _LOGGER.info(
        "Importing %s from a PowerPilot %s file of %s",
        ", ".join(sorted(parts)), info.get("powerpilot"), info.get("created"),
    )
    await hass.config_entries.async_unload(entry_id)
    for kind, data in learning.items():
        store = new_store(hass, kind)
        await store.async_keep_copy("before_import")
        await store.async_save(data)
    if new_config is not None:
        hass.config_entries.async_update_entry(entry, options=new_config)
    await hass.config_entries.async_setup(entry_id)
    applied, skipped = 0, 0
    if CONTENT_SETTINGS in parts:
        applied, skipped = await _async_set_entities(hass, entry_id, payload.get("entities") or {})
    return {
        "imported": sorted(parts & {CONTENT_SETTINGS, CONTENT_LEARNING}),
        "learning": sorted(learning),
        "entities": applied,
        "entities_skipped": skipped,
        "missing": missing,
    }


async def _async_set_entities(hass: HomeAssistant, entry_id: str, entities: dict) -> tuple[int, int]:
    registry = er.async_get(hass)

    def entity_id(domain: str, suffix: str) -> str | None:
        return registry.async_get_entity_id(domain, DOMAIN, f"{entry_id}_{suffix}")

    def offered(domain: str, suffix: str):
        ent = entity_id(domain, suffix)
        state = hass.states.get(ent) if ent else None
        options = state.attributes.get("options") if state else None
        return list(options) if isinstance(options, list) else None

    applied = skipped = 0
    steps = entity_steps(entities, offered)
    skipped = len(entities) - len(steps)
    for suffix, domain, value in steps:
        target = entity_id(domain, suffix)
        if target is None:
            skipped += 1
            continue
        state = hass.states.get(target)
        if state is not None and state.state == value:
            applied += 1
            continue
        service, data = service_call(domain, value)
        try:
            await hass.services.async_call(
                domain, service, {"entity_id": target, **data}, blocking=True
            )
            applied += 1
        except Exception:  # noqa: BLE001 - one setting must not stop the rest
            _LOGGER.warning("Import: %s %s = %s was not set", domain, suffix, value, exc_info=True)
            skipped += 1
    return applied, skipped


def check_import(hass: HomeAssistant, hub, payload: dict) -> dict:
    """What the file holds and what would be left to pick (nothing set)."""
    info = check_file(payload)
    entry = hass.config_entries.async_get_entry(hub.entry_id)
    current = {**entry.data, **entry.options} if entry else dict(hub.config)
    _config, missing = merge_config(current, payload.get("config") or {}, _exists(hass))
    return {**info, "missing": missing}


# ---------- the views ----------


def _admin(request) -> bool:
    user = request.get("hass_user")
    return bool(user and user.is_admin)


class ExportView(HomeAssistantView):
    """Download PowerPilot's settings (and learning) as a JSON file."""

    url = EXPORT_URL
    name = "api:powerpilot:export"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        hass = request.app["hass"]
        if not _admin(request):
            return web.json_response({"error": "admin"}, status=403)
        hub = _hub(hass, request.query.get("entry_id"))
        if hub is None:
            return web.json_response({"error": "not_set_up"}, status=404)
        learning = request.query.get("learning") in ("1", "true", "yes")
        data = async_export(hass, hub, learning)
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        name = file_name(dt_util.now(), learning)
        return web.Response(
            body=body.encode("utf-8"),
            content_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )


class ImportView(HomeAssistantView):
    """Import a file made by the export (or only read it with ``check``)."""

    url = IMPORT_URL
    name = "api:powerpilot:import"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        hass = request.app["hass"]
        if not _admin(request):
            return web.json_response({"error": "admin"}, status=403)
        hub = _hub(hass, request.query.get("entry_id"))
        if hub is None:
            return web.json_response({"error": "not_set_up"}, status=404)
        if request.content_length is not None and request.content_length > MAX_BYTES:
            return web.json_response({"error": "too_large"}, status=413)
        try:
            payload = json.loads(await request.text())
        except (ValueError, UnicodeDecodeError):
            return web.json_response({"error": "not_powerpilot"}, status=400)
        try:
            if request.query.get("check") in ("1", "true", "yes"):
                return web.json_response(check_import(hass, hub, payload))
            parts = {p for p in (request.query.get("parts") or "").split(",") if p}
            result = await async_import(hass, hub, payload, parts)
        except TransferError as err:
            return web.json_response({"error": err.code, "message": str(err)}, status=400)
        return web.json_response(result)


# ---------- the report on demand ----------


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_REPORT,
        vol.Required("period"): vol.In(PERIODS),
        vol.Optional("start"): str,
        vol.Optional("end"): str,
        vol.Optional("format"): vol.In(FORMATS),
        vol.Optional("language"): str,
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_report(hass: HomeAssistant, connection, msg: dict) -> None:
    """The report for a period: the summary and, with ``format``, the file's
    content (CSV or a page to print)."""
    hub = _hub(hass, msg.get("entry_id"))
    if hub is None:
        connection.send_error(msg["id"], "not_found", "PowerPilot is not set up")
        return
    today = dt_util.now().date()
    try:
        start = date.fromisoformat(msg["start"]) if msg.get("start") else None
        end = date.fromisoformat(msg["end"]) if msg.get("end") else None
        start, end = period_bounds(msg["period"], today, start, end)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_format", str(err) or "period")
        return
    summary = hub.period_report(start, end)
    result = {"summary": summary}
    fmt = msg.get("format")
    if fmt:
        unit = summary.get("unit") or ""
        made = dt_util.now().strftime("%Y-%m-%d %H:%M")
        lang = msg.get("language") or hass.config.language
        content = (report_csv if fmt == "csv" else report_html)(summary, lang, unit, made)
        result.update({
            "content": content,
            "filename": f"powerpilot-report-{start.isoformat()}-{end.isoformat()}.{fmt}",
            "mime": "text/csv;charset=utf-8" if fmt == "csv" else "text/html;charset=utf-8",
        })
    connection.send_result(msg["id"], result)
