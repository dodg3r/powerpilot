"""What keeps failing in PowerPilot (v0.92.0), pure.

The hub runs each part of a refresh (prices, meters, the battery plan, EV
charging, Eco, the day log, notices, ...) so that one failing part never
stops the others. Before v0.92.0 each failure wrote a full traceback to
Home Assistant's log on every refresh, every two seconds, as long as it
kept failing. ``ProblemLog`` keeps one entry per part instead: the first
failure is logged in full (``failed`` answers ``"first"``), a part that
still fails is logged again only once every ``REPEAT_SECONDS`` with how
many times it failed (``"repeat"``), and a part that works again is logged
once (``ok`` answers True) and leaves the list. The Settings tab's health
card shows the parts failing now (``active``).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

# A part that keeps failing is logged again at most once an hour.
REPEAT_SECONDS = 3600
# The error text kept for the page (the exception's type and message).
MAX_TEXT = 300


@dataclass
class Problem:
    area: str
    error: str
    first: datetime
    last: datetime
    count: int = 1
    logged: datetime | None = None
    logged_count: int = 0


def error_text(err: BaseException) -> str:
    """``ValueError: bad value``: the type and the message, cut short."""
    message = str(err).strip()
    text = f"{type(err).__name__}: {message}" if message else type(err).__name__
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


class ProblemLog:
    """The parts failing now, one entry each."""

    def __init__(self) -> None:
        self._problems: dict[str, Problem] = {}

    def failed(self, area: str, err: BaseException, now: datetime) -> str | None:
        """Note a failure of ``area``. Answers ``"first"`` when it should be
        logged in full, ``"repeat"`` when it should be logged again with its
        count, else None."""
        text = error_text(err)
        problem = self._problems.get(area)
        if problem is None:
            self._problems[area] = Problem(area, text, now, now, logged=now, logged_count=1)
            return "first"
        problem.count += 1
        problem.last = now
        if text != problem.error:
            # Another error in the same part: worth its own traceback.
            problem.error = text
            problem.logged = now
            problem.logged_count = problem.count
            return "first"
        if problem.logged is None or (now - problem.logged).total_seconds() >= REPEAT_SECONDS:
            problem.logged = now
            problem.logged_count = problem.count
            return "repeat"
        return None

    def ok(self, area: str) -> Problem | None:
        """``area`` worked: the problem it had, if any (to log it once)."""
        return self._problems.pop(area, None)

    def get(self, area: str) -> Problem | None:
        return self._problems.get(area)

    def active(self) -> list[dict]:
        """The parts failing now, the longest failing first."""
        return [
            {
                "area": p.area,
                "error": p.error,
                "since": p.first.isoformat(),
                "last": p.last.isoformat(),
                "count": p.count,
            }
            for p in sorted(self._problems.values(), key=lambda p: (p.first, p.area))
        ]
