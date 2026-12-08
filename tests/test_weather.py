"""Outdoor temperature ahead from a weather forecast (pure)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from custom_components.powerpilot.weather import forecast_temps, is_daily, parse_forecast, temps_ahead

UTC = timezone.utc
START = datetime(2026, 11, 26, 20, tzinfo=UTC)
HOURS = [START + timedelta(hours=i) for i in range(30)]


def test_hourly_forecast():
    entries = [
        {"datetime": (START + timedelta(hours=i)).isoformat(), "temperature": -5 - i}
        for i in range(6)
    ]
    temps = forecast_temps(entries, HOURS)
    assert temps[START] == -5
    assert temps[START + timedelta(hours=5)] == -10
    # Three hours past the last entry the forecast stops.
    assert START + timedelta(hours=7) in temps
    assert START + timedelta(hours=8) not in temps


def test_three_hourly_forecast_fills_the_hours_between():
    entries = [
        {"datetime": (START + timedelta(hours=3 * i)).isoformat().replace("+00:00", "Z"), "temperature": t}
        for i, t in enumerate([0, -3, -6])
    ]
    temps = forecast_temps(entries, HOURS)
    assert [temps[START + timedelta(hours=i)] for i in range(6)] == [0, 0, 0, -3, -3, -3]


def test_daily_forecast_uses_the_middle_of_high_and_low():
    entries = [
        {"datetime": "2026-11-26T11:00:00+00:00", "temperature": 2, "templow": -6},
        {"datetime": "2026-11-27T11:00:00+00:00", "temperature": -4},
    ]
    assert is_daily(parse_forecast(entries))
    temps = forecast_temps(entries, HOURS)
    assert temps[START] == -2.0
    assert temps[datetime(2026, 11, 27, 10, tzinfo=UTC)] == -4


def test_bad_entries_and_fallback_to_now():
    assert forecast_temps(None, HOURS) == {}
    assert forecast_temps([{"datetime": "x", "temperature": 1}, {"temperature": 2}, "y"], HOURS) == {}
    ahead = temps_ahead(HOURS[:3], {HOURS[1]: -8.0}, -3.0)
    assert ahead == {HOURS[0]: -3.0, HOURS[1]: -8.0, HOURS[2]: -3.0}
    assert temps_ahead(HOURS[:2], {}, None) == {}


def test_day_means():
    from datetime import datetime, timezone

    from custom_components.powerpilot.weather import day_means

    temps = {
        datetime(2026, 12, 8, 22, tzinfo=timezone.utc): -4.0,
        datetime(2026, 12, 8, 23, tzinfo=timezone.utc): -6.0,
        datetime(2026, 12, 9, 0, tzinfo=timezone.utc): -10.0,
    }
    out = day_means(temps, lambda s: s.date())
    assert out == {datetime(2026, 12, 8).date(): -5.0, datetime(2026, 12, 9).date(): -10.0}


def test_current_temp_from_the_weather_entity():
    from custom_components.powerpilot.weather import current_temp

    assert current_temp({"temperature": -3.24, "temperature_unit": "°C"}) == -3.2
    assert current_temp({"temperature": 23, "temperature_unit": "°F"}) == -5.0
    assert current_temp({"temperature": "unknown"}, -7.0) == -7.0
    assert current_temp(None, None) is None
