"""The device list (pure, no Home Assistant).

Devices are kept as a list of dicts in the config entry (v0.8.0), like the
cars in EV Smart Charger:

    {"name": "Heat pump", "type": "heat_pump", "slug": "heat_pump", ...entities}

The slug is made from the name when the device is added and never changes
afterwards, so a renamed device keeps its entity ids. A config entry from
v0.1.0-v0.7.0 has no list; its heat pump becomes the device ``heat_pump``.
"""
from __future__ import annotations

import re
import unicodedata

from .const import (
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_NAME,
    CONF_DEVICE_POWER,
    CONF_DEVICE_SLUG,
    CONF_DEVICE_TYPE,
    CONF_DEVICES,
    CONF_HP_RUNNING,
    DEVICE_TYPE_HEAT_PUMP,
    DEVICE_TYPE_KEYS,
    DEVICE_TYPES,
    HEAT_PUMP_KEYS,
    LEGACY_HEAT_PUMP_NAME,
    LEGACY_HEAT_PUMP_SLUG,
    has_heat_pump,
)

# Slugs that would collide with PowerPilot's own entity ids.
_RESERVED = {"house", "price", "battery_plan", "battery_mode"}


def slugify(name: str) -> str:
    """Lower case ASCII with underscores: "Värmepump 2" -> "varmepump_2"."""
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def make_slug(name: str, device_type: str, taken) -> str:
    """A slug for a new device that no other device (or PowerPilot) uses."""
    base = slugify(name) or device_type
    used = set(taken) | _RESERVED
    slug, number = base, 2
    while slug in used:
        slug = f"{base}_{number}"
        number += 1
    return slug


def clean_device(device) -> dict | None:
    """A stored device with its type's entities, or None when it is broken."""
    if not isinstance(device, dict):
        return None
    device_type = device.get(CONF_DEVICE_TYPE)
    slug = device.get(CONF_DEVICE_SLUG)
    if device_type not in DEVICE_TYPES or not isinstance(slug, str) or not slug:
        return None
    name = str(device.get(CONF_DEVICE_NAME) or "").strip() or slug
    cleaned = {CONF_DEVICE_NAME: name, CONF_DEVICE_TYPE: device_type, CONF_DEVICE_SLUG: slug}
    for key in DEVICE_TYPE_KEYS[device_type]:
        value = device.get(key)
        cleaned[key] = value if isinstance(value, str) and value else None
    return cleaned


def devices_from_config(config: dict) -> list[dict]:
    """The devices of a config entry.

    Without a stored list (v0.1.0-v0.7.0) a mapped heat pump becomes the
    device ``heat_pump``, which keeps its entity ids.
    """
    stored = config.get(CONF_DEVICES)
    if isinstance(stored, list):
        devices, seen = [], set()
        for device in stored:
            cleaned = clean_device(device)
            if cleaned is None or cleaned[CONF_DEVICE_SLUG] in seen:
                continue
            seen.add(cleaned[CONF_DEVICE_SLUG])
            devices.append(cleaned)
        return devices
    if has_heat_pump(config):
        legacy = {
            CONF_DEVICE_NAME: LEGACY_HEAT_PUMP_NAME,
            CONF_DEVICE_TYPE: DEVICE_TYPE_HEAT_PUMP,
            CONF_DEVICE_SLUG: LEGACY_HEAT_PUMP_SLUG,
        }
        legacy.update({key: config.get(key) for key in HEAT_PUMP_KEYS})
        return [clean_device(legacy)]
    return []


def device_errors(device_type: str, entities: dict) -> dict[str, str]:
    """What is missing for a device of this type."""
    if device_type == DEVICE_TYPE_HEAT_PUMP:
        if not entities.get(CONF_HP_RUNNING):
            return {CONF_HP_RUNNING: "running_required"}
        return {}
    if not entities.get(CONF_DEVICE_POWER) and not entities.get(CONF_DEVICE_ENERGY):
        return {CONF_DEVICE_POWER: "power_or_energy_required"}
    return {}


def name_error(name: str, others) -> str | None:
    """None when the name can be used, else the error key."""
    if not name:
        return "name_required"
    if name.casefold() in {str(o).casefold() for o in others}:
        return "name_exists"
    return None


def charger_status(power_w: float | None, threshold_w: float) -> str:
    """An EV charger: charging above the threshold, else idle (or unknown)."""
    if power_w is None:
        return "unknown"
    return "charging" if power_w > threshold_w else "idle"


def device_status(power_w: float | None, threshold_w: float) -> str:
    """Another device: on above the threshold, else off (or unknown)."""
    if power_w is None:
        return "unknown"
    return "on" if power_w > threshold_w else "off"

