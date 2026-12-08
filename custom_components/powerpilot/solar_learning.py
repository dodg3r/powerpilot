"""Learn the solar forecast from what the panels gave (pure, v0.85.0).

The solar forecast (one or more sensors with a day's kWh) is spread over the
day with a sine between sunrise and sunset (``planner.distribute_solar``).
Forecasts miss, often the same way for weeks: a roof with shade in the
afternoon, a forecast that is too careful on clear days. A battery plan that
trusts a forecast that is too low charges from the grid at night before a
sunny day for nothing.

So every finished day is compared with the forecast the plan used for it:

- ``note_forecast``: the day's forecast as it stood before ``FORECAST_HOUR``
  (the last value seen then, i.e. what the night's plan worked with); when
  none was seen before that hour (Home Assistant was down), the first value
  seen later.
- ``learn_day``: the day's real production per clock hour (the day log)
  against that forecast. Kept ``DAYS_KEPT`` days.

What is learnt:

- A factor (real / forecast), from the days weighted by age (each day back
  weighs ``DECAY`` of the one after), per kind of day: dull, mixed and clear
  (the forecast against the largest forecast of the weeks around it). A
  kind of day with fewer than ``MIN_KIND_DAYS`` days uses all days; fewer
  than ``MIN_DAYS`` days in all = no correction. Kept within
  ``FACTOR_MIN`` - ``FACTOR_MAX``.
- The day's shape: per clock hour, the real production against the sine's
  share of it (shade, an east or west roof), from ``MIN_DAYS`` days on,
  within ``SHAPE_MIN`` - ``SHAPE_MAX``.
- Today so far (``spread_day(so_far=)``): from ``INTRADAY_HOUR`` the rest of
  today follows how the day went until now, half way (``INTRADAY_WEIGHT``)
  and within the factor's limits, once ``INTRADAY_MIN_KWH`` was expected.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import math
from typing import Callable

DAYS_KEPT = 60
DECAY = 0.93
MIN_DAYS = 7
MIN_KIND_DAYS = 3
FACTOR_MIN = 0.5
FACTOR_MAX = 1.5
SHAPE_MIN = 0.3
SHAPE_MAX = 2.5
# A day whose forecast or production is below this teaches nothing (snow on
# the panels, a dark December day).
MIN_DAY_KWH = 0.5
# The forecast the night's plan used: the last value before this hour.
FORECAST_HOUR = 6
# The kinds of day, by the forecast against the largest forecast within
# ``KIND_WINDOW_DAYS`` days: below DULL = dull, below CLEAR = mixed.
KIND_DULL = 0.35
KIND_CLEAR = 0.7
KIND_WINDOW_DAYS = 20
KINDS = ("dull", "mixed", "clear")
# Today's rest follows the day so far.
INTRADAY_HOUR = 10
INTRADAY_WEIGHT = 0.5
INTRADAY_MIN_KWH = 0.5
# The days shown on the solar tab.
DAYS_SHOWN = 14


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return float(value)


def sun_weight(start: datetime, sunrise: datetime, sunset: datetime) -> float:
    """The sine's weight of the hour from ``start`` (``distribute_solar``)."""
    day = (sunset - sunrise).total_seconds()
    if day <= 0:
        return 0.0
    middle = (start - sunrise).total_seconds() + 1800
    if middle <= 0 or middle >= day:
        return 0.0
    return math.sin(math.pi * middle / day)


def day_hours(sunrise: datetime) -> list[datetime]:
    """Every hour start that can hold sun on the day of ``sunrise``."""
    first = sunrise.replace(minute=0, second=0, microsecond=0)
    return [first + timedelta(hours=k) for k in range(0, 26)]


def sine_share(
    total: float, sunrise: datetime, sunset: datetime, clock: Callable[[datetime], int]
) -> list[float]:
    """``total`` spread with the plain sine, per clock hour 0-23."""
    out = [0.0] * 24
    weights = [(s, sun_weight(s, sunrise, sunset)) for s in day_hours(sunrise)]
    whole = sum(w for _, w in weights)
    if whole <= 0:
        return out
    for start, w in weights:
        if w > 0:
            out[clock(start) % 24] += total * w / whole
    return out


def day_kind(forecast: float, largest: float | None) -> str:
    if not largest or largest <= 0:
        return "mixed"
    share = forecast / largest
    if share < KIND_DULL:
        return "dull"
    if share < KIND_CLEAR:
        return "mixed"
    return "clear"


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass
class LearntDay:
    forecast: float                  # kWh, as the plan used it
    actual: float                    # kWh, measured
    hours: list[float]               # measured per clock hour
    sine: list[float]                # the measured total spread with the sine


@dataclass
class SolarLearning:
    """The days learnt and the forecasts noted (kept in the history store)."""

    enabled: bool = True
    days: dict[str, LearntDay] = field(default_factory=dict)
    # Forecast per day: {"2026-12-08": {"kwh": 12.3, "early": True}}.
    forecasts: dict[str, dict] = field(default_factory=dict)

    # ---------- noting and learning ----------

    def note_forecast(self, day: date, kwh: float | None, hour: int) -> None:
        """The day's forecast now (``hour`` = the local hour)."""
        kwh = _number(kwh)
        if kwh is None or kwh < 0:
            return
        key = day.isoformat()
        if hour < FORECAST_HOUR:
            # Before the hour: the latest value is what the night's plan used.
            self.forecasts[key] = {"kwh": round(kwh, 3), "early": True}
        elif key not in self.forecasts:
            # Nothing seen before the hour: the first value seen later.
            self.forecasts[key] = {"kwh": round(kwh, 3), "early": False}

    def forecast_for(self, day: date) -> float | None:
        noted = self.forecasts.get(day.isoformat())
        return _number(noted.get("kwh")) if isinstance(noted, dict) else None

    def learn_day(
        self,
        day: date,
        hours: list[float | None],
        sunrise: datetime | None,
        sunset: datetime | None,
        clock: Callable[[datetime], int],
        forecast: float | None = None,
    ) -> bool:
        """A finished day: ``hours`` = measured kWh per clock hour (None where
        not measured). True when it was learnt."""
        forecast = forecast if forecast is not None else self.forecast_for(day)
        if forecast is None or sunrise is None or sunset is None:
            return False
        if len(hours) != 24 or any(h is None for h in hours):
            return False
        actual = sum(float(h) for h in hours)
        if forecast < MIN_DAY_KWH or actual < MIN_DAY_KWH:
            return False
        self.days[day.isoformat()] = LearntDay(
            round(forecast, 3), round(actual, 3), [round(float(h), 3) for h in hours],
            [round(v, 3) for v in sine_share(actual, sunrise, sunset, clock)],
        )
        return True

    def prune(self, today: date) -> None:
        first = (today - timedelta(days=DAYS_KEPT)).isoformat()
        self.days = {d: v for d, v in self.days.items() if d >= first}
        self.forecasts = {d: v for d, v in self.forecasts.items() if d >= first}

    def wipe(self) -> None:
        self.days.clear()
        self.forecasts.clear()

    # ---------- what was learnt ----------

    def _weighted(self, today: date) -> list[tuple[float, str, LearntDay]]:
        out = []
        for key, learnt in self.days.items():
            try:
                age = (today - date.fromisoformat(key)).days
            except ValueError:
                continue
            if age < 0:
                continue
            out.append((DECAY ** age, key, learnt))
        return out

    def _largest(self, day: date, extra: float | None = None) -> float | None:
        lo = (day - timedelta(days=KIND_WINDOW_DAYS)).isoformat()
        hi = (day + timedelta(days=KIND_WINDOW_DAYS)).isoformat()
        values = [v.forecast for k, v in self.days.items() if lo <= k <= hi]
        if extra is not None:
            values.append(extra)
        return max(values) if values else None

    def kind_of(self, day: date, forecast: float) -> str:
        return day_kind(forecast, self._largest(day, forecast))

    def factor(self, today: date, kind: str | None = None) -> float | None:
        """Real / forecast, for a kind of day where it has enough days;
        None before ``MIN_DAYS`` days."""
        days = self._weighted(today)
        if len(days) < MIN_DAYS:
            return None

        def ratio(rows):
            f = sum(w * d.forecast for w, _, d in rows)
            a = sum(w * d.actual for w, _, d in rows)
            return a / f if f > 0 else None

        if kind is not None:
            same = [
                r for r in days
                if self.kind_of(date.fromisoformat(r[1]), r[2].forecast) == kind
            ]
            if len(same) >= MIN_KIND_DAYS:
                value = ratio(same)
                if value is not None:
                    return round(_clamp(value, FACTOR_MIN, FACTOR_MAX), 3)
        value = ratio(days)
        return None if value is None else round(_clamp(value, FACTOR_MIN, FACTOR_MAX), 3)

    def shape(self, today: date) -> list[float] | None:
        """Per clock hour: real against the sine's share; None before
        ``MIN_DAYS`` days."""
        days = self._weighted(today)
        if len(days) < MIN_DAYS:
            return None
        out = []
        for h in range(24):
            real = sum(w * d.hours[h] for w, _, d in days)
            sine = sum(w * d.sine[h] for w, _, d in days)
            if sine < 0.05:
                out.append(1.0)
            else:
                out.append(round(_clamp(real / sine, SHAPE_MIN, SHAPE_MAX), 3))
        return out

    # ---------- the corrected forecast ----------

    def corrected_total(self, day: date, raw: float | None, today: date) -> float | None:
        if raw is None:
            return None
        if not self.enabled:
            return raw
        factor = self.factor(today, self.kind_of(day, raw))
        return raw if factor is None else round(raw * factor, 3)

    def spread_day(
        self,
        day: date,
        raw: float | None,
        sunrise: datetime | None,
        sunset: datetime | None,
        starts: list[datetime],
        clock: Callable[[datetime], int],
        today: date,
        so_far: tuple[float, datetime] | None = None,
    ) -> dict[datetime, float]:
        """The day's forecast over ``starts`` (kWh per hour start): the
        learnt factor and shape, and for today the day so far
        (``so_far`` = kWh produced today until the moment given)."""
        if not raw or raw <= 0 or sunrise is None or sunset is None:
            return {}
        total = self.corrected_total(day, raw, today) or raw
        shape = self.shape(today) if self.enabled else None

        def weight(start: datetime) -> float:
            w = sun_weight(start, sunrise, sunset)
            if w > 0 and shape is not None:
                w *= shape[clock(start) % 24]
            return w

        whole = [(s, weight(s)) for s in day_hours(sunrise)]
        whole_sum = sum(w for _, w in whole)
        if whole_sum <= 0:
            return {}
        scale = 1.0
        if self.enabled and so_far is not None:
            produced, moment = so_far
            if clock(moment) >= INTRADAY_HOUR and produced is not None:
                done = sum(w for s, w in whole if s + timedelta(hours=1) <= moment)
                part = next(
                    (w for s, w in whole if s <= moment < s + timedelta(hours=1)), 0.0
                )
                if part:
                    start = moment.replace(minute=0, second=0, microsecond=0)
                    done += part * (moment - start).total_seconds() / 3600
                expected = total * done / whole_sum
                if expected >= INTRADAY_MIN_KWH:
                    seen = produced / expected
                    scale = _clamp(1 + INTRADAY_WEIGHT * (seen - 1), FACTOR_MIN, FACTOR_MAX)
        return {
            s: round(total * scale * w / whole_sum, 3)
            for s in starts
            for w in (weight(s),)
            if w > 0
        }

    # ---------- shown on the page ----------

    def summary(self, today: date, raw_today: float | None, raw_tomorrow: float | None) -> dict:
        tomorrow = today + timedelta(days=1)
        recent = []
        for key in sorted(self.days)[-DAYS_SHOWN:]:
            d = self.days[key]
            recent.append({"date": key, "forecast": d.forecast, "actual": d.actual})
        factor = self.factor(today)
        return {
            "enabled": self.enabled,
            "days": len(self.days),
            "needs_days": max(0, MIN_DAYS - len(self.days)),
            "factor": factor,
            "factors": {kind: self.factor(today, kind) for kind in KINDS} if factor else {},
            "today_raw": raw_today,
            "today_corrected": self.corrected_total(today, raw_today, today),
            "tomorrow_raw": raw_tomorrow,
            "tomorrow_corrected": self.corrected_total(tomorrow, raw_tomorrow, today),
            "recent": recent,
        }

    # ---------- kept over a restart ----------

    def dump(self) -> dict:
        return {
            "days": {
                k: {"f": v.forecast, "a": v.actual, "h": v.hours, "s": v.sine}
                for k, v in self.days.items()
            },
            "forecasts": dict(self.forecasts),
        }

    def load(self, data) -> None:
        if not isinstance(data, dict):
            return
        days = data.get("days")
        for key, value in (days if isinstance(days, dict) else {}).items():
            if not isinstance(value, dict):
                continue
            try:
                date.fromisoformat(key)
            except (TypeError, ValueError):
                continue
            f, a = _number(value.get("f")), _number(value.get("a"))
            hours, sine = value.get("h"), value.get("s")
            if f is None or a is None or not isinstance(hours, list) or not isinstance(sine, list):
                continue
            if len(hours) != 24 or len(sine) != 24:
                continue
            hours = [_number(h) for h in hours]
            sine = [_number(h) for h in sine]
            if any(h is None for h in hours + sine):
                continue
            self.days[key] = LearntDay(f, a, hours, sine)
        forecasts = data.get("forecasts")
        for key, value in (forecasts if isinstance(forecasts, dict) else {}).items():
            if isinstance(value, dict) and _number(value.get("kwh")) is not None:
                self.forecasts[key] = {"kwh": float(value["kwh"]), "early": bool(value.get("early"))}
