"""A whole made-up house run for a day and a half: prices, solar, a home
battery, a heat pump, an EV charger and a car, all on, with the clock moved
five minutes at a time.

It checks that every part works beside the others, and it is where the
browser tests (``browser_tests/``) get their houses from: with
``POWERPILOT_HOUSE_DIR`` set, every entity and the answers to the page's
questions are written there, so the page is always tested against what the
integration really publishes. A small house (prices and a heat pump, nothing
else) is there too: nothing may need solar or a battery.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
import math
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from freezegun import freeze_time
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from homeassistant.helpers.json import JSONEncoder

from custom_components.powerpilot.const import DOMAIN
from custom_components.powerpilot.hub import PowerPilotHub

TZ = ZoneInfo("Europe/Stockholm")
# A Tuesday in spring: sun, a need for heat and no change of the clocks.
START = datetime(2026, 3, 16, 0, 0, tzinfo=TZ)
END = datetime(2026, 3, 17, 14, 20, tzinfo=TZ)
# Longer steps would not all be counted (a gap in the readings).
STEP = timedelta(minutes=5)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
SPOT = (0.42, 0.38, 0.35, 0.33, 0.36, 0.45, 0.75, 1.12, 1.35, 1.05, 0.82, 0.68,
        0.60, 0.55, 0.62, 0.80, 1.18, 1.65, 1.92, 1.55, 1.12, 0.85, 0.62, 0.48)

CONFIG = {
    "name": "PowerPilot",
    "price_sensor": "sensor.spot",
    "price_vat": 25, "buy_markup": 0.1, "buy_grid_fee": 0.3, "buy_energy_tax": 0.45,
    "sell_grid_benefit_high": 0.06, "sell_grid_benefit_low": 0.05,
    "grid_power": "sensor.grid",
    "grid_import_energy": "sensor.grid_import",
    "grid_export_energy": "sensor.grid_export",
    "outdoor_temp": "sensor.outdoor",
    "notify_services": ["mobile_app_phone"],
    "main_fuse": 25, "fuse_mode": "adjust",
    "phase_current_l1": "sensor.l1", "phase_current_l2": "sensor.l2",
    "phase_current_l3": "sensor.l3", "phase_power_l1": "sensor.l1_power",
    "devices": [
        {"name": "Heat pump", "type": "heat_pump", "slug": "pump",
         "heat_pump_running": "switch.pump", "heat_pump_eco": "input_boolean.pump_eco",
         "heat_pump_indoor_temp": "sensor.indoor", "heat_pump_power": "sensor.pump_power",
         "heat_pump_energy": "sensor.pump_energy",
         "heat_pump_eco_control": "input_boolean.pump_eco",
         "heat_pump_power_control": "switch.pump"},
        {"name": "Charger", "type": "ev_charger", "slug": "charger",
         "device_power": "sensor.charger_power", "device_energy": "sensor.charger_energy",
         "charger_status": "sensor.charger_state",
         "charger_current": "input_number.charger_current",
         "charger_switch": "input_boolean.charger", "charger_phases": 3,
         "charger_min_a": 6, "charger_max_a": 16},
        {"name": "Car", "type": "car", "slug": "car", "car_soc": "sensor.car_level",
         "car_connection": "sensor.car_cable", "car_battery_kwh": 77},
        {"name": "Battery", "type": "battery", "slug": "battery",
         "battery_power": "sensor.battery_power", "battery_soc": "sensor.battery_level",
         "battery_charge_energy": "sensor.battery_in",
         "battery_discharge_energy": "sensor.battery_out",
         "battery_capacity_kwh": 10, "battery_max_charge_kw": 5,
         "battery_max_discharge_kw": 5},
        {"name": "Solar", "type": "solar", "slug": "solar", "solar_power": "sensor.solar_power",
         "device_energy": "sensor.solar_energy",
         "solar_forecast_today": ["sensor.solar_today"],
         "solar_forecast_tomorrow": ["sensor.solar_tomorrow"]},
    ],
}


class House:
    """The devices themselves: what they draw, and their meters."""

    def __init__(self, hass) -> None:
        self.hass = hass
        self.kwh = dict.fromkeys(
            ("grid_import", "grid_export", "pump_energy", "charger_energy",
             "battery_in", "battery_out", "solar_energy"), 1000.0)
        self.battery = 45.0
        self.car = 38.0
        self.eco = self.charging = False
        self.pump = True
        self.amps = 6.0
        self.battery_w = 0.0

    def _set(self, entity_id, value, unit=None, **attributes):
        if unit:
            attributes["unit_of_measurement"] = unit
        self.hass.states.async_set(entity_id, str(value), attributes)

    def prices(self, now) -> None:
        def day(offset, scale):
            first = now.replace(hour=0, minute=0) + timedelta(days=offset)
            return [
                {"start": (first + timedelta(minutes=15 * q)).isoformat(),
                 "value": round(scale * SPOT[q // 4] * (1 + 0.04 * (q % 4 - 1.5)), 4)}
                for q in range(96)
            ]

        hour = SPOT[now.hour]
        self._set("sensor.spot", hour, "SEK/kWh", raw_today=day(0, 1.0),
                  raw_tomorrow=day(1, 0.9) if now.hour >= 13 else [])

    def step(self, now, hours, plan) -> None:
        """What was drawn for ``hours``, then the readings now."""
        hour = now.hour + now.minute / 60
        solar_w = round(max(0.0, 4200 * math.sin(math.pi * (hour - 6.5) / 11.5)))
        pump_w = (900 if self.eco else 1600) if self.pump else 0
        # The car comes home at 17 and leaves at 7.
        home = hour >= 17 or hour < 7
        charger_w = self.amps * 230 * 3 if home and self.charging and self.car < 100 else 0
        self.battery_w = 0.0
        if plan == "charge" and self.battery < 94:
            self.battery_w = 4000.0
        elif plan in ("discharge", "sell") and self.battery > 15:
            self.battery_w = -2500.0
        house_w = 700 + 500 * (17 <= hour < 22) + pump_w + charger_w
        grid_w = house_w + self.battery_w - solar_w
        for name, watts in (
            ("grid_import", grid_w), ("grid_export", -grid_w), ("pump_energy", pump_w),
            ("charger_energy", charger_w), ("battery_in", self.battery_w),
            ("battery_out", -self.battery_w), ("solar_energy", solar_w),
        ):
            self.kwh[name] += max(0.0, watts) / 1000 * hours
            self._set(f"sensor.{name}", round(self.kwh[name], 3), "kWh")
        self.battery += self.battery_w / 1000 * hours / 10 * 100
        self.car += charger_w / 1000 * hours / 77 * 100
        if not home and hour >= 16.5:
            self.car = 38.0
        self._set("sensor.solar_power", solar_w, "W")
        self._set("sensor.pump_power", pump_w, "W")
        self._set("sensor.charger_power", round(charger_w), "W")
        self._set("sensor.battery_power", self.battery_w, "W")
        self._set("sensor.battery_level", round(self.battery, 1), "%")
        self._set("sensor.car_level", round(self.car), "%")
        self._set("sensor.car_cable", "connected" if home else "disconnected")
        self._set("sensor.charger_state",
                  "charging" if charger_w else "connected" if home else "available")
        self._set("sensor.outdoor", round(2 + 5 * math.sin(math.pi * (hour - 8) / 12), 1), "°C")
        self._set("sensor.indoor", 21.2, "°C")
        for phase, extra in (("l1", 1.5), ("l2", 0.0), ("l3", 0.6)):
            self._set(f"sensor.{phase}",
                      round(abs(grid_w) / 690 + extra + now.minute / 100, 2), "A")
        self._set("sensor.l1_power", round(abs(grid_w) / 3 + 345 + now.minute * 2.3), "W")
        self._set("sensor.solar_today", 28.4, "kWh")
        self._set("sensor.solar_tomorrow", 19.7, "kWh")
        self.switches()
        self._set("sensor.grid", round(grid_w), "W")

    def switches(self) -> None:
        self._set("switch.pump", "on" if self.pump else "off")
        self._set("input_boolean.pump_eco", "on" if self.eco else "off")
        self._set("input_boolean.charger", "on" if self.charging else "off")
        self._set("input_number.charger_current", self.amps, "A", min=6, max=16, step=1)

    def obey(self, calls) -> None:
        """Do what PowerPilot asked of the devices."""
        for call in calls:
            entity_id = call.data["entity_id"]
            entity_id = entity_id[0] if isinstance(entity_id, list) else entity_id
            on = call.service == "turn_on"
            if entity_id == "input_number.charger_current":
                self.amps = float(call.data["value"])
            elif entity_id == "input_boolean.charger":
                self.charging = on
            elif entity_id == "input_boolean.pump_eco":
                self.eco = on
            elif entity_id == "switch.pump":
                self.pump = on
            else:
                raise AssertionError(f"PowerPilot commanded {entity_id}")
        calls.clear()


async def _settings(hass) -> None:
    async def call(domain, service, entity, **data):
        entity_id = f"{domain}.powerpilot_{entity}"
        assert hass.states.get(entity_id) is not None, entity_id
        await hass.services.async_call(
            domain, service, {"entity_id": entity_id, **data}, blocking=True)

    for entity, option in (
        ("battery_mode", "shadow"), ("battery_strategy", "balanced"),
        ("pump_mode", "control"), ("pump_control_type", "both"),
        ("charger_mode", "control"), ("charger_car", "Car"),
    ):
        await call("select", "select_option", entity, option=option)
    await call("switch", "turn_on", "pump_eco_expensive")
    for day in WEEKDAYS:
        await call("switch", "turn_on", f"charger_{day}_ready")
        await call("select", "select_option", f"charger_{day}_ready_time", option="07:00")
    await call("number", "set_value", "pump_run_hours", value=16)


class Connection:
    """Takes the answer to one question. The real websocket checks when its
    user signed in, which the stopped clock would fail."""

    def __init__(self) -> None:
        self.result = self.error = None

    def send_result(self, _number, result=None) -> None:
        self.result = result

    def send_error(self, _number, code, message) -> None:
        self.error = f"{code}: {message}"


async def _answers(hass) -> list:
    """The page's questions with PowerPilot's own answers."""
    today = END.date()
    questions = [{"type": f"{DOMAIN}/{kind}", "date": (today - timedelta(days=back)).isoformat()}
                 for kind in ("day", "outcome") for back in range(4)]
    questions += [{"type": f"{DOMAIN}/{kind}"} for kind in ("month", "health", "notices")]
    questions += [{"type": f"{DOMAIN}/month", "month": month} for month in ("2026-03", "2026-02")]
    out = []
    for number, question in enumerate(questions, 1):
        handler, schema = hass.data["websocket_api"][question["type"]]
        message = {"id": number, **question}
        connection = Connection()
        handler(hass, connection, schema(message) if schema else message)
        await hass.async_block_till_done()
        assert connection.error is None and connection.result is not None, question
        out.append({"question": question, "answer": connection.result})
    return out


def _write(name, hass, hub, answers) -> None:
    folder = os.environ.get("POWERPILOT_HOUSE_DIR")
    if not folder:
        return
    house = {
        "now": END.isoformat(), "time_zone": "Europe/Stockholm",
        "states": {s.entity_id: s.as_dict() for s in hass.states.async_all()},
        "answers": answers, "live": hub.live_values(),
    }
    text = json.dumps(house, cls=JSONEncoder)
    (Path(folder) / f"{name}.json").write_text(text, encoding="utf-8")


async def _stockholm(hass) -> None:
    zone = getattr(hass.config, "async_set_time_zone", None)
    if zone is not None:
        await zone("Europe/Stockholm")
    else:  # an older Home Assistant
        hass.config.set_time_zone("Europe/Stockholm")
    hass.config.latitude, hass.config.longitude = 59.3, 18.1


async def _start(hass, config):
    """Set PowerPilot up with ``config``; the readings are there already."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="PowerPilot", data=config)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, hass.data[DOMAIN][entry.entry_id]


async def test_a_day_and_a_half_with_every_device(hass, caplog, monkeypatch):
    # Every device's readings first, then one refresh: five minutes pass
    # between two steps, so half a step must not count.
    monkeypatch.setattr(PowerPilotHub, "_async_state_changed", lambda hub, event: None)
    # The battery plan each hour (and when anything it needs changes) is
    # enough here; every five minutes makes the test several times slower.
    monkeypatch.setattr("custom_components.powerpilot.battery_plan.PLAN_INTERVAL_SECONDS", 3600)
    caplog.set_level(logging.WARNING)
    await _stockholm(hass)
    calls = []
    notices = async_mock_service(hass, "notify", "mobile_app_phone")
    with freeze_time(START.astimezone(ZoneInfo("UTC"))) as clock:
        house = House(hass)
        house.prices(START)
        house.step(START, 0, None)
        entry, hub = await _start(hass, CONFIG)
        await _settings(hass)
        for service in ("turn_on", "turn_off"):
            calls.append(async_mock_service(hass, "input_boolean", service))
        calls.append(async_mock_service(hass, "input_number", "set_value"))
        now = START
        ready_level = None
        while now < END:
            now += STEP
            clock.move_to(now.astimezone(ZoneInfo("UTC")))
            if now.minute == 0:
                house.prices(now)
            plan = hass.states.get("sensor.powerpilot_battery_plan").state
            house.step(now, STEP / timedelta(hours=1), plan)
            async_fire_time_changed(hass, now)
            hub.refresh()
            await hass.async_block_till_done()
            for made in calls:
                house.obey(made)
            house.switches()
            hub.refresh()
            await hass.async_block_till_done()
            if now == START + timedelta(hours=7):
                ready_level = house.car
        assert "Traceback" not in caplog.text

        state = hass.states.get
        assert state("sensor.powerpilot_price").attributes["quarters"]
        assert state("sensor.powerpilot_battery_plan").attributes["hours"]
        assert state("sensor.powerpilot_pump_schedule").attributes["hours"]
        assert state("sensor.powerpilot_charger_charge_plan").attributes["planned_kwh"] is not None
        # Charged by PowerPilot itself to the target by the ready time.
        assert ready_level > 79
        assert notices
        answers = await _answers(hass)
        yesterday = answers[1]["answer"]
        assert yesterday["source"] == "log"
        assert all(h["price"] is not None for h in yesterday["hours"])
        _write("whole", hass, hub, answers)
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_a_small_house(hass):
    """Prices and a heat pump: no grid meter, solar, battery or charger."""
    await _stockholm(hass)
    with freeze_time(END.astimezone(ZoneInfo("UTC"))):
        house = House(hass)
        house.prices(END)
        house.step(END, 0, None)
        config = {key: value for key, value in CONFIG.items()
                  if key == "name" or key.startswith(("price", "buy", "sell"))}
        config["devices"] = [CONFIG["devices"][0]]
        entry, hub = await _start(hass, config)
        state = hass.states.get("sensor.powerpilot_house")
        assert [d["slug"] for d in state.attributes["devices"]] == ["pump"]
        assert not state.attributes["has_solar"] and not state.attributes["has_battery"]
        assert hass.states.get("sensor.powerpilot_battery_plan") is None
        _write("small", hass, hub, await _answers(hass))
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
