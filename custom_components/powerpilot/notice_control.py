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
    DOMAIN,
)
from .notices import BatteryView, ChargerView, HouseView
from .planner import quarter_windows
from .values import state_number as _number


_LOGGER = logging.getLogger(__name__)
# The name notices carry in Home Assistant's logbook (the hub has no
# ``name``).
LOGBOOK_NAME = "PowerPilot"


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
                reached=deadline is not None and device.latch.deadline == deadline,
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
            for service in services:
                self.hass.async_create_task(self._async_notify(service, notice.title, notice.message))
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

    async def _async_notify(self, service: str, title: str, message: str) -> None:
        if not self.hass.services.has_service("notify", service):
            # Shown on the health card too (``health.py``).
            _LOGGER.warning("Notify service notify.%s is missing", service)
            return
        what = f"Sending to notify.{service} failed"
        try:
            await self.hass.services.async_call(
                "notify", service, {"title": title, "message": message}, blocking=False
            )
        except Exception as err:  # noqa: BLE001 - a failing phone must not stop the hub
            self._problem(f"notify:{service}", what, err)
        else:
            self._solved(f"notify:{service}", what)
