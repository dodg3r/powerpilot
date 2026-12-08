"""Export and import of PowerPilot's settings and learning (pure, v0.87.0).

Settings → Export / import (administrators only) downloads one JSON file:

- ``settings``: the setup (Configure: grid, prices, devices, notifications)
  and the values of PowerPilot's own number / select / switch entities, by
  their unique id without the config entry's id (so they find their match in
  another Home Assistant).
- ``learning`` (optional): the history file (house use, solar learning,
  battery cost, the planner's learning, savings, ...) and the day log, each
  with its version (``data_files.VERSIONS``).

Importing into another house: entities differ per house, so an entity id or
a notify service from the file is used only where it exists here; else this
house's own pick is kept, and what is left without one is listed so it can
be picked again under Configure. A device mode is imported at most as
Shadow: an import never turns Control on.

Pure: only the standard library and ``data_files``, tested without Home
Assistant.
"""
from __future__ import annotations

from datetime import datetime
import re
from typing import Callable

from .data_files import DAYS, HISTORY, VERSIONS, NewerFile, migrate

FORMAT = "powerpilot_export"
FORMAT_VERSION = 1
CONTENT_SETTINGS = "settings"
CONTENT_LEARNING = "learning"
PARTS = (CONTENT_SETTINGS, CONTENT_LEARNING)
# Platforms whose entities are PowerPilot's own settings.
SETTING_DOMAINS = ("number", "select", "switch")
# Kept from this house, never taken from the file.
LOCAL_KEYS = ("name",)
# Setup keys whose value names notify services, not entities.
SERVICE_KEYS = ("notify_services",)
DEVICES_KEY = "devices"
SLUG_KEY = "slug"
NAME_KEY = "name"
# Entities that are actions, not settings (the one-tap charge plan).
ACTION_SUFFIXES = ("_quick_plan",)
# An import never sets a mode above Shadow.
MODE_SUFFIX = "_mode"
CONTROL = "control"
SHADOW = "shadow"
# Largest file the page sends (bytes); a year's day log is a few MB.
MAX_BYTES = 64 * 1024 * 1024

_ENTITY = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")


class TransferError(ValueError):
    """A file that cannot be imported; ``code`` names why."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code


def is_entity_ref(value) -> bool:
    return isinstance(value, str) and bool(_ENTITY.match(value))


def _is_ref_value(value) -> bool:
    """An entity id, or a non-empty list of them."""
    if is_entity_ref(value):
        return True
    return (
        isinstance(value, list)
        and bool(value)
        and all(is_entity_ref(v) or v in ("", None) for v in value)
        and any(is_entity_ref(v) for v in value)
    )


def entity_suffix(unique_id: str, entry_id: str) -> str | None:
    """A unique id without this entry's id (``<entry>_battery_mode`` →
    ``battery_mode``); None for another entry's entity."""
    prefix = f"{entry_id}_"
    if not isinstance(unique_id, str) or not unique_id.startswith(prefix):
        return None
    return unique_id[len(prefix):] or None


def is_action(suffix: str) -> bool:
    return any(suffix.endswith(s) for s in ACTION_SUFFIXES)


def build_export(
    *,
    config: dict,
    entities: dict[str, dict],
    version: str,
    created: datetime,
    history: dict | None = None,
    days: dict | None = None,
    title: str | None = None,
) -> dict:
    """The file's content. ``entities``: ``{suffix: {"domain", "state"}}``;
    ``history`` / ``days``: the files' data (learning), None for settings
    only."""
    learning = history is not None or days is not None
    out = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "powerpilot": version,
        "created": created.isoformat(),
        "title": title,
        "parts": [CONTENT_SETTINGS, CONTENT_LEARNING] if learning else [CONTENT_SETTINGS],
        "config": {k: v for k, v in (config or {}).items() if k not in LOCAL_KEYS},
        "entities": {
            k: {"domain": v["domain"], "state": v["state"]}
            for k, v in sorted((entities or {}).items())
            if isinstance(v, dict) and v.get("domain") in SETTING_DOMAINS
            and isinstance(v.get("state"), str) and not is_action(k)
        },
    }
    if learning:
        out["learning"] = {}
        if history is not None:
            out["learning"][HISTORY] = {"version": VERSIONS[HISTORY], "data": history}
        if days is not None:
            out["learning"][DAYS] = {"version": VERSIONS[DAYS], "data": days}
    return out


def file_name(created: datetime, learning: bool) -> str:
    kind = "settings-learning" if learning else "settings"
    return f"powerpilot-{kind}-{created.strftime('%Y-%m-%d')}.json"


def check_file(payload) -> dict:
    """What the file holds, for the page before it imports (raises
    ``TransferError``): parts, version, date, devices, days in the log."""
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise TransferError("not_powerpilot", "Not a PowerPilot export file")
    if not isinstance(payload.get("format_version"), int) or payload["format_version"] > FORMAT_VERSION:
        raise TransferError("newer_file", "The file is from a newer PowerPilot")
    config = payload.get("config")
    if not isinstance(config, dict):
        raise TransferError("broken", "The file has no settings")
    learning = payload.get("learning") if isinstance(payload.get("learning"), dict) else {}
    for kind in (HISTORY, DAYS):
        part = learning.get(kind)
        if part is None:
            continue
        if not isinstance(part, dict) or not isinstance(part.get("version"), int) or not isinstance(part.get("data"), dict):
            raise TransferError("broken", f"The file's {kind} is broken")
        if part["version"] > VERSIONS[kind]:
            raise TransferError("newer_file", "The file is from a newer PowerPilot")
    devices = [
        {"name": d.get(NAME_KEY), "type": d.get("type")}
        for d in config.get(DEVICES_KEY) or [] if isinstance(d, dict)
    ]
    day_part = learning.get(DAYS)
    day_count = len((day_part["data"].get("days") or {})) if day_part else 0
    return {
        "powerpilot": payload.get("powerpilot"),
        "created": payload.get("created"),
        "title": payload.get("title"),
        "has_learning": bool(learning.get(HISTORY) or learning.get(DAYS)),
        "devices": devices,
        "entities": len(payload.get("entities") or {}),
        "days": day_count,
    }


def learning_data(payload) -> dict[str, dict]:
    """The file's learning brought up to this version: ``{kind: data}``."""
    learning = payload.get("learning") if isinstance(payload, dict) else None
    out: dict[str, dict] = {}
    if not isinstance(learning, dict):
        return out
    for kind in (HISTORY, DAYS):
        part = learning.get(kind)
        if not isinstance(part, dict) or not isinstance(part.get("data"), dict):
            continue
        try:
            out[kind] = migrate(kind, int(part.get("version") or 1), part["data"])
        except NewerFile as err:
            raise TransferError("newer_file", str(err)) from err
    return out


def _pick(key, theirs, ours, exists: Callable[[str], bool], service: bool):
    """One setup value: the file's where its entities exist here, else ours."""
    check = (lambda r: exists(f"notify.{r.removeprefix('notify.')}")) if service else exists
    if service:
        names = theirs if isinstance(theirs, list) else [theirs] if theirs else []
        kept = [n for n in names if isinstance(n, str) and check(n)]
        return (kept or ours), not kept and bool(names) and not ours
    if not _is_ref_value(theirs):
        return theirs, False
    if isinstance(theirs, list):
        kept = [v for v in theirs if is_entity_ref(v) and exists(v)]
        if len(kept) == len([v for v in theirs if is_entity_ref(v)]):
            return theirs, False
        if ours:
            return ours, False
        return (kept or None), True
    if exists(theirs):
        return theirs, False
    if ours:
        return ours, False
    return None, True


def merge_config(
    current: dict, imported: dict, exists: Callable[[str], bool]
) -> tuple[dict, list[dict]]:
    """This house's setup with the file's: plain values from the file, an
    entity from the file only where it exists here (else this house's pick).
    Devices are matched by slug; this house's devices that the file lacks are
    kept. Returns the setup and what is left to pick:
    ``[{"device": name | None, "key": key}]``."""
    current = dict(current or {})
    imported = dict(imported or {})
    out = dict(current)
    missing: list[dict] = []
    for key, theirs in imported.items():
        if key in LOCAL_KEYS or key == DEVICES_KEY:
            continue
        value, lost = _pick(key, theirs, current.get(key), exists, key in SERVICE_KEYS)
        if value is None:
            out.pop(key, None)
        else:
            out[key] = value
        if lost:
            missing.append({"device": None, "key": key})
    if isinstance(imported.get(DEVICES_KEY), list):
        ours = {
            d.get(SLUG_KEY): d for d in current.get(DEVICES_KEY) or []
            if isinstance(d, dict) and d.get(SLUG_KEY)
        }
        devices = []
        seen = set()
        for device in imported[DEVICES_KEY]:
            if not isinstance(device, dict):
                continue
            slug = device.get(SLUG_KEY)
            mine = ours.get(slug, {}) if slug else {}
            merged = {}
            for key, theirs in device.items():
                value, lost = _pick(key, theirs, mine.get(key), exists, False)
                if value is not None:
                    merged[key] = value
                if lost:
                    missing.append({"device": device.get(NAME_KEY) or slug, "key": key})
            devices.append(merged)
            if slug:
                seen.add(slug)
        devices.extend(d for s, d in ours.items() if s not in seen)
        out[DEVICES_KEY] = devices
    return out, missing


def entity_steps(
    entities: dict, offered: Callable[[str, str], list[str] | None] | None = None
) -> list[tuple[str, str, str]]:
    """The file's entity values as ``(suffix, domain, value)`` to set here,
    in a fixed order. A mode is capped at Shadow; an action is left out;
    ``offered(domain, suffix)`` gives a select's options here (None when not
    known) and a value it lacks is left out."""
    steps = []
    for suffix, item in sorted((entities or {}).items()):
        if not isinstance(item, dict) or is_action(suffix):
            continue
        domain, state = item.get("domain"), item.get("state")
        if domain not in SETTING_DOMAINS or not isinstance(state, str):
            continue
        if state in ("unknown", "unavailable", ""):
            continue
        if domain == "switch" and state not in ("on", "off"):
            continue
        if domain == "number":
            try:
                float(state)
            except ValueError:
                continue
        if domain == "select":
            if suffix.endswith(MODE_SUFFIX) and state == CONTROL:
                state = SHADOW
            options = offered(domain, suffix) if offered else None
            if options is not None and state not in options:
                continue
        steps.append((suffix, domain, state))
    return steps


def service_call(domain: str, value: str) -> tuple[str, dict]:
    """The service and its data (without the entity id) for one step."""
    if domain == "number":
        return "set_value", {"value": float(value)}
    if domain == "select":
        return "select_option", {"option": value}
    return ("turn_on" if value == "on" else "turn_off"), {}
