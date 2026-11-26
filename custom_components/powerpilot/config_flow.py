"""Config flow for PowerPilot.

Steps: name -> house meters -> electricity price -> battery planner ->
heat pump. Every entity is
optional: PowerPilot shows what is mapped. The options flow walks the same
steps (without the name) and stores the result in ``entry.options``.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    BATTERY_NUMBER_KEYS,
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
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
    DOMAIN,
    HEAT_PUMP_KEYS,
    HOUSE_BOOL_KEYS,
    HOUSE_ENTITY_KEYS,
    HP_ECO_DOMAINS,
    HP_RUNNING_DOMAINS,
    SENSOR_DOMAINS,
    SOLAR_FORECAST_KEYS,
    battery_powers,
    entity_list,
)

_BATTERY_NUMBERS = {
    CONF_BATTERY_CAPACITY: (DEFAULT_BATTERY_CAPACITY, 0, 100, 0.1),
    CONF_BATTERY_MAX_CHARGE: (DEFAULT_BATTERY_MAX_POWER, 0, 50, 0.1),
    CONF_BATTERY_MAX_DISCHARGE: (DEFAULT_BATTERY_MAX_POWER, 0, 50, 0.1),
}

_DOMAINS = {
    CONF_HP_RUNNING: HP_RUNNING_DOMAINS,
    CONF_HP_ECO: HP_ECO_DOMAINS,
    CONF_HP_INDOOR: SENSOR_DOMAINS,
    CONF_HP_OUTDOOR: SENSOR_DOMAINS,
    CONF_HP_POWER: SENSOR_DOMAINS,
    CONF_HP_ENERGY: SENSOR_DOMAINS,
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
    marker, sel = _entity_field(CONF_SOLAR_POWER, current, SENSOR_DOMAINS)
    fields[marker] = sel
    marker, sel = _entity_field(CONF_BATTERY_POWER, current, SENSOR_DOMAINS)
    fields[marker] = sel
    fields[
        vol.Optional(CONF_BATTERY_INVERT, default=bool(current.get(CONF_BATTERY_INVERT)))
    ] = selector.BooleanSelector()
    marker, sel = _entity_field(
        CONF_BATTERY_SOC, current, ["sensor", "number", "input_number"]
    )
    fields[marker] = sel
    return vol.Schema(fields)


def normalize_house(user_input: dict) -> dict:
    data: dict[str, Any] = {key: user_input.get(key) or None for key in HOUSE_ENTITY_KEYS}
    for key in HOUSE_BOOL_KEYS:
        data[key] = bool(user_input.get(key))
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


def battery_schema(current: dict | None = None) -> vol.Schema:
    """The battery's fixed facts (size, charge and discharge power) and the
    solar forecast. Settings that change over time are number entities."""
    current = current or {}
    fields: dict[Any, Any] = {}
    charge, discharge = battery_powers(current)
    filled = {
        **current,
        CONF_BATTERY_MAX_CHARGE: charge or None,
        CONF_BATTERY_MAX_DISCHARGE: discharge or None,
    }
    for key in BATTERY_NUMBER_KEYS:
        default, low, high, step = _BATTERY_NUMBERS[key]
        value = filled.get(key)
        fields[vol.Optional(key, default=default if value is None else value)] = (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=low, max=high, step=step, mode=selector.NumberSelectorMode.BOX
                )
            )
        )
    for key in SOLAR_FORECAST_KEYS:
        # Several sensors (one per roof plane) are summed.
        value = entity_list(current.get(key))
        description = {"suggested_value": value} if value else None
        fields[vol.Optional(key, description=description)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=SENSOR_DOMAINS, multiple=True)
        )
    return vol.Schema(fields)


def normalize_battery(user_input: dict) -> dict:
    data: dict[str, Any] = {}
    for key in BATTERY_NUMBER_KEYS:
        default = _BATTERY_NUMBERS[key][0]
        value = user_input.get(key)
        data[key] = float(default if value is None else value)
    for key in SOLAR_FORECAST_KEYS:
        data[key] = entity_list(user_input.get(key)) or None
    return data


def heat_pump_schema(current: dict | None = None) -> vol.Schema:
    """Every field optional, prefilled with the current mapping."""
    current = current or {}
    fields: dict[Any, Any] = {}
    for key in HEAT_PUMP_KEYS:
        marker, sel = _entity_field(key, current, _DOMAINS[key])
        fields[marker] = sel
    return vol.Schema(fields)


def normalize_heat_pump(user_input: dict) -> tuple[dict, dict]:
    """Return (data, errors). Cleared fields are stored as None."""
    data = {key: user_input.get(key) or None for key in HEAT_PUMP_KEYS}
    errors: dict[str, str] = {}
    others = any(data[key] for key in HEAT_PUMP_KEYS if key != CONF_HP_RUNNING)
    if others and not data[CONF_HP_RUNNING]:
        errors[CONF_HP_RUNNING] = "running_required"
    return data, errors


class PowerPilotConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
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
            return await self.async_step_battery()
        return self.async_show_form(step_id="price", data_schema=price_schema())

    async def async_step_battery(self, user_input: dict | None = None):
        if user_input is not None:
            self._data.update(normalize_battery(user_input))
            return await self.async_step_heat_pump()
        return self.async_show_form(step_id="battery", data_schema=battery_schema())

    async def async_step_heat_pump(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = normalize_heat_pump(user_input)
            if not errors:
                self._data.update(data)
                return self.async_create_entry(
                    title=self._data[CONF_NAME], data=self._data
                )
        return self.async_show_form(
            step_id="heat_pump",
            data_schema=heat_pump_schema(user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return PowerPilotOptionsFlow(config_entry)


class PowerPilotOptionsFlow(config_entries.OptionsFlow):
    """Change the mapped entities and the price settings."""

    def __init__(self, config_entry) -> None:
        # Not self.config_entry: newer Home Assistant makes it a read-only
        # property, and assigning it fails (500 when opening Configure).
        self._entry = config_entry
        self._data: dict[str, Any] = {}

    def _current(self) -> dict:
        return {**self._entry.data, **self._entry.options, **self._data}

    async def async_step_init(self, user_input: dict | None = None):
        return await self.async_step_house()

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
            return await self.async_step_battery()
        return self.async_show_form(
            step_id="price", data_schema=price_schema(self._current())
        )

    async def async_step_battery(self, user_input: dict | None = None):
        if user_input is not None:
            self._data.update(normalize_battery(user_input))
            return await self.async_step_heat_pump()
        return self.async_show_form(
            step_id="battery", data_schema=battery_schema(self._current())
        )

    async def async_step_heat_pump(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        current = self._current()
        if user_input is not None:
            data, errors = normalize_heat_pump(user_input)
            if not errors:
                self._data.update(data)
                return self.async_create_entry(title="", data=self._data)
            current = user_input
        return self.async_show_form(
            step_id="heat_pump",
            data_schema=heat_pump_schema(current),
            errors=errors,
        )
