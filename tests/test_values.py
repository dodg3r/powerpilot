"""The shared value readers (values.py)."""
from datetime import datetime, timedelta, timezone
import math

from custom_components.powerpilot.values import (
    iso_time,
    number,
    parse_time,
    stat_time,
    state_number,
)


def test_number_takes_only_finite_numbers():
    assert number(3) == 3.0
    assert number(-1.5) == -1.5
    for bad in (None, True, False, "3", math.nan, math.inf, -math.inf, [1]):
        assert number(bad) is None


def test_state_number_reads_state_text():
    assert state_number("12.5") == 12.5
    assert state_number("12,5") == 12.5
    assert state_number(" -3 ") == -3.0
    assert state_number(7) == 7.0
    for bad in (None, True, "", "unknown", "unavailable", "none", "nan", "inf", "-"):
        assert state_number(bad) is None


def test_iso_time():
    assert iso_time("2026-12-17T10:00:00") == datetime(2026, 12, 17, 10)
    assert iso_time("2026-12-17T10:00:00Z") == datetime(2026, 12, 17, 10, tzinfo=timezone.utc)
    when = datetime(2026, 12, 17, 10, tzinfo=timezone.utc)
    assert iso_time(when) is when
    for bad in (None, 5, "not a time"):
        assert iso_time(bad) is None


def test_stat_time_always_has_a_zone():
    utc = datetime(2026, 12, 17, 10, tzinfo=timezone.utc)
    assert stat_time(utc.timestamp()) == utc
    assert stat_time(utc.timestamp() * 1000) == utc
    assert stat_time(datetime(2026, 12, 17, 10)) == utc
    assert stat_time("2026-12-17T10:00:00") == utc
    plus_one = datetime(2026, 12, 17, 11, tzinfo=timezone(timedelta(hours=1)))
    assert stat_time(plus_one) == utc
    for bad in (None, True, "x"):
        assert stat_time(bad) is None


def test_parse_time():
    assert parse_time("06:30") == 390
    assert parse_time("23:59:59") == 1439
    for bad in (None, "6", "24:00", "12:60", "ab:cd", 630):
        assert parse_time(bad) is None
