"""Home Assistant's entities as ``entity_fit`` looks at them (v0.126.0)."""
from __future__ import annotations

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

from .entity_fit import Candidate
from .price_source import has_attribute_prices


def _of(registry, state: State) -> Candidate:
    entry = registry.async_get(state.entity_id)
    return Candidate(
        entity_id=state.entity_id,
        state=state.state,
        unit=state.attributes.get("unit_of_measurement")
        or getattr(entry, "unit_of_measurement", None),
        attributes=dict(state.attributes),
        # The core Nord Pool gives its prices through a service.
        prices=has_attribute_prices(state.attributes)
        or getattr(entry, "platform", None) == "nordpool",
    )


def candidate(hass: HomeAssistant, entity_id: str) -> Candidate | None:
    state = hass.states.get(entity_id)
    return None if state is None else _of(er.async_get(hass), state)


def candidates(hass: HomeAssistant, domains) -> list[Candidate]:
    registry = er.async_get(hass)
    return [_of(registry, state) for state in hass.states.async_all(sorted(set(domains)))]
