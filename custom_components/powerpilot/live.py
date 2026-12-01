"""Live values for the page (v0.57.0, pure).

The page's house view shows the power of the grid, the sun, the home battery
and the devices. Before v0.57.0 it read them from ``sensor.powerpilot_house``,
which the hub writes at most every ``REFRESH_MIN_SECONDS`` (2 s), and the page
drew itself again at most every 5 s. A plain Lovelace card follows a sensor
on every change. The page now subscribes to ``powerpilot/live`` over the
websocket: on every change of a mapped power sensor (at most once per
``LIVE_SECONDS``) the hub reads the meters again, without planning anything
or writing any state, and sends these values; the page changes only the
numbers and flows in place.
"""
from __future__ import annotations

from typing import Mapping

from .house import HouseSnapshot

# At most one live message per this many seconds.
LIVE_SECONDS = 1.0


def live_values(
    house: HouseSnapshot | None, devices: Mapping[str, float | None]
) -> dict:
    """What the page's live parts show: the house's powers (W; grid + =
    bought, battery + = charging), the battery level and each device's
    power by its slug."""
    grid = house.grid_w if house else None
    return {
        "grid_w": grid,
        "solar_w": house.solar_w if house else None,
        "battery_w": house.battery_w if house else None,
        "battery_soc": house.battery_soc if house else None,
        "house_w": house.house_w if house else None,
        "export_w": round(max(0.0, -grid), 1) if grid is not None else None,
        "devices": dict(devices),
    }
