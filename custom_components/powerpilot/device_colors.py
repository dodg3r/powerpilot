"""Each device's own colour (pure, no Home Assistant; v0.50.0).

Heat pumps and EV chargers get a colour of their own when they are added:
the first one in ``PALETTE`` that no other device has. The page shows it
as a dot by the device's name and uses it for the device's row under the
price chart's bars (Eco hours, planned charging). The colour can be
changed under Configure -> Devices.

The palette leaves out the colours that already mean something in the
price chart: purple (charge), yellow (solar), green (discharge / Eco text),
turquoise (sell), red (not followed) and the blue battery level line.
"""
from __future__ import annotations

from .const import DEVICE_TYPE_EV_CHARGER, DEVICE_TYPE_HEAT_PUMP

CONF_DEVICE_COLOR = "color"

# Name -> the colour drawn on the page (the page keeps the same table).
PALETTE: dict[str, str] = {
    "orange": "#ff8c42",
    "pink": "#f472b6",
    "blue": "#5b8def",
    "sand": "#c8a46e",
    "lime": "#a3d13f",
    "grey": "#b0b8c4",
}
COLOR_NAMES: tuple[str, ...] = tuple(PALETTE)

# The device types that get a colour: those with a row under the bars.
COLOR_TYPES = (DEVICE_TYPE_HEAT_PUMP, DEVICE_TYPE_EV_CHARGER)


def valid_color(value) -> str | None:
    """The colour name when it is one of the palette's, else None."""
    return value if isinstance(value, str) and value in PALETTE else None


def free_color(devices, skip: int | None = None) -> str:
    """The first palette colour no device (but ``skip``, an index) has.

    When every colour is taken the palette starts over, so a seventh device
    gets the first colour again.
    """
    used = []
    for index, device in enumerate(devices or ()):
        if index == skip or not isinstance(device, dict):
            continue
        color = valid_color(device.get(CONF_DEVICE_COLOR))
        if color:
            used.append(color)
    for name in COLOR_NAMES:
        if name not in used:
            return name
    return COLOR_NAMES[len(used) % len(COLOR_NAMES)]


def assign_colors(devices: list[dict], type_key: str = "type") -> list[dict]:
    """Give every heat pump and EV charger without a valid colour the first
    free one, in list order (setups from before v0.50.0 get theirs this
    way). Other types keep no colour. Returns new dicts."""
    out = [dict(d) for d in devices]
    for device in out:
        if device.get(type_key) not in COLOR_TYPES:
            device.pop(CONF_DEVICE_COLOR, None)
            continue
        if not valid_color(device.get(CONF_DEVICE_COLOR)):
            device[CONF_DEVICE_COLOR] = None
    for index, device in enumerate(out):
        if device.get(type_key) in COLOR_TYPES and device[CONF_DEVICE_COLOR] is None:
            device[CONF_DEVICE_COLOR] = free_color(out, skip=index)
    return out
