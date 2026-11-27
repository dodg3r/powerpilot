"""Config flow for PowerPilot.

Steps: name -> grid meter -> electricity price -> devices. Everything is
optional: PowerPilot shows what is mapped.

Devices (v0.8.0) work like the cars in EV Smart Charger: a list where a
device is added (name -> type -> that type's entities), changed or removed.
Since v0.13.0 solar and the home battery are devices too (the battery with
its size and powers), so nothing needs solar or a battery.

The options flow opens with a menu: Devices (only the list) or All settings
(grid -> price). Both store the result in ``entry.options``.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_HOUSE_DEVICES_MOVED,
    CONF_OUTDOOR_TEMP,
    CONF_WEATHER,
    CONF_CHARGER_STATUS,
    CONF_CHARGE_PLAN,
    CONF_DEVICE_ENERGY,
    CONF_DEVICE_NAME,
    CONF_DEVICE_POWER,
    CONF_DEVICE_SLUG,
    CONF_DEVICE_TYPE,
    CONF_DEVICES,
    CONF_GRID_EXPORT,
    CONF_GRID_INVERT,
    CONF_GRID_POWER,
    CONF_HP_ECO,
    CONF_HP_ENERGY,
    CONF_HP_INDOOR,
    CONF_HP_OUTDOOR,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
    CONF_PRICE_ADDITION,
    CONF_PRICE_SENSOR,
    CONF_PRICE_VAT,
    CONF_SOLAR_POWER,
    DEFAULT_BATTERY_CAPACITY,
    DEFAULT_BATTERY_MAX_POWER,
    DEFAULT_NAME,
    DEFAULT_PRICE_ADDITION,
    DEFAULT_PRICE_VAT,
    DEVICE_TYPE_BOOL_KEYS,
    DEVICE_TYPE_KEYS,
    DEVICE_TYPE_LIST_KEYS,
    DEVICE_TYPE_NUMBER_KEYS,
    DEVICE_TYPES,
    DOMAIN,
    HEAT_PUMP_KEYS,
    HOUSE_BOOL_KEYS,
    HOUSE_ENTITY_KEYS,
    HP_ECO_DOMAINS,
    HP_RUNNING_DOMAINS,
    LEGACY_BATTERY_KEYS,
    LEGACY_SOLAR_KEYS,
    SENSOR_DOMAINS,
    entity_list,
    CONF_CAR_CAPACITY,
    CONF_CHARGER_PHASES,
    CONF_CHARGER_MIN_A,
    CONF_CHARGER_MAX_A,
    CONF_CAR_SOC,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_SWITCH,
    CONF_MAIN_FUSE,
    CONF_FUSE_MARGIN,
    CONF_PHASE_CURRENTS,
    DEFAULT_FUSE_MARGIN,
    HOUSE_NUMBER_KEYS,
)
from .devices import (
    clean_device,
    device_errors,
    devices_from_config,
    make_slug,
    name_error,
    type_error,
)

_BATTERY_NUMBERS = {
    CONF_BATTERY_CAPACITY: (DEFAULT_BATTERY_CAPACITY, 0, 100, 0.1),
    CONF_BATTERY_MAX_CHARGE: (DEFAULT_BATTERY_MAX_POWER, 0, 50, 0.1),
    CONF_BATTERY_MAX_DISCHARGE: (DEFAULT_BATTERY_MAX_POWER, 0, 50, 0.1),
    # An EV charger's fixed facts (v0.16.0); car size 0 = no own charging plan.
    CONF_CAR_CAPACITY: (0.0, 0, 200, 0.5),
    CONF_CHARGER_PHASES: (3, 1, 3, 1),
    CONF_CHARGER_MIN_A: (6, 1, 32, 1),
    CONF_CHARGER_MAX_A: (16, 1, 80, 1),
}

_DOMAINS = {
    CONF_HP_RUNNING: HP_RUNNING_DOMAINS,
    CONF_HP_ECO: HP_ECO_DOMAINS,
    CONF_HP_INDOOR: SENSOR_DOMAINS,
    CONF_HP_OUTDOOR: SENSOR_DOMAINS,
    CONF_HP_POWER: SENSOR_DOMAINS,
    CONF_HP_ENERGY: SENSOR_DOMAINS,
    CONF_DEVICE_POWER: SENSOR_DOMAINS,
    CONF_DEVICE_ENERGY: SENSOR_DOMAINS,
    CONF_CHARGER_STATUS: ["sensor", "binary_sensor", "select"],
    CONF_CHARGE_PLAN: SENSOR_DOMAINS,
    CONF_SOLAR_POWER: SENSOR_DOMAINS,
    CONF_BATTERY_POWER: SENSOR_DOMAINS,
    CONF_BATTERY_SOC: ["sensor", "number", "input_number"],
    CONF_CAR_SOC: ["sensor", "number", "input_number"],
    CONF_CHARGER_CURRENT: ["number", "input_number"],
    CONF_CHARGER_SWITCH: ["switch", "input_boolean"],
}

# Labels in the device list and the type picker (selector labels cannot be
# translated in Home Assistant 2023.1).
_DEVICE_ACTION = "action"
_LABELS = {
    "en": {
        "done": "Done",
        "save": "Save",
        "add": "Add a device",
        "edit": "Change {name}",
        "remove": "Remove {name}",
        "heat_pump": "Heat pump",
        "ev_charger": "EV charger",
        "solar": "Solar panels",
        "battery": "Home battery",
        "other": "Other",
        "none": "No devices yet.",
    },
    "sv": {
        "done": "Klar",
        "save": "Spara",
        "add": "Lägg till enhet",
        "edit": "Ändra {name}",
        "remove": "Ta bort {name}",
        "heat_pump": "Värmepump",
        "ev_charger": "Billaddare",
        "solar": "Solceller",
        "battery": "Hemmabatteri",
        "other": "Annat",
        "none": "Inga enheter än.",
    },
}


def _entity_field(key: str, current: dict, domains: list[str]) -> tuple:
    value = current.get(key)
    description = {"suggested_value": value} if value else None
    return (
        vol.Optional(key, description=description),
        selector.EntitySelector(selector.EntitySelectorConfig(domain=domains)),
    )


def house_schema(current: dict | None = None) -> vol.Schema:
    current = current or {}
    fields: dict[Any, Any] = {}
    for key in (CONF_GRID_POWER, CONF_GRID_EXPORT):
        marker, sel = _entity_field(key, current, SENSOR_DOMAINS)
        fields[marker] = sel
    fields[vol.Optional(CONF_GRID_INVERT, default=bool(current.get(CONF_GRID_INVERT)))] = (
        selector.BooleanSelector()
    )
    # The house use follows the outdoor temperature (v0.14.0).
    marker, sel = _entity_field(CONF_OUTDOOR_TEMP, current, SENSOR_DOMAINS)
    fields[marker] = sel
    marker, sel = _entity_field(CONF_WEATHER, current, ["weather"])
    fields[marker] = sel
    # The main fuse (v0.16.0): size 0 = no load balancing.
    for key, default, high, step in (
        (CONF_MAIN_FUSE, 0, 200, 1),
        (CONF_FUSE_MARGIN, DEFAULT_FUSE_MARGIN, 20, 0.5),
    ):
        value = current.get(key)
        fields[vol.Optional(key, default=default if value is None else value)] = (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=high, step=step, mode=selector.NumberSelectorMode.BOX
                )
            )
        )
    for key in CONF_PHASE_CURRENTS:
        marker, sel = _entity_field(key, current, SENSOR_DOMAINS)
        fields[marker] = sel
    return vol.Schema(fields)


def normalize_house(user_input: dict) -> dict:
    data: dict[str, Any] = {key: user_input.get(key) or None for key in HOUSE_ENTITY_KEYS}
    for key in HOUSE_BOOL_KEYS:
        data[key] = bool(user_input.get(key))
    for key in HOUSE_NUMBER_KEYS:
        try:
            data[key] = max(0.0, float(user_input.get(key) or 0))
        except (TypeError, ValueError):
            data[key] = 0.0
    return data


def price_schema(current: dict | None = None) -> vol.Schema:
    current = current or {}
    marker, sel = _entity_field(CONF_PRICE_SENSOR, current, SENSOR_DOMAINS)
    addition = current.get(CONF_PRICE_ADDITION)
    vat = current.get(CONF_PRICE_VAT)
    return vol.Schema(
        {
            marker: sel,
            vol.Optional(
                CONF_PRICE_ADDITION,
                default=DEFAULT_PRICE_ADDITION if addition is None else addition,
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=10, step=0.01, mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Optional(
                CONF_PRICE_VAT, default=DEFAULT_PRICE_VAT if vat is None else vat
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=50, step=1, mode=selector.NumberSelectorMode.BOX
                )
            ),
        }
    )


def normalize_price(user_input: dict) -> dict:
    return {
        CONF_PRICE_SENSOR: user_input.get(CONF_PRICE_SENSOR) or None,
        CONF_PRICE_ADDITION: float(
            user_input.get(CONF_PRICE_ADDITION) or DEFAULT_PRICE_ADDITION
        ),
        CONF_PRICE_VAT: float(user_input.get(CONF_PRICE_VAT) or DEFAULT_PRICE_VAT),
    }


def _labels(hass) -> dict:
    lang = (getattr(getattr(hass, "config", None), "language", None) or "en")
    return _LABELS["sv"] if str(lang).startswith("sv") else _LABELS["en"]


def devices_list_schema(labels: dict, devices: list[dict], save: bool) -> vol.Schema:
    options = [
        {"value": "done", "label": labels["save"] if save else labels["done"]},
        {"value": "add", "label": labels["add"]},
    ]
    for index, device in enumerate(devices):
        options.append(
            {"value": f"edit:{index}", "label": labels["edit"].format(name=device[CONF_DEVICE_NAME])}
        )
    for index, device in enumerate(devices):
        options.append(
            {"value": f"remove:{index}", "label": labels["remove"].format(name=device[CONF_DEVICE_NAME])}
        )
    return vol.Schema(
        {
            vol.Required(_DEVICE_ACTION, default="done"): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options, mode=selector.SelectSelectorMode.LIST
                )
            )
        }
    )


def devices_text(labels: dict, devices: list[dict]) -> str:
    """The list shown above the actions."""
    if not devices:
        return labels["none"]
    return "\n".join(
        f"- {d[CONF_DEVICE_NAME]} ({labels[d[CONF_DEVICE_TYPE]]})" for d in devices
    )


def device_schema(labels: dict, current: dict | None = None) -> vol.Schema:
    current = current or {}
    return vol.Schema(
        {
            vol.Required(
                CONF_DEVICE_NAME, default=current.get(CONF_DEVICE_NAME) or ""
            ): str,
            vol.Required(
                CONF_DEVICE_TYPE, default=current.get(CONF_DEVICE_TYPE) or DEVICE_TYPES[0]
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[{"value": t, "label": labels[t]} for t in DEVICE_TYPES],
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
        }
    )


def device_entities_schema(device_type: str, current: dict | None = None) -> vol.Schema:
    """The entities (and for a battery its fixed facts) of a device type,
    prefilled with the current mapping."""
    current = current or {}
    fields: dict[Any, Any] = {}
    for key in DEVICE_TYPE_KEYS[device_type]:
        marker, sel = _entity_field(key, current, _DOMAINS[key])
        fields[marker] = sel
    for key in DEVICE_TYPE_BOOL_KEYS.get(device_type, ()):
        fields[vol.Optional(key, default=bool(current.get(key)))] = selector.BooleanSelector()
    for key in DEVICE_TYPE_LIST_KEYS.get(device_type, ()):
        # Several sensors (one per roof plane) are summed.
        value = entity_list(current.get(key))
        description = {"suggested_value": value} if value else None
        fields[vol.Optional(key, description=description)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=SENSOR_DOMAINS, multiple=True)
        )
    for key in DEVICE_TYPE_NUMBER_KEYS.get(device_type, ()):
        default, low, high, step = _BATTERY_NUMBERS[key]
        value = current.get(key)
        fields[vol.Optional(key, default=default if value is None else value)] = (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=low, max=high, step=step, mode=selector.NumberSelectorMode.BOX
                )
            )
        )
    return vol.Schema(fields)


def normalize_device_entities(device_type: str, user_input: dict) -> tuple[dict, dict]:
    """Return (entities, errors). Cleared fields are stored as None."""
    data: dict[str, Any] = {
        key: user_input.get(key) or None for key in DEVICE_TYPE_KEYS[device_type]
    }
    for key in DEVICE_TYPE_BOOL_KEYS.get(device_type, ()):
        data[key] = bool(user_input.get(key))
    for key in DEVICE_TYPE_LIST_KEYS.get(device_type, ()):
        data[key] = entity_list(user_input.get(key)) or None
    for key in DEVICE_TYPE_NUMBER_KEYS.get(device_type, ()):
        default = _BATTERY_NUMBERS[key][0]
        value = user_input.get(key)
        data[key] = float(default if value is None else value)
    return data, device_errors(device_type, data)


class _DeviceSteps:
    """The device list, shared by the config flow and the options flow."""

    _devices: list[dict] | None = None
    _editing: int | None = None
    _pending: dict | None = None
    _save_label = False

    def _seed_devices(self) -> list[dict]:
        if self._devices is None:
            self._devices = devices_from_config(self._base())
        return self._devices

    def _base(self) -> dict:
        raise NotImplementedError

    async def _async_devices_done(self):
        raise NotImplementedError

    def _device_data(self) -> dict:
        """The device list for the entry. The single heat pump keys of
        v0.1.0-v0.7.0 and the solar / battery keys of v0.2.0-v0.12.0 are
        cleared: the list holds them now."""
        data: dict[str, Any] = {CONF_DEVICES: list(self._seed_devices())}
        data.update({key: None for key in HEAT_PUMP_KEYS})
        data.update({key: None for key in LEGACY_SOLAR_KEYS + LEGACY_BATTERY_KEYS})
        data[CONF_HOUSE_DEVICES_MOVED] = True
        return data

    async def async_step_devices(self, user_input: dict | None = None):
        devices = self._seed_devices()
        if user_input is not None:
            action = str(user_input.get(_DEVICE_ACTION, "done"))
            if action == "add":
                self._editing, self._pending = None, None
                return await self.async_step_device()
            if action.startswith("edit:"):
                index = int(action.split(":", 1)[1])
                if 0 <= index < len(devices):
                    self._editing, self._pending = index, None
                    return await self.async_step_device()
            elif action.startswith("remove:"):
                index = int(action.split(":", 1)[1])
                if 0 <= index < len(devices):
                    devices.pop(index)
            elif action == "done":
                return await self._async_devices_done()
        labels = _labels(self.hass)
        return self.async_show_form(
            step_id="devices",
            data_schema=devices_list_schema(labels, devices, self._save_label),
            description_placeholders={"devices": devices_text(labels, devices)},
        )

    async def async_step_device(self, user_input: dict | None = None):
        devices = self._seed_devices()
        current = devices[self._editing] if self._editing is not None else None
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input.get(CONF_DEVICE_NAME) or "").strip()
            device_type = user_input.get(CONF_DEVICE_TYPE)
            others = [
                d[CONF_DEVICE_NAME] for i, d in enumerate(devices) if i != self._editing
            ]
            error = name_error(name, others)
            if error:
                errors[CONF_DEVICE_NAME] = error
            if device_type not in DEVICE_TYPES:
                errors[CONF_DEVICE_TYPE] = "type_required"
            elif type_error(device_type, devices, self._editing):
                errors[CONF_DEVICE_TYPE] = type_error(device_type, devices, self._editing)
            if not errors:
                self._pending = {CONF_DEVICE_NAME: name, CONF_DEVICE_TYPE: device_type}
                return await self._async_step_entities(None)
            current = {**(current or {}), CONF_DEVICE_NAME: name, CONF_DEVICE_TYPE: device_type}
        return self.async_show_form(
            step_id="device",
            data_schema=device_schema(_labels(self.hass), current),
            errors=errors,
        )

    async def _async_step_entities(self, user_input: dict | None):
        pending = self._pending or {}
        device_type = pending.get(CONF_DEVICE_TYPE, DEVICE_TYPES[0])
        devices = self._seed_devices()
        current = devices[self._editing] if self._editing is not None else {}
        errors: dict[str, str] = {}
        if user_input is not None:
            entities, errors = normalize_device_entities(device_type, user_input)
            if not errors:
                if self._editing is None:
                    slug = make_slug(
                        pending[CONF_DEVICE_NAME],
                        device_type,
                        [d[CONF_DEVICE_SLUG] for d in devices],
                    )
                else:
                    slug = current[CONF_DEVICE_SLUG]
                device = clean_device(
                    {**pending, CONF_DEVICE_SLUG: slug, **entities}
                )
                if self._editing is None:
                    devices.append(device)
                else:
                    devices[self._editing] = device
                self._editing, self._pending = None, None
                return await self.async_step_devices()
            current = user_input
        return self.async_show_form(
            step_id=f"device_{device_type}",
            data_schema=device_entities_schema(device_type, current),
            errors=errors,
            description_placeholders={"name": pending.get(CONF_DEVICE_NAME, "")},
        )

    async def async_step_device_heat_pump(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)

    async def async_step_device_ev_charger(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)

    async def async_step_device_other(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)

    async def async_step_device_solar(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)

    async def async_step_device_battery(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)


class PowerPilotConfigFlow(_DeviceSteps, config_entries.ConfigFlow, domain=DOMAIN):
    """Set up PowerPilot."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict | None = None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            self._data[CONF_NAME] = user_input.get(CONF_NAME) or DEFAULT_NAME
            return await self.async_step_house()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Optional(CONF_NAME, default=DEFAULT_NAME): str}
            ),
        )

    async def async_step_house(self, user_input: dict | None = None):
        if user_input is not None:
            self._data.update(normalize_house(user_input))
            return await self.async_step_price()
        return self.async_show_form(step_id="house", data_schema=house_schema())

    async def async_step_price(self, user_input: dict | None = None):
        if user_input is not None:
            self._data.update(normalize_price(user_input))
            return await self.async_step_devices()
        return self.async_show_form(step_id="price", data_schema=price_schema())

    def _base(self) -> dict:
        return self._data

    async def _async_devices_done(self):
        self._data.update(self._device_data())
        return self.async_create_entry(title=self._data[CONF_NAME], data=self._data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return PowerPilotOptionsFlow(config_entry)


class PowerPilotOptionsFlow(_DeviceSteps, config_entries.OptionsFlow):
    """Configure: the devices, or all other settings."""

    _save_label = True

    def __init__(self, config_entry) -> None:
        # Not self.config_entry: newer Home Assistant makes it a read-only
        # property, and assigning it fails (500 when opening Configure).
        self._entry = config_entry
        self._data: dict[str, Any] = {}

    def _current(self) -> dict:
        return {**self._entry.data, **self._entry.options, **self._data}

    def _base(self) -> dict:
        return {**self._entry.data, **self._entry.options}

    def _save(self, data: dict):
        """Keep what this walk did not touch."""
        return self.async_create_entry(
            title="", data={**self._entry.options, **data}
        )

    async def async_step_init(self, user_input: dict | None = None):
        return self.async_show_menu(step_id="init", menu_options=["devices", "house"])

    async def _async_devices_done(self):
        return self._save(self._device_data())

    async def async_step_house(self, user_input: dict | None = None):
        if user_input is not None:
            self._data.update(normalize_house(user_input))
            return await self.async_step_price()
        return self.async_show_form(
            step_id="house", data_schema=house_schema(self._current())
        )

    async def async_step_price(self, user_input: dict | None = None):
        if user_input is not None:
            self._data.update(normalize_price(user_input))
            return self._save(self._data)
        return self.async_show_form(
            step_id="price", data_schema=price_schema(self._current())
        )
