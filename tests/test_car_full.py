"""Is the car on the charger full (pure, v0.123.0)."""
from __future__ import annotations

from datetime import datetime, timedelta
import json

import pytest

from custom_components.powerpilot.car_full import ForceTarget, FullWatch, draws

HOUR = datetime(2026, 11, 28, 1, 0)
DEADLINE = datetime(2026, 11, 28, 7, 0)
ON, OFF = 11000.0, 0.0


class Car:
    """A charger's readings, moved along in steps of 10 s."""

    def __init__(self, **kw) -> None:
        self.watch, self.t, self.kw = FullWatch(), 0.0, kw
        self.unplugged = 0

    def run(self, seconds: float, status, power=OFF, phases=None, **kw) -> bool:
        """``seconds`` of one reading; is the car full afterwards."""
        end = self.t + seconds
        while True:
            self.unplugged += self.watch.update(self.t, status, power, phases, **{**self.kw, **kw})
            if self.t >= end:
                return self.watch.full
            self.t += 10

    def charge(self) -> "Car":
        assert not self.run(600, "charging", ON)
        return self


def test_draws_needs_every_known_reading():
    assert draws(None, None) is None and draws(None, []) is None
    assert draws(3000, None) and draws(3000, [0, 13.0, 0])
    assert not draws(0, [5.9, 5.9, 5.9])        # the current kept its last value
    assert not draws(3000, [0, 0, 0]) and not draws(200, None)


def test_paused_by_the_car_then_ended_stays_full_as_preparing():
    """The charger goes back to "preparing" with a full car."""
    car = Car().charge()
    assert not car.run(30, "SuspendedEV")
    assert car.watch.holds(car.t)
    assert car.run(0, "Finishing")
    assert car.run(8 * 3600, "Preparing")


def test_charging_without_power_for_a_minute():
    car = Car().charge()
    assert not car.run(50, "charging")
    assert car.run(20, "charging")


def test_a_short_dip_is_not_full():
    car = Car().charge()
    car.run(40, "charging")
    car.run(10, "charging", ON)
    assert not car.run(50, "charging")


def test_the_car_pauses_for_ten_minutes():
    car = Car().charge()
    assert not car.run(590, "suspended_ev")
    assert car.watch.holds(car.t)
    assert car.run(20, "suspended_ev")


def test_the_chargers_own_pause_is_never_full():
    car = Car().charge()
    assert not car.run(3600, "SuspendedEVSE")


def test_complete_for_a_minute_also_when_it_goes_on_to_preparing():
    car = Car().charge()
    assert not car.run(20, "finishing")
    assert car.run(60, "preparing")


def test_own_stop_is_not_full():
    car = Car().charge()
    assert not car.run(300, "finishing", allowed=False)
    assert not car.run(3600, "preparing", allowed=False)
    assert not car.run(3600, "preparing")


def test_a_stop_by_somebody_else_without_control():
    car = Car(controlled=False).charge()
    assert not car.run(3600, "finishing")
    car = Car(controlled=False).charge()
    assert car.run(70, "completed")


def test_a_car_that_never_drew_is_not_full():
    """It may wait for its own timer."""
    car = Car()
    assert not car.run(7200, "SuspendedEV")
    assert not car.run(7200, "charging")


def test_no_reading_of_the_power_says_nothing():
    car = Car().charge()
    assert not car.run(3600, "charging", None)


def test_the_cars_own_level_decides():
    car = Car().charge()
    assert not car.run(3600, "SuspendedEV", level=60, wanted=80)
    assert car.run(10, "SuspendedEV", level=79.5, wanted=80)
    assert car.run(10, "preparing", level=78, wanted=80)        # a small drop stays
    assert not car.run(10, "preparing", level=70, wanted=80)


def test_full_until_unplugged_for_a_minute():
    car = Car().charge()
    assert car.run(70, "charging")
    # A blink, lost contact and a word that passes by.
    assert car.run(30, "available")
    assert car.run(10, "preparing") and car.unplugged == 0
    assert car.run(3600, "unavailable") and car.run(3600, None) and car.run(60, "idle")
    assert car.unplugged == 0
    assert not car.run(60, "available")
    assert car.unplugged == 1 and car.watch.plugged is False and not car.watch.charged
    car.run(600, "available")
    assert car.unplugged == 1


def test_no_start_just_after_available():
    car = Car()
    car.run(0, "available")
    car.t += 10
    car.run(0, "preparing")
    assert car.watch.holds(car.t) and not car.watch.holds(car.t + 30)


def test_a_full_car_that_draws_again():
    car = Car().charge()
    assert car.run(70, "charging")
    assert car.run(300, "charging", ON) and car.run(60, "charging")     # heating
    assert not car.run(610, "charging", ON)


def test_force_charging_turned_on_tries_again():
    car = Car().charge()
    assert car.run(70, "charging")
    car.watch.restart()
    assert not car.run(300, "charging")     # it gets time to take power
    assert car.run(310, "charging")


def test_hours_charged_for_a_ready_time():
    watch = FullWatch()
    watch.update(0, "charging", ON)
    for n in range(3):
        watch.note_quarter(HOUR + timedelta(hours=n), DEADLINE)
    assert watch.hours_before(HOUR + timedelta(hours=2), DEADLINE) == 2
    assert watch.hours_before(HOUR, None) == 0
    assert watch.hours_before(HOUR, DEADLINE + timedelta(days=1)) == 0
    watch.note_quarter(HOUR, DEADLINE + timedelta(days=1))
    assert watch.hours == {HOUR}


def test_kept_over_a_restart():
    car = Car().charge()
    car.watch.note_quarter(HOUR, DEADLINE)
    car.run(70, "charging")
    fresh = FullWatch()
    fresh.load(json.loads(json.dumps(car.watch.dump())))
    assert fresh.full and fresh.plugged and fresh.charged
    assert fresh.hours == {HOUR} and fresh.deadline == DEADLINE
    assert FullWatch().dump() is None


@pytest.mark.parametrize("data", [None, [], {}, {"plugged": "x"}, {"plugged": True, "hours": 3}])
def test_a_broken_file(data):
    watch = FullWatch()
    watch.load(data)
    assert not watch.full and watch.hours == set()


def test_force_target_stays_reached():
    force = ForceTarget()
    assert not force.update(True, 80, 70) and not force.update(True, 80, None)
    assert force.update(True, 80, 80) and force.update(True, 80, 78) and force.update(True, 80, None)
    kept = ForceTarget()
    kept.load(force.dump())
    assert kept.target == 80
    assert not force.update(True, 90, 80)       # raised
    assert force.update(True, 80, 81) and not force.update(False, 80, 81)
