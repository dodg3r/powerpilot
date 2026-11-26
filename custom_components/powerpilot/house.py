"""House energy flows (read only).

Reads the mapped meters (grid, solar, home battery) and works out the flows
the house view draws. The math is pure so it can be tested without Home
Assistant.

Sign conventions after normalisation:
- grid_w: + = import from the grid, - = export
- battery_w: + = charging, - = discharging
- house_w: what the house uses = solar + grid - battery (never below 0)
"""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.core import HomeAssistant

from .const import (
    entity_list,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_GRID_EXPORT,
    CONF_GRID_INVERT,
    CONF_GRID_POWER,
    CONF_SOLAR_POWER,
)
from .heat_pump import _number, power_to_w

# Below this a flow is drawn as idle (meter noise).
IDLE_W = 30.0


@dataclass(frozen=True)
class HouseSnapshot:
    """One reading of the house."""

    grid_w: float | None
    solar_w: float | None
    battery_w: float | None
    battery_soc: float | None
    house_w: float | None


def net_grid_w(
    grid: float | None, export: float | None, invert: bool
) -> float | None:
    """Net grid power, + = import. With an export sensor: import - |export|."""
    if grid is None:
        return None
    value = -grid if invert else grid
    if export is not None:
        value = abs(value) - abs(export)
    return value


def house_consumption_w(
    grid_w: float | None, solar_w: float | None, battery_w: float | None
) -> float | None:
    """What the house uses. Needs the grid; solar and battery count as 0."""
    if grid_w is None:
        return None
    return max(0.0, (solar_w or 0.0) + grid_w - (battery_w or 0.0))


def flow_direction(value: float | None) -> int:
    """+1, -1 or 0 (idle) for drawing a flow."""
    if value is None or abs(value) < IDLE_W:
        return 0
    return 1 if value > 0 else -1


def describe(snapshot: HouseSnapshot) -> str:
    """A short machine code the dashboard turns into a sentence."""
    grid = flow_direction(snapshot.grid_w)
    solar = flow_direction(snapshot.solar_w)
    battery = flow_direction(snapshot.battery_w)
    if snapshot.grid_w is None:
        return "no_grid"
    if solar > 0 and grid < 0:
        return "solar_export"
    if solar > 0 and battery > 0:
        return "solar_battery"
    if solar > 0 and grid <= 0:
        return "solar_covers"
    if battery < 0 and grid <= 0:
        return "battery_covers"
    if battery > 0 and grid > 0:
        return "grid_battery"
    return "grid"


class HouseReader:
    """Reads the mapped meters into a snapshot."""

    def __init__(self, hass: HomeAssistant, config: dict) -> None:
        self.hass = hass
        self.config = config

    def entities(self) -> list[str]:
        keys = (
            CONF_GRID_POWER,
            CONF_GRID_EXPORT,
            CONF_BATTERY_POWER,
            CONF_BATTERY_SOC,
        )
        found = [self.config[key] for key in keys if self.config.get(key)]
        return found + entity_list(self.config.get(CONF_SOLAR_POWER))

    def _solar(self) -> float | None:
        """Every solar device's power, added up (v0.13.0); None when none of
        them reads."""
        values = []
        for entity_id in entity_list(self.config.get(CONF_SOLAR_POWER)):
            state = self.hass.states.get(entity_id)
            if state is None:
                continue
            value = power_to_w(
                _number(state.state), state.attributes.get("unit_of_measurement")
            )
            if value is not None:
                values.append(max(0.0, value))
        return sum(values) if values else None

    def _power(self, key: str) -> float | None:
        entity_id = self.config.get(key)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None:
            return None
        return power_to_w(
            _number(state.state), state.attributes.get("unit_of_measurement")
        )

    def _value(self, key: str) -> float | None:
        entity_id = self.config.get(key)
        state = self.hass.states.get(entity_id) if entity_id else None
        return _number(state.state) if state is not None else None

    def read(self) -> HouseSnapshot:
        grid = net_grid_w(
            self._power(CONF_GRID_POWER),
            self._power(CONF_GRID_EXPORT),
            bool(self.config.get(CONF_GRID_INVERT)),
        )
        solar = self._solar()
        battery = self._power(CONF_BATTERY_POWER)
        if battery is not None and self.config.get(CONF_BATTERY_INVERT):
            battery = -battery
        return HouseSnapshot(
            grid_w=_round(grid),
            solar_w=_round(solar),
            battery_w=_round(battery),
            battery_soc=self._value(CONF_BATTERY_SOC),
            house_w=_round(house_consumption_w(grid, solar, battery)),
        )


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)
