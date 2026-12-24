"""The charge plan an EV charger's outcome is compared with (pure, v0.125.0).

The live charge plan is made again all the time from the hours left. When a
planned hour passes without the car charging, the same need moves to a later
hour. Before v0.125.0 plan against outcome logged each hour of the live plan
as it began, so such a need was counted once per hour it was moved.

``PlanBasis`` keeps the plan as it was when the car was plugged in, so one
need counts once per ready time. It is taken again only when the ready time,
the target or the car changes, when the car's level is read after having been
unknown, and, before its first planned hour has begun, when the car is
plugged in again or missing prices arrive. Nothing is planned while no car is
plugged in. A car without a level has no known need: its planned hours are
``unknown``, never a number. Kept over a restart.
"""
from __future__ import annotations

from datetime import datetime

from .ev_charge import EvPlan
from .values import iso_time, number


class PlanBasis:
    """One charger's plan to compare with."""

    def __init__(self) -> None:
        self.clear()

    def clear(self) -> None:
        self.key: tuple | None = None          # ready time, target, car
        self.hours: dict[datetime, float] = {}
        self.unknown = False                   # the need was not known
        self.unpriced = False                  # made without every price
        self.started = False                   # a planned hour has begun
        self.away = False                      # unplugged since it was taken

    def update(
        self,
        plan: EvPlan | None,
        hour: datetime,
        *,
        plugged: bool,
        target: float | None,
        car: str | None,
        level_known: bool,
    ) -> None:
        """One round. ``target``: the user's own for the ready day (the
        car's limit comes and goes with its sensors)."""
        if plan is None or plan.state is None or plan.deadline is None:
            self.clear()
            return
        if not plugged:
            self.away = True
            return
        key = (plan.deadline, target, car)
        if plan.plan_active and (
            key != self.key
            or (self.unknown and level_known)
            or (not self.started and (self.away or (self.unpriced and not plan.unpriced)))
        ):
            self.key = key
            self.hours = plan.kwh_by_hour()
            self.unknown = plan.needed_kwh is None
            self.unpriced = plan.unpriced
            self.started = False
        elif key != self.key:
            self.clear()        # waits for the prices
            return
        self.away = False
        if hour in self.hours:
            self.started = True

    def reading(self, hour: datetime) -> dict:
        """What was planned for ``hour``: ``plan_kwh``, and ``plan_unknown``
        when charging was planned but not how much."""
        planned = 0.0 if self.away else self.hours.get(hour, 0.0)
        if planned > 0 and self.unknown:
            return {"plan_kwh": None, "plan_unknown": True}
        return {"plan_kwh": planned}

    def dump(self) -> dict | None:
        if self.key is None:
            return None
        deadline, target, car = self.key
        return {
            "deadline": deadline.isoformat(), "target": target, "car": car,
            "hours": {h.isoformat(): kwh for h, kwh in self.hours.items()},
            **{k: True for k in ("unknown", "unpriced", "started", "away") if getattr(self, k)},
        }

    def load(self, data) -> None:
        if not isinstance(data, dict):
            return
        deadline = iso_time(data.get("deadline"))
        hours = data.get("hours")
        if deadline is None or not isinstance(hours, dict):
            return
        car = data.get("car")
        self.key = (deadline, number(data.get("target")), car if isinstance(car, str) else None)
        found = ((iso_time(h), number(kwh)) for h, kwh in hours.items())
        self.hours = {h: kwh for h, kwh in found if h is not None and kwh is not None and kwh > 0}
        for name in ("unknown", "unpriced", "started", "away"):
            setattr(self, name, data.get(name) is True)
