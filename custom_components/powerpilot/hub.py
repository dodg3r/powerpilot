"""PowerPilot hub: reads the house and tells the entities when it changes.

Read only. The hub tracks every mapped entity (and re-reads on a timer as a
backstop), builds a snapshot and calls its listeners. Later modules (battery,
EV, planner) hang off the same hub.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)

from .const import UPDATE_INTERVAL_SECONDS, has_heat_pump
from .heat_pump import HeatPumpReader, HeatPumpSnapshot


class PowerPilotHub:
    """Shared state for one config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str, config: dict) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self.config = config
        self.heat_pump: HeatPumpReader | None = (
            HeatPumpReader(hass, config) if has_heat_pump(config) else None
        )
        self.heat_pump_snapshot: HeatPumpSnapshot | None = None
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []

    def tracked_entities(self) -> list[str]:
        return self.heat_pump.entities() if self.heat_pump else []

    async def async_setup(self) -> None:
        self.refresh()
        entities = self.tracked_entities()
        if entities:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, entities, self._async_state_changed
                )
            )
        self._unsubs.append(
            async_track_time_interval(
                self.hass,
                self._async_interval,
                timedelta(seconds=UPDATE_INTERVAL_SECONDS),
            )
        )

    async def async_unload(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._listeners.clear()

    @callback
    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    @callback
    def refresh(self) -> None:
        if self.heat_pump is not None:
            self.heat_pump_snapshot = self.heat_pump.read()
        for listener in list(self._listeners):
            listener()

    @callback
    def _async_state_changed(self, event: Event) -> None:
        self.refresh()

    @callback
    def _async_interval(self, now) -> None:
        self.refresh()
