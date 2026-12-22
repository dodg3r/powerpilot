"""The hub's heat pump Eco and on / off control (v0.35.0 / v0.39.0), a
mixin of ``PowerPilotHub``. Moved out of ``hub.py`` in v0.61.0, unchanged.
Control acts only for a heat pump in the mode Control."""

from __future__ import annotations

from datetime import datetime
import logging
import time

from homeassistant.util import dt as dt_util

from .const import (
    DEVICE_MODE_CONTROL,
    DEVICE_MODE_SHADOW,
    CONF_HP_ECO_CONTROL,
    CONF_HP_POWER_CONTROL,
)
from .heat_pump_power import (
    controls_eco,
    controls_onoff,
    off_hours,
    entity_is_off,
    wants_off,
)
from .heat_pump_eco import (
    REASON_READ_MODE as ECO_REASON_READ_MODE,
    RETRIES,
    EcoHour,
    EcoPlan,
    cold_eco_hours,
    entity_is_eco,
    plan_eco,
)
from .weather import day_means, temps_ahead
from .device import Device

_LOGGER = logging.getLogger(__name__)

# v0.41.1: heat pump Control compares and corrects only after this long
# from setup, so synced entities and restored settings are back first.
CONTROL_STARTUP_GRACE_SECONDS = 30.0


class HeatPumpControlMixin:
    """Eco hours and, in Control, the Eco and on / off entities."""

    def _heat_pumps_without_entity(self) -> list[tuple[str, str]]:
        """Heat pumps in Control that lack the entity their control type
        switches, as (health code, slug) (v0.115.0)."""
        out = []
        for device in self.heat_pumps:
            settings = device.settings
            if settings is None or settings.mode != DEVICE_MODE_CONTROL:
                continue
            if controls_onoff(settings.control_type) and not device.config.get(CONF_HP_POWER_CONTROL):
                out.append(("no_power_entity", device.slug))
            if (
                settings.eco_expensive
                and controls_eco(settings.control_type)
                and not device.config.get(CONF_HP_ECO_CONTROL)
            ):
                out.append(("no_eco_entity", device.slug))
        return out

    # ---------- Heat pump Eco (v0.35.0) ----------

    def _update_eco(self, current_hour: datetime, prices: dict) -> None:
        """Each heat pump's Eco hours (the most expensive hours of each day,
        v0.41.0) and, in Control, switching its Eco entity."""
        pumps = self.heat_pumps
        if not pumps:
            return
        # Today's past hours too, so the day's picks stay put (v0.41.0).
        today = dt_util.as_local(current_hour).date()
        hours = []
        for s, p in sorted(prices.items()):
            day = dt_util.as_local(s).date()
            if day >= today:
                hours.append(EcoHour(s, p, day))
        mono = time.monotonic()
        # The day's mean outdoor temperature (v0.85.0), for "fewer Eco hours
        # when it is cold"; the hours left of today and tomorrow's hours.
        ahead = sorted(s for s in prices if s >= current_hour)
        means = day_means(
            temps_ahead(ahead, self._temp_forecast, self.outdoor_temp()),
            lambda s: dt_util.as_local(s).date(),
        ) if ahead else {}
        self.day_mean_temps = means
        for device in pumps:
            settings = device.settings
            if settings is None:
                continue
            counts = None
            if settings.eco_cold_limit:
                counts = {
                    day: cold_eco_hours(settings.eco_max_hours, mean, settings.eco_min_outdoor_c)
                    for day, mean in means.items()
                }
            device.eco_day_counts = counts or {}
            if settings.mode in (DEVICE_MODE_SHADOW, DEVICE_MODE_CONTROL):
                # v0.39.0: no Eco hours when the control type is on / off only;
                # v0.66.0: with Both, none in the hours the heat pump is off.
                device.eco_plan = plan_eco(
                    hours, current_hour,
                    settings.eco_expensive and controls_eco(settings.control_type),
                    settings.eco_max_hours,
                    off_hours(settings.control_type, device.plan.hours if device.plan else []),
                    counts,
                )
            else:
                device.eco_plan = EcoPlan(frozenset(), ECO_REASON_READ_MODE)
            eco = device.eco_plan
            if device.plan is not None:
                starts = {s.isoformat() for s in eco.hours}
                for row in device.plan.hours:
                    row["eco"] = row.get("start") in starts
            self._log_change(
                f"eco_{device.slug}", (eco.now, eco.reason, len(eco.hours)),
                "Heat pump %s Eco: now %s (%s), %d hour(s) ahead",
                device.slug, eco.now, eco.reason, len(eco.hours),
            )
            self._control_eco(device, mono)
            self._control_power(device, current_hour, prices, mono)

    def _control_eco(self, device: Device, mono: float) -> None:
        entity_id = device.config.get(CONF_HP_ECO_CONTROL)
        if not entity_id or device.eco_busy:
            return
        settings = device.settings
        domain = entity_id.split(".", 1)[0]
        state = self.hass.states.get(entity_id)
        attrs = state.attributes if state is not None else {}
        if domain == "climate":
            current = attrs.get("preset_mode")
            options = attrs.get("preset_modes") or []
        else:
            current = state.state if state is not None else None
            options = attrs.get("options") or []
        is_eco = entity_is_eco(domain, state.state if state else None, current) if state else None
        active = bool(
            settings.mode == DEVICE_MODE_CONTROL
            and settings.eco_expensive
            and controls_eco(settings.control_type)
            and state is not None
        )
        want = bool(device.eco_plan and device.eco_plan.now)
        # v0.41.1: the entity's real Eco state, shown when it differs.
        device.eco_actual = is_eco
        if self._in_startup_grace(mono):
            # Let the entities and PowerPilot's own settings come back first.
            return
        control = device.eco_control
        claimed = control.claimed
        command = control.step(active, want, domain, is_eco, current, list(options), mono)
        name = attrs.get("friendly_name") or entity_id
        if control.failed:
            # The entity did not follow Eco after the retries (v0.37.0).
            _LOGGER.warning("Heat pump %s: %s did not go to Eco", device.slug, entity_id)
            self._deliver([self.notifier.eco_failed(device.name, name, control.tries)], dt_util.now())
        if control.release_failed:
            _LOGGER.warning("Heat pump %s: %s did not leave Eco", device.slug, entity_id)
            self._deliver([self.notifier.eco_back_failed(device.name, name, RETRIES + 1)], dt_util.now())
        if control.claimed != claimed:
            self.schedule_history_save()
        if command is None:
            return
        service_domain, service, data = command
        device.eco_busy = True
        self.hass.async_create_task(
            self._async_eco_call(device, service_domain, service, {**data, "entity_id": entity_id})
        )
        self.schedule_history_save()

    async def _async_eco_call(self, device: Device, domain: str, service: str, data: dict) -> None:
        _LOGGER.info("Heat pump %s Eco control: %s.%s %s", device.slug, domain, service, data)
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception as err:  # noqa: BLE001 - log and go on
            _LOGGER.warning("Heat pump %s: %s.%s failed: %s", device.slug, domain, service, err)
        finally:
            device.eco_busy = False

    def _control_power(
        self, device: Device, current_hour: datetime, prices: dict, mono: float
    ) -> None:
        """On / off by the schedule (v0.39.0): in Control with the control
        type onoff / both, the heat pump is turned off outside its run hours
        and on again when a run hour comes (only when PowerPilot turned it
        off)."""
        settings = device.settings
        plan = device.plan
        device.power_want_off = bool(
            settings is not None
            and controls_onoff(settings.control_type)
            and wants_off(plan.state if plan else None, prices.get(current_hour) is not None)
        )
        entity_id = device.config.get(CONF_HP_POWER_CONTROL)
        if not entity_id or device.power_busy:
            return
        domain = entity_id.split(".", 1)[0]
        state = self.hass.states.get(entity_id)
        attrs = state.attributes if state is not None else {}
        current = state.state if state is not None else None
        options = (attrs.get("hvac_modes") or []) if domain == "climate" else []
        is_off = entity_is_off(domain, current) if state is not None else None
        active = bool(
            settings is not None
            and settings.mode == DEVICE_MODE_CONTROL
            and controls_onoff(settings.control_type)
            and state is not None
        )
        if self._in_startup_grace(mono):
            return
        control = device.power_control
        claimed = control.claimed
        command = control.step(
            active, device.power_want_off, domain, is_off, current, list(options), mono
        )
        name = attrs.get("friendly_name") or entity_id
        if control.failed:
            _LOGGER.warning("Heat pump %s: %s did not turn off", device.slug, entity_id)
            self._deliver([self.notifier.power_failed(device.name, name, control.tries)], dt_util.now())
        if control.release_failed:
            _LOGGER.warning("Heat pump %s: %s did not turn on again", device.slug, entity_id)
            self._deliver([self.notifier.power_back_failed(device.name, name, RETRIES + 1)], dt_util.now())
        if control.claimed != claimed:
            self.schedule_history_save()
        if command is None:
            return
        service_domain, service, data = command
        device.power_busy = True
        self.hass.async_create_task(
            self._async_power_call(device, service_domain, service, {**data, "entity_id": entity_id})
        )
        self.schedule_history_save()

    async def _async_power_call(self, device: Device, domain: str, service: str, data: dict) -> None:
        _LOGGER.info("Heat pump %s on / off control: %s.%s %s", device.slug, domain, service, data)
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception as err:  # noqa: BLE001 - log and go on
            _LOGGER.warning("Heat pump %s: %s.%s failed: %s", device.slug, domain, service, err)
        finally:
            device.power_busy = False

    def _in_startup_grace(self, mono: float) -> bool:
        """The first seconds after setup (v0.41.1): heat pump Control waits
        for the entities (also ones synced from another Home Assistant) and
        PowerPilot's restored settings before it compares and corrects."""
        if self._started_mono is None:
            self._started_mono = mono
        return mono - self._started_mono < CONTROL_STARTUP_GRACE_SECONDS

    def schedule_history_save(self) -> None:
        """Keep the history soon (Eco set by Control must survive a restart)."""
        self._store.async_delay_save(self._history_data, 1)
