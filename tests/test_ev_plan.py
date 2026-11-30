"""EV charging in the battery plan (pure): chargers' plans add up."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.ev_plan import add_charging

TZ = timezone(timedelta(hours=1))
T0 = datetime(2026, 11, 26, 1, tzinfo=TZ)


def test_two_chargers_add_up():
    assert add_charging({T0: 11.0}, {T0: 7.0, T0 + timedelta(hours=1): 7.0}) == {
        T0: 18.0, T0 + timedelta(hours=1): 7.0,
    }
