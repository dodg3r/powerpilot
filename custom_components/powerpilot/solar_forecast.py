"""The solar forecast per hour, as the hub and the battery plan use it
(also without a battery, v0.15.0).

Reads the mapped forecast sensors (summed, e.g. one per roof plane) and
spreads each day's total between sunrise and sunset
(``planner.distribute_solar``), or with what was learnt
(``solar_learning.SolarLearning.spread_day``).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import logging

from homeassistant.const import SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET
from homeassistant.core import HomeAssistant
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from .const import CONF_SOLAR_FORECAST_TODAY, CONF_SOLAR_FORECAST_TOMORROW, entity_list
from .heat_pump import energy_to_kwh
from .planner import distribute_solar
from .values import state_number as _number

_LOGGER = logging.getLogger(__name__)


def local_hour(moment: datetime) -> int:
    """The local clock hour (0-23) a moment is in."""
    return dt_util.as_local(moment).hour


def solar_by_hour(
    hass: HomeAssistant,
    config: dict,
    starts: list[datetime],
    learning=None,
    so_far: tuple[float, datetime] | None = None,
) -> dict[datetime, float]:
    """The solar forecast today / tomorrow spread over the given hours (kWh).

    With ``learning`` (v0.85.0, ``solar_learning.SolarLearning``) the
    forecast is corrected by what was learnt, and today's rest by the day so
    far (``so_far`` = kWh produced today until then)."""
    solar: dict[datetime, float] = {}
    if not starts:
        return solar
    today = dt_util.as_local(starts[0]).date()
    now_day = dt_util.now().date()
    for key, day in (
        (CONF_SOLAR_FORECAST_TODAY, today),
        (CONF_SOLAR_FORECAST_TOMORROW, today + timedelta(days=1)),
    ):
        total = forecast_kwh(hass, config, key)
        if not total:
            continue
        sunrise, sunset = sun_times(hass, day)
        day_starts = [s for s in starts if dt_util.as_local(s).date() == day]
        if learning is not None:
            solar.update(learning.spread_day(
                day, total, sunrise, sunset, day_starts, local_hour, now_day,
                so_far if day == now_day else None,
            ))
        else:
            solar.update(distribute_solar(total, sunrise, sunset, day_starts))
    return solar


def forecast_kwh(hass: HomeAssistant, config: dict, key: str) -> float | None:
    """The sum of the mapped forecast sensors (e.g. one per roof plane).

    Sensors without a value are left out; None when none has one.
    """
    values = []
    for entity_id in entity_list(config.get(key)):
        state = hass.states.get(entity_id)
        if state is None:
            continue
        kwh = energy_to_kwh(_number(state.state), state.attributes.get("unit_of_measurement"))
        if kwh is not None:
            values.append(kwh)
    return sum(values) if values else None


def sun_times(hass: HomeAssistant, day: date) -> tuple[datetime | None, datetime | None]:
    try:
        sunrise = get_astral_event_date(hass, SUN_EVENT_SUNRISE, day)
        sunset = get_astral_event_date(hass, SUN_EVENT_SUNSET, day)
    except Exception:  # noqa: BLE001 - no location: no solar in the plan
        _LOGGER.debug("No sunrise / sunset for %s: no solar spread", day, exc_info=True)
        return None, None
    if sunrise is None or sunset is None:
        return None, None
    return dt_util.as_local(sunrise), dt_util.as_local(sunset)
