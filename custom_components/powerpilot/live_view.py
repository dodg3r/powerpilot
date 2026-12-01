"""``powerpilot/live`` over the websocket (v0.57.0): the page's live values.

The page subscribes while it is open. On every change of a mapped meter the
hub's ``live_values`` are sent, at most once per ``LIVE_SECONDS``; a change
inside that time is sent when it is over, so the last value is never lost.
Read only: nothing is planned, written or sent to a device.
"""
from __future__ import annotations

import time

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event

from .const import DOMAIN
from .live import LIVE_SECONDS
from .refresh_gate import RefreshGate

WS_LIVE = f"{DOMAIN}/live"


def _hub(hass: HomeAssistant, entry_id: str | None):
    hubs = {k: v for k, v in hass.data.get(DOMAIN, {}).items() if not k.startswith("_")}
    return hubs.get(entry_id) if entry_id else next(iter(hubs.values()), None)


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_LIVE,
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_live(hass: HomeAssistant, connection, msg: dict) -> None:
    hub = _hub(hass, msg.get("entry_id"))
    if hub is None:
        connection.send_error(msg["id"], "not_found", "PowerPilot is not set up")
        return
    gate = RefreshGate(LIVE_SECONDS)
    later: list = []

    @callback
    def send() -> None:
        gate.ran(time.monotonic())
        current = _hub(hass, msg.get("entry_id"))
        if current is None:
            return
        connection.send_message(websocket_api.event_message(msg["id"], current.live_values()))

    @callback
    def send_later(_now) -> None:
        later.clear()
        send()

    @callback
    def changed(_event) -> None:
        delay = gate.delay(time.monotonic())
        if delay <= 0:
            send()
        elif not later:
            later.append(async_call_later(hass, delay, send_later))

    unsub = async_track_state_change_event(hass, hub.live_entities(), changed)

    @callback
    def stop() -> None:
        unsub()
        while later:
            later.pop()()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    send()
