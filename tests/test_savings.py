"""Plan against outcome per day (pure)."""
from __future__ import annotations

import pytest

from custom_components.powerpilot.savings import (
    actual_saving,
    add_hour,
    clean_days,
    planned_saving,
)


def test_actual_saving_from_the_meters():
    # The battery covers 1.5 kWh, the grid gives the last 0.5 kWh.
    assert actual_saving(2.0, 0.5, -1.5) == pytest.approx(3.0)
    # Charging from the grid costs.
    assert actual_saving(0.5, 3.0, 2.0) == pytest.approx(-1.0)
    # Charging from solar that would have been exported is free.
    assert actual_saving(1.0, -1.0, 2.0) == pytest.approx(0.0)
    assert actual_saving(None, 1.0, 1.0) is None
    assert actual_saving(1.0, None, 1.0) is None


def test_planned_saving():
    assert planned_saving(2.0, 1.0, 0.0, 0.0) == pytest.approx(2.0)
    assert planned_saving(0.5, 1.0, 0.0, 3.0) == pytest.approx(-1.0)
    assert planned_saving(1.0, 1.0, 3.0, 0.0) == pytest.approx(0.0)


def test_hours_add_up_per_day_and_old_days_go():
    days = []
    days = add_hour(days, "2026-11-26", 1.0, 0.5)
    days = add_hour(days, "2026-11-26", None, 0.25)
    days = add_hour(days, "2026-11-27", 2.0, None)
    assert days[0] == {"date": "2026-11-26", "planned": 1.0, "actual": 0.75, "hours": 2}
    assert days[1] == {"date": "2026-11-27", "planned": 2.0, "actual": None, "hours": 1}
    for n in range(1, 40):
        days = add_hour(days, f"2027-01-{n:02d}" if n < 32 else f"2027-02-{n - 31:02d}", 1.0, 1.0)
    assert len(days) == 30
    assert days[-1]["date"] == "2027-02-08"


def test_clean_days():
    assert clean_days(None) == []
    days = clean_days([
        {"date": "2026-11-27", "planned": 1, "actual": "x", "hours": 3},
        {"date": 5},
        "bad",
        {"date": "2026-11-26", "planned": None, "actual": 2.5, "hours": 24},
    ])
    assert [d["date"] for d in days] == ["2026-11-26", "2026-11-27"]
    assert days[1] == {"date": "2026-11-27", "planned": 1.0, "actual": None, "hours": 3}


def test_actual_saving_with_a_sell_price():
    """v0.40.0: export earns the sell price."""
    # Charging 1 kWh of solar that would have been sold at 0.5: costs 0.5.
    assert actual_saving(2.0, -1.0, 1.0, 0.5) == pytest.approx(-0.5)
    # Discharging 1 kWh into the house instead of buying at 2.0.
    assert actual_saving(2.0, 0.0, -1.0, 0.5) == pytest.approx(2.0)
    # Without a sell price: as before.
    assert actual_saving(1.0, -1.0, 2.0) == pytest.approx(0.0)


def test_planned_saving_with_lost_sales():
    assert planned_saving(2.0, 1.0, 3.0, 0.0, 0.5, 2.0, 0.0) == pytest.approx(-1.0)
