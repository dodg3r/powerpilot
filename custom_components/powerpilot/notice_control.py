"""The hub's notices to the mobile app, a mixin of ``PowerPilotHub``.

``notices.Notifier`` decides what to say from a ``HouseView`` and a
``BatteryView`` built here; the notices go to the picked
``notify.mobile_app_*`` services (each kind behind
``switch.powerpilot_notify_<event>``), to the logbook and to
``RecentNotices``. A failing phone never stops the hub.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import time

from homeassistant.util import dt as dt_util

from .const import (
    CONF_NOTIFY_SERVICES,
    CONF_CHARGER_STATUS,
    DEVICE_MODE_CONTROL,
    DOMAIN,
)
from .live_activity import (
    LIVE_ONLY_HOME,
    LIVE_SETTINGS,
    BatteryLive,
    ChargerLive,
    EcoLive,
    LivePhone,
    Push,
    cards as live_cards,
    payload as live_payload,
    tracker_of,
)
from .notices import BatteryView, ChargerView, HouseView
from .planner import quarter_windows
from .quiet import holds_start, silent_data
from .values import state_number as _number


_LOGGER = logging.getLogger(__name__)
# The name notices carry in Home Assistant's logbook (the hub has no
# ``name``).
LOGBOOK_NAME = "PowerPilot"
# The health is looked at for a notice at most this often (v0.118.0).
HEALTH_CHECK_SECONDS = 60.0


class NoticeMixin:
    """Notices to the mobile app for ``PowerPilotHub``."""

    # ---------- Notifications to the mobile app (v0.22.0) ----------

    @property
    def notify_services(self) -> list[str]:
        services = self.config.get(CONF_NOTIFY_SERVICES) or []
        if isinstance(services, str):
            services = [services]
        return [str(s).removeprefix("notify.") for s in services if s]

    def set_notify(self, event: str, on: bool) -> None:
        if event in self.notify_enabled:
            self.notify_enabled[event] = bool(on)

    def _house_view(self, now: datetime) -> HouseView:
        chargers = []
        for device in self.ev_chargers:
            plan = device.ev_plan
            deadline = plan.deadline if plan else None
            today_state = self.hass.states.get(f"sensor.{DOMAIN}_{device.slug}_charged_today")
            chargers.append(ChargerView(
                slug=device.slug,
                name=device.name,
                charging=device.charging,
                power_w=device.charger_power_w,
                charged_today_kwh=_number(today_state.state) if today_state else None,
                car=device.car.name if device.car else None,
                target=plan.target_soc if plan else None,
                deadline=dt_util.as_local(deadline) if deadline else None,
                reached=deadline is not None and (
                    device.latch.deadline == deadline or device.full_watch.full
                ),
                finished=device.full_watch.full and device.latch.deadline != deadline,
                needed_kwh=plan.needed_kwh if plan else None,
                planned_kwh=sum(plan.kwh_by_hour().values()) if plan and plan.planned else (0.0 if plan else None),
                connected=device.connected,
                has_status=bool(device.config.get(CONF_CHARGER_STATUS)),
            ))
        tomorrow = (now + timedelta(days=1)).date()
        limit = self.fuse_limit
        trip = self.fuse_trip()
        return HouseView(
            now=now,
            mono=time.monotonic(),
            chargers=chargers,
            hard_trip=bool(limit and limit.valid and limit.hard_trip),
            hard_limit_a=self.hard_limit_a if limit else None,
            trip_phase=trip.get("phase"),
            trip_current_a=trip.get("current_a"),
            trip_stopped=bool(trip.get("stopped")),
            trip_charging=bool(trip.get("charging")),
            has_price_sensor=bool(self.price_entity),
            tomorrow_prices=any(dt_util.as_local(s).date() == tomorrow for s in self._raw_prices),
            battery=self._battery_view(now),
        )

    def _battery_view(self, now: datetime | None = None) -> BatteryView | None:
        """The home battery for the notifications (v0.26.0)."""
        if self.battery is None:
            return None
        house = self.house_snapshot
        view = BatteryView(
            power_w=house.battery_w if house else None,
            soc=house.battery_soc if house else None,
        )
        snap = self.planner.snapshot if self.planner is not None else None
        if snap is None or not snap.action or not snap.hours:
            return view
        first = snap.hours[0]
        # v0.67.0: the notices follow the hour's decision; an hour planned on
        # quarter prices names the quarters it moves in, and resting in the
        # others is not "not following the plan".
        view.action = first.get("action") or snap.action
        view.reason = first.get("reason") or snap.reason
        view.quarter_action = snap.action
        view.price = _number(first.get("price"))
        try:
            start = dt_util.as_local(datetime.fromisoformat(first.get("start")))
        except (TypeError, ValueError):
            start = None
        if start is not None:
            now = now or dt_util.now()
            view.windows = quarter_windows(
                start, first.get("quarter_kwh"),
                int(max(0.0, (now - start).total_seconds()) // 900),
            )
        for hour in snap.hours[1:]:
            if hour.get("action") != view.action:
                try:
                    view.next_at = dt_util.as_local(datetime.fromisoformat(hour.get("start")))
                except (TypeError, ValueError):
                    break
                view.next_action = hour.get("action")
                break
        return view

    def _send_notices(self, now: datetime) -> None:
        self._deliver(self.notifier.check(self._house_view(now)), now)
        with self._guard("month_notice", "Monthly report notice failed"):
            self._send_month_notice(now)

    def _deliver(self, notices: list, now: datetime) -> None:
        services = self.notify_services
        added = False
        local = dt_util.as_local(now)
        for notice in notices:
            # The switch per kind only turns off the phones (v0.43.0): every
            # notice is kept for the page and the logbook.
            phone = self.notify_enabled.get(notice.event, False)
            self.recent_notices.add(
                dt_util.as_local(now), notice, phone and bool(services), phone_off=not phone
            )
            added = True
            self._log_notice(notice)
            _LOGGER.info("Notice %s: %s", notice.event, notice.title)
            if not phone:
                continue
            data = silent_data(self.notifier.lang) if self.quiet.silences(notice.event, local) else None
            for service in services:
                self.hass.async_create_task(
                    self._async_notify(service, notice.title, notice.message, data)
                )
        if added:
            self._store.async_delay_save(self._history_data, 1)

    def _log_notice(self, notice) -> None:
        """Write the notice to Home Assistant's logbook, when it runs."""
        if not self.hass.services.has_service("logbook", "log"):
            return
        self.hass.async_create_task(self._async_logbook(f"{notice.title} – {notice.message}"))

    async def _async_logbook(self, message: str) -> None:
        try:
            await self.hass.services.async_call(
                "logbook", "log", {"name": LOGBOOK_NAME, "message": message, "domain": DOMAIN},
                blocking=False,
            )
        except Exception as err:  # noqa: BLE001 - the logbook must not stop the hub
            self._problem("logbook", "Writing to the logbook failed", err)
        else:
            self._solved("logbook", "Writing to the logbook failed")

    def _send_health_notice(self, now: datetime) -> None:
        """Tell the phones when the health turns red (v0.118.0)."""
        mono = time.monotonic()
        if self._health_checked is not None and mono - self._health_checked < HEALTH_CHECK_SECONDS:
            return
        self._health_checked = mono
        uptime = (now - self.started_at).total_seconds() / 60
        new = self.health_watch.step(self.health(), mono, uptime)
        if new:
            names = {d.slug: d.name for d in self.devices}
            for finding in new:
                state = self.hass.states.get(finding.get("entity") or "")
                if state is not None:
                    names[state.entity_id] = state.name
            self._deliver([self.notifier.health(new, names)], now)

    def set_quiet(self, key: str, value) -> None:
        """One of the Quiet nights settings (``quiet.py``) changed."""
        self.quiet.set(key, value)

    async def _async_notify(
        self, service: str, title: str, message: str, data: dict | None = None
    ) -> None:
        if not self.hass.services.has_service("notify", service):
            # Shown on the health card too (``health.py``).
            _LOGGER.warning("Notify service notify.%s is missing", service)
            return
        what = f"Sending to notify.{service} failed"
        try:
            await self.hass.services.async_call(
                "notify", service,
                {"title": title, "message": message, **({"data": data} if data else {})},
                blocking=False,
            )
        except Exception as err:  # noqa: BLE001 - a failing phone must not stop the hub
            self._problem(f"notify:{service}", what, err)
        else:
            self._solved(f"notify:{service}", what)

    # ---------- Live activities on the lock screen (v0.101.0) ----------

    def set_live(self, key: str, on: bool) -> None:
        if key in LIVE_SETTINGS:
            self.live_settings[key] = bool(on)

    def _live_input(self, now: datetime, current_hour: datetime, prices: dict):
        local = dt_util.as_local
        price_now = prices.get(current_hour)
        chargers = []
        for device in self.ev_chargers:
            plan = device.ev_plan
            chargers.append(ChargerLive(
                slug=device.slug,
                name=device.name,
                charging=device.charging,
                connected=device.connected,
                car=device.car.name if device.car else None,
                power_w=device.charger_power_w,
                soc=device.car_soc,
                target=plan.target_soc if plan else None,
                deadline=local(plan.deadline) if plan and plan.deadline else None,
                planned=[local(s) for s in plan.planned] if plan else [],
                price=self.ev_price_now(device) if self.ev_by_quarter(device) else price_now,
                step_min=plan.step_min if plan else 60,
            ))
        battery = None
        if self.battery is not None:
            house = self.house_snapshot
            action, until = None, None
            snap = self.planner.snapshot if self.planner is not None else None
            if snap is not None and snap.hours:
                action = snap.hours[0].get("action")
                for hour in snap.hours[1:]:
                    if hour.get("action") != action:
                        try:
                            until = local(datetime.fromisoformat(hour.get("start")))
                        except (TypeError, ValueError):
                            until = None
                        break
            battery = BatteryLive(
                battery_w=house.battery_w if house else None,
                grid_w=house.grid_w if house else None,
                solar_w=house.solar_w if house else None,
                house_w=house.house_w if house else None,
                soc=house.battery_soc if house else None,
                plan_action=action,
                plan_until=until,
                buy_price=price_now,
                sell_price=self.export_price,
            )
        pumps = []
        for device in self.heat_pumps:
            settings = device.settings
            eco = device.eco_plan
            pumps.append(EcoLive(
                slug=device.slug,
                name=device.name,
                on=bool(
                    settings is not None and settings.mode == DEVICE_MODE_CONTROL
                    and device.eco_control.owned and eco is not None and eco.now
                ),
                hours=[local(s) for s in eco.hours] if eco else [],
                now=local(now),
                price=price_now,
            ))
        return chargers, battery, pumps

    def _phone_home(self, service: str) -> bool | None:
        state = self.hass.states.get(tracker_of(service))
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        return state.state == "home"

    def _send_live(self, now: datetime, current_hour: datetime, prices: dict) -> None:
        services = self.notify_services
        if not services:
            return
        chargers, battery, pumps = self._live_input(now, current_hour, prices)
        lang = self.notifier.lang
        mono = time.monotonic()
        only_home = self.live_settings.get(LIVE_ONLY_HOME, True)
        # At night (v0.118.0): no new card where its start always sounds.
        quiet = self.quiet.now(dt_util.as_local(now))
        apps = [
            dict(e.data) for e in self.hass.config_entries.async_entries("mobile_app")
        ] if quiet else []
        silent = silent_data(lang) if quiet else None
        for service in services:
            phone = self.live_phones.setdefault(service, LivePhone())
            wanted = live_cards(
                dt_util.as_local(now), chargers, battery, pumps,
                self.live_settings, lang, phone.showing(),
            )
            hold = quiet and holds_start(service, apps)
            for push in phone.step(wanted, mono, self._phone_home(service), only_home, hold):
                _LOGGER.debug("Live activity %s %s on notify.%s", push.action, push.tag, service)
                self.hass.async_create_task(self._async_live(service, push, silent))

    async def async_clear_live(self) -> None:
        """End every card PowerPilot shows (on unload)."""
        mono = time.monotonic()
        for service, phone in self.live_phones.items():
            for push in phone.clear_all(mono):
                await self._async_live(service, push)

    async def _async_live(self, service: str, push: Push, silent: dict | None = None) -> None:
        if not self.hass.services.has_service("notify", service):
            return
        what = f"Live activity on notify.{service} failed"
        try:
            await self.hass.services.async_call(
                "notify", service, live_payload(push, silent), blocking=False
            )
        except Exception as err:  # noqa: BLE001 - a failing phone must not stop the hub
            self._problem(f"live:{service}", what, err)
        else:
            self._solved(f"live:{service}", what)
