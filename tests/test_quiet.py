"""Quiet nights (v0.118.0): no sound from the phones at night."""
from __future__ import annotations

from datetime import datetime

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.powerpilot.const import CONF_NOTIFY_SERVICES, DOMAIN
from custom_components.powerpilot.live_activity import LivePhone, charger_card, payload
from custom_components.powerpilot.notices import Notice
from custom_components.powerpilot.quiet import QuietNights, holds_start, silent_data

from .test_live_activity import NOW, ON, _charger


def _at(hour, minute=0):
    return datetime(2026, 12, 22, hour, minute)


def test_when_it_is_quiet():
    quiet = QuietNights()
    assert [quiet.now(_at(*t)) for t in ((21, 59), (22, 0), (0, 0), (6, 59), (7, 0), (12, 0))] == [
        False, True, True, True, False, False,
    ]
    quiet.set("quiet_start", "01:00")
    quiet.set("quiet_end", "nonsense")
    assert quiet.stop == "07:00"
    assert [quiet.now(_at(h)) for h in (0, 1, 6, 7, 23)] == [False, True, True, False, False]
    quiet.set("quiet_end", "01:00")
    assert not any(quiet.now(_at(h)) for h in range(24))
    quiet = QuietNights(enabled=False)
    assert not quiet.now(_at(23))


def test_the_main_fuse_sounds_unless_turned_off():
    quiet = QuietNights()
    assert quiet.silences("charging", _at(23))
    assert not quiet.silences("charging", _at(12))
    assert not quiet.silences("hard_trip", _at(23))
    assert not quiet.silences("fuse_overload", _at(23))
    quiet.set("quiet_fuse_sound", False)
    assert quiet.silences("hard_trip", _at(23))
    assert not quiet.silences("hard_trip", _at(12))


def test_only_android_starts_a_card_at_night():
    phones = [
        {"device_name": "Annas Pixel 8", "os_name": "Android"},
        {"device_name": "Olles iPhone", "os_name": "iOS"},
        {"device_name": "Åsas Pixel"},
    ]
    assert not holds_start("mobile_app_annas_pixel_8", phones)
    assert holds_start("notify.mobile_app_olles_iphone", phones)
    assert holds_start("mobile_app_asas_pixel", phones)     # not known which
    assert holds_start("mobile_app_renamed", phones)


def test_a_held_card_starts_in_the_morning_and_a_shown_one_goes_on():
    card = charger_card(_charger(), NOW, ON, "sv")
    phone = LivePhone()
    assert phone.step([card], 0, True, True, hold_start=True) == []
    assert [p.action for p in phone.step([card], 10, True, True)] == ["start"]
    later = charger_card(_charger(soc=80), NOW, ON, "sv")
    assert [p.action for p in phone.step([later], 1000, True, True, hold_start=True)] == ["update"]
    data = payload(LivePhone().step([card], 0, True, True)[0], silent_data("sv"))["data"]
    assert data["channel"] == "PowerPilot tyst" and data["importance"] == "low"
    assert data["push"]["sound"] == "none" and data["live_update"] is True


async def _setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_NOTIFY_SERVICES: ["mobile_app_phone"],
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return hass.data[DOMAIN][entry.entry_id]


async def test_the_entities_and_what_is_sent(hass):
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    hub = await _setup(hass)
    assert hass.states.get("switch.powerpilot_quiet_nights").state == "on"
    assert hass.states.get("switch.powerpilot_quiet_fuse_sound").state == "on"
    assert hass.states.get("select.powerpilot_quiet_start").state == "22:00"
    assert hass.states.get("select.powerpilot_quiet_end").state == "07:00"

    async def send(event, local):
        calls.clear()
        hub._deliver([Notice(event, "Title", "Message")], local)
        await hass.async_block_till_done()
        return calls[0].data

    from homeassistant.util import dt as dt_util
    night = dt_util.now().replace(hour=23, minute=30)
    noon = night.replace(hour=12)
    assert (await send("charging", night))["data"] == silent_data("en")
    assert "data" not in await send("charging", noon)
    assert "data" not in await send("hard_trip", night)

    await hass.services.async_call("select", "select_option", {
        "entity_id": "select.powerpilot_quiet_start", "option": "23:45"}, blocking=True)
    assert hub.quiet.start == "23:45"
    assert "data" not in await send("charging", night)
    await hass.services.async_call("select", "select_option", {
        "entity_id": "select.powerpilot_quiet_start", "option": "21:00"}, blocking=True)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.powerpilot_quiet_fuse_sound"}, blocking=True)
    assert "data" in await send("hard_trip", night)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.powerpilot_quiet_nights"}, blocking=True)
    assert "data" not in await send("hard_trip", night)
