"""PowerPilot's buttons (v0.76.0).

Per EV charger "Charge plan for tomorrow": one tap sets tomorrow (today
before 04:00) to car ready, the plan's ready time (10:00) and target
(80 %), as a one-off (``ev_charge.QuickPlan``; the day's own values come
back after the ready time). It changes only PowerPilot's own settings;
nothing is sent to the charger. Made to be put on a dashboard.
"""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .device import Device
from .device_settings import ev_chargers
from .entity_names import localize_entities
from .hub import PowerPilotHub


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: PowerPilotHub = hass.data[DOMAIN][entry.entry_id]
    entities = [QuickPlanButton(hub, entry, device) for device in ev_chargers(hub)]
    localize_entities(entities, hass.config.language)
    async_add_entities(entities)


class QuickPlanButton(ButtonEntity):
    """One tap: a charge plan for tomorrow (v0.76.0)."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:car-clock"
    _attr_name = "Charge plan for tomorrow"

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        self.hub = hub
        self.device = device
        self._attr_unique_id = f"{entry.entry_id}_{device.slug}_quick_plan"
        self.entity_id = f"button.{DOMAIN}_{device.slug}_quick_plan"
        self._attr_device_info = device.device_info(entry.entry_id)
        self._shown: dict | None = None

    @property
    def extra_state_attributes(self) -> dict:
        quick = self.device.quick
        settings = self.device.settings
        return {
            "active": quick.active,
            "ready_by": quick.deadline.isoformat() if quick.deadline else None,
            "target": quick.set_to.get(f"target_{quick.day}") if quick.active else None,
            "ready_time": settings.quick_time if settings else None,
            "plan_target": settings.quick_target if settings else None,
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.add_listener(self._hub_updated))
        self._shown = self.extra_state_attributes

    def _hub_updated(self) -> None:
        attributes = self.extra_state_attributes
        if attributes != self._shown:
            self._shown = attributes
            self.async_write_ha_state()

    async def async_press(self) -> None:
        self.hub.quick_charge_plan(self.device.slug)
