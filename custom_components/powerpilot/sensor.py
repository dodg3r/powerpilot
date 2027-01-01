"""Sensors for PowerPilot (read only)."""
from __future__ import annotations

from datetime import datetime, timedelta
import time

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .battery_energy import stored_kwh, usable_kwh, with_energy
from .entity_names import localize_entities
from .const import (
    DEVICE_TYPE_HEAT_PUMP,
    CONF_SOLAR_ENERGY_TODAY,
    CONF_HP_ECO_CONTROL,
    CONF_HP_POWER_CONTROL,
    CONF_BATTERY_POWER,
    FUSE_MODE_NONE,
    CONF_BATTERY_SOC,
    CONF_DEVICE_ENERGY,
    CONF_HP_ENERGY,
    CONF_SOLAR_POWER,
    DEVICE_TYPE_EV_CHARGER,
    DOMAIN,
    MANUFACTURER,
    VERSION,
)
from .house import describe
from .heat_pump import MEASURED_SOURCES
from .heat_pump_power import controls_onoff, schedule_state
from .planner import with_followed
from .charger import CHARGED_TODAY_INTERVAL_SECONDS, ChargedToday
from .grid_energy import DayEnergy, MeterDelta, PowerDay
from .device import Device
from .hub import PowerPilotHub


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: PowerPilotHub = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [HouseSensor(hub, entry)]
    if hub.price_entity:
        entities.append(PriceSensor(hub, entry))
        entities.append(SellPriceSensor(hub, entry))
    if hub.planner is not None:
        entities.append(BatteryPlanSensor(hub, entry))
    for device in hub.devices:
        entities.append(DeviceStatusSensor(hub, entry, device))
        # A car (v0.17.0) has no power or energy of its own (its charger has).
        if device.type == "car":
            continue
        entities.append(DevicePowerSensor(hub, entry, device))
        # A battery has no energy meter (its level is on the status sensor);
        # an EV charger has "Charged today" instead (v0.62.0).
        if device.type not in ("battery", DEVICE_TYPE_EV_CHARGER):
            entities.append(DeviceEnergyTodaySensor(hub, entry, device))
        # Cycles only for the home battery (v0.62.1: v0.62.0 gave them to
        # EV chargers too).
        if device.type == "battery":
            entities.append(BatteryCyclesSensor(hub, entry, device))
        if device.type == "heat_pump" and device.settings is not None:
            entities.append(HeatPumpScheduleSensor(hub, entry, device))
        if device.is_ev:
            entities.append(ChargePlanSensor(hub, entry, device))
            entities.append(ChargedTodaySensor(hub, entry, device))
    if hub.fuse_mode != FUSE_MODE_NONE:
        entities.append(MainFuseSensor(hub, entry))
    # What PowerPilot saved this month (v0.85.0).
    entities.append(MonthSavingSensor(hub, entry))
    localize_entities(entities, hass.config.language)
    async_add_entities(entities)


class PowerPilotEntity(SensorEntity):
    """Base: one PowerPilot device, updated by the hub."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, key: str) -> None:
        self.hub = hub
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self.entity_id = f"sensor.{DOMAIN}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model="PowerPilot",
            sw_version=VERSION,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.add_listener(self._handle_update))
        self._handle_update()

    @callback
    def _handle_update(self) -> None:
        self._update_from_hub()
        self.async_write_ha_state()

    def _update_from_hub(self) -> None:
        raise NotImplementedError


class HouseSensor(PowerPilotEntity):
    """What the house uses; the flows the house view draws are attributes."""

    _attr_name = "House"
    _attr_icon = "mdi:home-lightning-bolt"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _unrecorded_attributes = frozenset({"devices", "surplus_hours", "solar_learning"})

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(hub, entry, "house")

    def _update_from_hub(self) -> None:
        house = self.hub.house_snapshot
        split = self.hub.energy_split
        hp = self.hub.heat_pump_snapshot
        worth = self.hub.worth_today
        self._attr_native_value = house.house_w if house else None
        attributes = {
            "grid_w": house.grid_w if house else None,
            "solar_w": house.solar_w if house else None,
            "battery_w": house.battery_w if house else None,
            "battery_soc": house.battery_soc if house else None,
            # Energy in the home battery from its level and size (v0.36.0).
            "battery_energy_kwh": stored_kwh(
                house.battery_soc if house else None, self.hub.battery_capacity_kwh
            ),
            "situation": describe(house) if house else None,
            # Solar used in the house and sold (v0.13.0), also without a battery.
            # Since v0.19.0 export is split: solar only up to what is left
            # after the house, the rest is the battery's.
            "solar_self_use_w": split.solar_self_use_w if split else None,
            "export_w": (
                round(max(0.0, -house.grid_w), 1)
                if house and house.grid_w is not None else None
            ),
            "solar_export_w": split.solar_export_w if split else None,
            "battery_home_w": split.battery_home_w if split else None,
            "battery_export_w": split.battery_export_w if split else None,
            # A grid power sensor or energy meter (v0.33.0).
            "has_grid": self.hub.has_grid_meter,
            # Solar's worth and the surplus ahead (v0.15.0): used at home at
            # the total price, sold at the spot price (``export_price``).
            "export_price": self.hub.export_price,
            # Bought and sold today for the whole house (v0.20.0).
            "grid_today": (
                self.hub.grid_day.as_dict()
                if (house is not None and house.grid_w is not None)
                or self.hub.has_import_meter or self.hub.has_export_meter
                else None
            ),
            # Where today's energy went (v0.46.0): the energy statistics chart.
            "flows_today": self.hub.flows_today,
            # Used at home and sold today (v0.52.0): from the flows, which
            # count the energy meters where set; the power counters without.
            "solar_today": (
                (worth or {}).get("solar") or self.hub.solar_day.as_dict()
                if self.hub.has_solar else None
            ),
            "battery_today": (
                (worth or {}).get("battery") or self.hub.battery_day.as_dict()
                if house is not None and (house.battery_w is not None or self.hub.battery_metered)
                else None
            ),
            "solar_surplus_today": self.hub.surplus_today or None,
            "surplus_hours": [
                {"start": s.isoformat(), "kwh": kwh}
                for s, kwh in sorted(self.hub.surplus.items())
            ],
            # From the devices (v0.13.0): nothing needs solar or a battery.
            "has_solar": bool(self.hub.config.get(CONF_SOLAR_POWER))
            or any(d.type == "solar" for d in self.hub.devices),
            "has_battery": bool(
                self.hub.config.get(CONF_BATTERY_POWER)
                or self.hub.config.get(CONF_BATTERY_SOC)
            ),
            "has_heat_pump": bool(self.hub.heat_pumps),
            # v0.85.0: the outdoor temperature now (sensor or weather) and
            # what was learnt about the solar forecast.
            "outdoor_now": self.hub.outdoor_temp(),
            "solar_learning": self.hub.solar_learning_summary,
            # Every device, for the page's tabs and the house view.
            "devices": [
                {
                    "slug": d.slug,
                    "name": d.name,
                    "type": d.type,
                    "color": getattr(d, "color", None),
                    "status": d.snapshot.status if d.snapshot else None,
                    "power_w": d.snapshot.power_w if d.snapshot else None,
                    # A heat pump's Eco apart from its run state (v0.52.0).
                    **(
                        {"eco": getattr(d.snapshot, "eco", None) if d.snapshot else None}
                        if d.type == "heat_pump" else {}
                    ),
                    # A plugged-in car that is full or at its target (v0.124.0).
                    **(self.hub.level_state(d) if d.type in ("ev_charger", "car") else {}),
                }
                for d in self.hub.devices
            ],
        }
        if hp is not None:
            attributes.update(
                {
                    "heat_pump_w": hp.power_w,
                    "heat_pump_status": hp.status,
                    "indoor_temperature": hp.indoor_c,
                    "outdoor_temperature": hp.outdoor_c,
                }
            )
        self._attr_extra_state_attributes = attributes


class MonthSavingSensor(PowerPilotEntity):
    """What PowerPilot saved this month so far (v0.85.0, the monthly
    report): the home battery, EV chargers in Control and heat pump Eco
    (an estimate). Per device, solar's worth and last month are attributes;
    the page reads any month through ``powerpilot/month``."""

    _attr_name = "Saved this month"
    _attr_icon = "mdi:piggy-bank-outline"
    _unrecorded_attributes = frozenset({"days", "last_month", "months"})
    # Worked out at most this often (the day log's month is many hours).
    EVERY_SECONDS = 60.0

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(hub, entry, "month_saving")
        self._at: float | None = None

    def _update_from_hub(self) -> None:
        mono = time.monotonic()
        if self._at is not None and mono - self._at < self.EVERY_SECONDS:
            return
        self._at = mono
        data = self.hub.month_saving
        now, last = data["now"], data["last"]
        self._attr_native_value = now["total"]
        self._attr_native_unit_of_measurement = self.hub.money_unit
        self._attr_extra_state_attributes = {
            "month": now["month"],
            "battery": now["battery"],
            "devices": now["devices"],
            "solar_value": now["solar_value"],
            "since": now["since"],
            "days": now["days"],
            "months": now["months"],
            "last_month": {
                k: last[k] for k in ("month", "total", "battery", "devices", "solar_value", "since")
            },
        }


class PriceSensor(PowerPilotEntity):
    """Buy price now (spot with VAT, markup, grid fee and energy tax,
    v0.40.0); the hours are attributes."""

    _attr_name = "Electricity price"
    _attr_icon = "mdi:cash-clock"
    _attr_state_class = SensorStateClass.MEASUREMENT
    # The hour list is for the dashboard, not for the recorder.
    _unrecorded_attributes = frozenset({"hours", "earlier", "quarters", "temps"})

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(hub, entry, "price")

    def _update_from_hub(self) -> None:
        snap = self.hub.price_snapshot
        self._attr_native_value = (
            None if snap.current is None else round(snap.current, 3)
        )
        self._attr_native_unit_of_measurement = snap.unit
        self._attr_extra_state_attributes = {
            "source": snap.source,
            "price_sensor": self.hub.price_entity,
            "min": snap.minimum,
            "max": snap.maximum,
            "average": snap.average,
            "spot": snap.spot_current,
            "sell": snap.sell_current,
            "parts": self.hub.price_parts,
            "hours": snap.hours,
            "earlier": snap.earlier,
            # Quarter-hour prices (v0.65.0) where the price source has them.
            "quarter_price": snap.quarter_current,
            "quarters": snap.quarters,
            # The price now against the whole day 00-24 (v0.84.0): the
            # colour of the price now (green low, red high).
            "level": snap.level,
            "quarter_level": snap.quarter_level,
            # The same for the spot price (v0.127.0): its colour where the
            # page shows spot.
            "spot_level": snap.spot_level,
            "spot_quarter_level": snap.spot_quarter_level,
            # The outdoor temperature per hour ahead (v0.85.0), for the
            # price chart's temperature line: [[start, °C], ...].
            "temps": self.hub.temps_by_hour(snap.hours),
        }


class SellPriceSensor(PowerPilotEntity):
    """What a sold kWh earns now (v0.40.0): spot + grid benefit (high or
    low load) + any other sell addition, without VAT."""

    _attr_name = "Sell price"
    _attr_icon = "mdi:cash-plus"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(hub, entry, "sell_price")

    def _update_from_hub(self) -> None:
        snap = self.hub.price_snapshot
        self._attr_native_value = (
            None if snap.sell_current is None else round(snap.sell_current, 3)
        )
        self._attr_native_unit_of_measurement = snap.unit
        parts = self.hub.price_parts or {}
        self._attr_extra_state_attributes = {
            "spot": snap.spot_current,
            "grid_benefit": parts.get("grid_benefit"),
            "sell_addition": parts.get("sell_addition"),
            "high_load": parts.get("high_load"),
        }


class BatteryPlanSensor(PowerPilotEntity, RestoreEntity):
    """What the planner wants the battery to do now (shadow mode).

    State: idle, charge (from the grid), solar, discharge or sell (v0.43.0); none in read
    mode (the battery mode select decides).

    The plan is only shown: nothing is sent to the battery.
    """

    _attr_name = "Battery plan"
    _attr_translation_key = "battery_plan"
    _attr_icon = "mdi:home-battery-outline"
    _unrecorded_attributes = frozenset(
        {"hours", "history", "load_profile", "days", "hour_plan"}
    )

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(hub, entry, "battery_plan")
        self._attr_device_info = hub.battery_device_info(entry.entry_id)

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        # Since v0.86.0 the history file brings the planner back; the
        # attributes only for an update from an older version.
        if (
            last is not None and self.hub.planner is not None
            and not self.hub.planner_restored
        ):
            self.hub.planner.restore(
                last.attributes.get("load_average_kw", last.attributes.get("load_kw")),
                last.attributes.get("history"),
                last.attributes.get("load_profile"),
                last.attributes.get("days"),
                last.attributes.get("hour_plan"),
                last.attributes.get("battery_cost_per_kwh"),
            )
            self.hub.refresh()
        await super().async_added_to_hass()

    def _update_from_hub(self) -> None:
        snap = self.hub.plan_snapshot
        if snap is None:
            self._attr_native_value = None
            return
        self._attr_native_value = snap.action
        planner = self.hub.planner
        capacity = planner.spec.capacity_kwh if planner else None
        self._attr_extra_state_attributes = {
            "mode": self.hub.battery_mode,
            "reason": snap.reason,
            "capacity_kwh": planner.spec.capacity_kwh if planner else None,
            "max_charge_kw": planner.spec.charge_kw if planner else None,
            "max_discharge_kw": planner.spec.discharge_kw if planner else None,
            "min_soc": planner.spec.min_soc if planner else None,
            "max_cycles": planner.spec.max_cycles if planner else None,
            "min_spread": planner.spec.min_spread if planner else None,
            # The strategy and its settings (v0.43.0).
            "strategy": planner.strategy if planner else None,
            "reserve_soc": planner.spec.reserve_soc if planner else None,
            "wear_cost": planner.spec.wear_cost if planner else None,
            "discharged_today_kwh": snap.discharged_today_kwh,
            "load_kw": snap.load_kw,
            "load_average_kw": snap.load_average_kw,
            "load_profile": snap.load_profile,
            "outdoor_temperature": snap.outdoor_c,
            "load_slope_kw_per_c": snap.load_slope_kw_per_c,
            "saving": snap.saving,
            "solar_kwh": snap.solar_kwh,
            "ev_kwh": snap.ev_kwh,
            "covers_ev": planner.covers_ev if planner else None,
            "unit": self.hub.price_unit,
            "updated": snap.updated.isoformat() if snap.updated else None,
            "hours": with_energy(snap.hours, capacity),
            # The inverter's own AI (v0.70.0): the hours are PowerPilot's
            # suggestion, not a plan the battery follows.
            "suggestion": snap.suggestion,
            "suggestion_action": snap.suggestion_action,
            "history": with_energy(with_followed(snap.history), capacity),
            "days": snap.days,
            # The decision for the hour now as it stood when the hour began
            # (v0.39.0): the hour is judged against it.
            "hour_plan": snap.hour_plan,
            # What a kWh in the battery cost, a running average of its
            # charging across days (v0.58.0): plan against outcome values
            # the battery's energy with it.
            "battery_cost_per_kwh": (
                None if planner is None or planner.cost_avg is None
                else round(planner.cost_avg, 4)
            ),
            # The inverter's own AI (v0.69.0): the profiles and what was
            # learnt from the active one, with suggested settings.
            "inverter_learning": (
                planner.learning_summary(dt_util.now().date().isoformat())
                if planner is not None else None
            ),
        }


class DeviceEntity(PowerPilotEntity):
    """A sensor of one device (v0.8.0): its own Home Assistant device.

    Entity ids are ``sensor.powerpilot_<slug>_<what>``; the heat pump of
    v0.1.0-v0.7.0 has the slug ``heat_pump`` and keeps its ids.
    """

    def __init__(
        self, hub: PowerPilotHub, entry: ConfigEntry, device: Device, what: str
    ) -> None:
        super().__init__(hub, entry, f"{device.slug}_{what}")
        self.device = device
        self._attr_device_info = device.device_info(entry.entry_id)


class DeviceStatusSensor(DeviceEntity):
    """Heat pump: off, on, eco or unknown. EV charger: charging, idle or
    unknown. Solar: producing, idle or unknown. Battery: charging,
    discharging, idle or unknown. Other: on, off or unknown. The readings are
    attributes."""

    _attr_name = "Status"
    _attr_translation_key = "status"

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        super().__init__(hub, entry, device, "status")
        # A heat pump's states name the pump and Eco apart (v0.52.0), so a
        # pump standing still never reads as Eco turned off.
        if device.type == "heat_pump":
            self._attr_translation_key = "heat_pump_status"
        # An EV charger's states from its own status words (v0.62.1).
        elif device.type == DEVICE_TYPE_EV_CHARGER:
            self._attr_translation_key = "ev_charger_status"
        self._attr_icon = {
            "heat_pump": "mdi:heat-pump",
            "ev_charger": "mdi:ev-station",
            "solar": "mdi:solar-power-variant",
            "battery": "mdi:home-battery",
            "car": "mdi:car",
        }.get(device.type, "mdi:power-plug")

    def _update_from_hub(self) -> None:
        snap = self.device.snapshot
        attributes = {
            "device_name": self.device.name,
            "device_type": self.device.type,
            "slug": self.device.slug,
        }
        if snap is None:
            self._attr_native_value = None
            self._attr_extra_state_attributes = attributes
            return
        self._attr_native_value = snap.status
        if self.device.type == "heat_pump":
            attributes.update(
                {
                    "running": snap.running,
                    "eco": snap.eco,
                    "indoor_temperature": snap.indoor_c,
                    "outdoor_temperature": snap.outdoor_c,
                }
            )
        elif self.device.type == "battery":
            attributes["level"] = snap.level
            # Energy left in kWh from the level and the battery size (v0.36.0).
            # The house reader's level is the same sensor (flat keys).
            level = snap.level
            if level is None and self.hub.house_snapshot is not None:
                level = self.hub.house_snapshot.battery_soc
            capacity = self.hub.battery_capacity_kwh
            attributes["capacity_kwh"] = capacity
            attributes["stored_kwh"] = stored_kwh(level, capacity)
            attributes["usable_kwh"] = usable_kwh(
                level, capacity, self.hub.battery_min_soc
            )
        elif self.device.type == "car":
            # Car (v0.17.0): home / away / connected, and the charger it is on.
            attributes.update(
                {
                    "level": snap.level,
                    "limit": snap.limit,
                    **remembered_level(snap),
                    "capacity_kwh": snap.capacity_kwh,
                    "location": snap.location,
                    "connection": snap.connection,
                    "home_and_connected": snap.matches,
                    # v0.28.0: who gives way first when the fuse runs short.
                    "priority": self.device.settings.get("priority")
                    if self.device.settings is not None else None,
                    "chargers": [
                        c.slug for c in self.hub.ev_chargers
                        if self.hub.active_car_name(c) == self.device.name
                    ],
                }
            )
            self._attr_extra_state_attributes = attributes
            return
        elif self.device.type == "solar":
            attributes["forecast_today_kwh"] = snap.forecast_today_kwh
            attributes["forecast_tomorrow_kwh"] = snap.forecast_tomorrow_kwh
            # Produced today and in all (v0.86.0, ``solar_meters``).
            attributes["produced_today_kwh"] = self.device.produced_today_kwh
            attributes["produced_total_kwh"] = self.device.produced_total_kwh
        else:
            attributes["charger_status"] = snap.charger_status
        attributes.update(
            {
                "power_w": snap.power_w,
                "power_source": snap.power_source,
                "energy_kwh": snap.energy_kwh,
            }
        )
        self._attr_extra_state_attributes = attributes


class DevicePowerSensor(DeviceEntity):
    """Power from the mapped sensor, else derived from the energy meter."""

    _attr_name = "Power"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        super().__init__(hub, entry, device, "power")

    def _update_from_hub(self) -> None:
        snap = self.device.snapshot
        self._attr_native_value = snap.power_w if snap else None
        self._attr_extra_state_attributes = {
            "source": snap.power_source if snap else None
        }


class BatteryCyclesSensor(DeviceEntity):
    """Home battery cycles today (v0.51.0): the energy taken out of the
    battery today over its size; the last 30 days and their average are
    attributes (pure ``battery_cycles.py``)."""

    _attr_name = "Cycles today"
    _attr_icon = "mdi:battery-sync"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        super().__init__(hub, entry, device, "cycles_today")

    def _update_from_hub(self) -> None:
        data = self.hub.battery_cycles or {}
        self._attr_native_value = data.get("today")
        self._attr_extra_state_attributes = {
            "discharged_today_kwh": data.get("discharged_today_kwh"),
            "capacity_kwh": data.get("capacity_kwh"),
            "average_cycles": data.get("average"),
            "days": data.get("days") or [],
        }


class DeviceEnergyTodaySensor(DeviceEntity, RestoreEntity):
    """Energy used (or produced) today: the meter's increases since
    midnight (v0.83.0, ``grid_energy.DayEnergy``), so a meter swapped in
    Configure, a reset or a jump never counts; kept over a restart."""

    _attr_name = "Energy today"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        super().__init__(hub, entry, device, "energy_today")
        self._day = DayEnergy()
        # A heat pump without an energy meter (v0.97.0): its power (sensor
        # or current) added up since midnight.
        self._power_day = PowerDay()
        self._wipes = hub.today_wipes

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        if last is not None:
            self._day.load(dict(last.attributes), dt_util.now().date())
            self._power_day.load(dict(last.attributes), dt_util.now().date())
        await super().async_added_to_hass()

    def _meter_entity(self) -> str | None:
        config = self.device.config
        return config.get(CONF_HP_ENERGY) or config.get(CONF_DEVICE_ENERGY) or None

    def _update_from_hub(self) -> None:
        snap = self.device.snapshot
        meter = snap.energy_kwh if snap else None
        now = dt_util.now()
        if self._wipes != self.hub.today_wipes:
            # Today's history was deleted: counted from now (v0.126.0).
            self._wipes = self.hub.today_wipes
            self._day.kwh = self._power_day.kwh = 0.0
        value = self._day.step(meter, now.date(), self._meter_entity(), now)
        # Solar with a daily energy sensor (v0.86.0): produced today as
        # ``SolarMeter`` tells it.
        daily = (
            self.device.produced_today_kwh
            if self.device.config.get(CONF_SOLAR_ENERGY_TODAY) else None
        )
        if daily is not None:
            self._attr_native_value = daily
            self._attr_last_reset = _start_of_day(now)
            self._attr_extra_state_attributes = self._day.dump()
            return
        if meter is None and self._meter_entity() is None and self._from_power(snap):
            self._attr_native_value = self._power_day.step(
                snap.power_w, time.monotonic(), now.date()
            )
            self._attr_last_reset = _start_of_day(now)
            self._attr_extra_state_attributes = self._power_day.dump()
            return
        if meter is None:
            self._attr_native_value = None
            return
        self._attr_native_value = value
        self._attr_last_reset = _start_of_day(now)
        self._attr_extra_state_attributes = self._day.dump()

    def _from_power(self, snap) -> bool:
        """A heat pump without an energy meter counts its measured power
        (v0.97.0; the energy meter wins wherever it is set)."""
        return (
            self.device.type == DEVICE_TYPE_HEAT_PUMP
            and snap is not None
            and snap.power_source in MEASURED_SOURCES
        )


class ChargedTodaySensor(DeviceEntity, RestoreEntity):
    """Energy the charger delivered today (v0.18.0, like EV Smart Charger):
    its power integrated every 10 s, from midnight; kept over a restart."""

    _attr_name = "Charged today"
    _attr_icon = "mdi:battery-charging"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        super().__init__(hub, entry, device, "charged_today")
        self._counter = ChargedToday()
        self._meter = MeterDelta()
        self._wipes = hub.today_wipes

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        today = dt_util.now().date().isoformat()
        if last is not None and last.attributes.get("date") == today:
            try:
                cost = last.attributes.get("cost")
                self._counter = ChargedToday(
                    today, float(last.state),
                    float(cost) if isinstance(cost, (int, float)) else 0.0,
                )
            except (TypeError, ValueError):
                pass
            # The energy meter's last reading (v0.52.0): what was charged
            # while Home Assistant was down still counts (same day).
            self._meter.load(last.attributes.get("meter"), dt_util.now().date())
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._tick, timedelta(seconds=CHARGED_TODAY_INTERVAL_SECONDS)
            )
        )

    @callback
    def _tick(self, _now=None) -> None:
        self._update_from_hub()
        self.async_write_ha_state()

    def _update_from_hub(self) -> None:
        now = dt_util.now()
        day = now.date().isoformat()
        if self._wipes != self.hub.today_wipes:
            self._wipes = self.hub.today_wipes
            self._counter.kwh = self._counter.cost = 0.0
        snap = self.device.snapshot
        meter = getattr(snap, "energy_kwh", None) if snap is not None else None
        # What it cost (v0.72.0): at the buy price now, the quarter's when
        # the charge plan is per quarter (v0.128.0).
        price = self.hub.ev_price_now(self.device)
        if self.device.config.get(CONF_DEVICE_ENERGY) and meter is not None:
            # The charger's energy meter wins over its power (v0.52.0).
            delta = self._meter.step(
                meter, now.date(), self.device.config.get(CONF_DEVICE_ENERGY), now
            )
            self._attr_native_value = self._counter.add_kwh(delta, time.monotonic(), day, price)
        else:
            power = self.device.charger_power_w if self.device.charging else 0.0
            self._attr_native_value = self._counter.add(power, time.monotonic(), day, price)
        self._attr_last_reset = _start_of_day(now)
        self._attr_extra_state_attributes = {
            "date": self._counter.day,
            "cost": round(self._counter.cost, 2),
            "unit": self.hub.price_unit,
            "meter": self._meter.dump(),
            "source": "meter" if self._meter.last is not None else "power",
        }


class HeatPumpScheduleSensor(DeviceEntity):
    """Would the heat pump run now (Shadow / Control): run / off, or with
    the control type Eco only eco / normal (v0.62.0); the hours
    ahead, the settings and the Eco hours (v0.35.0) are attributes. Only
    Control's Eco switching sends anything to the heat pump."""

    _attr_name = "Schedule"
    _attr_translation_key = "schedule"
    _attr_icon = "mdi:calendar-clock"
    _unrecorded_attributes = frozenset({"hours"})

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        super().__init__(hub, entry, device, "schedule")

    def _update_from_hub(self) -> None:
        plan = self.device.plan
        settings = self.device.settings
        eco = self.device.eco_plan
        # Eco only (v0.62.0): Eco now / Normal now, not run / not run.
        self._attr_native_value = schedule_state(
            settings.control_type, plan.state if plan else None, bool(eco and eco.now)
        )
        self._attr_extra_state_attributes = {
            "plan_state": plan.state if plan else None,
            "mode": settings.mode,
            "schedule_mode": settings.schedule_mode,
            "reason": plan.reason if plan else None,
            "outdoor_limit": settings.outdoor_limit,
            "max_outdoor_temperature": settings.max_outdoor_c,
            "outdoor_temperature": getattr(self.device.snapshot, "outdoor_c", None),
            "blocked": plan.blocked if plan else False,
            "run_hours": settings.run_hours,
            # Auto only in hours under this price (v0.105.0).
            "price_limit": settings.price_limit,
            "max_price": settings.max_price,
            "planned_hours_today": plan.planned_hours_today if plan else 0.0,
            "planned_hours": plan.planned_hours if plan else 0.0,
            "planned_until": (
                plan.planned_until.isoformat() if plan and plan.planned_until else None
            ),
            "solar_hours": plan.solar_hours if plan else 0.0,
            "running_kw": self.device.running_power.kw,
            # Eco on the most expensive hours of each day (v0.35.0, v0.41.0);
            # each hour also has ``eco``.
            "eco_expensive": settings.eco_expensive,
            "eco_max_hours": settings.eco_max_hours,
            # Less house use in the battery plan (v0.38.0); counted only in
            # Control, where the Eco is really set.
            "eco_during_kwh": settings.eco_during_kwh,
            "eco_rebound_kwh": settings.eco_rebound_kwh,
            "eco_rebound_hours": settings.eco_rebound_hours,
            "eco_in_battery_plan": bool(self.hub.eco_counts(self.device)),
            # What was learnt instead of those (v0.118.0).
            "eco_learning": self.hub.eco_learning_state(self.device),
            # Fewer Eco hours when it is cold (v0.85.0): the setting, the
            # limit, Eco hours per day where the cold took some, and the
            # day's mean outdoor temperature.
            "eco_cold_limit": settings.eco_cold_limit,
            "eco_min_outdoor_temperature": settings.eco_min_outdoor_c,
            "eco_day_hours": {
                d.isoformat(): n for d, n in sorted(self.device.eco_day_counts.items())
            },
            "day_mean_temperatures": {
                d.isoformat(): t for d, t in sorted(self.hub.day_mean_temps.items())
            },
            "eco_now": bool(eco and eco.now),
            "eco_reason": eco.reason if eco else None,
            "eco_hours": sorted(s.isoformat() for s in eco.hours) if eco else [],
            "eco_entity": self.device.config.get(CONF_HP_ECO_CONTROL),
            "eco_set_by_powerpilot": self.device.eco_control.owned,
            # v0.37.0: owned / pending / by_hand / failed / idle.
            "eco_control": self.device.eco_control.state,
            # v0.41.1: the Eco entity's real state, and Eco outside the Eco
            # hours (by hand, or not given back yet).
            "eco_actual": self.device.eco_actual,
            "eco_outside_hours": bool(
                self.device.eco_actual is True and not (eco and eco.now)
            ),
            # On / off by the schedule (v0.39.0): what Control controls
            # (eco / onoff / both), the entity, whether the schedule wants
            # the heat pump off now and the control's state.
            "control_type": settings.control_type,
            # v0.41.0: run hours are only used when PowerPilot turns the
            # heat pump on / off; with Eco only it runs every hour.
            "schedule_used": controls_onoff(settings.control_type),
            "power_entity": self.device.config.get(CONF_HP_POWER_CONTROL),
            "power_want_off": self.device.power_want_off,
            "power_set_by_powerpilot": self.device.power_control.owned,
            "power_control": self.device.power_control.state,
            "unit": self.hub.price_unit,
            "hours": plan.hours if plan else [],
        }


def _start_of_day(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


class ChargePlanSensor(DeviceEntity):
    """PowerPilot's own EV charging (v0.16.0): charge (a planned hour), solar
    (live surplus), paused (the main fuse), idle; the plan and the current
    are attributes. Only the mode Control sends anything to the charger."""

    _attr_name = "Charge plan"
    _attr_translation_key = "charge_plan"
    _attr_icon = "mdi:ev-plug-type2"
    _unrecorded_attributes = frozenset({"hours"})

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry, device: Device) -> None:
        super().__init__(hub, entry, device, "charge_plan")

    def _update_from_hub(self) -> None:
        plan = self.device.ev_plan
        settings = self.device.settings
        ev = self.device.ev
        self._attr_native_value = plan.state if plan else None
        self._attr_extra_state_attributes = {
            "mode": settings.mode,
            "reason": plan.reason if plan else None,
            "profile": settings.profile,
            "night_amps": settings.night_amps,
            "keep_weekly": settings.keep_weekly,
            "stop": settings.stop,
            "boost": settings.boost,
            "boost_amps": settings.boost_amps,
            "boost_target": settings.boost_target,
            "hands_off": self.device.hands_off,
            "solar_max_amps": settings.solar_max_amps,
            "solar_drop_delay": settings.solar_drop_delay,
            "spike_delay": settings.spike_delay,
            "import_threshold": settings.import_threshold,
            "week": {
                day: {
                    "ready": settings.ready[day],
                    "time": settings.ready_time[day],
                    "target": settings.target[day],
                }
                for day in settings.ready
            },
            "ready_day": plan.ready_day if plan else None,
            "target_soc": plan.target_soc if plan else None,
            "plan_active": plan.plan_active if plan else False,
            "solar_skip": plan.solar_skip if plan else False,
            "reserve_used": plan.reserve_used if plan else False,
            "unpriced": plan.unpriced if plan else False,
            "committed": sorted(h.isoformat() for h in self.device.committed) if plan else [],
            "connected": self.device.connected,
            "charger_status": self.device.status_text,
            "charger_status_entity": self.device.config.get("charger_status"),
            # v0.123.0: the car takes no more (``car_full``).
            "car_full": self.device.full_watch.full,
            # The charger's state in PowerPilot's words (v0.62.1).
            "charger_state": self.device.snapshot.status if self.device.snapshot else None,
            "charger_power_w": self.device.charger_power_w,
            "charger_phase_a": self.device.phase_currents,
            "charger_phase_w": getattr(self.device.snapshot, "phase_power_w", None),
            "model": ev.model,
            "control": (
                "buttons" if self.device.charger_state().uses_buttons
                else "switch" if self.device.config.get("charger_switch") else None
            ),
            "car_soc": self.device.car_soc,
            **remembered_level(self.device.car),
            "car_guest": self.device.car.guest if self.device.car else True,
            "car_capacity_kwh": self.device.car.capacity_kwh if self.device.car else None,
            "car": self.device.car.name if self.device.car else None,
            "car_limit": self.device.car.limit if self.device.car else None,
            "needed_kwh": plan.needed_kwh if plan else None,
            "deadline": plan.deadline.isoformat() if plan and plan.deadline else None,
            # About when a plan that waits for prices is made (v0.131.0).
            "plan_expected_at": (
                plan.expected_at.isoformat() if plan and plan.expected_at else None
            ),
            "planned_hours": [s.isoformat() for s in plan.planned_hours()] if plan else [],
            "cheapest_hours": [s.isoformat() for s in plan.cheapest_hours()] if plan else [],
            # v0.128.0: the plan per quarter hour: the setting, what the plan
            # counts in now (hours without quarter prices) and its quarters.
            "plan_step": settings.plan_step,
            "planned_step_min": plan.step_min if plan else 60,
            "planned_quarters": (
                [s.isoformat() for s in plan.planned] if plan and plan.quarters else []
            ),
            "planned_kwh": round(sum(plan.kwh_by_hour().values()), 2) if plan else 0.0,
            # v0.30.0: per hour, for the Overview's price chart (also
            # without a home battery and before the car is plugged in).
            "planned_kwh_by_hour": (
                {s.isoformat(): kwh for s, kwh in plan.kwh_by_hour().items()} if plan else {}
            ),
            "solar_hours": plan.solar_hours if plan else 0,
            "want_a": plan.want_a if plan else 0,
            "current_a": plan.allowed_a if plan else 0,
            "fuse_state": self.device.fuse_state,
            "fuse_mode": self.hub.fuse_mode,
            "fuse_would_a": self.device.fuse_would_a,
            # v0.28.0: the charger's place when the fuse runs short.
            "priority": self.device.priority,
            "priority_rank": self.device.priority_rank,
            "priority_why": self.device.priority_why,
            "priority_hours_left": (
                None if self.device.priority_hours_left is None
                else round(self.device.priority_hours_left, 1)
            ),
            "fuse_offered_a": (
                None if self.device.fuse_offered_a is None
                else round(self.device.fuse_offered_a, 1)
            ),
            "fuse_gave_way": self.device.fuse_gave_way,
            "fuse_excluded": self.device.fuse_excluded,
            "setpoint_a": self.device.setpoint_a,
            # Solar surplus like EV Smart Charger (v0.18.0).
            **self._solar(),
            "phases": ev.phases,
            "min_a": ev.min_a,
            "max_a": ev.max_a,
            "levels": ev.levels,
            "power_kw": plan.power_kw if plan else ev.power_kw(ev.max_a),
            "unit": self.hub.price_unit,
            "hours": plan.hours if plan else [],
        }


    def _solar(self) -> dict:
        settings = self.device.settings
        spare = self.device.spare
        solar = self.device.solar_decision
        return {
            "solar_offset": settings.solar_offset,
            "battery_first": settings.battery_first,
            "spare_w": round(spare.watts) if spare and spare.watts is not None else None,
            "battery_reserved_w": round(spare.reserved_w) if spare else 0,
            "battery_first_active": spare.battery_first if spare else False,
            "surplus_a": solar.surplus_a if solar else None,
            "solar_a": solar.amps if solar else 0,
            "solar_target_a": solar.target_a if solar else 0,
            "solar_pending": solar.pending if solar else None,
            "solar_pending_s": solar.pending_s if solar else 0,
            "start_threshold_a": solar.start_a if solar else None,
            "stop_threshold_a": solar.stop_a if solar else None,
            "start_threshold_w": (
                round(solar.start_a * ev_phase_watts(self.device)) if solar else None
            ),
        }


def remembered_level(car) -> dict:
    """Whether a car's level is the last known one (v0.122.0), what was
    read and when, and what the charger gave since."""
    read_at = getattr(car, "level_read_at", None)
    return {
        "level_remembered": bool(getattr(car, "remembered", False)),
        "level_read": getattr(car, "level_read", None),
        "level_read_at": read_at.isoformat() if read_at else None,
        "charged_since_kwh": getattr(car, "charged_since_kwh", None),
    }


def ev_phase_watts(device: Device) -> float:
    """Watts per amp of a charger (its phases at 230 V)."""
    return (device.ev.phases if device.ev else 3) * 230.0


class MainFuseSensor(PowerPilotEntity):
    """The main fuse (v0.16.0): the highest phase current now (A); each
    phase, the room left for the chargers and whether it is overloaded are
    attributes."""

    _attr_name = "Main fuse"
    _attr_icon = "mdi:fuse"
    _attr_native_unit_of_measurement = "A"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hub: PowerPilotHub, entry: ConfigEntry) -> None:
        super().__init__(hub, entry, "main_fuse")

    def _update_from_hub(self) -> None:
        limit = self.hub.fuse_limit
        self._attr_native_value = (
            # A house that sells on every phase has no load: 0 (v0.130.0).
            # The attribute ``phases`` keeps the sign (- = sold).
            round(max(0.0, limit.max_grid_a), 1)
            if limit is not None and limit.max_grid_a is not None else None
        )
        self._attr_extra_state_attributes = {
            "fuse_a": self.hub.fuse_a,
            "mode": self.hub.fuse_mode,
            "hard_limit_a": self.hub.hard_limit_a,
            "hard_trip": limit.hard_trip if limit else False,
            "battery_self_balancing": self.hub.battery_self_balances,
            "battery_balance_source": self.hub.battery_balance_source,
            "valid": limit.valid if limit else False,
            "room_a": round(limit.limit_a, 1) if limit and limit.limit_a is not None else None,
            "bottleneck_phase": limit.bottleneck_phase if limit else None,
            "overloaded": limit.overloaded if limit else False,
            "reason": limit.reason if limit else "no EV charger",
            # v0.113.0 (fuse_watch.py).
            "frozen_phases": list(self.hub.phase_watch.silent),
            "battery_backed_off": self.hub.battery_backoff.failed_at is None,
            # v0.28.0: the chargers in the order they get the room (the
            # last is lowered first); excluded ones (automation off) last.
            "priority_order": [
                {"slug": r.slug, "rank": r.rank, "why": r.why}
                for r in self.hub.charger_order
            ],
            "phases": [
                {
                    "phase": r.phase,
                    "grid_a": None if r.grid_current_a is None else round(r.grid_current_a, 1),
                    "house_a": None if r.house_current_a is None else round(r.house_current_a, 1),
                    "charger_a": round(r.charger_current_a, 1),
                    "battery_flex_a": round(r.flexible_a, 1),
                    "source": r.source,
                }
                for r in (limit.phases if limit else [])
            ],
        }
