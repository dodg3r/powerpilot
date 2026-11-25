"""Constants for PowerPilot."""
from __future__ import annotations

DOMAIN = "powerpilot"
VERSION = "0.2.1"
DEFAULT_NAME = "PowerPilot"
MANUFACTURER = "dodg3r"

PLATFORMS = ["sensor"]

# Sidebar panel (v0.2.0).
PANEL_URL_PATH = "powerpilot"
PANEL_TITLE = "PowerPilot"
PANEL_ICON = "mdi:home-lightning-bolt"
PANEL_COMPONENT = "powerpilot-panel"
FRONTEND_URL_BASE = "/powerpilot_static"
PANEL_FILENAME = "powerpilot-panel.js"

# House meters (v0.2.0, all optional, read only).
CONF_GRID_POWER = "grid_power"          # net grid power, + = import
CONF_GRID_EXPORT = "grid_export_power"  # optional separate export sensor
CONF_GRID_INVERT = "grid_invert"        # sensor reports + = export
CONF_SOLAR_POWER = "solar_power"
CONF_BATTERY_POWER = "battery_power"    # + = charging
CONF_BATTERY_INVERT = "battery_invert"  # sensor reports + = discharging
CONF_BATTERY_SOC = "battery_soc"

HOUSE_ENTITY_KEYS = (
    CONF_GRID_POWER,
    CONF_GRID_EXPORT,
    CONF_SOLAR_POWER,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
)
HOUSE_BOOL_KEYS = (CONF_GRID_INVERT, CONF_BATTERY_INVERT)

# Electricity price (v0.2.0).
CONF_PRICE_SENSOR = "price_sensor"
CONF_PRICE_ADDITION = "price_addition"  # per kWh, excl. VAT
CONF_PRICE_VAT = "price_vat"            # percent
DEFAULT_PRICE_ADDITION = 0.0
DEFAULT_PRICE_VAT = 0.0
# Prices are re-read this often (and whenever the price sensor changes).
PRICE_REFRESH_SECONDS = 10 * 60

# Heat pump (generic, read only). Every role is an entity the user picks.
CONF_HP_RUNNING = "heat_pump_running"
CONF_HP_ECO = "heat_pump_eco"
CONF_HP_INDOOR = "heat_pump_indoor_temp"
CONF_HP_OUTDOOR = "heat_pump_outdoor_temp"
CONF_HP_POWER = "heat_pump_power"
CONF_HP_ENERGY = "heat_pump_energy"

HEAT_PUMP_KEYS = (
    CONF_HP_RUNNING,
    CONF_HP_ECO,
    CONF_HP_INDOOR,
    CONF_HP_OUTDOOR,
    CONF_HP_POWER,
    CONF_HP_ENERGY,
)

# Entity domains offered per role in the setup.
HP_RUNNING_DOMAINS = ["switch", "binary_sensor", "input_boolean", "sensor"]
HP_ECO_DOMAINS = ["switch", "binary_sensor", "input_boolean", "select", "sensor"]
SENSOR_DOMAINS = ["sensor"]

# Heat pump states published by the status sensor.
HP_STATE_OFF = "off"
HP_STATE_ON = "on"
HP_STATE_ECO = "eco"
HP_STATE_UNKNOWN = "unknown"
HP_STATES = [HP_STATE_OFF, HP_STATE_ON, HP_STATE_ECO, HP_STATE_UNKNOWN]

# Without a power sensor the power is derived from the energy meter. The meter
# only steps in whole increments, so the last derived value is kept until the
# next step; after this long without a step the pump is taken as idle.
HP_DERIVED_POWER_TIMEOUT_SECONDS = 15 * 60
# Backstop re-evaluation (the entities are also tracked for every change).
UPDATE_INTERVAL_SECONDS = 60


def has_heat_pump(config: dict) -> bool:
    """A heat pump is configured when its running entity is mapped."""
    return bool(config.get(CONF_HP_RUNNING))
