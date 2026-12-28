"""Constants for PowerPilot."""
from __future__ import annotations

DOMAIN = "powerpilot"
VERSION = "0.130.0"
DEFAULT_NAME = "PowerPilot"
MANUFACTURER = "dodg3r"

PLATFORMS = ["sensor", "number", "select", "switch"]

# Sidebar panel (v0.2.0).
PANEL_URL_PATH = "powerpilot"
PANEL_TITLE = "PowerPilot"
PANEL_ICON = "mdi:home-lightning-bolt"
PANEL_COMPONENT = "powerpilot-panel"
FRONTEND_URL_BASE = "/powerpilot_static"
PANEL_FILENAME = "powerpilot-panel.js"
# Dashboard cards (v0.53.0), loaded on every page of the frontend.
CARDS_FILENAME = "powerpilot-cards.js"

# House meters (v0.2.0, all optional, read only). Since v0.13.0 only the
# grid meter is set up here; solar and the home battery are devices. The
# solar / battery keys stay as the flat names the readers and the planner
# use (``devices.effective_config`` fills them from the devices).
CONF_GRID_POWER = "grid_power"          # net grid power, + = import
CONF_GRID_EXPORT = "grid_export_power"  # optional separate export sensor
CONF_GRID_INVERT = "grid_invert"        # sensor reports + = export
# Optional grid energy meters (v0.33.0, kWh, total_increasing): bought and
# sold are counted from them when set (exact, survive restarts), else
# from the grid power.
CONF_GRID_IMPORT_ENERGY = "grid_import_energy"
CONF_GRID_EXPORT_ENERGY = "grid_export_energy"
CONF_SOLAR_POWER = "solar_power"
CONF_BATTERY_POWER = "battery_power"    # + = charging
CONF_BATTERY_INVERT = "battery_invert"  # sensor reports + = discharging
CONF_BATTERY_SOC = "battery_soc"
# The battery's charged / discharged energy meters (v0.52.0, optional, kWh,
# increasing): when set they count the battery's energy, the power only
# shows the live value.
CONF_BATTERY_CHARGE_ENERGY = "battery_charge_energy"
CONF_BATTERY_DISCHARGE_ENERGY = "battery_discharge_energy"
# A home battery that balances against the main fuse itself (v0.18.0, EV
# Smart Charger v2.53.0). Its charging is credited back before the chargers
# are limited. Since v0.29.0 the battery power sensor is the total or L1,
# with L2 and L3 in the last two phase keys; the first phase key and its
# invert box are kept for setups of v0.18.0-v0.28.0 (three phase sensors
# beside the total).
CONF_BATTERY_SELF_BALANCING = "battery_self_balancing"
CONF_BATTERY_PHASE_POWERS = (
    "battery_phase_power_l1", "battery_phase_power_l2", "battery_phase_power_l3",
)
CONF_BATTERY_PHASE_INVERT = "battery_phase_invert"

# Outdoor temperature now and a weather entity with a forecast (v0.14.0,
# optional): the house use estimate follows them.
CONF_OUTDOOR_TEMP = "outdoor_temp"
CONF_WEATHER = "weather_entity"
WEATHER_REFRESH_SECONDS = 30 * 60
# Main fuse (v0.16.0): its size, a margin and a current sensor per phase
# (else the grid power is split evenly over the phases).
CONF_MAIN_FUSE = "main_fuse"
CONF_FUSE_MARGIN = "fuse_margin"
CONF_PHASE_CURRENTS = ("phase_current_l1", "phase_current_l2", "phase_current_l3")
# The same meter's power per phase (optional, v0.129.0): shows
# whether a current that stands still is a steady load (``fuse_watch``) and
# whether the phase buys or sells (``fuse_math.phase_directions``, v0.130.0).
CONF_PHASE_POWERS = ("phase_power_l1", "phase_power_l2", "phase_power_l3")
# The meter's returned (sold) power per phase (optional, v0.130.0).
CONF_PHASE_EXPORTS = ("phase_export_l1", "phase_export_l2", "phase_export_l3")
DEFAULT_FUSE_MARGIN = 1.0
# Load balancing (v0.18.0, like EV Smart Charger): none, display (computed
# and shown, the chargers are not limited) or adjust (the chargers are
# limited; Control carries it out). A phase above fuse + the hard limit
# stops the chargers at once.
CONF_FUSE_MODE = "fuse_mode"
FUSE_MODE_NONE = "none"
FUSE_MODE_DISPLAY = "display"
FUSE_MODE_ADJUST = "adjust"
FUSE_MODES = (FUSE_MODE_ADJUST, FUSE_MODE_DISPLAY, FUSE_MODE_NONE)
CONF_FUSE_HARD_TRIP = "fuse_hard_trip"
DEFAULT_FUSE_HARD_TRIP = 10.0
GRID_ENTITY_KEYS = (
    CONF_GRID_POWER, CONF_GRID_EXPORT, CONF_GRID_IMPORT_ENERGY,
    CONF_GRID_EXPORT_ENERGY, CONF_OUTDOOR_TEMP, CONF_WEATHER,
)
HOUSE_NUMBER_KEYS = (CONF_MAIN_FUSE, CONF_FUSE_MARGIN, CONF_FUSE_HARD_TRIP)
HOUSE_BOOL_KEYS = (CONF_GRID_INVERT,)
HOUSE_CHOICE_KEYS = {CONF_FUSE_MODE: FUSE_MODES}
# EV Smart Charger's fuse timing (v2.26.0 / v2.56.0): an increase waits
# until the room has held this long; with a self-balancing battery a
# decrease waits for the battery's power sensor.
FUSE_INCREASE_DELAY_SECONDS = 60
FUSE_BATTERY_BALANCE_GRACE_SECONDS = 10

# Electricity price (v0.2.0).
CONF_PRICE_SENSOR = "price_sensor"
CONF_PRICE_ADDITION = "price_addition"  # per kWh, excl. VAT
CONF_PRICE_VAT = "price_vat"            # percent
# Buy and sell prices from their parts (v0.40.0, Configure -> Electricity price). Per
# kWh in the price sensor's currency. Buy parts with VAT, sell parts without.
CONF_BUY_MARKUP = "buy_markup"              # supplier markup, incl. VAT
CONF_BUY_GRID_FEE = "buy_grid_fee"          # grid fee, incl. VAT (high load)
CONF_BUY_GRID_FEE_LOW = "buy_grid_fee_low"  # empty = the same every hour
CONF_BUY_ENERGY_TAX = "buy_energy_tax"      # incl. VAT
CONF_SELL_BENEFIT_HIGH = "sell_grid_benefit_high"
CONF_SELL_BENEFIT_LOW = "sell_grid_benefit_low"
CONF_SELL_ADDITION = "sell_addition"
CONF_PEAK_MONTHS = "peak_months"            # ["11", "12", "1", ...]
CONF_PEAK_WEEKDAYS = "peak_weekdays"        # ["mon", ...]
CONF_PEAK_START = "peak_start"              # "06:00"
CONF_PEAK_END = "peak_end"                  # "22:00" ("24:00" = midnight)
CONF_PEAK_HOLIDAYS_LOW = "peak_holidays_low"
# Form defaults for a setup that never had prices (Swedish example:
# Tibber + Ellevio, November 2026). A setup from before v0.40.0 shows its
# own addition as the markup and zero for the rest, which keeps its price.
DEFAULT_PRICES_VAT = 25.0
DEFAULT_BUY_MARKUP = 0.125
DEFAULT_BUY_GRID_FEE = 0.26
DEFAULT_BUY_ENERGY_TAX = 0.45
DEFAULT_SELL_BENEFIT_HIGH = 0.063
DEFAULT_SELL_BENEFIT_LOW = 0.051
# Prices are re-read this often (and whenever the price sensor changes).
# The core Nord Pool service is only asked when a price is missing, on a
# new day or, from 12:45, at most this often until tomorrow's prices come
# (v0.55.0, ``price.price_read_due``).
PRICE_REFRESH_SECONDS = 10 * 60
# Quick re-reads while the price sensor is not ready at start (v0.12.0):
# every 30 s, at most 20 times (10 min), then the normal re-read.
PRICE_RETRY_SECONDS = 30
PRICE_RETRY_TRIES = 20

# Battery planner (v0.3.0, shadow mode: plans, never commands).
CONF_BATTERY_CAPACITY = "battery_capacity_kwh"   # 0 = no planner
CONF_BATTERY_MAX_POWER = "battery_max_kw"        # v0.3.0-v0.5.0: one limit for both
CONF_BATTERY_MAX_CHARGE = "battery_max_charge_kw"        # v0.6.0
CONF_BATTERY_MAX_DISCHARGE = "battery_max_discharge_kw"  # v0.6.0
# Planner settings. Since v0.6.0 these are number entities changed from the
# dashboard; a value stored in the config entry (v0.3.0-v0.5.0) is only the
# start value.
CONF_BATTERY_MIN_SOC = "battery_min_soc"         # percent the plan keeps
CONF_BATTERY_MAX_CYCLES = "battery_max_cycles"   # per calendar day, 0 = no limit
CONF_BATTERY_MIN_SPREAD = "battery_min_spread"   # per kWh, 0 = none
# Strategy settings (v0.43.0): the level Balanced Energy keeps for the house
# and the wear cost per kWh the battery sells.
CONF_BATTERY_RESERVE_SOC = "battery_reserve_soc"  # percent
CONF_BATTERY_WEAR_COST = "battery_wear_cost"      # per kWh sold from the battery
# Solar forecast: one sensor or a list (one per roof plane, v0.4.0), summed.
CONF_SOLAR_FORECAST_TODAY = "solar_forecast_today"        # kWh for today
CONF_SOLAR_FORECAST_TOMORROW = "solar_forecast_tomorrow"  # kWh for tomorrow
DEFAULT_BATTERY_CAPACITY = 0.0
DEFAULT_BATTERY_MAX_POWER = 0.0
DEFAULT_BATTERY_MIN_SOC = 10.0
# Fixed facts in the setup step.
BATTERY_NUMBER_KEYS = (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
)
# Settings changed from the dashboard (number entities).
PLANNER_SETTING_KEYS = (
    CONF_BATTERY_MIN_SOC,
    CONF_BATTERY_MAX_CYCLES,
    CONF_BATTERY_MIN_SPREAD,
    CONF_BATTERY_RESERVE_SOC,
    CONF_BATTERY_WEAR_COST,
)
SOLAR_FORECAST_KEYS = (CONF_SOLAR_FORECAST_TODAY, CONF_SOLAR_FORECAST_TOMORROW)
# The plan is computed again this often (and on a new hour or new prices).
PLAN_INTERVAL_SECONDS = 5 * 60
# House use before any hour has been measured, and the smallest weight a new
# hour gets in the estimate (per clock hour since v0.4.0, see load_profile.py).
DEFAULT_HOUSE_LOAD_KW = 1.0
LOAD_AVERAGE_WEIGHT = 0.2
# Past hours kept for plan against outcome.
PLAN_HISTORY_HOURS = 24

# Mode per device (v0.7.0). Read: PowerPilot only reads and shows. Shadow:
# it also plans and shows the plan. Control would send the plan to the
# device; it exists only as a value and is never offered or acted on yet.
DEVICE_MODE_READ = "read"
DEVICE_MODE_SHADOW = "shadow"
DEVICE_MODE_CONTROL = "control"
# The modes the user can pick (Control is hidden on purpose).
DEVICE_MODES_OFFERED = [DEVICE_MODE_READ, DEVICE_MODE_SHADOW]
# EV chargers (v0.16.0): Control is offered, so PowerPilot may set the
# charger's current and start / stop it. The home battery stays without.
EV_MODES_OFFERED = [DEVICE_MODE_READ, DEVICE_MODE_SHADOW, DEVICE_MODE_CONTROL]
# Heat pumps (v0.35.0, the maintainer's decision): Control only switches the
# Eco entity the user picked (Eco on expensive hours the battery can not
# cover). Nothing else is sent to the heat pump.
HP_MODES_OFFERED = [DEVICE_MODE_READ, DEVICE_MODE_SHADOW, DEVICE_MODE_CONTROL]
DEFAULT_DEVICE_MODE = DEVICE_MODE_READ

# Heat pump (generic, read only). Every role is an entity the user picks.
CONF_HP_RUNNING = "heat_pump_running"
CONF_HP_ECO = "heat_pump_eco"
CONF_HP_INDOOR = "heat_pump_indoor_temp"
CONF_HP_OUTDOOR = "heat_pump_outdoor_temp"
CONF_HP_POWER = "heat_pump_power"
CONF_HP_ENERGY = "heat_pump_energy"
# A current sensor (A) for a heat pump without a power sensor or energy
# meter (v0.97.0): power = current x 230 V x phases x power factor.
CONF_HP_CURRENT = "heat_pump_current"
CONF_HP_PHASES = "heat_pump_phases"
CONF_HP_POWER_FACTOR = "heat_pump_power_factor"
DEFAULT_HP_PHASES = 3
DEFAULT_HP_POWER_FACTOR = 0.95
# The entity Control switches to Eco (v0.35.0): a switch / input_boolean
# (on = Eco), a select / input_select with an option containing "eco" or a
# climate entity with an Eco preset, from the heat pump's own integration.
CONF_HP_ECO_CONTROL = "heat_pump_eco_control"
# The entity Control turns on / off by the schedule (v0.39.0): a switch /
# input_boolean or a climate entity (HVAC mode off and back).
CONF_HP_POWER_CONTROL = "heat_pump_power_control"

HEAT_PUMP_KEYS = (
    CONF_HP_RUNNING,
    CONF_HP_ECO,
    CONF_HP_INDOOR,
    CONF_HP_OUTDOOR,
    CONF_HP_POWER,
    CONF_HP_CURRENT,
    CONF_HP_ENERGY,
    CONF_HP_ECO_CONTROL,
    CONF_HP_POWER_CONTROL,
)
HP_NUMBER_KEYS = (CONF_HP_PHASES, CONF_HP_POWER_FACTOR)

# Entity domains offered per role in the setup.
HP_RUNNING_DOMAINS = ["switch", "binary_sensor", "input_boolean", "sensor"]
HP_ECO_DOMAINS = ["switch", "binary_sensor", "input_boolean", "select", "sensor"]
HP_ECO_CONTROL_DOMAINS = ["switch", "input_boolean", "select", "input_select", "climate"]
HP_POWER_CONTROL_DOMAINS = ["switch", "input_boolean", "climate"]
SENSOR_DOMAINS = ["sensor"]

# Heat pump states published by the status sensor.
# A heat pump drawing at least this much is running (v0.14.1).
HP_RUNNING_W = 300.0
HP_STATE_OFF = "off"
HP_STATE_ON = "on"
HP_STATE_ECO = "eco"          # Eco and running
HP_STATE_ECO_OFF = "eco_off"  # Eco, standing still (v0.37.0: was "off")
HP_STATE_UNKNOWN = "unknown"

# Without a power sensor the power is derived from the energy meter. The meter
# only steps in whole increments, so the last derived value is kept until the
# next step; after this long without a step the pump is taken as idle.
HP_DERIVED_POWER_TIMEOUT_SECONDS = 15 * 60
# Backstop re-evaluation (the entities are also tracked for every change).
UPDATE_INTERVAL_SECONDS = 60
# A state change of a mapped entity refreshes the hub at most this often
# (v0.55.0): sensors that update every second or two would otherwise work
# out every plan and write every PowerPilot sensor each time. While an EV
# charger in Control is charging or wants to charge every change refreshes
# at once, so the main fuse is followed as before.
REFRESH_MIN_SECONDS = 2.0


def has_heat_pump(config: dict) -> bool:
    """A heat pump is configured when its running entity is mapped."""
    return bool(config.get(CONF_HP_RUNNING))


# Devices (v0.8.0): a list in the config entry, like the cars in EV Smart
# Charger. Each device has a name, a type, a slug (fixed when it is added;
# entity ids are built from it) and the entities of its type.
CONF_DEVICES = "devices"
CONF_DEVICE_NAME = "name"
CONF_DEVICE_TYPE = "type"
CONF_DEVICE_SLUG = "slug"
DEVICE_TYPE_HEAT_PUMP = "heat_pump"
DEVICE_TYPE_EV_CHARGER = "ev_charger"
DEVICE_TYPE_OTHER = "other"
# Solar and the home battery are devices since v0.13.0.
DEVICE_TYPE_SOLAR = "solar"
DEVICE_TYPE_BATTERY = "battery"
# A car (v0.17.0, the car profiles of EV Smart Charger): its own level,
# charge limit, battery size and, for automatic selection, where it is and
# whether it is plugged in. Chargers charge the car chosen on them.
DEVICE_TYPE_CAR = "car"
DEVICE_TYPES = [
    DEVICE_TYPE_SOLAR,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_HEAT_PUMP,
    DEVICE_TYPE_EV_CHARGER,
    DEVICE_TYPE_CAR,
    DEVICE_TYPE_OTHER,
]
# Entities of an EV charger or another device.
CONF_DEVICE_POWER = "device_power"
CONF_DEVICE_ENERGY = "device_energy"
# Solar (v0.86.0): an energy sensor that starts over each day, beside the
# lifetime total (``device_energy``); either or both (``solar_meters``).
CONF_SOLAR_ENERGY_TODAY = "solar_energy_today"
CONF_CHARGER_STATUS = "charger_status"
# PowerPilot's own EV charging (v0.16.0): the charger's current setting and
# on / off, and fixed facts. Since v0.17.0 (like EV Smart Charger) the
# charger is a Tuya or generic model, turned on / off with a switch or with
# start / stop buttons, its current set with a number or a select; the car's
# level and battery size moved to the car devices.
CONF_CAR_SOC = "car_soc"
CONF_CHARGER_CURRENT = "charger_current"
CONF_CHARGER_SWITCH = "charger_switch"
CONF_CAR_CAPACITY = "car_capacity"      # v0.16.0 only: moved to the car
CONF_CHARGER_PHASES = "charger_phases"
CONF_CHARGER_MIN_A = "charger_min_a"
CONF_CHARGER_MAX_A = "charger_max_a"
CONF_CHARGER_START_BUTTON = "charger_start_button"
CONF_CHARGER_STOP_BUTTON = "charger_stop_button"
CONF_CHARGER_MODEL = "charger_model"
CONF_CHARGING_POWER_L2 = "charging_power_l2"
CONF_CHARGING_POWER_L3 = "charging_power_l3"
CONF_CHARGER_CURRENTS = ("charger_current_l1", "charger_current_l2", "charger_current_l3")
CHARGER_MODEL_GENERIC = "generic"
CHARGER_MODEL_TUYA = "tuya"
CHARGER_MODELS = (CHARGER_MODEL_GENERIC, CHARGER_MODEL_TUYA)
# Tuya chargers take only these currents (EV Smart Charger's levels).
TUYA_AMP_LEVELS = (6, 8, 10, 13, 16, 20, 24, 32)
EV_NUMBER_KEYS = (CONF_CHARGER_PHASES, CONF_CHARGER_MIN_A, CONF_CHARGER_MAX_A)
EV_CHOICE_KEYS = {CONF_CHARGER_MODEL: CHARGER_MODELS}
# A car's entities and its battery size (v0.17.0).
CONF_CAR_SOC_LIMIT = "car_soc_limit"
CONF_CAR_LOCATION = "car_location"
CONF_CAR_CONNECTION = "car_connection"
CONF_CAR_BATTERY = "car_battery_kwh"
DEFAULT_CAR_BATTERY = 60.0
CAR_KEYS = (CONF_CAR_SOC, CONF_CAR_SOC_LIMIT, CONF_CAR_LOCATION, CONF_CAR_CONNECTION)
CAR_NUMBER_KEYS = (CONF_CAR_BATTERY,)
# A charger with a car level of v0.16.0 becomes this car (v0.17.0).
LEGACY_CAR_NAME = "Car"
LEGACY_CAR_SLUG = "car"
# The profile without sensors that is always there (EV Smart Charger's guest).
GUEST_CAR = "Guest"
RESERVED_CAR_NAMES = frozenset({"guest", "gäst", "gast"})
CAR_LOCATION_HOME_STATES = frozenset({"home"})
CAR_CONNECTED_STATES = frozenset({"connected", "on", "plugged_in", "plugged"})
# Hours a car without a level (the guest) is planned on: the cheapest.
GUEST_HOURS = 5
DEVICE_TYPE_KEYS = {
    DEVICE_TYPE_HEAT_PUMP: HEAT_PUMP_KEYS,
    # Total-or-L1 fields are followed by their L2 and L3 (v0.29.0).
    DEVICE_TYPE_EV_CHARGER: (
        CONF_DEVICE_POWER,
        CONF_CHARGING_POWER_L2,
        CONF_CHARGING_POWER_L3,
        *CONF_CHARGER_CURRENTS,
        CONF_CHARGER_STATUS,
        CONF_DEVICE_ENERGY,
        CONF_CHARGER_CURRENT,
        CONF_CHARGER_SWITCH,
        CONF_CHARGER_START_BUTTON,
        CONF_CHARGER_STOP_BUTTON,
    ),
    DEVICE_TYPE_CAR: CAR_KEYS,
    DEVICE_TYPE_OTHER: (CONF_DEVICE_POWER, CONF_DEVICE_ENERGY),
    DEVICE_TYPE_SOLAR: (CONF_SOLAR_POWER, CONF_SOLAR_ENERGY_TODAY, CONF_DEVICE_ENERGY),
    # The power sensor is the total or L1, then L2 and L3 (v0.29.0). The
    # first phase key is only kept for setups of v0.18.0-v0.28.0, which had
    # three phase sensors beside the total (shown only when it is set).
    DEVICE_TYPE_BATTERY: (
        CONF_BATTERY_POWER, *CONF_BATTERY_PHASE_POWERS, CONF_BATTERY_SOC,
        CONF_BATTERY_CHARGE_ENERGY, CONF_BATTERY_DISCHARGE_ENERGY,
    ),
}
# Besides single entities (v0.13.0): entity lists, on / off facts and numbers.
DEVICE_TYPE_LIST_KEYS = {DEVICE_TYPE_SOLAR: SOLAR_FORECAST_KEYS}
DEVICE_TYPE_BOOL_KEYS = {
    DEVICE_TYPE_BATTERY: (
        CONF_BATTERY_INVERT, CONF_BATTERY_SELF_BALANCING, CONF_BATTERY_PHASE_INVERT,
    ),
}
# A choice among fixed values (v0.17.0: the charger model).
DEVICE_TYPE_CHOICE_KEYS = {DEVICE_TYPE_EV_CHARGER: EV_CHOICE_KEYS}
DEVICE_TYPE_NUMBER_KEYS = {
    DEVICE_TYPE_HEAT_PUMP: HP_NUMBER_KEYS,
    DEVICE_TYPE_BATTERY: BATTERY_NUMBER_KEYS,
    DEVICE_TYPE_EV_CHARGER: EV_NUMBER_KEYS,
    DEVICE_TYPE_CAR: CAR_NUMBER_KEYS,
}


# Solar and battery set up in the house / battery steps (v0.2.0-v0.12.0)
# become the devices "Solar" and "Battery" (v0.13.0). Once the device list
# has been saved this marker is set and the old keys are cleared.
CONF_HOUSE_DEVICES_MOVED = "house_devices_moved"
LEGACY_SOLAR_SLUG = "solar"
LEGACY_SOLAR_NAME = "Solar"
LEGACY_BATTERY_SLUG = "battery"
LEGACY_BATTERY_NAME = "Battery"
LEGACY_SOLAR_KEYS = (CONF_SOLAR_POWER,) + SOLAR_FORECAST_KEYS
LEGACY_BATTERY_KEYS = (
    CONF_BATTERY_POWER,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_SOC,
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_MAX_POWER,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
)
# Below this a battery rests / solar is idle (meter noise).
FLOW_IDLE_W = 30.0
# The heat pump of v0.1.0-v0.7.0 becomes a device with this slug, so its
# entity ids (sensor.powerpilot_heat_pump_*) stay the same.
LEGACY_HEAT_PUMP_SLUG = "heat_pump"
LEGACY_HEAT_PUMP_NAME = "Heat pump"
# Device states published by the status sensor (besides the heat pump's).
# Above this power a charger charges / another device runs.
CHARGER_CHARGING_W = 100.0
DEVICE_ON_W = 5.0


def battery_powers(config: dict) -> tuple[float, float]:
    """(largest charge kW, largest discharge kW).

    A direction without its own value uses the single limit from v0.3.0-v0.5.0.
    """
    shared = float(config.get(CONF_BATTERY_MAX_POWER) or 0)

    def pick(key: str) -> float:
        value = config.get(key)
        return shared if value is None else float(value or 0)

    return pick(CONF_BATTERY_MAX_CHARGE), pick(CONF_BATTERY_MAX_DISCHARGE)


def has_planner(config: dict) -> bool:
    """The battery planner runs with a size, a power, a level and prices."""
    charge, discharge = battery_powers(config)
    return bool(
        float(config.get(CONF_BATTERY_CAPACITY) or 0) > 0
        and charge > 0
        and discharge > 0
        and config.get(CONF_BATTERY_SOC)
        and config.get(CONF_PRICE_SENSOR)
    )


def entity_list(value) -> list[str]:
    """One entity id, a list of them or nothing, as a list of ids."""
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple)):
        return [v for v in value if isinstance(v, str) and v]
    return []

# The house picture on the PowerPilot page: the 3D house (v0.72.0) with a
# label at each part and the charger's session in the picture, and Neon
# glass (v0.82.0, default): the 3D house's places as a glass house on a
# lit floor with flows of light. The gabled house (v0.20.0) and the villa
# (v0.21.0) were removed in v0.84.0: a saved pick of them restores as the
# default.
HOUSE_STYLE_NEON = "neon"
HOUSE_STYLE_ISO = "iso"
HOUSE_STYLES = (HOUSE_STYLE_NEON, HOUSE_STYLE_ISO)
# The price chart's resolution (v0.65.0): hourly prices or the quarter-hour
# prices the price sensor gives. Only the page reads it.
PRICE_RESOLUTION_HOUR = "hour"
PRICE_RESOLUTION_QUARTER = "quarter"
PRICE_RESOLUTIONS = (PRICE_RESOLUTION_HOUR, PRICE_RESOLUTION_QUARTER)
# What the price charts show (v0.94.0, ``select.powerpilot_price_chart_basis``,
# only the page reads it): the buy price with its parts, or the plain spot
# price from the price sensor (Nord Pool: without VAT).
PRICE_BASIS_BUY = "buy"
PRICE_BASIS_SPOT = "spot"
PRICE_BASES = (PRICE_BASIS_BUY, PRICE_BASIS_SPOT)
# The house picture's heading has its own choice of the same two (v0.127.0,
# ``select.powerpilot_house_price_basis``), apart from the price charts'.

# Notifications to the mobile app (v0.22.0): the notify services picked
# under Configure -> Notifications (e.g. "mobile_app_pixel").
CONF_NOTIFY_SERVICES = "notify_services"
