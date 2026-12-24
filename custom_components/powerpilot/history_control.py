"""The hub's history, a mixin of ``PowerPilotHub``.

- History over a restart (``history.py``): what is learnt and counted is
  saved to HA storage (``powerpilot.history``) at most once a minute and
  on unload, and restored at start.
- History per day (``day_history.py``): the day log of finished hours with
  the battery plan's planned / actual / saving and each device's hour
  (``day_outcome.DeviceHours``); today's worth, flows and battery cycles.
- Hours from the long-term statistics (``lts_backfill.py``): hours lost
  while Home Assistant was down are corrected from the energy meters'
  hourly sums at minute 12 of each hour; the solar devices' totals are
  seeded from their statistics.
- Delete history (``history_wipe.py``).

Nothing here sends anything to a device.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import logging

from homeassistant.util import dt as dt_util

from .const import (
    CONF_CAR_SOC,
    CONF_CAR_SOC_LIMIT,
    DEVICE_TYPE_HEAT_PUMP,
    DEVICE_MODE_CONTROL,
    DEVICE_MODE_SHADOW,
    DEVICE_TYPE_EV_CHARGER,
    CONF_DEVICE_ENERGY,
    CONF_SOLAR_ENERGY_TODAY,
)
from .car_memory import charged_since, last_number
from .data_store import async_open
from .day_history import DayLog, HourMeter, add_plan
from .price import dump_known_prices, load_known_prices
from .eco_learning import (
    LEARN_DAYS,
    WAIT_CONTROL,
    WAIT_DATA,
    WAIT_POWER,
    WAIT_TEMPERATURE,
    rows_from_log,
)
from .lts_backfill import (
    apply_lts,
    hours_to_check,
    level_battery,
    level_kwh,
    lts_parts,
    missing_parts,
    repair_hours,
    soc_checked,
    with_soc_battery,
)
from .energy_flow import day_flows
from .battery_cycles import DAYS_SHOWN, average_cycles, cycle_days
from .history import HistoryParts
from .history import dump as dump_history
from .history import load as load_history
from .history_wipe import wipe_day_log, wipe_timed
from .day_outcome import DeviceHours, KIND_EV, KIND_HEAT_PUMP, summarize as summarize_outcome
from .heat_pump import energy_to_kwh
from .values import state_number as _number
from .energy_flow import flow_worth
from .solar_surplus import BatteryDay, GridDay, HourlyLoad, SolarDay


_LOGGER = logging.getLogger(__name__)

CAR_RECALL_DAYS = 10        # what the recorder keeps by default


class HistoryMixin:
    """History over a restart, the day log, long-term statistics and delete
    history for ``PowerPilotHub``."""

    # ---------- History over a restart (v0.22.0) ----------

    def _history_parts(self) -> HistoryParts:
        return HistoryParts(
            hourly_load=self._hourly_load,
            days={"solar": self.solar_day, "battery": self.battery_day, "grid": self.grid_day},
            running={d.slug: d.running_power for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP},
            eco={d.slug: d.eco_control for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP},
            power={d.slug: d.power_control for d in self.devices if d.type == DEVICE_TYPE_HEAT_PUMP},
            eco_learning={d.slug: d.eco_learning for d in self.heat_pumps},
            health=self.health_watch,
            latches={d.slug: d.latch for d in self.ev_chargers},
            quick={d.slug: d.quick for d in self.ev_chargers},
            notices=self.recent_notices,
            meters=self.grid_meters,
            energy_meters=self.energy_meters,
            inverter=self.planner.learning if self.planner is not None else None,
            solar_learning=self.solar_learning,
            savings=self.savings,
            sessions=self.ev_sessions,
            cars={d.slug: d.car_memory for d in self.cars},
            chargers={d.slug: d.charge_counter for d in self.ev_chargers},
            car_select=self._car_select,
            full={d.slug: d.full_watch for d in self.ev_chargers},
            force={d.slug: d.force_target for d in self.ev_chargers},
            basis={d.slug: d.plan_basis for d in self.ev_chargers},
            guests={d.slug: d.guest_pick for d in self.ev_chargers},
        )

    def export_history(self) -> dict:
        """The history file's data as it would be saved now (v0.87.0)."""
        return self._history_data()

    def export_days(self) -> dict:
        """The day log's data (v0.87.0)."""
        return self.day_log.dump()

    def _history_data(self) -> dict:
        data = dump_history(self._history_parts())
        # The battery planner's learning (v0.86.0): load profile, plan
        # history, days and battery cost, kept in the file rather than only
        # in the plan sensor's restored state.
        if self.planner is not None:
            data["planner"] = self.planner.dump()
        data["solar_meters"] = {
            d.slug: d.solar_meter.dump() for d in self.devices if d.solar_meter is not None
        }
        prices = dump_known_prices(
            self.price_entity, self._raw_prices, self._raw_quarters, dt_util.now().date()
        )
        if prices is not None:
            data["prices"] = prices
        # Chargers lowered when Home Assistant stopped (v0.113.0).
        if self.shutdown_amps:
            data["shutdown_amps"] = dict(self.shutdown_amps)
        return data

    async def _async_restore_history(self) -> None:
        try:
            data = await async_open(self._store, self.entry_id)
        except Exception:  # noqa: BLE001 - a broken file is a fresh start
            _LOGGER.exception("Reading the history failed")
            return
        if data:
            today = dt_util.now().date()
            self._hourly_load = load_history(self._history_parts(), data, today)
            if self.planner is not None:
                self.planner_restored = self.planner.restore_dump(data.get("planner"))
            for device in self.devices:
                if device.solar_meter is not None:
                    device.solar_meter.load((data.get("solar_meters") or {}).get(device.slug), today)
            saved = data.get("shutdown_amps")
            for slug, amps in (saved if isinstance(saved, dict) else {}).items():
                if _number(amps) is not None:
                    self.shutdown_amps[slug] = _number(amps)
            # Today's prices (v0.110.0), before the first read: a source that
            # lists only from now on no longer has the past hours.
            hours, quarters = load_known_prices(
                data.get("prices"), self.price_entity, today,
                lambda epoch: dt_util.as_local(dt_util.utc_from_timestamp(epoch)),
            )
            if hours:
                self._set_raw_prices(hours, quarters)
            _LOGGER.debug("History restored: %s", sorted(data))

    async def _async_recall_cars(self) -> None:
        """A car whose level was never read (v0.123.0): its last one from
        Home Assistant's history, and what the charger has given it since."""
        cars = [
            c for c in self.cars if c.config.get(CONF_CAR_SOC) and c.car_memory.level is None
        ]
        if not cars or "recorder" not in self.hass.config.components:
            return
        from homeassistant.components.recorder import get_instance, history

        now = dt_util.utcnow()

        async def readings(entity_id: str | None, since: datetime) -> list[tuple]:
            if not entity_id:
                return []
            states = await get_instance(self.hass).async_add_executor_job(
                history.state_changes_during_period, self.hass, since, now, entity_id,
            )
            return [
                (s.last_changed, s.state, s.attributes.get("unit_of_measurement"))
                for s in (states or {}).get(entity_id, [])
            ]

        async def percent(entity_id: str | None) -> tuple | None:
            """The last reading in % (a car's limit may be in A)."""
            return last_number([
                (at, state) for at, state, unit in await readings(
                    entity_id, now - timedelta(days=CAR_RECALL_DAYS)
                ) if unit in (None, "%")
            ])

        recalled = False
        for car in cars:
            try:
                last = await percent(car.config[CONF_CAR_SOC])
                if last is None:
                    continue
                limit = await percent(car.config.get(CONF_CAR_SOC_LIMIT))
                charged = 0.0
                for charger in self.ev_chargers:
                    if self.active_car_name(charger) == car.name:
                        charged += charged_since([
                            (at, energy_to_kwh(_number(state), unit))
                            for at, state, unit in await readings(
                                charger.config.get(CONF_DEVICE_ENERGY), last[0]
                            )
                        ], last[0])
            except Exception:  # noqa: BLE001 - history is a bonus
                _LOGGER.debug("Car %s: no history of its level", car.slug, exc_info=True)
                continue
            memory = car.car_memory
            if memory.level is not None or not 0 <= last[1] <= 100:
                continue            # it has answered meanwhile
            memory.level, memory.read_at, memory.charged_kwh = last[1], last[0], charged
            if memory.limit is None and limit is not None and 0 < limit[1] <= 100:
                memory.limit = limit[1]
            recalled = True
            _LOGGER.info("Car %s: last known level %s %% (%s) from the history, %.1f kWh charged since",
                         car.slug, last[1], last[0], charged)
        if recalled:
            self.schedule_history_save()
            self.refresh()

    # ---------- History per day (v0.24.0) ----------

    def _update_day_log(
        self, now: datetime, current_hour: datetime, prices: dict[datetime, float]
    ) -> None:
        """Measure the hour in progress; a finished hour goes into the day
        log with what the battery planner planned and did in it."""
        house = self.house_snapshot
        grid = house.grid_w if house else None
        values = {
            "import": max(0.0, grid) if grid is not None else None,
            "export": max(0.0, -grid) if grid is not None else None,
            "solar": house.solar_w if house else None,
            "house": house.house_w if house else None,
            "battery": house.battery_w if house else None,
            "outdoor": self.outdoor_temp(),
        }
        start = self._hour_meter.start
        devices_done = self._device_hours.add(now, current_hour, self._device_readings(current_hour))
        # Energy bought / sold costs / earns the quarter's price (v0.65.0).
        local = dt_util.as_local(now)
        quarter = local.replace(minute=local.minute - local.minute % 15, second=0, microsecond=0)
        done = self._hour_meter.add(
            now, current_hour, values, prices.get(current_hour),
            self._sell_prices.get(current_hour),
            house.battery_soc if house else None,
            price_now=self._price_cache.buy_quarters.get(quarter),
            spot_now=self._price_cache.sell_quarters.get(quarter),
        )
        # The energy meters' increases go to the hour now (v0.33.0) and,
        # since v0.52.0, to its 5-minute split too, with solar's and the
        # battery's meters: a meter wins over the power wherever it is set.
        d_imp, d_exp = self._grid_delta
        others = {k: v for k, v in (self._energy_delta or {}).items() if v is not None}
        if d_imp is not None or d_exp is not None or others:
            self._hour_meter.add_kwh(d_imp, d_exp, others, at=now)
        if done is None or start is None:
            return
        plan_hour = None
        if self.planner is not None:
            for h in list(getattr(self.planner, "_history", None) or []):
                try:
                    if datetime.fromisoformat(h.get("start")) == start:
                        plan_hour = h
                except (TypeError, ValueError):
                    continue
        if devices_done is not None and devices_done[0] == start and devices_done[1]:
            done = {**done, "devices": devices_done[1]}
        self.day_log.add(dt_util.as_local(start), add_plan(done, plan_hour))
        self.day_log.prune(dt_util.as_local(now).date())
        with self._guard("savings", "Booking the hour's savings failed"):
            self._book_hour_savings(start, done)
        self._day_store.async_delay_save(self.day_log.dump, 5)

    def _device_readings(self, current_hour: datetime) -> dict[str, dict]:
        """What each EV charger and heat pump does now and was planned to
        do this hour, for plan against outcome (v0.92.0)."""
        out: dict[str, dict] = {}
        for device in self.devices:
            snap = device.snapshot
            power = getattr(snap, "power_w", None) if snap is not None else None
            if device.type == DEVICE_TYPE_EV_CHARGER:
                plan = device.ev_plan
                # The plan from the plug-in, not the live one (v0.125.0).
                planned = (
                    device.plan_basis.reading(current_hour)
                    if plan is not None and plan.state is not None else {"plan_kwh": None}
                )
                out[device.slug] = {"kind": KIND_EV, "power_w": power, **planned}
            elif device.type == DEVICE_TYPE_HEAT_PUMP:
                settings = device.settings
                mode = settings.mode if settings is not None else None
                eco = device.eco_plan
                out[device.slug] = {
                    "kind": KIND_HEAT_PUMP, "power_w": power,
                    "plan_eco": bool(eco.now) if eco is not None and mode in (DEVICE_MODE_SHADOW, DEVICE_MODE_CONTROL) else None,
                    # Eco held is only known where PowerPilot sends it.
                    "eco": device.eco_actual if mode == DEVICE_MODE_CONTROL else None,
                    # Turned off by the schedule: no hour to learn Eco from.
                    "off": mode == DEVICE_MODE_CONTROL and device.power_control.claimed,
                }
        return out

    def _update_eco_learning(self, now: datetime) -> None:
        """Once a day (and at start) look at each heat pump's hours for what
        Eco gives (v0.118.0, ``eco_learning.py``), beside the event loop."""
        today = dt_util.as_local(now).date()
        for device in self.heat_pumps:
            if device.eco_learning.checked == today or not self.eco_counts(device):
                continue
            device.eco_learning.checked = today
            hours: dict[datetime, dict] = {}
            for back in range(LEARN_DAYS):
                hours.update(self.day_log.hours(today - timedelta(days=back)))
            self.hass.async_create_task(self._async_learn_eco(device, hours, today))

    async def _async_learn_eco(self, device, hours: dict[datetime, dict], today: date) -> None:
        with self._guard("eco_learning", "Learning from the heat pump failed"):
            learning = device.eco_learning
            learnt = await self.hass.async_add_executor_job(
                lambda: learning.learn(rows_from_log(hours, device.slug), today)
            )
            _LOGGER.debug(
                "Eco of %s: %d days, %d Eco hours, %s: %s kWh less, %s kWh more over %s h",
                device.slug, learning.days, learning.eco_hours,
                "learnt" if learnt else "not certain enough",
                learning.during, learning.rebound, learning.hours,
            )
            if learnt:
                self.refresh()

    def eco_learning_state(self, device) -> dict:
        """What the page shows of it: whether it is on, the learnt values or
        what they wait for, and the values that count now."""
        learning = device.eco_learning
        waits = None
        if not learning.ready:
            if not self.eco_counts(device):
                waits = WAIT_CONTROL
            elif self.outdoor_temp() is None:
                waits = WAIT_TEMPERATURE
            elif getattr(device.snapshot, "power_w", None) is None:
                waits = WAIT_POWER
            else:
                waits = WAIT_DATA
        during, rebound, hours = device.eco_effect
        return {
            "enabled": device.settings.eco_learn, "ready": learning.ready, "waits": waits,
            "learnt": learning.learnt, "days": learning.days, "eco_hours": learning.eco_hours,
            "during_kwh": during, "rebound_kwh": rebound, "rebound_hours": hours,
        }

    def day_outcome(self, day: date) -> dict:
        """Plan against outcome for the whole house on ``day`` (v0.92.0,
        ``day_outcome.summarize``): its finished hours."""
        names = {d.slug: d.name for d in self.devices}
        result = summarize_outcome(self.day_log.hours(day), names)
        result.update({"date": day.isoformat(), "today": day == dt_util.now().date(), "unit": self.money_unit})
        return result

    def _today_records(self) -> list[dict]:
        """Today's day log hours and the hour in progress."""
        today = dt_util.now().date()
        records = list(self.day_log.hours(today).values())
        meter = self._hour_meter
        if meter.start is not None and dt_util.as_local(meter.start).date() == today:
            records.append(meter.finish())
        return records

    @property
    def worth_today(self) -> dict | None:
        """Solar and battery used at home and sold today from the flows
        (v0.52.0), so they follow the energy meters where set; None
        without the grid's amounts (then the power counters stand)."""
        return flow_worth(self._today_records())

    @property
    def flows_today(self) -> dict | None:
        """Where today's energy went (v0.46.0): the day log's hours of today
        and the hour in progress, split per 5 minutes."""
        return day_flows(self._today_records())

    @property
    def battery_cycles(self) -> dict | None:
        """Home battery cycles per day (v0.51.0): energy taken out of the
        battery over its size, today (with the hour in progress) and the
        last 30 days from the day log. None without a home battery."""
        if not any(d.type == "battery" for d in self.devices):
            return None
        capacity = self.battery_capacity_kwh
        today = dt_util.now().date()
        today_hours = list(self.day_log.hours(today).values())
        meter = self._hour_meter
        if meter.start is not None and dt_util.as_local(meter.start).date() == today:
            today_hours.append(meter.finish())
        days = {}
        for back in range(1, DAYS_SHOWN):
            day = today - timedelta(days=back)
            hours = self.day_log.hours(day)
            if hours:
                days[day] = list(hours.values())
        entries = cycle_days(days, today, today_hours, capacity)
        now = entries[-1] if entries and entries[-1]["date"] == today.isoformat() else None
        return {
            "capacity_kwh": capacity,
            "today": now["cycles"] if now else None,
            "discharged_today_kwh": now["discharged_kwh"] if now else None,
            "average": average_cycles(entries, today),
            "days": entries,
        }

    # ---------- Hours from the long-term statistics (v0.53.0) ----------

    def lts_meter_entities(self) -> dict[str, list[str]]:
        """The configured energy meters per part (``energy_meters.PARTS``)
        whose hourly sums can correct the day log."""
        meters = self.energy_meter_entities()
        out = {
            **self.grid_meter_entities(),
            "solar": list(meters["solar"]),
            "charge": list(meters["charge"]),
            "discharge": list(meters["discharge"]),
        }
        return {k: v for k, v in out.items() if v}

    async def _async_seed_solar_totals(self) -> None:
        """Seed each solar device's own lifetime count (daily sensor only,
        ``solar_meters``) once from the daily sensor's long-term statistics
        sum. Best effort: without the recorder or a sum it counts from now."""
        wanted = [
            d for d in self.devices
            if d.solar_meter is not None and not d.solar_meter.seeded
            and d.config.get(CONF_SOLAR_ENERGY_TODAY) and not d.config.get(CONF_DEVICE_ENERGY)
        ]
        if not wanted or "recorder" not in self.hass.config.components:
            return
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import get_last_statistics
        except ImportError:  # pragma: no cover - no recorder
            return
        for device in wanted:
            entity_id = device.config[CONF_SOLAR_ENERGY_TODAY]
            try:
                stats = await get_instance(self.hass).async_add_executor_job(
                    get_last_statistics, self.hass, 1, entity_id, True, {"sum"}
                )
            except Exception:  # noqa: BLE001 - the seed is a bonus
                _LOGGER.debug("No statistics sum for %s", entity_id)
                continue
            rows = (stats or {}).get(entity_id) or []
            total = _number(rows[0].get("sum")) if rows else None
            if device.solar_meter.seed(total):
                _LOGGER.debug("Solar total of %s seeded with %.1f kWh", device.slug, total)
                self.schedule_history_save()

    async def _async_backfill_solar(self) -> None:
        with self._guard("solar_history", "Solar learning from the history failed"):
            await self.async_backfill_solar_learning()

    async def _async_backfill(self, now=None) -> None:
        with self._guard("backfill", "Correcting hours from the statistics failed"):
            await self.async_backfill()

    async def async_backfill(self) -> int:
        """Correct the recent hours that are missing or short in the day log
        with the energy meters' hourly sums; returns how many changed."""
        meters = self.lts_meter_entities()
        if not meters:
            return 0
        now = dt_util.utcnow()
        today = dt_util.as_local(now).date()
        log_hours: dict[datetime, dict] = {}
        for day in (today - timedelta(days=1), today):
            log_hours.update(
                {s.astimezone(timezone.utc): r for s, r in self.day_log.hours(day).items()}
            )
        current = self._hour_meter.start
        starts = hours_to_check(
            now, log_hours, current.astimezone(timezone.utc) if current else None
        )
        if not starts:
            return 0
        from .day_view import async_energy_sums
        from .grid_energy import energy_changes

        ids = sorted({e for entities in meters.values() for e in entities})
        sums = await async_energy_sums(
            self.hass, ids, starts[0] - timedelta(hours=1), starts[-1] + timedelta(hours=1)
        )
        energy: dict[str, dict] = {}
        for part, entities in meters.items():
            if not all(sums.get(e) for e in entities):
                continue
            total: dict = {}
            seen: dict = {}
            for entity in entities:
                for when, kwh in energy_changes(sums[entity]).items():
                    total[when] = total.get(when, 0.0) + kwh
                    seen[when] = seen.get(when, 0) + 1
            # An hour counts only where every meter of the part has it.
            energy[part] = {w: v for w, v in total.items() if seen[w] == len(entities)}
        prices, _sell = self._price_cache.get(
            self._prices_version, self.price_settings, self._raw_prices, dt_util.as_local
        )
        changed = 0
        for start in starts:
            record = log_hours.get(start)
            parts = lts_parts(start, energy)
            # A battery meter without statistics for the hour: its energy
            # from the battery's level (v0.58.0).
            if self.planner is not None:
                soc_kwh = self.planner.soc_battery_kwh(dt_util.as_local(start))
                if soc_kwh is None:
                    # The planner kept no level for the hour before (Home
                    # Assistant was down at its end): the day log's levels
                    # (v0.100.0).
                    soc_kwh = level_kwh(
                        (log_hours.get(start - timedelta(hours=1)) or {}).get("soc"),
                        (record or {}).get("soc"),
                        self.planner.spec.capacity_kwh, self.planner.spec.efficiency,
                    )
                parts = with_soc_battery(meters, parts, soc_kwh)
                # A battery without energy meters (v0.100.0): its power was
                # measured only while Home Assistant ran; the level covers
                # the whole hour.
                parts = level_battery(meters, parts, soc_kwh)
                # Battery sums that contradict the level (v0.65.0): the
                # level wins, so battery and house are not booked as ~0.
                parts, contradicted = soc_checked(meters, parts, soc_kwh)
                if contradicted:
                    _LOGGER.debug(
                        "Hour %s: battery statistics (charge %s, discharge %s) contradict the level (%s kWh); using the level",
                        dt_util.as_local(start).strftime("%Y-%m-%d %H:%M"),
                        lts_parts(start, energy).get("charge"),
                        lts_parts(start, energy).get("discharge"), round(soc_kwh, 2),
                    )
            # Correct an hour only when every meter has its statistics
            # (v0.58.0): else try again next hour.
            missing = missing_parts(meters, parts)
            if missing:
                _LOGGER.debug(
                    "Hour %s not corrected yet: no statistics for %s (%s)",
                    dt_util.as_local(start).strftime("%Y-%m-%d %H:%M"),
                    ", ".join(missing),
                    ", ".join(e for p in missing for e in meters.get(p, [])),
                )
                continue
            fixed = apply_lts(
                record, parts, prices.get(start), self._sell_prices.get(start)
            )
            if fixed is None:
                continue
            if self.planner is not None and fixed.get("import_kwh") is not None:
                grid = (fixed.get("import_kwh") or 0.0) - (fixed.get("export_kwh") or 0.0)
                entry = self.planner.correct_hour(
                    dt_util.as_local(start), grid, fixed.get("battery_kwh")
                )
                if entry is not None:
                    for key in ("actual", "saving_actual"):
                        if entry.get(key) is not None:
                            fixed[key] = entry[key]
            local = dt_util.as_local(start)
            self.day_log.days.setdefault(local.date().isoformat(), {})[local.isoformat()] = fixed
            changed += 1
            _LOGGER.debug(
                "Hour %s corrected from the statistics (%s): %s",
                local.strftime("%Y-%m-%d %H:00"), "short" if record else "missing",
                {p: fixed.get(f"{p}_kwh") for p in ("import", "export", "solar", "house", "battery")},
            )
        if changed:
            self._day_store.async_delay_save(self.day_log.dump, 5)
            self.refresh()
        return changed

    # ---------- Delete history (v0.68.0) ----------

    def delete_history(self, categories: set[str], cut: date | None) -> dict[str, int]:
        """Delete PowerPilot's own history (``history_wipe.py``): the
        categories asked for, before the local day ``cut`` (all without it).
        Settings, devices and Home Assistant's statistics stay. Returns how
        much went per part."""
        out: dict[str, int] = {}
        if categories & {"plan", "measured"}:
            self.day_log.days, out["day_log_hours"] = wipe_day_log(
                self.day_log.days, cut,
                measured="measured" in categories, plan="plan" in categories,
            )
            self._day_store.async_delay_save(self.day_log.dump, 1)
        if "measured" in categories and (cut is None or cut > dt_util.now().date()):
            # Today's counters and the hour in progress too (v0.126.0): they
            # held a wrong amount until midnight.
            self.solar_day, self.battery_day, self.grid_day = SolarDay(), BatteryDay(), GridDay()
            self._hour_meter, self._device_hours = HourMeter(), DeviceHours()
            self.today_wipes += 1
        if self.planner is not None:
            out.update(self.planner.wipe(categories, cut))
        if "load_profile" in categories:
            # The profile learnt without a battery planner; the hour in
            # progress starts over too.
            self._hourly_load = HourlyLoad()
            out["load_profile"] = 1
            # ... and what Eco gives (v0.118.0), learnt again from the day log.
            for device in self.heat_pumps:
                device.eco_learning.wipe()
        if "measured" in categories:
            # The savings per device (v0.85.0) and the solar learning
            # follow the measured hours.
            out["savings_days"] = self.savings.wipe(cut)
            if cut is None:
                out["solar_days"] = len(self.solar_learning.days)
                self.solar_learning.wipe()
        if "notices" in categories:
            self.recent_notices.items, out["notices"] = wipe_timed(
                self.recent_notices.items, cut, "time", dt_util.as_local
            )
        self._store.async_delay_save(self._history_data, 1)
        _LOGGER.info(
            "History deleted (%s, before %s): %s",
            ", ".join(sorted(categories)), cut.isoformat() if cut else "all", out,
        )
        self.refresh()
        return out

    async def _async_restore_day_log(self) -> None:
        try:
            data = await async_open(self._day_store, self.entry_id)
        except Exception:  # noqa: BLE001 - a broken file is a fresh start
            _LOGGER.exception("Reading the day log failed")
            return
        self.day_log = DayLog.load(data, dt_util.now().date())
        # Hours corrected before v0.100.0 with the battery near 0 while its
        # level moved: the battery from the level.
        if self.planner is not None:
            fixed = repair_hours(
                self.day_log.days, self.planner.spec.capacity_kwh, self.planner.spec.efficiency
            )
            if fixed:
                _LOGGER.info("Day log: %d hour(s) corrected with the battery's level", fixed)
                self._day_store.async_delay_save(self.day_log.dump, 5)
