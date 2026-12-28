"""The hub's EV charging, cars and main fuse (v0.16.0-v0.18.0), a mixin of
``PowerPilotHub``. Moved out of ``hub.py`` in v0.61.0, unchanged. A charger
is commanded only in the mode Control."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
import asyncio
import logging
import time

from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import (
    DEVICE_TYPE_CAR,
    GUEST_CAR,
    CONF_MAIN_FUSE,
    CONF_FUSE_MARGIN,
    CONF_FUSE_MODE,
    CONF_FUSE_HARD_TRIP,
    DEFAULT_FUSE_HARD_TRIP,
    FUSE_MODES,
    FUSE_MODE_ADJUST,
    FUSE_MODE_NONE,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SELF_BALANCING,
    CONF_CAR_LOCATION,
    CONF_CAR_SOC,
    CONF_CHARGER_STATUS,
    CONF_DEVICE_ENERGY,
    CONF_GRID_EXPORT,
    CONF_GRID_POWER,
    CONF_PHASE_CURRENTS,
    CONF_PHASE_EXPORTS,
    CONF_PHASE_POWERS,
    DEFAULT_FUSE_MARGIN,
)
from .devices import (
    battery_grid_charge_a,
    battery_phase_keys,
)
from .ev_plan import add_charging
from .ev_charge import (
    DEFAULT_EFFICIENCY,
    STARTUP_GRACE_S as EV_STARTUP_GRACE_S,
    SunInfo,
)
from .cars import (
    CAR_STATUS_AWAY,
    CAR_STATUS_CONNECTED,
    level_state,
    pick_charger,
    resolve_active,
    surely_away,
)
from .fuse_math import (
    FuseLimit,
    PhaseReading,
    active_powers,
    compute_fuse_limit,
    phase_directions,
)
from .charger_priority import (
    DEFAULT_PRIORITY,
    gave_way,
    offered_room,
    rank_chargers,
)
from .values import state_number as _number
from .entity_fit import AMPS, POWER, wrong_unit
from .heat_pump import energy_to_kwh, power_to_w
from .phases import PHASE_VOLTAGE, phase_attributes
from .charger import is_disconnected, press_pending, press_rejected, rejection_state
from .device import CarChoice, Device

_LOGGER = logging.getLogger(__name__)

FUSE_RECHECK_SECONDS = 2        # while the battery or a decrease has its wait
SHUTDOWN_SECONDS = 15           # for the chargers when Home Assistant stops

class EvControlMixin:
    """EV chargers, cars and the main fuse."""

    # ---------- EV charging and the main fuse (v0.16.0) ----------

    @property
    def ev_chargers(self) -> list[Device]:
        return [d for d in self.devices if d.is_ev]

    @property
    def fuse_a(self) -> float:
        try:
            return max(0.0, float(self.config.get(CONF_MAIN_FUSE) or 0))
        except (TypeError, ValueError):
            return 0.0

    @property
    def fuse_mode(self) -> str:
        """Load balancing (v0.18.0): none / display / adjust."""
        if self.fuse_a <= 0:
            return FUSE_MODE_NONE
        mode = self.config.get(CONF_FUSE_MODE)
        return mode if mode in FUSE_MODES else FUSE_MODE_ADJUST

    @property
    def hard_limit_a(self) -> float:
        """A phase above this stops the chargers at once (fuse + X)."""
        extra = self.config.get(CONF_FUSE_HARD_TRIP)
        try:
            extra = DEFAULT_FUSE_HARD_TRIP if extra is None else max(0.0, float(extra))
        except (TypeError, ValueError):
            extra = DEFAULT_FUSE_HARD_TRIP
        return self.fuse_a + extra

    @property
    def battery_self_balances(self) -> bool:
        """The home battery balances against the fuse itself (v0.18.0):
        the box and the power on every phase, or (v0.27.0) the battery's
        own power sensor, split over three phases."""
        return self.battery_balance_source is not None

    @property
    def battery_balance_source(self) -> str | None:
        """``phases`` (a sensor per phase), ``attributes`` (the power
        sensor's L1 / L2 / L3 attributes, v0.29.0), ``total`` (the battery's
        power sensor split over three phases, v0.27.0) or None."""
        battery = self.battery
        if battery is None or not battery.config.get(CONF_BATTERY_SELF_BALANCING):
            return None
        if battery_phase_keys(battery.config) is not None:
            return "phases"
        if self._battery_attribute_phases() is not None:
            return "attributes"
        if battery.config.get(CONF_BATTERY_POWER):
            return "total"
        return None

    def _battery_attribute_phases(self) -> list[float] | None:
        """The home battery's power per phase (W, + = charging) from its
        power sensor's L1 / L2 / L3 attributes (v0.29.0)."""
        battery = self.battery
        entity = battery.config.get(CONF_BATTERY_POWER) if battery else None
        state = self.hass.states.get(entity) if entity else None
        if state is None:
            return None
        attrs = phase_attributes(state.attributes, _number(state.state))
        if attrs is None or any(v is None for v in attrs):
            return None
        watts = [power_to_w(v, state.attributes.get("unit_of_measurement")) for v in attrs]
        if any(v is None for v in watts):
            return None
        sign = -1 if battery.config.get(CONF_BATTERY_INVERT) else 1
        return [sign * v for v in watts]

    def _battery_flexible_a(self, index: int) -> float | None:
        """Current the self-balancing battery takes from the grid on a phase
        (EV Smart Charger v2.53.0); it will lower that itself."""
        source = self.battery_balance_source
        if source is None or index >= 3:
            return None
        if source == "total":
            house = self.house_snapshot
            return battery_grid_charge_a(
                house.battery_w if house else None, house.grid_w if house else None
            )
        if source == "attributes":
            phases = self._battery_attribute_phases()
            return None if phases is None else max(0.0, phases[index]) / PHASE_VOLTAGE
        config = self.battery.config
        keys, invert_key = battery_phase_keys(config)
        state = self.hass.states.get(config.get(keys[index]))
        power = None if state is None else power_to_w(
            _number(state.state), state.attributes.get("unit_of_measurement")
        )
        if power is None:
            return None
        if config.get(invert_key):
            power = -power
        return max(0.0, power) / PHASE_VOLTAGE

    def _grid_phase_currents(self) -> list[float | None] | None:
        """The main fuse's current per phase, None without phase sensors.
        One sensor with L1 / L2 / L3 attributes gives all three (v0.29.0);
        else each mapped sensor is one phase."""
        mapped = [self.config[k] for k in CONF_PHASE_CURRENTS if self.config.get(k)]
        if not mapped:
            return None
        states = [self.hass.states.get(e) for e in mapped]
        # A sensor that does not read A is a missing phase (v0.126.0).
        states = [
            None if st is None or wrong_unit(AMPS, st.attributes.get("unit_of_measurement"))
            else st for st in states
        ]
        if len(mapped) == 1:
            attrs = None if states[0] is None else phase_attributes(
                states[0].attributes, _number(states[0].state)
            )
            if attrs is not None and all(v is not None for v in attrs):
                self._phase_attributes_seen = True
                return attrs
            if self._phase_attributes_seen:
                # v0.113.0: a phase it had is gone; the state alone would
                # pass for a single phase.
                return attrs or [None, None, None]
        return [_number(st.state) if st is not None else None for st in states]

    def _grid_phase_powers(
        self, phases: int, keys: tuple[str, ...] = CONF_PHASE_POWERS
    ) -> list[float | None]:
        """The main fuse's consumed (or with ``CONF_PHASE_EXPORTS`` returned)
        power (W) per phase, in the order of the phase currents, None where
        there is none (v0.129.0). One sensor with L1 / L2 / L3 attributes
        gives all three."""
        read: dict[int, float | None] = {}
        for n, key in enumerate(keys):
            state = self.hass.states.get(self.config[key]) if self.config.get(key) else None
            unit = None if state is None else state.attributes.get("unit_of_measurement")
            if state is None or wrong_unit(POWER, unit):
                continue
            value = _number(state.state)
            attrs = phase_attributes(state.attributes, value) if n == 0 else None
            if attrs is not None:
                read = {i: power_to_w(v, unit) for i, v in enumerate(attrs)}
                break
            read[n] = power_to_w(value, unit)
        mapped = [n for n, key in enumerate(CONF_PHASE_CURRENTS) if self.config.get(key)]
        if len(mapped) != phases:       # one current sensor for every phase
            mapped = list(range(phases))
        return [read.get(n) for n in mapped]

    def _phase_stamps(self, phases: int) -> list:
        """When each phase was last reported (v0.113.0): the phase sensors,
        else the grid power's. ``last_reported`` (Home Assistant 2024.3)
        also moves when the same value comes again."""
        mapped = [self.config[k] for k in CONF_PHASE_CURRENTS if self.config.get(k)]
        shared = not mapped or len(mapped) != phases
        if not mapped:
            mapped = [
                self.config[k] for k in (CONF_GRID_POWER, CONF_GRID_EXPORT) if self.config.get(k)
            ]
        stamps = []
        for entity in mapped:
            state = self.hass.states.get(entity)
            stamps.append(
                None if state is None
                else getattr(state, "last_reported", None) or state.last_updated
            )
        return [tuple(stamps)] * phases if shared else stamps

    def _fuse_readings(self) -> list[PhaseReading]:
        """One reading per phase: the phase current sensors (else the grid
        power split evenly) and what the chargers draw on each phase. With
        phase sensors a phase without a reading, or with a frozen one
        (``fuse_watch.PhaseWatch``), is missing: it is never guessed from
        the grid power (v0.113.0)."""
        house = self.house_snapshot
        grid = house.grid_w if house else None
        grid_currents = self._grid_phase_currents()
        phases = len(grid_currents) if grid_currents is not None else 3
        charger_a = [0.0] * phases
        for device in self.ev_chargers:
            if not device.balanced:
                # Automation off (v0.28.0): its current is house load.
                continue
            measured = device.fuse_phase_currents
            if measured is not None:
                # The charger's own current sensors (v0.17.0).
                for n in range(min(len(measured), phases)):
                    charger_a[n] += measured[n]
                continue
            if not device.charging:
                continue
            amps = device.ev.current_for(device.charger_power_w)
            for n in range(min(device.ev.phases, phases)):
                charger_a[n] += amps
        values = list(grid_currents) if grid_currents is not None else [grid] * phases
        powers = exports = []
        if grid_currents is not None:
            powers = self._grid_phase_powers(phases)
            exports = self._grid_phase_powers(phases, CONF_PHASE_EXPORTS)
        frozen = self.phase_watch.update(
            self._phase_stamps(phases), values, charger_a, time.monotonic(),
            active_powers(powers, exports),
        )
        # v0.130.0: which phases buy and which sell, where the power per
        # phase tells; else the whole house's direction for every phase.
        directions = (
            phase_directions(grid_currents, powers, grid, exports) if powers else [None] * phases
        )
        readings = []
        for n in range(phases):
            current = grid_currents[n] if grid_currents is not None else None
            share = None if grid is None else grid / phases
            if n + 1 in frozen or (grid_currents is not None and current is None):
                current = share = None
            import_w = None if share is None else max(0.0, share)
            export_w = None if share is None else max(0.0, -share)
            if current is not None and directions[n] is not None:
                import_w, export_w = directions[n]
            readings.append(
                PhaseReading(
                    grid_current_a=current,
                    import_w=import_w,
                    export_w=export_w,
                    charger_current_a=charger_a[n],
                    flexible_a=self._battery_flexible_a(n),
                )
            )
        return readings

    @property
    def cars(self) -> list[Device]:
        return [d for d in self.devices if d.type == DEVICE_TYPE_CAR]

    @property
    def car_names(self) -> list[str]:
        return [d.name for d in self.cars]

    def active_car_name(self, charger: Device) -> str | None:
        """The car chosen on a charger: a car or the guest (always there)."""
        if charger.settings is None:
            return None
        return resolve_active(charger.settings.get("car"), self.car_names)

    def _remember_cars(self, now: datetime) -> None:
        """Each car's last known level (v0.122.0, ``car_memory``): what the
        chargers gave goes to the car on them, a reading is noted, and a
        level that is missing is replaced by the last known one."""
        cars = {d.slug: d for d in self.cars}
        slugs = {d.name: d.slug for d in self.cars}
        for charger in self.ev_chargers:
            slug, kwh = charger.charge_counter.step(
                now, slugs.get(self.active_car_name(charger)),
                charger.charger_power_w if charger.charging else 0.0,
                charger.config.get(CONF_DEVICE_ENERGY) or None,
                getattr(charger.snapshot, "energy_kwh", None),
            )
            if slug in cars:
                cars[slug].car_memory.charge(kwh)
        for car in cars.values():
            snap, memory = car.snapshot, car.car_memory
            if snap is None or not car.config.get(CONF_CAR_SOC):
                continue
            memory.note(snap.level, snap.limit, now)
            remembered = snap.level is None and memory.level is not None
            self._log_change(
                f"car_level_{car.slug}", (remembered,),
                "Car %s: the level is %s", car.slug,
                "the last known one, its sensor is silent" if remembered else "read",
            )
            if not remembered:
                continue
            car.snapshot = replace(
                snap,
                level=memory.estimate(float(snap.capacity_kwh or 0.0), DEFAULT_EFFICIENCY),
                limit=snap.limit if snap.limit is not None else memory.limit,
                remembered=True,
                level_read=memory.level,
                level_read_at=memory.read_at,
                charged_since_kwh=round(memory.charged_kwh, 2),
            )

    def _update_cars(self, now: datetime) -> None:
        """Automatic car selection and each charger's car (v0.17.0)."""
        self._remember_cars(now)
        cars = self.cars
        chargers = self.ev_chargers
        by_name = {d.name: d for d in cars}
        unplugged = bool(chargers) and all(
            c.config.get(CONF_CHARGER_STATUS) and is_disconnected(c.status_text)
            for c in chargers
        )
        arrived = self._car_select.arrivals(
            {d.name: getattr(d.snapshot, "match_known", False) for d in cars}, unplugged
        ) if cars else None
        # Silent sensors count as they last were (v0.122.0).
        matches = self._car_select.matched
        if arrived and chargers:
            slug = pick_charger(
                arrived, [(c.slug, self.active_car_name(c)) for c in chargers], matches
            )
            charger = self.device(slug) if slug else None
            if charger is not None and charger.settings is not None:
                _LOGGER.info("%s is home and plugged in: the car on %s", arrived, charger.slug)
                charger.settings.set("car", arrived)
        self._pick_guest(chargers, cars)
        for charger in chargers:
            name = self.active_car_name(charger)
            if name is None:
                charger.car = None
                continue
            car = by_name.get(name) if name is not None else None
            snap = car.snapshot if car is not None else None
            charger.car = CarChoice(
                name=name or GUEST_CAR,
                guest=car is None,
                level=getattr(snap, "level", None),
                limit=getattr(snap, "limit", None),
                capacity_kwh=float(getattr(snap, "capacity_kwh", None) or 0.0),
                priority=(
                    car.settings.get("priority")
                    if car is not None and car.settings is not None
                    else DEFAULT_PRIORITY
                ),
                remembered=bool(getattr(snap, "remembered", False)),
                level_read=getattr(snap, "level_read", None),
                level_read_at=getattr(snap, "level_read_at", None),
                charged_since_kwh=getattr(snap, "charged_since_kwh", None),
            )

    def level_state(self, device: Device) -> dict:
        """What the page says of a plugged-in car's level (v0.124.0,
        ``cars.level_state``), for a charger or a car: ``level_state``
        (full / target / None) and ``level_target`` (%). Shown only."""
        nothing = {"level_state": None, "level_target": None}
        if device.type == DEVICE_TYPE_CAR:
            car = device
            charger = next(
                (c for c in self.ev_chargers if self.active_car_name(c) == car.name), None
            )
        else:
            charger = device
            name = self.active_car_name(charger)
            car = next((c for c in self.cars if c.name == name), None)
        snap = car.snapshot if car is not None else None
        where = getattr(snap, "status", None)
        # Without a status sensor a charger can not tell that a car is there.
        there = (
            charger is not None and bool(charger.config.get(CONF_CHARGER_STATUS))
            and charger.connected
        )
        if charger is not None and charger.charging and (there or where == CAR_STATUS_CONNECTED):
            return nothing
        if where == CAR_STATUS_AWAY:
            if device is car:
                return nothing
            snap = None         # another car is on the charger
        elif not there and where != CAR_STATUS_CONNECTED:
            return nothing
        target, reached = (
            charger.shown_target(dt_util.now().weekday()) if charger is not None else (None, False)
        )
        state = level_state(
            getattr(snap, "level", None), getattr(snap, "limit", None),
            target, remembered=bool(getattr(snap, "remembered", False)),
            full=there and charger.full_watch.full,
            reached=reached and getattr(snap, "level", None) is not None,
        )
        return nothing if state is None else {"level_state": state[0], "level_target": state[1]}

    def _pick_guest(self, chargers: list[Device], cars: list[Device]) -> None:
        """The guest on a charger while all own cars are away (v0.123.0)."""
        all_away = bool(cars) and all(
            surely_away(getattr(d.snapshot, "location", None), bool(d.config.get(CONF_CAR_LOCATION)))
            for d in cars
        )
        for charger in chargers:
            if charger.settings is None or not charger.config.get(CONF_CHARGER_STATUS):
                continue
            car = charger.guest_pick.update(
                time.monotonic(), charger.full_watch.plugged,
                self.active_car_name(charger), all_away,
            )
            if car is not None and charger.settings.set("car", car):
                _LOGGER.info("EV %s: %s", charger.slug,
                             "a guest, every own car is away" if car == GUEST_CAR
                             else f"the guest has left, {car} again")

    def fuse_trip(self) -> dict:
        """The phase above the hard limit now (v0.75.0): ``phase`` (1-3) and
        ``current_a`` (the highest phase), ``stopped`` (load balancing in
        adjust stopped a charger PowerPilot controls that was charging) and
        ``charging`` (any charger was charging). Empty without a trip."""
        limit = self.fuse_limit
        if limit is None or not limit.valid or not limit.hard_trip:
            return {}
        read = [r for r in limit.phases if r.grid_current_a is not None]
        top = max(read, key=lambda r: r.grid_current_a) if read else None
        chargers = self.ev_chargers
        return {
            "phase": top.phase if top else None,
            "current_a": top.grid_current_a if top else limit.max_grid_a,
            "stopped": self.fuse_mode == FUSE_MODE_ADJUST and any(
                d.controls and d.balanced and d.charging for d in chargers
            ),
            "charging": any(d.charging for d in chargers),
        }

    def _update_fuse_limit(self, balanced: list[Device]) -> bool:
        """The main fuse's room; True when the self-balancing battery had
        its time to back off and did not (v0.113.0): its charging is house
        load then and the chargers are lowered at once."""
        margin = self.config.get(CONF_FUSE_MARGIN)
        margin = DEFAULT_FUSE_MARGIN if margin is None else float(margin)
        commanded = sum(d.setpoint_a or 0.0 for d in balanced) or None

        def limit(readings: list[PhaseReading]) -> FuseLimit:
            return compute_fuse_limit(
                readings, self.fuse_a, margin,
                commanded_a=commanded, charger_on=any(d.charging for d in balanced),
                hard_limit_a=self.hard_limit_a,
            )

        readings = self._fuse_readings()
        self.fuse_limit = limit(readings)
        failed = self.battery_backoff.update(
            self.fuse_limit, self.fuse_a, time.monotonic(), self.phase_watch.reported_at
        )
        if failed:
            self.fuse_limit = limit([replace(r, flexible_a=None) for r in readings])
        self._log_change(
            "battery_backoff", (failed,),
            "Main fuse: the battery's grid charging is %s",
            "not credited, it did not back off" if failed else "credited",
        )
        self._log_change(
            "phase_watch", tuple(self.phase_watch.silent),
            "Main fuse: phases with a frozen reading: %s", self.phase_watch.silent or "none",
        )
        return failed

    def _recheck_fuse(self) -> None:
        """A wait of seconds is not left to the next state change
        (v0.113.0)."""
        waiting = self.battery_backoff.pending or any(
            d.limiter is not None and d.limiter.lowering for d in self.ev_chargers
        )
        if waiting and self._fuse_unsub is None:
            @callback
            def again(_now) -> None:
                self._fuse_unsub = None
                self.refresh()

            self._fuse_unsub = async_call_later(self.hass, FUSE_RECHECK_SECONDS, again)

    async def async_shutdown_chargers(self, _event=None) -> None:
        """Home Assistant stops normally (v0.113.0): with load balancing on,
        every running charger in Control goes to its lowest current, since
        nothing watches the main fuse until PowerPilot is back."""
        self._stopping = True
        if self.fuse_mode != FUSE_MODE_ADJUST:
            return
        jobs = []
        for device in self.ev_chargers:
            before = device.setpoint_a
            steps = device.shutdown_steps(time.monotonic())
            if steps:
                _LOGGER.info("EV %s: lowered, Home Assistant is stopping", device.slug)
                if before is not None:
                    self.shutdown_amps[device.slug] = before
                jobs.append(self._async_run_steps(device, steps))
        if not jobs:
            return
        self._store.async_delay_save(self._history_data, 0)
        try:
            await asyncio.wait_for(asyncio.gather(*jobs), SHUTDOWN_SECONDS)
        except asyncio.TimeoutError:
            _LOGGER.warning("A charger did not answer before Home Assistant stopped")

    def _restore_after_shutdown(self, device: Device, mono: float) -> list[tuple]:
        """The current from before the stop for a charge started by hand."""
        amps = self.shutdown_amps.get(device.slug)
        if amps is None:
            return []
        steps = device.restore_after_shutdown(amps)
        if steps is None and mono - self._ev_started_mono < EV_STARTUP_GRACE_S:
            return []
        self.shutdown_amps.pop(device.slug, None)
        return steps or []

    def _update_ev(self, now: datetime, current_hour: datetime, prices: dict) -> None:
        chargers = self.ev_chargers
        self.fuse_limit = None
        self.charger_order = []
        house = self.house_snapshot
        mode = self.fuse_mode
        balanced = [d for d in chargers if d.balanced]
        lower_now = False
        if mode != FUSE_MODE_NONE:
            lower_now = self._update_fuse_limit(balanced)
        trip = self.fuse_trip()
        self._log_change(
            "fuse_trip", (bool(trip), trip.get("phase")),
            "Main fuse: hard limit %s (L%s at %s A, limit %s A, stopped a charger %s, a charger charging %s)",
            "passed" if trip else "clear", trip.get("phase"),
            None if trip.get("current_a") is None else round(trip["current_a"], 1),
            self.hard_limit_a, trip.get("stopped"), trip.get("charging"),
        )
        if not chargers:
            return
        mono = time.monotonic()
        if self._ev_started_mono is None:
            self._ev_started_mono = mono
        startup_grace = mono - self._ev_started_mono < EV_STARTUP_GRACE_S
        for device in chargers:
            device.sun = self._sun_info(now, device)
            changed = device.update_ev(
                now, current_hour, prices, self.surplus, self._sell_prices, house, mono,
                startup_grace=startup_grace,
                quarters=self._price_cache.buy_quarters,
                sell_quarters=self._price_cache.sell_quarters,
            )
            for key in changed:
                _LOGGER.info("EV %s: %s turned off", device.slug, key)
        # v0.28.0: the room goes to the chargers in priority order, so the
        # one with the lowest priority is lowered first (to its lowest
        # current, then paused). Chargers with their automation off take no
        # part. The home battery has already given up its grid charging
        # (credited in the fuse limit) and the heat pumps are not touched.
        self.charger_order = rank_chargers(
            [d.priority_need() for d in chargers], now
        )
        by_slug = {d.slug: d for d in chargers}
        room = None
        if self.fuse_limit is not None and self.fuse_limit.valid:
            room = self.fuse_limit.limit_a
        phase = self.fuse_limit.bottleneck_phase if self.fuse_limit is not None else None
        times = self.phase_watch.reported_at
        reported_at = times[phase - 1] if phase and phase <= len(times) else None
        used = 0.0
        for ranked in self.charger_order:
            device = by_slug[ranked.slug]
            device.set_rank(ranked)
            if ranked.rank is None:
                device.exclude_from_fuse()
            else:
                limit = self.fuse_limit
                offered = offered_room(room, used)
                if offered is not None:
                    limit = replace(limit, limit_a=offered)
                used += device.apply_fuse(
                    limit, mono, adjust=mode == FUSE_MODE_ADJUST,
                    lower_now=lower_now, reported_at=reported_at,
                ) or 0
                device.fuse_offered_a = offered
                want = device.ev_plan.want_a if device.ev_plan is not None else 0
                device.fuse_gave_way = gave_way(room, offered, device.fuse_would_a, want)
            plan = device.ev_plan
            if plan is not None:
                self._log_change(
                    f"ev_{device.slug}",
                    (plan.state, plan.reason, plan.allowed_a, len(plan.planned), ranked.rank),
                    "EV %s: %s (%s), want %s A, allowed %s A, fuse %s, priority %s (%s), %s h planned, need %s kWh",
                    device.slug, plan.state, plan.reason, plan.want_a, plan.allowed_a,
                    device.fuse_state, ranked.rank, ranked.why,
                    len(plan.planned) * plan.step_min / 60, plan.needed_kwh,
                )
            if device.controls and not device.busy and not self._stopping:
                steps = device.control_steps(mono) or self._restore_after_shutdown(device, mono)
                if steps:
                    device.busy = True
                    self.hass.async_create_task(self._async_run_steps(device, steps))
                self._button_failed_notice(device)
        self._recheck_fuse()

    def _button_failed_notice(self, device: Device) -> None:
        """A start / stop button the charger did not answer after the
        presses (v0.63.0): one notice."""
        memory = device.memory
        if not memory.failed or memory.failed_told:
            return
        memory.failed_told = True
        if not memory.commanded_on and not device.charging:
            # A pausing or full car's session some chargers do not end
            # (v0.123.0): nothing draws, and it is stopped again if it does.
            _LOGGER.info("EV %s: the stop was not answered, nothing draws", device.slug)
            return
        state = device.charger_state()
        button = state.start_button if memory.commanded_on else state.stop_button
        _LOGGER.warning(
            "EV %s: %s pressed %d times without an answer from the charger; "
            "not pressed again until its status changes",
            device.slug, button, memory.presses,
        )
        self._deliver(
            [self.notifier.charger_failed(
                device.name, bool(memory.commanded_on), memory.presses,
            )],
            dt_util.now(),
        )

    async def _async_run_steps(self, device: Device, steps: list[tuple]) -> None:
        """Carry out Control's steps for one charger, one round at a time."""
        try:
            for step in steps:
                if step[0] == "sleep":
                    await asyncio.sleep(step[1])
                    continue
                _, domain, service, data = step
                _LOGGER.info("EV %s control: %s.%s %s", device.slug, domain, service, data)
                try:
                    await self.hass.services.async_call(domain, service, data, blocking=True)
                except Exception as err:  # noqa: BLE001 - log and go on
                    state = device.charger_state()
                    entity = data.get("entity_id")
                    pressed = service == "press" and state.uses_buttons
                    start = entity == state.start_button
                    if pressed and rejection_state(start, str(err)) is not None:
                        # v0.63.0: the charger is already there (EV Smart
                        # Charger): not an error, and not pressed again.
                        press_rejected(device.memory)
                        _LOGGER.info(
                            "EV %s: %s rejected, the charger is already %s: %s",
                            device.slug, entity, "charging" if start else "stopped", err,
                        )
                        continue
                    if pressed and press_pending(str(err)):
                        # v0.84.0: sent, but the charger has not answered
                        # yet (OCPP "Command ... is still pending"). It may
                        # still take: the press counts and the readings
                        # (or BUTTON_CONFIRM_S) decide; no rejection.
                        _LOGGER.info(
                            "EV %s: %s sent, no answer from the charger yet; waiting for its readings: %s",
                            device.slug, entity, err,
                        )
                        continue
                    _LOGGER.warning("EV %s: %s.%s failed: %s", device.slug, domain, service, err)
        finally:
            device.busy = False

    def _sun_info(self, now: datetime, device: Device) -> SunInfo:
        """Sunset before the deadline and the next sunny day (v0.17.0)."""
        plan = device.ev_plan
        deadline = plan.deadline if plan is not None else None
        try:
            from homeassistant.helpers.sun import get_astral_event_date
        except ImportError:  # pragma: no cover
            return SunInfo()

        def event(name: str, day) -> datetime | None:
            value = get_astral_event_date(self.hass, name, day)
            return dt_util.as_local(value) if value is not None else None

        info = SunInfo()
        try:
            local = dt_util.as_local(now)
            if deadline is not None:
                sset = event("sunset", deadline.date())
                if sset is None or sset >= deadline:
                    sset = event("sunset", deadline.date() - timedelta(days=1))
                info.sunset_before_deadline = sset
            today = local.date()
            rise_today = event("sunrise", today)
            if rise_today is not None and local < rise_today:
                day, which = today, 0
            else:
                day, which = today + timedelta(days=1), 1
            info.sunrise = event("sunrise", day)
            info.sunset_eve = event("sunset", day - timedelta(days=1))
            info.forecast_kwh = self._forecast_kwh(which)
        except Exception:  # noqa: BLE001 - no sun: no reserve, no sunset rule
            _LOGGER.debug("No sunrise / sunset: no solar reserve or sunset rule", exc_info=True)
            return SunInfo()
        return info

    def _forecast_kwh(self, which: int) -> float | None:
        """The solar forecast today (0) or tomorrow (1), kWh, summed."""
        from .const import SOLAR_FORECAST_KEYS, entity_list
        key = SOLAR_FORECAST_KEYS[which] if which < len(SOLAR_FORECAST_KEYS) else None
        if key is None:
            return None
        total, seen = 0.0, False
        for entity_id in entity_list(self.config.get(key)):
            state = self.hass.states.get(entity_id)
            value = _number(state.state) if state is not None else None
            if value is None:
                continue
            value = energy_to_kwh(value, state.attributes.get("unit_of_measurement"))
            if value is None:
                continue
            total, seen = total + value, True
        return round(total, 2) if seen else None

    @staticmethod
    def ev_by_quarter(device: Device) -> bool:
        """The charger's plan is per quarter hour now (v0.128.0)."""
        return device.ev_plan is not None and device.ev_plan.quarters

    def ev_price_now(self, device: Device) -> float | None:
        """The buy price now for what a charger takes: the quarter's when
        its plan is per quarter, else the hour's."""
        quarter = self.price_snapshot.quarter_current if self.ev_by_quarter(device) else None
        return self.price_snapshot.current if quarter is None else quarter

    def _ev_charging(self, now: datetime) -> tuple[dict[datetime, float], float | None]:
        """Planned EV charging of every charger with PowerPilot's own charge
        plan (Shadow / Control), and what those chargers draw now (W, None
        when none of them has a power)."""
        planned: dict[datetime, float] = {}
        power: float | None = None
        for device in self.devices:
            if device.ev_plan is None or device.ev_plan.state is None:
                continue
            snap = device.snapshot
            planned = add_charging(planned, device.ev_plan.kwh_for_battery(dt_util.as_local(now)))
            if snap is not None and snap.power_w is not None:
                power = (power or 0.0) + snap.power_w
        return planned, power
