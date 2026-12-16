"""PowerPilot: house energy overview and planner for Home Assistant.

Read only: it reads the entities the user maps and shows them. It never sends
a command to any device.
"""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    CARDS_FILENAME,
    DEVICE_TYPE_EV_CHARGER,
    DEVICE_TYPE_HEAT_PUMP,
    DOMAIN,
    FRONTEND_URL_BASE,
    MANUFACTURER,
    PANEL_COMPONENT,
    PANEL_FILENAME,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL_PATH,
    PLATFORMS,
    VERSION,
)
from .day_view import async_register as async_register_day_view
from .hub import PowerPilotHub

_LOGGER = logging.getLogger(__name__)
FRONTEND_DIR = Path(__file__).parent / "frontend"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up PowerPilot from a config entry."""
    # The options flow stores a changed mapping in options; it wins.
    hub = PowerPilotHub(hass, entry.entry_id, {**entry.data, **entry.options})
    await hub.async_setup()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = hub
    _create_main_device(hass, entry, hub)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    async_register_day_view(hass)
    _remove_stale_devices(hass, entry, hub)
    _remove_old_ev_entities(hass, entry, hub)
    await _async_register_panel(hass, entry.data.get(CONF_NAME) or PANEL_TITLE)
    await _async_register_cards(hass)
    _LOGGER.info("PowerPilot %s set up (read only)", VERSION)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hub: PowerPilotHub = hass.data[DOMAIN].pop(entry.entry_id)
        await hub.async_unload()
        _remove_panel(hass)
    return unloaded


def _create_main_device(
    hass: HomeAssistant, entry: ConfigEntry, hub: PowerPilotHub
) -> None:
    """Create PowerPilot's own device first, so the devices can name it by
    its registry id (`via_device_id`, Home Assistant 2026.9 and later)."""
    main = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer=MANUFACTURER,
        model="PowerPilot",
        sw_version=VERSION,
    )
    for device in hub.devices:
        device.parent_id = main.id


def _remove_stale_devices(
    hass: HomeAssistant, entry: ConfigEntry, hub: PowerPilotHub
) -> None:
    """Remove the Home Assistant devices (and their entities) of devices
    that were removed in Configure."""
    registry = dr.async_get(hass)
    wanted = {entry.entry_id} | {f"{entry.entry_id}_{d.slug}" for d in hub.devices}
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        ids = {value for domain, value in device.identifiers if domain == DOMAIN}
        if ids and not ids & wanted:
            registry.async_remove_device(device.id)


# A charger's settings of v0.16.0 replaced by the weekly planner and the
# charging profile in v0.17.0.
# "Energy today" of an EV charger, removed in v0.62.0 ("Charged today"
# counts the same from the meter or the power).
# "Cycles today" given to EV chargers by mistake in v0.62.0.
# The old Force charging, Force off at unplug and the Boost schedule,
# removed in v0.72.0 (Boost is Force charging now).
_OLD_EV_KEYS = (
    "target_soc", "ready_by", "solar_charging", "energy_today", "cycles_today",
    "force", "force_auto_off", "boost_schedule", "boost_start", "boost_end",
)


# The main mode PowerPilot AI / Manual (v0.44.0), removed in v0.73.0:
# PowerPilot always plans; the strategy and each device's mode remain.
_OLD_KEYS = ("main_mode",)


# A heat pump's "Less use the hour after Eco", replaced in v0.71.0 by
# "Extra use after Eco" (the other way round) and its hours.
_OLD_HEAT_PUMP_KEYS = ("eco_after_kwh",)


def _remove_old_ev_entities(
    hass: HomeAssistant, entry: ConfigEntry, hub: PowerPilotHub
) -> None:
    registry = er.async_get(hass)
    old = {
        f"{entry.entry_id}_{d.slug}_{key}"
        for d in hub.devices
        if d.type == DEVICE_TYPE_EV_CHARGER
        for key in _OLD_EV_KEYS
    } | {
        f"{entry.entry_id}_{d.slug}_{key}"
        for d in hub.devices
        if d.type == DEVICE_TYPE_HEAT_PUMP
        for key in _OLD_HEAT_PUMP_KEYS
    } | {f"{entry.entry_id}_{key}" for key in _OLD_KEYS}
    # The one-tap charge plan was a button in v0.77.0, a switch since v0.79.0.
    old_buttons = {
        f"{entry.entry_id}_{d.slug}_quick_plan"
        for d in hub.devices
        if d.type == DEVICE_TYPE_EV_CHARGER
    }
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id in old or (
            entity.domain == "button" and entity.unique_id in old_buttons
        ):
            registry.async_remove(entity.entity_id)


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def _async_register_static(hass: HomeAssistant) -> bool:
    """Serve the panel's JavaScript. Once per Home Assistant start."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get("_static_registered"):
        return True
    http = getattr(hass, "http", None)
    if http is None:
        return False
    try:
        from homeassistant.components.http import StaticPathConfig

        await http.async_register_static_paths(
            [StaticPathConfig(FRONTEND_URL_BASE, str(FRONTEND_DIR), False)]
        )
    except ImportError:  # Home Assistant before 2024.7
        await hass.async_add_executor_job(
            http.register_static_path, FRONTEND_URL_BASE, str(FRONTEND_DIR), False
        )
    domain_data["_static_registered"] = True
    return True


async def _async_register_panel(hass: HomeAssistant, title: str) -> None:
    """Add PowerPilot to the sidebar (needs the frontend; skipped in tests)."""
    if "frontend" not in hass.config.components:
        return
    if not await _async_register_static(hass):
        return
    from homeassistant.components import panel_custom

    digest = await hass.async_add_executor_job(_panel_hash)
    _remove_panel(hass)
    hass.data[DOMAIN]["_panel_registered"] = True
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=f"{PANEL_COMPONENT}-{digest}",
        sidebar_title=title,
        sidebar_icon=PANEL_ICON,
        module_url=f"{FRONTEND_URL_BASE}/{PANEL_FILENAME}?v={VERSION}&h={digest}",
        require_admin=False,
        config={"version": VERSION},
    )


def _panel_hash() -> str:
    """Changes whenever a file of the panel changes (the entry module and its
    parts under ``panel/``, v0.92.0), so browsers load the new ones."""
    digest = hashlib.sha256()
    for path in [FRONTEND_DIR / PANEL_FILENAME, *sorted((FRONTEND_DIR / "panel").glob("*.js"))]:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:8]


def _file_hash(name: str) -> str:
    data = (FRONTEND_DIR / name).read_bytes()
    return hashlib.sha256(data).hexdigest()[:8]


def cards_url(panel_hash: str, cards_hash: str) -> str:
    """The dashboard cards' module (v0.53.0). It imports the panel with the
    panel's own ``?v=&h=`` query, so the page and the cards share one copy;
    ``c`` changes with the cards file."""
    return f"{FRONTEND_URL_BASE}/{CARDS_FILENAME}?v={VERSION}&h={panel_hash}&c={cards_hash}"


async def _async_register_cards(hass: HomeAssistant) -> None:
    """Load the dashboard cards on every page of the frontend (v0.53.0), so
    they show up under Add card without a dashboard resource to add by
    hand. Once per Home Assistant start; skipped without the frontend."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get("_cards_url") or "frontend" not in hass.config.components:
        return
    if not await _async_register_static(hass):
        return
    from homeassistant.components import frontend

    panel_hash = await hass.async_add_executor_job(_panel_hash)
    card_hash = await hass.async_add_executor_job(_file_hash, CARDS_FILENAME)
    url = cards_url(panel_hash, card_hash)
    frontend.add_extra_js_url(hass, url)
    domain_data["_cards_url"] = url


def _remove_panel(hass: HomeAssistant) -> None:
    domain_data = hass.data.get(DOMAIN, {})
    if not domain_data.pop("_panel_registered", False):
        return
    from homeassistant.components import frontend

    frontend.async_remove_panel(hass, PANEL_URL_PATH)
