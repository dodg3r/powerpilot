"""The device list (pure, no Home Assistant).

Devices are kept as a list of dicts in the config entry (v0.8.0), like the
cars in EV Smart Charger:

    {"name": "Heat pump", "type": "heat_pump", "slug": "heat_pump", ...entities}

The slug is made from the name when the device is added and never changes
afterwards, so a renamed device keeps its entity ids. A config entry from
v0.1.0-v0.7.0 has no list; its heat pump becomes the device ``heat_pump``.

Since v0.13.0 solar and the home battery are devices too. Solar and battery
set up in the house / battery steps before become the devices ``solar`` and
``battery`` until the list is saved. ``effective_config`` turns the devices
back into the flat keys the house reader and the battery planner read.
"""
from __future__ import annotations

import re
import unicodedata

from .charger import is_complete, is_disconnected, is_unavailable
from .device_colors import COLOR_TYPES, CONF_DEVICE_COLOR, assign_colors, valid_color

from .const import (
    BATTERY_NUMBER_KEYS,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_MAX_POWER,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_HOUSE_DEVICES_MOVED,
    CONF_SOLAR_POWER,
    DEVICE_TYPE_BATTERY,
    CONF_BATTERY_SELF_BALANCING,
    CONF_BATTERY_PHASE_INVERT,
    CONF_BATTERY_PHASE_POWERS,
    DEVICE_TYPE_BOOL_KEYS,
    DEVICE_TYPE_CHOICE_KEYS,
    DEVICE_TYPE_EV_CHARGER,
    CONF_CAR_BATTERY,
    CONF_CAR_CAPACITY,
    CONF_CAR_SOC,
    CONF_CHARGER_START_BUTTON,
    CONF_CHARGER_STOP_BUTTON,
    DEFAULT_CAR_BATTERY,
    LEGACY_CAR_NAME,
    LEGACY_CAR_SLUG,
    DEVICE_TYPE_LIST_KEYS,
    DEVICE_TYPE_NUMBER_KEYS,
    DEVICE_TYPE_SOLAR,
    LEGACY_BATTERY_KEYS,
    LEGACY_BATTERY_NAME,
    LEGACY_BATTERY_SLUG,
    LEGACY_SOLAR_KEYS,
    LEGACY_SOLAR_NAME,
    LEGACY_SOLAR_SLUG,
    SOLAR_FORECAST_KEYS,
    battery_powers,
    entity_list,
    CONF_DEVICE_ENERGY,
    CONF_SOLAR_ENERGY_TODAY,
    CONF_DEVICE_NAME,
    CONF_DEVICE_POWER,
    CONF_DEVICE_SLUG,
    CONF_DEVICE_TYPE,
    CONF_DEVICES,
    CONF_HP_RUNNING,
    DEVICE_TYPE_HEAT_PUMP,
    DEVICE_TYPE_KEYS,
    DEVICE_TYPE_CAR,
    RESERVED_CAR_NAMES,
    DEVICE_TYPES,
    HEAT_PUMP_KEYS,
    HP_NUMBER_KEYS,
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
    for key in DEVICE_TYPE_LIST_KEYS.get(device_type, ()):
        cleaned[key] = entity_list(device.get(key)) or None
    for key in DEVICE_TYPE_BOOL_KEYS.get(device_type, ()):
        cleaned[key] = bool(device.get(key))
    for key, choices in DEVICE_TYPE_CHOICE_KEYS.get(device_type, {}).items():
        value = device.get(key)
        cleaned[key] = value if value in choices else choices[0]
    for key in DEVICE_TYPE_NUMBER_KEYS.get(device_type, ()):
        if key in HP_NUMBER_KEYS and device.get(key) is None:
            # Not set yet (v0.97.0): the setup and the reader use the default.
            cleaned[key] = None
            continue
        try:
            cleaned[key] = max(0.0, float(device.get(key) or 0))
        except (TypeError, ValueError):
            cleaned[key] = 0.0
    if device_type in COLOR_TYPES:
        # The device's colour (v0.50.0); a missing one is given out by
        # ``devices_from_config``.
        cleaned[CONF_DEVICE_COLOR] = valid_color(device.get(CONF_DEVICE_COLOR))
    return cleaned


def devices_from_config(config: dict) -> list[dict]:
    """The devices of a config entry.

    Without a stored list (v0.1.0-v0.7.0) a mapped heat pump becomes the
    device ``heat_pump``, which keeps its entity ids.
    """
    stored = config.get(CONF_DEVICES)
    devices: list[dict] = []
    if isinstance(stored, list):
        seen = set()
        for device in stored:
            cleaned = clean_device(device)
            if cleaned is None or cleaned[CONF_DEVICE_SLUG] in seen:
                continue
            seen.add(cleaned[CONF_DEVICE_SLUG])
            devices.append(cleaned)
        devices += legacy_cars(stored, devices)
    elif has_heat_pump(config):
        legacy = {
            CONF_DEVICE_NAME: LEGACY_HEAT_PUMP_NAME,
            CONF_DEVICE_TYPE: DEVICE_TYPE_HEAT_PUMP,
            CONF_DEVICE_SLUG: LEGACY_HEAT_PUMP_SLUG,
        }
        legacy.update({key: config.get(key) for key in HEAT_PUMP_KEYS})
        devices.append(clean_device(legacy))
    if not config.get(CONF_HOUSE_DEVICES_MOVED):
        devices += legacy_house_devices(config, devices)
    # Every heat pump and EV charger has a colour (v0.50.0).
    return assign_colors(devices, CONF_DEVICE_TYPE)


def legacy_cars(stored: list, devices: list[dict]) -> list[dict]:
    """v0.16.0 kept the car's level and battery size on the charger. The
    first charger with a car level becomes the car "Car" (v0.17.0), unless
    a car exists already."""
    if any(d[CONF_DEVICE_TYPE] == DEVICE_TYPE_CAR for d in devices):
        return []
    for device in stored:
        if (
            isinstance(device, dict)
            and device.get(CONF_DEVICE_TYPE) == DEVICE_TYPE_EV_CHARGER
            and isinstance(device.get(CONF_CAR_SOC), str)
            and device.get(CONF_CAR_SOC)
        ):
            try:
                capacity = float(device.get(CONF_CAR_CAPACITY) or 0)
            except (TypeError, ValueError):
                capacity = 0.0
            car = clean_device({
                CONF_DEVICE_NAME: LEGACY_CAR_NAME,
                CONF_DEVICE_TYPE: DEVICE_TYPE_CAR,
                CONF_DEVICE_SLUG: make_slug(
                    LEGACY_CAR_SLUG, DEVICE_TYPE_CAR, [d[CONF_DEVICE_SLUG] for d in devices]
                ),
                CONF_CAR_SOC: device[CONF_CAR_SOC],
                CONF_CAR_BATTERY: capacity if capacity > 0 else DEFAULT_CAR_BATTERY,
            })
            return [car] if car else []
    return []


def legacy_house_devices(config: dict, devices: list[dict]) -> list[dict]:
    """Solar and battery from the house / battery steps (v0.2.0-v0.12.0) as
    the devices ``solar`` and ``battery`` (v0.13.0), unless the list already
    has a device of that type."""
    types = {d[CONF_DEVICE_TYPE] for d in devices}
    taken = [d[CONF_DEVICE_SLUG] for d in devices]
    added: list[dict] = []
    if DEVICE_TYPE_SOLAR not in types and (
        config.get(CONF_SOLAR_POWER)
        or any(entity_list(config.get(k)) for k in SOLAR_FORECAST_KEYS)
    ):
        solar = {
            CONF_DEVICE_NAME: LEGACY_SOLAR_NAME,
            CONF_DEVICE_TYPE: DEVICE_TYPE_SOLAR,
            CONF_DEVICE_SLUG: make_slug(LEGACY_SOLAR_SLUG, DEVICE_TYPE_SOLAR, taken),
        }
        solar.update({key: config.get(key) for key in LEGACY_SOLAR_KEYS})
        added.append(clean_device(solar))
        taken.append(added[-1][CONF_DEVICE_SLUG])
    capacity = float(config.get(BATTERY_NUMBER_KEYS[0]) or 0)
    if DEVICE_TYPE_BATTERY not in types and (
        config.get(CONF_BATTERY_POWER) or config.get(CONF_BATTERY_SOC) or capacity > 0
    ):
        charge, discharge = battery_powers(config)
        battery = {
            CONF_DEVICE_NAME: LEGACY_BATTERY_NAME,
            CONF_DEVICE_TYPE: DEVICE_TYPE_BATTERY,
            CONF_DEVICE_SLUG: make_slug(LEGACY_BATTERY_SLUG, DEVICE_TYPE_BATTERY, taken),
        }
        battery.update({key: config.get(key) for key in LEGACY_BATTERY_KEYS})
        battery.update(
            {BATTERY_NUMBER_KEYS[1]: charge, BATTERY_NUMBER_KEYS[2]: discharge}
        )
        added.append(clean_device(battery))
    return added


def battery_phase_keys(config: dict) -> tuple[list[str], str] | None:
    """The home battery's sensor per phase and the box that flips them, or
    None without one per phase.

    v0.18.0-v0.28.0 had three separate phase sensors beside the total
    (still read when the first one is set). Since v0.29.0 the power sensor
    is the total, or L1 with L2 and L3 beside it.
    """
    legacy = list(CONF_BATTERY_PHASE_POWERS)
    if all(config.get(k) for k in legacy):
        return legacy, CONF_BATTERY_PHASE_INVERT
    if config.get(legacy[0]):
        return None
    keys = [CONF_BATTERY_POWER, *legacy[1:]]
    if all(config.get(k) for k in keys):
        return keys, CONF_BATTERY_INVERT
    return None


def battery_extra_phases(config: dict) -> list[str]:
    """L2 / L3 sensors added to the battery's power sensor (v0.29.0). Empty
    for the separate phase sensors of v0.18.0-v0.28.0, which sit beside a
    total."""
    if config.get(CONF_BATTERY_PHASE_POWERS[0]):
        return []
    return [config[k] for k in CONF_BATTERY_PHASE_POWERS[1:] if config.get(k)]


def effective_config(config: dict, devices: list[dict]) -> dict:
    """The config with the solar and battery keys taken from the devices.

    Solar: every solar device's power sensor and forecast sensors (lists,
    summed by the readers). Battery: the first battery device. Without such
    a device the keys are empty, so nothing needs solar or a battery.
    """
    out = dict(config)
    solars = [d for d in devices if d[CONF_DEVICE_TYPE] == DEVICE_TYPE_SOLAR]
    out[CONF_SOLAR_POWER] = [d[CONF_SOLAR_POWER] for d in solars if d.get(CONF_SOLAR_POWER)] or None
    for key in SOLAR_FORECAST_KEYS:
        out[key] = [e for d in solars for e in entity_list(d.get(key))] or None
    battery = next((d for d in devices if d[CONF_DEVICE_TYPE] == DEVICE_TYPE_BATTERY), None)
    for key in LEGACY_BATTERY_KEYS:
        out[key] = battery.get(key) if battery else None
    out[CONF_BATTERY_INVERT] = bool(battery and battery.get(CONF_BATTERY_INVERT))
    # The power per phase (v0.29.0): L2 / L3 beside the power sensor.
    for key in CONF_BATTERY_PHASE_POWERS:
        out[key] = battery.get(key) if battery else None
    out[CONF_BATTERY_PHASE_INVERT] = bool(battery and battery.get(CONF_BATTERY_PHASE_INVERT))
    out[CONF_BATTERY_MAX_POWER] = None
    return out


def device_errors(device_type: str, entities: dict) -> dict[str, str]:
    """What is missing for a device of this type."""
    if device_type == DEVICE_TYPE_HEAT_PUMP:
        if not entities.get(CONF_HP_RUNNING):
            return {CONF_HP_RUNNING: "running_required"}
        return {}
    if device_type == DEVICE_TYPE_SOLAR:
        if not any(
            entities.get(k)
            for k in (CONF_SOLAR_POWER, CONF_DEVICE_ENERGY, CONF_SOLAR_ENERGY_TODAY)
        ):
            return {CONF_SOLAR_POWER: "power_or_energy_required"}
        return {}
    if device_type == DEVICE_TYPE_BATTERY:
        if not entities.get(CONF_BATTERY_POWER) and not entities.get(CONF_BATTERY_SOC):
            return {CONF_BATTERY_POWER: "power_or_level_required"}
        # Balancing against the fuse itself needs the power on every phase,
        # or (v0.27.0) no phase sensor and the battery's own power sensor.
        if entities.get(CONF_BATTERY_SELF_BALANCING):
            if entities.get(CONF_BATTERY_PHASE_POWERS[0]):
                # Three separate phase sensors (v0.18.0-v0.28.0).
                for key in CONF_BATTERY_PHASE_POWERS:
                    if not entities.get(key):
                        return {key: "battery_phase_required"}
            elif not entities.get(CONF_BATTERY_POWER):
                return {CONF_BATTERY_POWER: "battery_balance_power_required"}
            else:
                # Total or L1, then L2 and L3 (v0.29.0): both or neither.
                l2, l3 = CONF_BATTERY_PHASE_POWERS[1:]
                if bool(entities.get(l2)) != bool(entities.get(l3)):
                    return {l3 if entities.get(l2) else l2: "battery_phase_required"}
        return {}
    if device_type == DEVICE_TYPE_CAR:
        return {}  # a car without sensors still has its name and size
    if device_type == DEVICE_TYPE_EV_CHARGER:
        # Start / stop buttons work only as a pair (EV Smart Charger).
        start = entities.get(CONF_CHARGER_START_BUTTON)
        stop = entities.get(CONF_CHARGER_STOP_BUTTON)
        if bool(start) != bool(stop):
            key = CONF_CHARGER_STOP_BUTTON if start else CONF_CHARGER_START_BUTTON
            return {key: "buttons_both_required"}
    if not entities.get(CONF_DEVICE_POWER) and not entities.get(CONF_DEVICE_ENERGY):
        return {CONF_DEVICE_POWER: "power_or_energy_required"}
    return {}


def name_error(name: str, others, device_type: str | None = None) -> str | None:
    """None when the name can be used, else the error key. A car may not be
    called "Guest" (the profile without sensors, v0.17.0)."""
    if not name:
        return "name_required"
    if device_type == DEVICE_TYPE_CAR and name.casefold() in RESERVED_CAR_NAMES:
        return "car_name_reserved"
    if name.casefold() in {str(o).casefold() for o in others}:
        return "name_exists"
    return None


def charger_status(
    power_w: float | None,
    threshold_w: float,
    raw: str | None = None,
    has_status: bool = False,
) -> str:
    """An EV charger's state (v0.62.1, EV Smart Charger's words): charging
    above the threshold; with a status sensor no car / complete / no contact
    / car connected from the charger's own status words (``charger.py``);
    without one idle (or unknown without a power reading)."""
    if power_w is not None and power_w > threshold_w:
        return "charging"
    if has_status:
        if is_unavailable(raw):
            return "offline"
        if is_disconnected(raw):
            return "no_car"
        if is_complete(raw):
            return "complete"
        return "connected"
    if power_w is None:
        return "unknown"
    return "idle"


def device_status(power_w: float | None, threshold_w: float) -> str:
    """Another device: on above the threshold, else off (or unknown)."""
    if power_w is None:
        return "unknown"
    return "on" if power_w > threshold_w else "off"



def type_error(device_type: str, devices: list[dict], editing: int | None) -> str | None:
    """None when a device of this type can be added, else the error key.
    There is one home battery (the planner plans one)."""
    if device_type == DEVICE_TYPE_BATTERY and any(
        d[CONF_DEVICE_TYPE] == DEVICE_TYPE_BATTERY
        for i, d in enumerate(devices)
        if i != editing
    ):
        return "battery_exists"
    return None


def battery_status(power_w: float | None, threshold_w: float) -> str:
    """The home battery: charging, discharging or idle (or unknown)."""
    if power_w is None:
        return "unknown"
    if power_w > threshold_w:
        return "charging"
    if power_w < -threshold_w:
        return "discharging"
    return "idle"


def battery_grid_charge_a(
    battery_w: float | None, grid_w: float | None, phases: int = 3, volts: float = 230.0
) -> float | None:
    """Current per phase the battery charges from the grid, from its total
    power (+ = charging) split evenly over the phases (v0.27.0). Only what
    the grid gives counts: solar charging is not on the fuse."""
    if battery_w is None:
        return None
    charging = max(0.0, battery_w)
    if grid_w is not None:
        charging = min(charging, max(0.0, grid_w))
    return charging / max(1, phases) / volts


def solar_status(power_w: float | None, threshold_w: float) -> str:
    """Solar: producing above the threshold, else idle (or unknown)."""
    if power_w is None:
        return "unknown"
    return "producing" if power_w > threshold_w else "idle"
