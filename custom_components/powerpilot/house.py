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
from .devices import battery_extra_phases
from .heat_pump import _number, power_to_w

# Below this a flow is drawn as idle (meter noise).
IDLE_W = 30.0
# The grid buys / sells only from this much (v0.15.1).
GRID_DEADBAND_W = 50.0
# A second source is named from this share of the house's use (v0.15.1).
SECOND_SOURCE_SHARE = 0.25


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
    """A short machine code the dashboard turns into a sentence.

    Since v0.15.1 the source that gives the house the most names the
    sentence (sun, battery or bought power); a second source is named only
    when it gives at least ``SECOND_SOURCE_SHARE`` of the house's use. The
    grid counts as buying / selling only from ``GRID_DEADBAND_W``, since it
    rarely sits exactly at 0.
    """
    if snapshot.grid_w is None:
        return "no_grid"
    grid = snapshot.grid_w
    solar = max(0.0, snapshot.solar_w or 0.0)
    battery = snapshot.battery_w or 0.0
    buying = grid if grid >= GRID_DEADBAND_W else 0.0
    selling = grid <= -GRID_DEADBAND_W
    charging = battery >= IDLE_W
    from_solar = solar if solar >= IDLE_W else 0.0
    from_battery = -battery if battery <= -IDLE_W else 0.0
    house = house_consumption_w(grid, solar, battery) or 0.0
    second = max(IDLE_W, SECOND_SOURCE_SHARE * house)

    sources = {"solar": from_solar, "battery": from_battery, "grid": buying}
    main = max(sources, key=lambda k: (sources[k], k == "grid"))
    if sources[main] <= 0:
        # Nothing clearly gives: charging from the sun, else the grid.
        if charging and from_solar:
            return "solar_battery"
        return "grid_battery" if charging else "grid"
    if main == "solar":
        if selling:
            return "solar_export"
        if charging:
            return "solar_battery"
        if from_battery >= second:
            return "solar_battery_help"
        if buying >= second:
            return "solar_grid"
        return "solar_covers"
    if main == "battery":
        if selling:
            return "battery_export"
        if buying >= second:
            return "battery_grid"
        if from_solar >= second:
            return "battery_solar"
        return "battery_covers"
    if charging:
        return "grid_battery"
    if from_solar >= second:
        return "grid_solar"
    if from_battery >= second:
        return "grid_battery_help"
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
        found += battery_extra_phases(self.config)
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

    def _battery(self) -> float | None:
        """The battery's power: the sensor, plus L2 / L3 when it is L1
        (v0.29.0)."""
        power = self._power(CONF_BATTERY_POWER)
        extra = []
        for entity_id in battery_extra_phases(self.config):
            state = self.hass.states.get(entity_id)
            if state is not None:
                extra.append(
                    power_to_w(_number(state.state), state.attributes.get("unit_of_measurement"))
                )
        extra = [v for v in extra if v is not None]
        if extra:
            power = (power or 0.0) + sum(extra)
        return power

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
        battery = self._battery()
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
