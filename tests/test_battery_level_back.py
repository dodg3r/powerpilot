"""v0.93.2: the battery plan comes back as soon as the battery level does,
instead of waiting up to five minutes for the timer (after a restart the
level can come a moment after the first plan)."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.battery_plan import REASON_NO_SOC, BatteryPlanner
from custom_components.powerpilot.const import CONF_BATTERY_CAPACITY, CONF_BATTERY_MAX_POWER
from custom_components.powerpilot.house import HouseSnapshot


async def test_plan_follows_the_level_coming_back(hass):
    planner = BatteryPlanner(hass, {CONF_BATTERY_CAPACITY: 10, CONF_BATTERY_MAX_POWER: 5})
    planner.set_mode("shadow")
    planner.load.average_kw = 1.0
    h8 = dt_util.as_local(dt_util.parse_datetime("2026-12-01T08:00:00+01:00"))
    prices = {h8 + timedelta(hours=i): 1.0 + i for i in range(6)}
    start = h8 + timedelta(minutes=5)

    missing = HouseSnapshot(grid_w=1000, solar_w=0, battery_w=0, battery_soc=None, house_w=1000)
    planner.update(start, missing, prices, h8)
    assert planner.snapshot.reason == REASON_NO_SOC

    # Ten seconds later the level is there: planned at once.
    back = HouseSnapshot(grid_w=1000, solar_w=0, battery_w=0, battery_soc=50, house_w=1000)
    planner.update(start + timedelta(seconds=10), back, prices, h8)
    assert planner.snapshot.reason != REASON_NO_SOC
    assert planner.snapshot.hours


def test_footnote_follows_the_mode():
    from tests.panel_source import panel_text

    src = panel_text()
    assert 'a.mode === "shadow" ? `<p class="muted small xp">${t.shadowNote}</p>`' in src
    assert 'a.strategy === "inverter" ? `<p class="muted small xp">${t.suggestionNote}</p>`' in src
