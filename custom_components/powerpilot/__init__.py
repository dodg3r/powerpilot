"""PowerPilot: house energy overview and planner for Home Assistant.

Version 0.1 is read only: it reads the entities the user maps and shows
them. It never sends a command to any device.
"""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PLATFORMS
from .hub import PowerPilotHub

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up PowerPilot from a config entry."""
    # The options flow stores a changed mapping in options; it wins.
    hub = PowerPilotHub(hass, entry.entry_id, {**entry.data, **entry.options})
    await hub.async_setup()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    _LOGGER.info("PowerPilot set up (read only)")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hub: PowerPilotHub = hass.data[DOMAIN].pop(entry.entry_id)
        await hub.async_unload()
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
