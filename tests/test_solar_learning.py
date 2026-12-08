"""Learning the solar forecast from what the panels gave (v0.85.0)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from custom_components.powerpilot.solar_learning import (
    FACTOR_MAX,
    MIN_DAYS,
    SolarLearning,
    day_kind,
    sine_share,
)

TZ = timezone.utc
TODAY = date(2026, 12, 8)


def clock(moment: datetime) -> int:
    return moment.hour


def sun(day: date):
    return (datetime(day.year, day.month, day.day, 8, 30, tzinfo=TZ),
            datetime(day.year, day.month, day.day, 15, 30, tzinfo=TZ))


def measured(day: date, total: float, shape=None):
    sunrise, sunset = sun(day)
    hours = sine_share(total, sunrise, sunset, clock)
    if shape:
        hours = [h * shape.get(i, 1.0) for i, h in enumerate(hours)]
        scale = total / sum(hours)
        hours = [h * scale for h in hours]
    return hours


def learnt(days=10, forecast=10.0, actual=13.0, shape=None):
    learning = SolarLearning()
    for back in range(1, days + 1):
        day = TODAY - timedelta(days=back)
        learning.note_forecast(day, forecast, 3)
        sunrise, sunset = sun(day)
        assert learning.learn_day(day, measured(day, actual, shape), sunrise, sunset, clock)
    return learning


def test_the_forecast_before_six_wins_else_the_first_seen():
    learning = SolarLearning()
    learning.note_forecast(TODAY, 8.0, 2)
    learning.note_forecast(TODAY, 9.0, 5)      # the latest before 06:00
    learning.note_forecast(TODAY, 15.0, 12)    # later values are not used
    assert learning.forecast_for(TODAY) == 9.0
    other = TODAY + timedelta(days=1)
    learning.note_forecast(other, 7.0, 9)      # a restart after 06:00
    learning.note_forecast(other, 11.0, 13)
    assert learning.forecast_for(other) == 7.0


def test_no_correction_before_enough_days():
    learning = learnt(days=MIN_DAYS - 1)
    assert learning.factor(TODAY) is None
    assert learning.corrected_total(TODAY, 10.0, TODAY) == 10.0
    assert learning.summary(TODAY, 10.0, 12.0)["needs_days"] == 1


def test_a_forecast_that_is_too_low_is_raised():
    learning = learnt(days=MIN_DAYS, forecast=10.0, actual=13.0)
    assert learning.factor(TODAY) == 1.3
    assert learning.corrected_total(TODAY, 10.0, TODAY) == 13.0
    # Turned off: the forecast as it stands, the days still learnt.
    learning.enabled = False
    assert learning.corrected_total(TODAY, 10.0, TODAY) == 10.0


def test_the_factor_is_kept_within_limits():
    learning = learnt(days=MIN_DAYS, forecast=2.0, actual=9.0)
    assert learning.factor(TODAY) == FACTOR_MAX


def test_a_day_with_missing_hours_or_no_sun_teaches_nothing():
    learning = SolarLearning()
    day = TODAY - timedelta(days=1)
    learning.note_forecast(day, 10.0, 3)
    sunrise, sunset = sun(day)
    hours = measured(day, 10.0)
    hours[12] = None
    assert not learning.learn_day(day, hours, sunrise, sunset, clock)
    assert not learning.learn_day(day, [0.0] * 24, sunrise, sunset, clock)   # snow
    assert not learning.learn_day(TODAY, measured(TODAY, 5.0), *sun(TODAY), clock)  # no forecast


def test_kinds_of_day_learn_apart():
    learning = SolarLearning()
    for back in range(1, 13):
        day = TODAY - timedelta(days=back)
        clear = back % 2 == 0
        forecast, actual = (20.0, 22.0) if clear else (4.0, 2.0)
        learning.note_forecast(day, forecast, 3)
        learning.learn_day(day, measured(day, actual), *sun(day), clock)
    assert day_kind(4.0, 20.0) == "dull"
    assert learning.factor(TODAY, "clear") == 1.1
    assert learning.factor(TODAY, "dull") == 0.5
    assert learning.corrected_total(TODAY, 20.0, TODAY) == 22.0
    assert learning.corrected_total(TODAY, 4.0, TODAY) == 2.0


def test_the_shape_moves_the_sun_to_the_hours_it_really_shines():
    # Shade in the afternoon: hours 13-15 give half.
    learning = learnt(days=MIN_DAYS, forecast=10.0, actual=10.0,
                      shape={13: 0.5, 14: 0.5, 15: 0.5})
    shape = learning.shape(TODAY)
    assert shape[14] < 0.8 and shape[10] > 1.0
    sunrise, sunset = sun(TODAY)
    starts = [datetime(2026, 12, 8, h, tzinfo=TZ) for h in range(24)]
    spread = learning.spread_day(TODAY, 10.0, sunrise, sunset, starts, clock, TODAY)
    plain = SolarLearning(enabled=False).spread_day(TODAY, 10.0, sunrise, sunset, starts, clock, TODAY)
    assert round(sum(spread.values()), 1) == 10.0
    assert spread[starts[14]] < plain[starts[14]]
    assert spread[starts[10]] > plain[starts[10]]


def test_today_follows_the_day_so_far():
    learning = SolarLearning()
    sunrise, sunset = sun(TODAY)
    starts = [datetime(2026, 12, 8, h, tzinfo=TZ) for h in range(12, 16)]
    now = datetime(2026, 12, 8, 12, 0, tzinfo=TZ)
    plain = learning.spread_day(TODAY, 10.0, sunrise, sunset, starts, clock, TODAY)
    # Half of what was expected so far: the rest a quarter lower.
    expected = sum(sine_share(10.0, sunrise, sunset, clock)[:12])
    sunny = learning.spread_day(TODAY, 10.0, sunrise, sunset, starts, clock, TODAY,
                                so_far=(expected * 0.5, now))
    assert round(sunny[starts[1]] / plain[starts[1]], 2) == 0.75
    # Before 10:00 nothing changes.
    early = learning.spread_day(TODAY, 10.0, sunrise, sunset, starts, clock, TODAY,
                                so_far=(0.0, datetime(2026, 12, 8, 9, 0, tzinfo=TZ)))
    assert early == plain


def test_round_trip():
    learning = learnt(days=MIN_DAYS)
    learning.enabled = False
    other = SolarLearning()
    other.load(learning.dump())
    assert other.days == learning.days
    assert other.forecasts == learning.forecasts
    other.load({"days": {"bad": {}, "2026-12-01": {"f": 1}}, "forecasts": "x"})
    learning.prune(TODAY + timedelta(days=70))
    assert learning.days == {}


# ---------- In Home Assistant ----------

from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from homeassistant.util import dt as dt_util  # noqa: E402

from custom_components.powerpilot.const import (  # noqa: E402
    CONF_GRID_POWER,
    CONF_SOLAR_FORECAST_TODAY,
    CONF_SOLAR_POWER,
    DOMAIN,
)


async def test_the_hub_learns_and_corrects(hass):
    hass.states.async_set("sensor.grid", "-500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.solar", "1500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.forecast", "10", {"unit_of_measurement": "kWh"})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data={
        "name": "PowerPilot", CONF_GRID_POWER: "sensor.grid",
        CONF_SOLAR_POWER: "sensor.solar", CONF_SOLAR_FORECAST_TODAY: "sensor.forecast",
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = hass.data[DOMAIN][entry.entry_id]
    assert hub.has_solar
    switch = hass.states.get("switch.powerpilot_solar_learning")
    assert switch is not None and switch.state == "on"
    today = dt_util.now().date()
    assert hub.solar_learning.forecast_for(today) == 10.0
    # A finished day in the day log: the panels gave 13 kWh on a 10 kWh forecast.
    learning = hub.solar_learning
    for back in range(1, MIN_DAYS + 1):
        day = today - timedelta(days=back)
        learning.forecasts[day.isoformat()] = {"kwh": 10.0, "early": True}
        sunrise = dt_util.start_of_local_day(day) + timedelta(hours=8, minutes=30)
        sunset = sunrise + timedelta(hours=7)
        for h, kwh in enumerate(sine_share(13.0, sunrise, sunset, lambda s: dt_util.as_local(s).hour)):
            start = dt_util.start_of_local_day(day) + timedelta(hours=h)
            hub.day_log.add(dt_util.as_local(start), {"solar_kwh": kwh, "seconds": 3600})
        hub._solar_learn_check = None
        assert hub._learn_solar_day(day)
    assert len(learning.days) == MIN_DAYS
    assert learning.factor(today) == 1.3
    hub.refresh()
    await hass.async_block_till_done()
    summary = hass.states.get("sensor.powerpilot_house").attributes["solar_learning"]
    assert summary["factor"] == 1.3
    assert summary["today_corrected"] == 13.0
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.powerpilot_solar_learning"}, blocking=True
    )
    assert hub.solar_learning.enabled is False
    assert hub._history_data()["solar_learning"]["enabled"] is False
