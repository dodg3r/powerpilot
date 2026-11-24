"""Config flow for PowerPilot."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_HP_ECO,
    CONF_HP_ENERGY,
    CONF_HP_INDOOR,
    CONF_HP_OUTDOOR,
    CONF_HP_POWER,
    CONF_HP_RUNNING,
    DEFAULT_NAME,
    DOMAIN,
    HEAT_PUMP_KEYS,
    HP_ECO_DOMAINS,
    HP_RUNNING_DOMAINS,
    SENSOR_DOMAINS,
)

_DOMAINS = {
    CONF_HP_RUNNING: HP_RUNNING_DOMAINS,
    CONF_HP_ECO: HP_ECO_DOMAINS,
    CONF_HP_INDOOR: SENSOR_DOMAINS,
    CONF_HP_OUTDOOR: SENSOR_DOMAINS,
    CONF_HP_POWER: SENSOR_DOMAINS,
    CONF_HP_ENERGY: SENSOR_DOMAINS,
}


def heat_pump_schema(current: dict | None = None) -> vol.Schema:
    """Every field optional, prefilled with the current mapping."""
    current = current or {}
    fields: dict[Any, Any] = {}
    for key in HEAT_PUMP_KEYS:
        value = current.get(key)
        description = {"suggested_value": value} if value else None
        fields[vol.Optional(key, description=description)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=_DOMAINS[key])
        )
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
            return await self.async_step_heat_pump()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Optional(CONF_NAME, default=DEFAULT_NAME): str}
            ),
        )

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
    """Change the mapped entities."""

    def __init__(self, config_entry) -> None:
        self.config_entry = config_entry

    async def async_step_init(self, user_input: dict | None = None):
        return await self.async_step_heat_pump(user_input)

    async def async_step_heat_pump(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        current = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            data, errors = normalize_heat_pump(user_input)
            if not errors:
                return self.async_create_entry(title="", data=data)
            current = user_input
        return self.async_show_form(
            step_id="heat_pump",
            data_schema=heat_pump_schema(current),
            errors=errors,
        )
