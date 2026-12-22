"""Eco's effect learnt from the heat pump's own hours (v0.118.0)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
import random

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

from custom_components.powerpilot.const import DOMAIN
from custom_components.powerpilot.day_history import HourMeter, merge_hours
from custom_components.powerpilot.day_outcome import DeviceHours, clean_devices, merge_devices
from custom_components.powerpilot.eco_learning import (
    EcoLearning,
    fit,
    rows_from_log,
)

TZ = timezone(timedelta(hours=1))
START = datetime(2026, 11, 1, tzinfo=TZ)
TODAY = date(2026, 12, 22)


def _log(days, during=0.4, rebound=(0.3, 0.2), noise=0.15, seed=1, hot_water=True, fixed=False):
    """A heat pump with a daily rhythm, colder weather over time, hot water
    now and then, and Eco on 2 + 2 hours that move a little by the day."""
    rnd = random.Random(seed)
    out = {}
    eco = set()
    for d in range(days):
        shift = 0 if fixed else rnd.choice([-1, 0, 0, 1])
        for hour in (7 + shift, 8 + shift, 17 + shift, 18 + shift):
            if fixed or rnd.random() < 0.85:
                eco.add(START + timedelta(days=d, hours=hour))
    for h in range(days * 24):
        at = START + timedelta(hours=h)
        temp = 6 - h / 100 + 4 * math.sin(h / 24 * 2 * math.pi) + rnd.gauss(0, 2)
        kwh = 0.6 + 0.05 * (17 - temp) + 0.3 * math.sin((at.hour - 5) / 24 * 2 * math.pi)
        if at in eco:
            kwh -= during
        else:
            for k, extra in enumerate(rebound, 1):
                before = at - timedelta(hours=k)
                if before in eco:
                    kwh += extra
                    break
        kwh += rnd.gauss(0, noise)
        if hot_water and rnd.random() < 0.08:
            kwh += 1.5
        out[at] = {
            "seconds": 3600, "outdoor_c": round(temp, 1),
            "devices": {"pump": {"kind": "heat_pump", "kwh": max(0.0, kwh), "eco": 1.0 if at in eco else 0.0}},
        }
    return out


def test_learns_what_eco_gives():
    learning = EcoLearning()
    assert learning.learn(rows_from_log(_log(50), "pump"), TODAY)
    assert abs(learning.during - 0.4) < 0.12
    assert abs(learning.rebound - 0.5) < 0.2
    assert 1 <= learning.hours <= 3
    assert learning.days == 50 and learning.eco_hours > 100
    # No effect at all is a value too.
    assert learning.learn(rows_from_log(_log(50, during=0.0, rebound=()), "pump"), TODAY)
    assert learning.during < 0.12 and learning.rebound < 0.25


def test_too_little_or_too_uncertain_is_not_used():
    learning = EcoLearning()
    assert not learning.learn(rows_from_log(_log(8), "pump"), TODAY)
    assert not learning.ready and learning.days == 8
    # A lot of noise: still learning.
    assert not learning.learn(rows_from_log(_log(20, noise=1.5), "pump"), TODAY)
    # Eco on the very same hours every day: nothing to compare with.
    fixed = rows_from_log(_log(50, fixed=True), "pump")
    assert fit(fixed) is None
    assert not learning.learn(fixed, TODAY)
    assert learning.dump() is None
    assert not learning.learn([], TODAY)


def test_what_was_learnt_stands_and_is_kept():
    learning = EcoLearning()
    learning.learn(rows_from_log(_log(50), "pump"), TODAY)
    during = learning.during
    assert not learning.learn([], TODAY + timedelta(days=90))
    assert learning.during == during and learning.eco_hours == 0
    back = EcoLearning()
    back.load(learning.dump())
    assert (back.during, back.rebound, back.hours, back.learnt) == (
        during, learning.rebound, learning.hours, "2026-12-22",
    )
    for broken in (None, [], {"during": "x"}, {"during": 1.0}):
        fresh = EcoLearning()
        fresh.load(broken)
        assert not fresh.ready
    learning.wipe()
    assert not learning.ready


def test_hours_that_can_not_be_compared_are_left_out():
    log = _log(2, hot_water=False)
    hours = sorted(log)
    # The first four have no known hours before them.
    assert len(rows_from_log(log, "pump")) == len(hours) - 4 + sum(
        1 for h in hours[:4] if any(log[b]["devices"]["pump"]["eco"] for b in hours if b < h)
    )
    assert rows_from_log(log, "other") == []
    base = len(rows_from_log(log, "pump"))
    at = hours[30]
    for change in ({"seconds": 1200}, {"outdoor_c": None}, {"lts": 1.0}):
        assert len(rows_from_log({**log, at: {**log[at], **change}}, "pump")) == base - 1
    # Turned off by the schedule: that hour and the ones after it, too.
    off = {**log[at], "devices": {"pump": {**log[at]["devices"]["pump"], "off": True}}}
    assert len(rows_from_log({**log, at: off}, "pump")) < base - 1
    # Eco not known (not in Control).
    unknown = {**log[at], "devices": {"pump": {**log[at]["devices"]["pump"], "eco": None}}}
    assert len(rows_from_log({**log, at: unknown}, "pump")) < base


def test_the_day_log_keeps_the_temperature_and_a_pump_turned_off():
    hour = datetime(2026, 12, 1, 5, tzinfo=TZ)
    meter = HourMeter()
    for minute in range(61):
        at = hour + timedelta(minutes=minute)
        done = meter.add(
            at, hour + timedelta(hours=minute // 60),
            {"house": 500.0, "outdoor": 2.0 if minute < 30 else 4.0}, 1.0, 1.0,
        )
    assert done["outdoor_c"] == 3.0
    assert merge_hours(done, {"outdoor_c": None, "seconds": 0})["outdoor_c"] == 3.0
    reading = {"pump": {"kind": "heat_pump", "power_w": 0, "eco": False, "off": True}}
    hours = DeviceHours()
    hours.add(hour, hour, reading)
    off = hours.finish()
    assert off["pump"]["off"] is True and clean_devices(off) == off
    on = {"pump": {**off["pump"]}}
    on["pump"].pop("off")
    assert merge_devices(off, on)["pump"]["off"] is True
    assert "off" not in merge_devices(on, on)["pump"]


async def test_the_hub_learns_and_uses_it(hass, hass_storage):
    hass.states.async_set("switch.eco", "off")
    hass.states.async_set("sensor.outdoor", "1.0", {"unit_of_measurement": "°C"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", "outdoor_temp": "sensor.outdoor",
        "devices": [{"type": "heat_pump", "name": "Pump", "slug": "pump",
                     "heat_pump_eco_control": "switch.eco"}],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    device = hub.heat_pumps[0]

    def shown():
        return hass.states.get("sensor.powerpilot_pump_schedule").attributes["eco_learning"]

    assert hass.states.get("switch.powerpilot_pump_eco_learn").state == "on"
    assert shown()["waits"] == "control" and shown()["during_kwh"] == 0.2
    today = dt_util.now().date()
    shift = dt_util.start_of_local_day(today) - timedelta(days=50) - START
    for start, record in _log(50).items():
        hub.day_log.add(dt_util.as_local(start + shift), record)
    await hass.services.async_call("select", "select_option", {
        "entity_id": "select.powerpilot_pump_mode", "option": "control"}, blocking=True)
    await hass.async_block_till_done()
    assert device.eco_learning.ready
    learnt = (device.eco_learning.during, device.eco_learning.rebound, device.eco_learning.hours)
    assert device.eco_effect == learnt
    assert shown()["ready"] is True and shown()["during_kwh"] == learnt[0]
    # Off: the user's own numbers.
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.powerpilot_pump_eco_learn"}, blocking=True)
    assert device.eco_effect == (0.2, 0.5, 1)
    # Kept over a restart.
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.data[DOMAIN][entry.entry_id].heat_pumps[0].eco_learning.during == learnt[0]
