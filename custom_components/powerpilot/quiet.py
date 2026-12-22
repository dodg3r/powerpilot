"""Quiet nights (v0.118.0), pure: no sound from the phones at night.

Between ``start`` and ``stop`` (22:00 to 07:00 by default, past midnight)
every notice still arrives, but without sound or vibration, so nothing is
missed in the morning. The main fuse's notices sound anyway unless
``fuse_sound`` is off.

How the Home Assistant app does it (its companion documentation):

- iPhone: ``push.sound`` "none" and the interruption level "passive" (the
  screen stays dark too).
- Android: a notice's sound belongs to its channel, and a channel's
  importance is set once, when it is first used. A quiet notice therefore
  goes to a channel of its own with low importance.

A live activity's updates are silent already, but its *start* always alerts
on an iPhone; there is no way to turn that off. At night a new card is
therefore not started on an iPhone (``holds_start``): it starts when the
night is over, if it still goes on. On Android it starts in the quiet
channel.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
import unicodedata

from .notices import EVENT_FUSE_OVERLOAD, EVENT_HARD_TRIP
from .values import parse_time

DEFAULT_START = "22:00"
DEFAULT_STOP = "07:00"
FUSE_EVENTS = (EVENT_HARD_TRIP, EVENT_FUSE_OVERLOAD)
CHANNELS = {"en": "PowerPilot quiet", "sv": "PowerPilot tyst"}
ANDROID = "android"
# The settings and their starting values (the entities' keys).
QUIET_NIGHTS = "quiet_nights"
QUIET_START = "quiet_start"
QUIET_END = "quiet_end"
QUIET_FUSE = "quiet_fuse_sound"


@dataclass
class QuietNights:
    enabled: bool = True
    start: str = DEFAULT_START
    stop: str = DEFAULT_STOP
    fuse_sound: bool = True

    def get(self, key: str):
        return getattr(self, _FIELDS[key])

    def set(self, key: str, value) -> None:
        """Change one setting; a time that is none is left out."""
        if key in (QUIET_START, QUIET_END) and parse_time(value) is None:
            return
        setattr(self, _FIELDS[key], value)

    def now(self, local: datetime) -> bool:
        """Is it quiet at this local time? The same start and stop: never."""
        start, stop = parse_time(self.start), parse_time(self.stop)
        if not self.enabled or start is None or stop is None or start == stop:
            return False
        minute = local.hour * 60 + local.minute
        if start < stop:
            return start <= minute < stop
        return minute >= start or minute < stop

    def silences(self, event: str, local: datetime) -> bool:
        """Should this kind of notice arrive without sound now?"""
        if event in FUSE_EVENTS and self.fuse_sound:
            return False
        return self.now(local)


_FIELDS = {
    QUIET_NIGHTS: "enabled", QUIET_START: "start", QUIET_END: "stop", QUIET_FUSE: "fuse_sound",
}


def silent_data(lang: str) -> dict:
    """The notice's ``data`` that takes its sound away, on both systems."""
    return {
        "push": {"sound": "none", "interruption-level": "passive"},
        "channel": CHANNELS.get(lang, CHANNELS["en"]),
        "importance": "low",
    }


def _slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


def holds_start(service: str, phones: list[dict]) -> bool:
    """Must a new live activity wait for the morning on this phone? Yes on
    everything but a phone known to be an Android. ``phones``: the mobile
    app's registrations (``device_name``, ``os_name``)."""
    name = service.removeprefix("notify.").removeprefix("mobile_app_")
    for phone in phones:
        if _slug(str(phone.get("device_name") or "")) == name:
            return str(phone.get("os_name") or "").strip().lower() != ANDROID
    return True
