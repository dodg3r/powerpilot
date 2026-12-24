"""A car's last known level (pure, v0.122.0)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.car_memory import CarMemory, ChargeCounter

T0 = datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc)
METER = "sensor.ev_energy"


def test_the_last_level_plus_what_was_charged():
    memory = CarMemory()
    assert memory.estimate(60, 0.9) is None                 # never read
    memory.note(40, 90, T0)
    memory.charge(6)
    assert memory.estimate(60, 0.9) == 49.0
    # The same level again (a car that reports in whole steps) keeps the
    # charged energy; a new one starts over.
    memory.note(40, None, T0 + timedelta(minutes=5))
    assert memory.charged_kwh == 6 and memory.limit == 90
    memory.note(48, None, T0 + timedelta(minutes=10))
    assert memory.charged_kwh == 0 and memory.estimate(60, 0.9) == 48
    # Silent: nothing changes, and the reading's time is the last one's.
    memory.note(None, None, T0 + timedelta(hours=5))
    assert memory.level == 48 and memory.read_at == T0 + timedelta(minutes=10)
    memory.charge(100)
    assert memory.estimate(60, 0.9) == 100
    assert memory.estimate(0, 0.9) == 48                    # no battery size


def test_counted_from_the_meter():
    counter = ChargeCounter()
    assert counter.step(T0, "volvo", 11000, METER, 100.0) == (None, 0.0)
    # The meter wins over the power, also over a long gap.
    owner, kwh = counter.step(T0 + timedelta(hours=1), "volvo", 11000, METER, 103.5)
    assert owner == "volvo" and kwh == 3.5
    # Silent, then back: all of it for the car that stood there.
    assert counter.step(T0 + timedelta(hours=2), "volvo", None, METER, None)[1] == 0
    assert counter.step(T0 + timedelta(hours=3), "tesla", None, METER, 105.5) == ("volvo", 2.0)
    # A small drop is noise; a meter that starts over counts from zero.
    assert counter.step(T0 + timedelta(hours=4), "tesla", None, METER, 105.4)[1] == 0
    assert counter.step(T0 + timedelta(hours=5), "tesla", None, METER, 1.0) == ("tesla", 1.0)
    # Another meter is a new start.
    assert counter.step(T0 + timedelta(hours=6), "tesla", None, "sensor.other", 900.0)[1] == 0


def test_counted_from_the_power():
    counter = ChargeCounter()
    counter.step(T0, "volvo", 6000)
    owner, kwh = counter.step(T0 + timedelta(seconds=60), "volvo", 6000)
    assert owner == "volvo" and round(kwh, 3) == 0.1
    # Home Assistant away for long: not guessed.
    assert counter.step(T0 + timedelta(hours=1), "volvo", 6000)[1] == 0


def test_round_trip():
    memory, counter = CarMemory(), ChargeCounter()
    assert memory.dump() is None and counter.dump() is None
    memory.note(40, 90, T0)
    memory.charge(6)
    counter.step(T0, "volvo", None, METER, 100.0)
    memory2, counter2 = CarMemory(), ChargeCounter()
    memory2.load(json.loads(json.dumps(memory.dump())))
    counter2.load(json.loads(json.dumps(counter.dump())))
    assert memory2 == memory
    # What was charged while Home Assistant was down counts too.
    assert counter2.step(T0 + timedelta(hours=1), "volvo", None, METER, 102.0) == ("volvo", 2.0)
    for broken in (None, [], {"level": "x"}, {"level": 5}):
        fresh = CarMemory()
        fresh.load(broken)
        assert fresh.level is None


def test_last_number_and_charged_since():
    """v0.123.0: the last level and what was charged since, from history."""
    from custom_components.powerpilot.car_memory import charged_since, last_number

    def at(n):
        return datetime(2026, 11, 28, n, 0)

    level = [(at(1), "66"), (at(2), "67"), (at(3), "unavailable"), (at(4), "unknown")]
    assert last_number(level) == (at(2), 67.0)
    assert last_number([(at(1), "unavailable")]) is None and last_number([]) is None
    meter = [(at(1), "10"), (at(3), "12"), (at(4), "unavailable"), (at(5), "13.5")]
    assert charged_since(meter, at(2)) == 3.5
    # A session meter that starts over, and one with no reading before.
    assert charged_since([(at(1), "20"), (at(3), "0"), (at(4), "5")], at(2)) == 5
    assert charged_since([(at(3), "100"), (at(4), "104")], at(2)) == 4
    assert charged_since([], at(2)) == 0
