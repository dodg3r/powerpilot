"""The hub's solar learning and monthly report (v0.85.0), a mixin of
``PowerPilotHub``.

- Solar learning (``solar_learning.py``): the day's solar forecast is noted,
  each finished day is learnt from the day log's solar per hour, and every
  solar forecast the hub and the battery plan use goes through
  ``solar_forecast_by_hour`` (corrected when ``switch.powerpilot_solar_learning``
  is on). At start, days the store does not have yet are filled from the
  recorder's history of the forecast sensors.
- Savings (``month_report.py``): EV charger sessions (``ev_saving.py``) and
  heat pump Eco hours are booked in the ``SavingsLedger``; ``month_report``
  puts a month together with the day log's battery saving and solar worth;
  on the 1st the hub sends last month's notice.

Nothing here sends anything to a device.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging

from homeassistant.util import dt as dt_util

from .solar_forecast import forecast_kwh, local_hour as _local_hour, solar_by_hour, sun_times
from .const import (
    CONF_CHARGER_STATUS,
    CONF_DEVICE_ENERGY,
    CONF_SOLAR_FORECAST_TODAY,
    CONF_SOLAR_FORECAST_TOMORROW,
    DEVICE_MODE_CONTROL,
    DEVICE_MODE_SHADOW,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_SOLAR,
)
from .devices import entity_list
from .ev_saving import HourFacts, session_saving
from .heat_pump_eco import eco_load_cut
from .heat_pump_power import controls_eco
from .month_report import (
    KIND_EV,
    KIND_HEAT_PUMP,
    month_key,
    month_summary,
    months_offered,
    notice_due,
    previous_month,
)
from .period_report import period_summary
from .solar_learning import FORECAST_HOUR, MIN_DAYS

_LOGGER = logging.getLogger(__name__)

# Days the recorder's history is searched for old forecasts at start.
BACKFILL_DAYS = 30
# Eco hours remembered for the estimate (the rebound reaches 6 hours back).
ECO_SEEN_HOURS = 12


class ReportMixin:
    """Solar learning, savings per device and the monthly report."""

    # ---------- Solar learning ----------

    def solar_forecast_by_hour(self, starts: list[datetime]) -> dict[datetime, float]:
        """The solar forecast per hour start (kWh), corrected by what was
        learnt when the learning is on."""
        if not self.has_solar:
            return {}
        learning = self.solar_learning if self.solar_learning.enabled else None
        return solar_by_hour(
            self.hass, self.config, starts, learning,
            self._solar_so_far() if learning is not None else None,
        )

    def _solar_so_far(self) -> tuple[float, datetime] | None:
        """Solar produced today until now (the day log and the hour now)."""
        total = None
        for record in self._today_records():
            value = record.get("solar_kwh") if isinstance(record, dict) else None
            if isinstance(value, (int, float)):
                total = (total or 0.0) + float(value)
        return None if total is None else (total, dt_util.now())

    def set_solar_learning(self, value: bool) -> None:
        if self.solar_learning.enabled == bool(value):
            return
        self.solar_learning.enabled = bool(value)
        self.schedule_history_save()
        if self.planner is not None:
            self.planner._last_plan = None  # plan again on the next update
        self.refresh()

    def solar_raw(self, key: str) -> float | None:
        return forecast_kwh(self.hass, self.config, key)

    def _update_solar_learning(self, now: datetime) -> None:
        if not self.has_solar:
            return
        local = dt_util.as_local(now)
        today = local.date()
        learning = self.solar_learning
        learning.note_forecast(today, self.solar_raw(CONF_SOLAR_FORECAST_TODAY), local.hour)
        # The day before, once its last hour is in the day log; tried once
        # per hour until it is learnt.
        yesterday = today - timedelta(days=1)
        check = (yesterday, local.hour)
        if yesterday.isoformat() in learning.days or self._solar_learn_check == check:
            return
        self._solar_learn_check = check
        if self._learn_solar_day(yesterday):
            learning.prune(today)
            self.schedule_history_save()
            _LOGGER.debug(
                "Solar learning: %s learnt, factor %s", yesterday, learning.factor(today)
            )

    def _solar_hours(self, day: date) -> list[float | None]:
        """The day log's solar kWh per clock hour (None where missing)."""
        hours: list[float | None] = [None] * 24
        for start, record in self.day_log.hours(day).items():
            value = record.get("solar_kwh") if isinstance(record, dict) else None
            if not isinstance(value, (int, float)):
                continue
            h = dt_util.as_local(start).hour
            hours[h] = (hours[h] or 0.0) + float(value)
        return hours

    def _learn_solar_day(self, day: date, forecast: float | None = None) -> bool:
        sunrise, sunset = sun_times(self.hass, day)
        return self.solar_learning.learn_day(
            day, self._solar_hours(day), sunrise, sunset, _local_hour, forecast
        )

    async def async_backfill_solar_learning(self) -> int:
        """Days the learning lacks, from the recorder's history of the
        forecast sensors (the value before ``FORECAST_HOUR``) and the day
        log's solar. Returns how many days were learnt."""
        if not self.has_solar or len(self.solar_learning.days) >= MIN_DAYS:
            return 0
        entities = entity_list(self.config.get(CONF_SOLAR_FORECAST_TODAY))
        if not entities:
            return 0
        try:
            from homeassistant.components.recorder import get_instance, history
        except ImportError:  # pragma: no cover - no recorder
            return 0
        if "recorder" not in self.hass.config.components:
            return 0
        today = dt_util.now().date()
        learnt = 0
        for back in range(1, BACKFILL_DAYS + 1):
            day = today - timedelta(days=back)
            if day.isoformat() in self.solar_learning.days:
                continue
            if all(h is None for h in self._solar_hours(day)):
                continue
            moment = dt_util.start_of_local_day(day) + timedelta(hours=FORECAST_HOUR)
            total = None
            for entity_id in entities:
                try:
                    states = await get_instance(self.hass).async_add_executor_job(
                        history.state_changes_during_period,
                        self.hass, moment - timedelta(hours=1), moment, entity_id,
                    )
                except Exception:  # noqa: BLE001 - history is a bonus
                    _LOGGER.debug("Solar learning: no history for %s", entity_id)
                    return learnt
                values = [
                    s.state for s in (states or {}).get(entity_id, [])
                    if getattr(s, "state", None) not in (None, "unknown", "unavailable")
                ]
                try:
                    value = float(values[-1]) if values else None
                except (TypeError, ValueError):
                    value = None
                if value is not None:
                    total = (total or 0.0) + value
            if total is None:
                continue
            self.solar_learning.forecasts.setdefault(
                day.isoformat(), {"kwh": round(total, 3), "early": True}
            )
            if self._learn_solar_day(day, total):
                learnt += 1
        if learnt:
            self.schedule_history_save()
            _LOGGER.info("Solar learning: %d day(s) learnt from the history", learnt)
        return learnt

    @property
    def solar_learning_summary(self) -> dict | None:
        if not self.has_solar:
            return None
        return self.solar_learning.summary(
            dt_util.now().date(),
            self.solar_raw(CONF_SOLAR_FORECAST_TODAY),
            self.solar_raw(CONF_SOLAR_FORECAST_TOMORROW),
        )

    # ---------- EV charger sessions ----------

    def _update_ev_sessions(self, now: datetime) -> None:
        for device in self.ev_chargers:
            if not device.config.get(CONF_CHARGER_STATUS):
                # Without a status the plug-in is not known: no sessions.
                continue
            session = self.ev_sessions.setdefault(device.slug, self._new_session())
            connected = bool(device.connected)
            controlled = bool(device.controls)
            if connected and not session.active:
                session.begin(now)
                self.schedule_history_save()
                continue
            if session.active and not connected:
                self._end_session(device, session, now)
                continue
            if not session.active:
                continue
            price = self.ev_price_now(device) if self.ev_by_quarter(device) else None
            meter = getattr(device.snapshot, "energy_kwh", None)
            if device.config.get(CONF_DEVICE_ENERGY) and meter is not None:
                last = self._ev_meter_last.get(device.slug)
                self._ev_meter_last[device.slug] = meter
                session.add_kwh(now, None if last is None else meter - last, controlled, price)
            else:
                session.add(now, device.charger_power_w if device.charging else 0.0, controlled, price)

    @staticmethod
    def _new_session():
        from .ev_saving import EvSession

        return EvSession()

    def _hour_facts(self, starts) -> dict[datetime, HourFacts]:
        out: dict[datetime, HourFacts] = {}
        days = {dt_util.as_local(s).date() for s in starts}
        for day in days:
            for start, record in self.day_log.hours(day).items():
                sell = record.get("sell")
                out[start] = HourFacts(
                    price=record.get("price"),
                    sell=sell if sell is not None else record.get("spot"),
                    export_kwh=record.get("export_kwh"),
                    solar_kwh=record.get("solar_kwh"),
                )
        return out

    def _end_session(self, device, session, now: datetime) -> None:
        paid = session.paid_prices()
        start, charged, controlled = session.end()
        self._ev_meter_last.pop(device.slug, None)
        self.schedule_history_save()
        if start is None or not charged or not controlled:
            return
        # The hours that charging at once would use too.
        ev = device.ev
        max_kw = ev.power_kw(ev.max_a) if ev is not None else 11.0
        starts = list(charged)
        moment = start
        while moment <= now:
            starts.append(moment)
            moment += timedelta(hours=1)
        facts = self._hour_facts(starts)
        # The hour now is not in the day log yet: the hour meter's so far.
        meter = self._hour_meter
        if meter.start is not None:
            so_far = meter.finish()
            facts[meter.start] = HourFacts(
                so_far.get("price"), so_far.get("sell"),
                so_far.get("export_kwh"), so_far.get("solar_kwh"),
            )
        result = session_saving(dt_util.as_local(start), charged, facts, max_kw, paid)
        _LOGGER.info("EV %s session from %s: %s", device.slug, start, result)
        if result is None:
            return
        self.savings.add(
            dt_util.as_local(now).date(), device.slug, KIND_EV, result["saving"],
            kwh=result["kwh"],
        )

    # ---------- Heat pump Eco estimate ----------

    def _note_eco_hours(self, current_hour: datetime) -> None:
        """The hours that were Eco while they were the hour now: in Control
        the entity really in Eco, in Shadow the plan's Eco."""
        for device in self.heat_pumps:
            settings = device.settings
            eco = device.eco_plan
            if settings is None or eco is None:
                continue
            if settings.mode == DEVICE_MODE_CONTROL:
                if eco.now and device.eco_actual is not False and device.eco_control.state not in ("failed", "by_hand"):
                    device.eco_seen.add(current_hour)
            elif settings.mode == DEVICE_MODE_SHADOW and eco.now:
                device.eco_seen.add(current_hour)
            cut = current_hour - timedelta(hours=ECO_SEEN_HOURS)
            device.eco_seen = {h for h in device.eco_seen if h >= cut}

    def _book_eco_hour(self, start: datetime, price: float | None) -> None:
        """Eco's estimate for a finished hour: what it moved, at its price."""
        if price is None:
            return
        for device in self.heat_pumps:
            settings = device.settings
            if settings is None or settings.mode not in (DEVICE_MODE_SHADOW, DEVICE_MODE_CONTROL):
                continue
            if not (settings.eco_expensive and controls_eco(settings.control_type)):
                continue
            hours = set(device.eco_seen)
            if not hours:
                continue
            cut = eco_load_cut(
                hours, *device.eco_effect,
            ).get(start)
            if not cut:
                continue
            self.savings.add(
                dt_util.as_local(start).date(), device.slug, KIND_HEAT_PUMP,
                cut * price, shadow=settings.mode == DEVICE_MODE_SHADOW,
            )

    def _book_hour_savings(self, start: datetime, record: dict) -> None:
        self._book_eco_hour(start, record.get("price") if isinstance(record, dict) else None)
        self.savings.prune(dt_util.as_local(start).date())

    # ---------- The monthly report ----------

    def month_report(self, key: str | None = None) -> dict:
        today = dt_util.now().date()
        key = key or month_key(today)
        records: dict[date, list[dict]] = {}
        for day_key in self.day_log.days:
            try:
                day = date.fromisoformat(day_key)
            except ValueError:
                continue
            if month_key(day) == key:
                records[day] = list(self.day_log.hours(day).values())
        if key == month_key(today):
            records[today] = self._today_records()
        names = {d.slug: d.name for d in self.devices}
        report = month_summary(
            key, records, self.savings, names, today,
            has_battery=any(d.type == DEVICE_TYPE_BATTERY for d in self.devices),
            has_solar=any(d.type == DEVICE_TYPE_SOLAR for d in self.devices),
        )
        first = min(filter(None, (self.day_log.first_day, self.savings.first_day)), default=None)
        report["months"] = months_offered(today, first)
        report["unit"] = self.money_unit
        return report

    def period_report(self, start: date, end: date) -> dict:
        """The report on demand (v0.87.0, ``period_report.period_summary``)
        for ``start``..``end``, today's hours so far included."""
        today = dt_util.now().date()
        records: dict[date, list[dict]] = {}
        for day_key in self.day_log.days:
            try:
                day = date.fromisoformat(day_key)
            except ValueError:
                continue
            if start <= day <= end:
                records[day] = list(self.day_log.hours(day).values())
        if start <= today <= end:
            records[today] = self._today_records()
        names = {d.slug: d.name for d in self.devices}
        report = period_summary(
            start, end, records, self.savings, names,
            has_battery=any(d.type == DEVICE_TYPE_BATTERY for d in self.devices),
            has_solar=any(d.type == DEVICE_TYPE_SOLAR for d in self.devices),
        )
        report["unit"] = self.money_unit
        return report

    @property
    def month_saving(self) -> dict:
        """This month and last month, for the sensor."""
        today = dt_util.now().date()
        return {"now": self.month_report(), "last": self.month_report(previous_month(today))}

    def _send_month_notice(self, now: datetime) -> None:
        local = dt_util.as_local(now)
        due = notice_due(local.date(), local.hour, self.savings.reported)
        if due is None:
            return
        self.savings.reported = due
        self.schedule_history_save()
        if not self.day_log.days and not self.savings.days:
            return
        report = self.month_report(due)
        if report.get("since") is None:
            return
        self._deliver([self.notifier.monthly_report(report)], now)
