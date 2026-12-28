"""Config flow for PowerPilot.

Steps (v0.122.0): name -> electricity price (the sensor, then the buy and
sell parts) -> grid (meter and weather) -> main fuse -> devices -> phones.
Everything is optional: PowerPilot shows what is mapped.

Long forms are split in groups (``FORM_GROUPS``), a group for special cases
folded until something in it is picked. Home Assistant has such groups
(``section``) since 2024.7; an older one shows the same fields in the same
order without them. A group's answers come nested: ``flatten`` them first.

Devices (v0.8.0) work like the cars in EV Smart Charger: a list where a
device is added (type and name -> that type's entities), changed or removed.
Since v0.13.0 solar and the home battery are devices too (the battery with
its size and powers), so nothing needs solar or a battery.

The options flow opens with a menu with the same parts, each on its own; all
store the result in ``entry.options``.
"""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

try:
    from homeassistant.data_entry_flow import section
except ImportError:  # before Home Assistant 2024.7
    section = None

from .const import (
    CONF_NOTIFY_SERVICES,
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
    CONF_BATTERY_POWER,
    CONF_BATTERY_SOC,
    CONF_BATTERY_CHARGE_ENERGY,
    CONF_BATTERY_DISCHARGE_ENERGY,
    CONF_HOUSE_DEVICES_MOVED,
    CONF_OUTDOOR_TEMP,
    CONF_WEATHER,
    CONF_CHARGER_STATUS,
    CONF_DEVICE_ENERGY,
    CONF_SOLAR_ENERGY_TODAY,
    CONF_DEVICE_NAME,
    CONF_DEVICE_POWER,
    CONF_DEVICE_SLUG,
    CONF_DEVICE_TYPE,
    CONF_DEVICES,
    CONF_GRID_EXPORT,
    CONF_GRID_EXPORT_ENERGY,
    CONF_GRID_IMPORT_ENERGY,
    CONF_GRID_INVERT,
    CONF_GRID_POWER,
    CONF_HP_ECO,
    CONF_HP_ECO_CONTROL,
    CONF_HP_POWER_CONTROL,
    CONF_HP_ENERGY,
    CONF_HP_INDOOR,
    CONF_HP_OUTDOOR,
    CONF_HP_POWER,
    CONF_HP_CURRENT,
    CONF_HP_PHASES,
    CONF_HP_POWER_FACTOR,
    DEFAULT_HP_PHASES,
    DEFAULT_HP_POWER_FACTOR,
    CONF_HP_RUNNING,
    CONF_PRICE_ADDITION,
    CONF_PRICE_SENSOR,
    CONF_PRICE_VAT,
    CONF_BUY_ENERGY_TAX,
    CONF_BUY_GRID_FEE,
    CONF_BUY_GRID_FEE_LOW,
    CONF_BUY_MARKUP,
    CONF_PEAK_END,
    CONF_PEAK_HOLIDAYS_LOW,
    CONF_PEAK_MONTHS,
    CONF_PEAK_START,
    CONF_PEAK_WEEKDAYS,
    CONF_SELL_ADDITION,
    CONF_SELL_BENEFIT_HIGH,
    CONF_SELL_BENEFIT_LOW,
    DEFAULT_BUY_ENERGY_TAX,
    DEFAULT_BUY_GRID_FEE,
    DEFAULT_BUY_MARKUP,
    DEFAULT_PRICES_VAT,
    DEFAULT_SELL_BENEFIT_HIGH,
    DEFAULT_SELL_BENEFIT_LOW,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_SELF_BALANCING,
    CONF_SOLAR_POWER,
    SOLAR_FORECAST_KEYS,
    DEFAULT_BATTERY_CAPACITY,
    DEFAULT_BATTERY_MAX_POWER,
    DEFAULT_NAME,
    DEVICE_TYPE_BOOL_KEYS,
    DEVICE_TYPE_KEYS,
    DEVICE_TYPE_LIST_KEYS,
    DEVICE_TYPE_NUMBER_KEYS,
    DEVICE_TYPES,
    DOMAIN,
    HEAT_PUMP_KEYS,
    HOUSE_BOOL_KEYS,
    GRID_ENTITY_KEYS,
    HP_ECO_DOMAINS,
    HP_ECO_CONTROL_DOMAINS,
    HP_POWER_CONTROL_DOMAINS,
    HP_RUNNING_DOMAINS,
    LEGACY_BATTERY_KEYS,
    LEGACY_SOLAR_KEYS,
    SENSOR_DOMAINS,
    entity_list,
    CONF_CHARGER_PHASES,
    CONF_CHARGER_MODEL,
    CONF_CHARGER_START_BUTTON,
    CONF_CHARGER_STOP_BUTTON,
    CONF_CHARGING_POWER_L2,
    CONF_CHARGING_POWER_L3,
    CONF_CHARGER_CURRENTS,
    DEVICE_TYPE_CAR,
    DEVICE_TYPE_CHOICE_KEYS,
    CONF_CHARGER_MIN_A,
    CONF_CHARGER_MAX_A,
    CONF_CAR_SOC,
    CONF_CAR_SOC_LIMIT,
    CONF_CAR_LOCATION,
    CONF_CAR_CONNECTION,
    CONF_CAR_BATTERY,
    DEFAULT_CAR_BATTERY,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_SWITCH,
    CONF_MAIN_FUSE,
    CONF_FUSE_MARGIN,
    CONF_PHASE_CURRENTS,
    CONF_PHASE_EXPORTS,
    CONF_PHASE_POWERS,
    DEFAULT_FUSE_MARGIN,
    HOUSE_NUMBER_KEYS,
    CONF_FUSE_MODE,
    CONF_FUSE_HARD_TRIP,
    DEFAULT_FUSE_HARD_TRIP,
    FUSE_MODES,
    FUSE_MODE_ADJUST,
    HOUSE_CHOICE_KEYS,
    CONF_BATTERY_PHASE_INVERT,
    CONF_BATTERY_PHASE_POWERS,
)
from .grid_energy import energy_dashboard_grid
from .price import WEEKDAY_KEYS, price_settings
from .device_colors import (
    COLOR_NAMES,
    COLOR_TYPES,
    CONF_DEVICE_COLOR,
    free_color,
    valid_color,
)
from .entities_now import candidate, candidates
from .entity_fit import Candidate, fitting, wrong_picks, wrong_text
from .devices import (
    clean_device,
    device_errors,
    devices_from_config,
    make_slug,
    name_error,
    type_error,
)

_BATTERY_NUMBERS = {
    CONF_BATTERY_CAPACITY: (DEFAULT_BATTERY_CAPACITY, 0, 100, 0.1),
    CONF_BATTERY_MAX_CHARGE: (DEFAULT_BATTERY_MAX_POWER, 0, 50, 0.1),
    CONF_BATTERY_MAX_DISCHARGE: (DEFAULT_BATTERY_MAX_POWER, 0, 50, 0.1),
    # An EV charger's fixed facts (v0.16.0).
    CONF_CHARGER_PHASES: (3, 1, 3, 1),
    CONF_CHARGER_MIN_A: (6, 1, 32, 1),
    CONF_CHARGER_MAX_A: (16, 1, 80, 1),
    # A heat pump's current sensor turned into power (v0.97.0).
    CONF_HP_PHASES: (DEFAULT_HP_PHASES, 1, 3, 1),
    CONF_HP_POWER_FACTOR: (DEFAULT_HP_POWER_FACTOR, 0.5, 1, 0.01),
    # A car's battery size (v0.17.0).
    CONF_CAR_BATTERY: (DEFAULT_CAR_BATTERY, 0, 200, 0.5),
}

_DOMAINS = {
    CONF_HP_RUNNING: HP_RUNNING_DOMAINS,
    CONF_HP_ECO: HP_ECO_DOMAINS,
    CONF_HP_ECO_CONTROL: HP_ECO_CONTROL_DOMAINS,
    CONF_HP_POWER_CONTROL: HP_POWER_CONTROL_DOMAINS,
    CONF_HP_INDOOR: SENSOR_DOMAINS,
    CONF_HP_OUTDOOR: SENSOR_DOMAINS,
    CONF_HP_POWER: SENSOR_DOMAINS,
    CONF_HP_ENERGY: SENSOR_DOMAINS,
    CONF_HP_CURRENT: SENSOR_DOMAINS,
    CONF_DEVICE_POWER: SENSOR_DOMAINS,
    CONF_DEVICE_ENERGY: SENSOR_DOMAINS,
    CONF_SOLAR_ENERGY_TODAY: SENSOR_DOMAINS,
    CONF_CHARGER_STATUS: ["sensor", "binary_sensor", "select"],
    CONF_SOLAR_POWER: SENSOR_DOMAINS,
    CONF_BATTERY_POWER: SENSOR_DOMAINS,
    **{key: SENSOR_DOMAINS for key in CONF_BATTERY_PHASE_POWERS},
    CONF_BATTERY_SOC: ["sensor", "number", "input_number"],
    CONF_BATTERY_CHARGE_ENERGY: SENSOR_DOMAINS,
    CONF_BATTERY_DISCHARGE_ENERGY: SENSOR_DOMAINS,
    CONF_CAR_SOC: ["sensor", "number", "input_number"],
    CONF_CHARGER_CURRENT: ["number", "input_number", "select", "input_select"],
    CONF_CHARGER_SWITCH: ["switch", "input_boolean"],
    CONF_CHARGER_START_BUTTON: ["button", "input_button"],
    CONF_CHARGER_STOP_BUTTON: ["button", "input_button"],
    CONF_CHARGING_POWER_L2: SENSOR_DOMAINS,
    CONF_CHARGING_POWER_L3: SENSOR_DOMAINS,
    **{key: SENSOR_DOMAINS for key in CONF_CHARGER_CURRENTS},
    CONF_CAR_SOC_LIMIT: ["sensor", "number", "input_number"],
    CONF_CAR_LOCATION: ["device_tracker", "person"],
    CONF_CAR_CONNECTION: ["sensor", "binary_sensor"],
}

# Labels in the device list and the type picker (selector labels cannot be
# translated in Home Assistant 2023.1).
_DEVICE_ACTION = "action"
_LABELS = {
    "en": {
        "done": "Done",
        "save": "Save",
        "add": "Add a device",
        "edit": "Change {name}",
        "remove": "Remove {name}",
        "heat_pump": "Heat pump",
        "ev_charger": "EV charger",
        "car": "Car",
        "solar": "Solar panels",
        "battery": "Home battery",
        "other": "Other",
        "none": "No devices yet.",
        "add_car": "Add a car",
        "no_cars": "No cars yet. Without a car the charger charges the guest.",
        "generic": "Generic (1 A steps, lowers the current while charging)",
        "tuya": "Tuya (6, 8, 10, 13, 16, 20, 24, 32 A; stop, set, start to lower)",
        "color_orange": "Orange",
        "color_pink": "Pink",
        "color_blue": "Blue",
        "color_sand": "Sand",
        "color_lime": "Lime",
        "color_grey": "Grey",
        "fuse_adjust": "Show and limit the chargers",
        "fuse_display": "Only show (the chargers are not limited)",
        "fuse_none": "Off",
        "months": ["January", "February", "March", "April", "May", "June", "July",
                   "August", "September", "October", "November", "December"],
        "weekdays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                     "Saturday", "Sunday"],
    },
    "sv": {
        "done": "Klar",
        "save": "Spara",
        "add": "Lägg till enhet",
        "edit": "Ändra {name}",
        "remove": "Ta bort {name}",
        "heat_pump": "Värmepump",
        "ev_charger": "Elbilsladdare",
        "car": "Bil",
        "solar": "Solceller",
        "battery": "Hemmabatteri",
        "other": "Annat",
        "none": "Inga enheter än.",
        "add_car": "Lägg till bil",
        "no_cars": "Inga bilar än. Utan bil laddar laddaren gästen.",
        "generic": "Generisk (steg om 1 A, sänker strömmen under laddning)",
        "tuya": "Tuya (6, 8, 10, 13, 16, 20, 24, 32 A; stopp, ändra, start för att sänka)",
        "color_orange": "Orange",
        "color_pink": "Rosa",
        "color_blue": "Blå",
        "color_sand": "Sand",
        "color_lime": "Lime",
        "color_grey": "Grå",
        "fuse_adjust": "Visa och begränsa laddarna",
        "fuse_display": "Bara visa (laddarna begränsas inte)",
        "fuse_none": "Av",
        "months": ["januari", "februari", "mars", "april", "maj", "juni", "juli",
                   "augusti", "september", "oktober", "november", "december"],
        "weekdays": ["måndag", "tisdag", "onsdag", "torsdag", "fredag",
                     "lördag", "söndag"],
    },
}


# Fields a device can not do without (v0.27.0): Home Assistant marks them
# with an asterisk. Fields where one of two is needed carry " *" in their
# label and say so in their description (strings / translations).
REQUIRED_KEYS = (CONF_HP_RUNNING,)

_LOGGER = logging.getLogger(__name__)

# The main fuse's sensors per phase.
PHASE_KEYS = CONF_PHASE_CURRENTS + CONF_PHASE_POWERS + CONF_PHASE_EXPORTS

# The forms' groups (v0.122.0) in order: name -> (fields, folded until one of
# its entities or boxes is set). A field in no group comes last, on its own.
# Names and texts: ``sections`` in strings / translations.
FORM_GROUPS: dict[str, dict[str, tuple[tuple[str, ...], bool]]] = {
    "grid": {
        "group_meter": ((
            CONF_GRID_POWER, CONF_GRID_EXPORT, CONF_GRID_INVERT,
            CONF_GRID_IMPORT_ENERGY, CONF_GRID_EXPORT_ENERGY,
        ), False),
        "group_weather": ((CONF_WEATHER, CONF_OUTDOOR_TEMP), False),
    },
    "fuse": {
        "group_fuse": ((
            CONF_MAIN_FUSE, CONF_FUSE_MODE, CONF_FUSE_MARGIN, CONF_FUSE_HARD_TRIP,
        ), False),
        "group_phases": (PHASE_KEYS, False),
    },
    "device_solar": {
        "group_power": ((CONF_SOLAR_POWER, CONF_DEVICE_ENERGY), False),
        "group_forecast": (SOLAR_FORECAST_KEYS, False),
        "group_today": ((CONF_SOLAR_ENERGY_TODAY,), True),
    },
    "device_battery": {
        "group_power": ((CONF_BATTERY_SOC, CONF_BATTERY_POWER, CONF_BATTERY_INVERT), False),
        "group_size": ((
            CONF_BATTERY_CAPACITY, CONF_BATTERY_MAX_CHARGE, CONF_BATTERY_MAX_DISCHARGE,
        ), False),
        "group_energy": ((CONF_BATTERY_CHARGE_ENERGY, CONF_BATTERY_DISCHARGE_ENERGY), False),
        "group_phases": ((
            *CONF_BATTERY_PHASE_POWERS, CONF_BATTERY_PHASE_INVERT, CONF_BATTERY_SELF_BALANCING,
        ), True),
    },
    "device_heat_pump": {
        "group_power": ((CONF_HP_RUNNING, CONF_HP_POWER, CONF_HP_ENERGY), False),
        "group_temperature": ((CONF_HP_INDOOR, CONF_HP_OUTDOOR), False),
        "group_control": ((CONF_HP_ECO_CONTROL, CONF_HP_POWER_CONTROL), False),
        "group_current": ((CONF_HP_CURRENT, CONF_HP_PHASES, CONF_HP_POWER_FACTOR), True),
        "group_eco": ((CONF_HP_ECO,), True),
    },
    "device_ev_charger": {
        "group_power": ((CONF_CHARGER_STATUS, CONF_DEVICE_POWER, CONF_DEVICE_ENERGY), False),
        "group_model": ((
            CONF_CHARGER_MODEL, CONF_CHARGER_PHASES, CONF_CHARGER_MIN_A, CONF_CHARGER_MAX_A,
        ), False),
        "group_control": ((
            CONF_CHARGER_CURRENT, CONF_CHARGER_SWITCH,
            CONF_CHARGER_START_BUTTON, CONF_CHARGER_STOP_BUTTON,
        ), False),
        "group_phases": ((
            CONF_CHARGING_POWER_L2, CONF_CHARGING_POWER_L3, *CONF_CHARGER_CURRENTS,
        ), True),
    },
}


def _entity_selector(
    key: str, current: dict, domains: list[str], items: list[Candidate] | None,
    multiple: bool = False,
) -> selector.EntitySelector:
    """Lists only what fits the field (v0.126.0, ``entity_fit``): the domains
    and, where the field has a unit, the entities with one it can read.
    ``items``: every entity now; None = only the domains."""
    config: dict[str, Any] = {"domain": domains}
    if multiple:
        config["multiple"] = True
    listed = None if items is None else fitting(key, domains, items, current.get(key))
    if listed is not None:
        config["include_entities"] = listed
    return selector.EntitySelector(selector.EntitySelectorConfig(**config))


def _entity_field(
    key: str, current: dict, domains: list[str], required: bool = False,
    items: list[Candidate] | None = None,
) -> tuple:
    value = current.get(key)
    description = {"suggested_value": value} if value else None
    marker = vol.Required if required else vol.Optional
    return (
        marker(key, description=description),
        _entity_selector(key, current, domains, items),
    )


def flatten(user_input: dict) -> dict:
    """The answers without their groups (v0.122.0)."""
    out: dict[str, Any] = {}
    for key, value in user_input.items():
        if isinstance(value, dict) and str(key).startswith("group_"):
            out.update(value)
        else:
            out[key] = value
    return out


def grouped_schema(
    form: str, fields: dict[Any, Any], current: dict, errors: dict | None = None,
    make_section=None,
) -> vol.Schema:
    """A form's fields in its groups' order, in groups where Home Assistant
    has them. A folded group opens when one of its entities or boxes is set
    or its answer was wrong. ``make_section``: ``section``, given by tests."""
    make_section = make_section or section
    by_key = {str(marker): marker for marker in fields}
    out: dict[Any, Any] = {}
    for name, (keys, folded) in FORM_GROUPS.get(form, {}).items():
        inner = {by_key[k]: fields[by_key.pop(k)] for k in keys if k in by_key}
        if not inner:
            continue
        if make_section is None:
            out.update(inner)
            continue
        used = any(
            (errors or {}).get(str(marker))
            or current.get(str(marker)) and not isinstance(sel, selector.NumberSelector)
            for marker, sel in inner.items()
        )
        out[vol.Required(name)] = make_section(
            vol.Schema(inner), {"collapsed": folded and not used}
        )
    out.update({marker: fields[marker] for marker in by_key.values()})
    return vol.Schema(out)


def form_errors(form: str, errors: dict[str, str]) -> dict[str, str]:
    """Home Assistant shows no error at a field inside a group: such an
    error goes above the form (the texts name the field)."""
    if section is None:
        return errors
    inside = {k for keys, _folded in FORM_GROUPS.get(form, {}).values() for k in keys}
    return {("base" if key in inside else key): text for key, text in errors.items()}


def grid_schema(current: dict | None = None, items: list[Candidate] | None = None) -> vol.Schema:
    """The grid meter and the weather."""
    current = current or {}
    fields: dict[Any, Any] = {}
    for key in (CONF_GRID_POWER, CONF_GRID_EXPORT):
        marker, sel = _entity_field(key, current, SENSOR_DOMAINS, items=items)
        fields[marker] = sel
    fields[vol.Optional(CONF_GRID_INVERT, default=bool(current.get(CONF_GRID_INVERT)))] = (
        selector.BooleanSelector()
    )
    # The grid's energy meters (v0.33.0): bought and sold from them.
    for key in (CONF_GRID_IMPORT_ENERGY, CONF_GRID_EXPORT_ENERGY):
        marker, sel = _entity_field(key, current, SENSOR_DOMAINS, items=items)
        fields[marker] = sel
    # The house use follows the outdoor temperature (v0.14.0).
    marker, sel = _entity_field(CONF_OUTDOOR_TEMP, current, SENSOR_DOMAINS, items=items)
    fields[marker] = sel
    marker, sel = _entity_field(CONF_WEATHER, current, ["weather"])
    fields[marker] = sel
    return grouped_schema("grid", fields, current)


def fuse_schema(
    current: dict | None = None, labels: dict | None = None,
    items: list[Candidate] | None = None,
) -> vol.Schema:
    """The main fuse, on its own page since v0.122.0."""
    current = current or {}
    fields: dict[Any, Any] = {}
    # The main fuse (v0.16.0): size 0 = no load balancing; the mode and the
    # hard limit (v0.18.0).
    mode = current.get(CONF_FUSE_MODE)
    fields[vol.Required(CONF_FUSE_MODE, default=mode if mode in FUSE_MODES else FUSE_MODE_ADJUST)] = (
        selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[{"value": m, "label": (labels or {}).get(f"fuse_{m}", m)} for m in FUSE_MODES],
                mode=selector.SelectSelectorMode.LIST,
            )
        )
    )
    for key, default, high, step in (
        (CONF_MAIN_FUSE, 0, 200, 1),
        (CONF_FUSE_MARGIN, DEFAULT_FUSE_MARGIN, 20, 0.5),
        (CONF_FUSE_HARD_TRIP, DEFAULT_FUSE_HARD_TRIP, 30, 1),
    ):
        value = current.get(key)
        fields[vol.Optional(key, default=default if value is None else value)] = (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=high, step=step, mode=selector.NumberSelectorMode.BOX
                )
            )
        )
    for key in PHASE_KEYS:
        marker, sel = _entity_field(key, current, SENSOR_DOMAINS, items=items)
        fields[marker] = sel
    return grouped_schema("fuse", fields, current)


async def async_energy_prefill(hass, current: dict) -> dict:
    """The grid's energy meters from the Energy dashboard (v0.33.0), as
    suggestions where the setup has never had the field (a field cleared on
    purpose is stored as None and stays empty)."""
    if all(key in current for key in (CONF_GRID_IMPORT_ENERGY, CONF_GRID_EXPORT_ENERGY)):
        return current
    if "energy" not in hass.config.components:
        return current
    try:
        from homeassistant.components.energy.data import async_get_manager

        manager = await async_get_manager(hass)
        imp, exp = energy_dashboard_grid(manager.data)
    except Exception:  # noqa: BLE001 - a suggestion only
        _LOGGER.debug("The Energy dashboard's grid meters were not read", exc_info=True)
        return current
    out = dict(current)
    for key, value in ((CONF_GRID_IMPORT_ENERGY, imp), (CONF_GRID_EXPORT_ENERGY, exp)):
        if key not in out and value:
            out[key] = value
    return out


def normalize_grid(user_input: dict) -> dict:
    data: dict[str, Any] = {key: user_input.get(key) or None for key in GRID_ENTITY_KEYS}
    for key in HOUSE_BOOL_KEYS:
        data[key] = bool(user_input.get(key))
    return data


def normalize_fuse(user_input: dict) -> dict:
    data: dict[str, Any] = {key: user_input.get(key) or None for key in PHASE_KEYS}
    for key in HOUSE_NUMBER_KEYS:
        try:
            data[key] = max(0.0, float(user_input.get(key) or 0))
        except (TypeError, ValueError):
            data[key] = 0.0
    if user_input.get(CONF_FUSE_HARD_TRIP) is None:
        data[CONF_FUSE_HARD_TRIP] = DEFAULT_FUSE_HARD_TRIP
    for key, choices in HOUSE_CHOICE_KEYS.items():
        value = user_input.get(key)
        data[key] = value if value in choices else choices[0]
    return data


def price_schema(current: dict | None = None, items: list[Candidate] | None = None) -> vol.Schema:
    """The price sensor; its buy and sell parts follow on their own pages."""
    current = current or {}
    marker, sel = _entity_field(CONF_PRICE_SENSOR, current, SENSOR_DOMAINS, items=items)
    return vol.Schema({marker: sel})


def normalize_price(user_input: dict) -> dict:
    return {CONF_PRICE_SENSOR: user_input.get(CONF_PRICE_SENSOR) or None}


def _money(minimum: float = 0) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum, max=10, step=0.001, mode=selector.NumberSelectorMode.BOX
        )
    )


def price_defaults(current: dict) -> dict:
    """What the Prices forms start from (v0.40.0): the saved parts; a setup
    from before v0.40.0 its addition as the markup (with VAT, the same buy
    price) and zero for the rest; a new setup a Swedish example."""
    if current.get(CONF_BUY_MARKUP) is not None:
        return dict(current)
    if current.get(CONF_PRICE_ADDITION) or current.get(CONF_PRICE_VAT):
        legacy = price_settings(current)
        return {
            **current,
            CONF_PRICE_VAT: legacy.vat_percent,
            CONF_BUY_MARKUP: round(legacy.markup, 4),
            CONF_BUY_GRID_FEE: 0.0,
            CONF_BUY_ENERGY_TAX: 0.0,
            CONF_SELL_BENEFIT_HIGH: 0.0,
            CONF_SELL_BENEFIT_LOW: 0.0,
        }
    return {
        **current,
        CONF_PRICE_VAT: DEFAULT_PRICES_VAT,
        CONF_BUY_MARKUP: DEFAULT_BUY_MARKUP,
        CONF_BUY_GRID_FEE: DEFAULT_BUY_GRID_FEE,
        CONF_BUY_ENERGY_TAX: DEFAULT_BUY_ENERGY_TAX,
        CONF_SELL_BENEFIT_HIGH: DEFAULT_SELL_BENEFIT_HIGH,
        CONF_SELL_BENEFIT_LOW: DEFAULT_SELL_BENEFIT_LOW,
    }


def buy_schema(current: dict) -> vol.Schema:
    """Electricity price, page 2: what a bought kWh costs."""
    d = price_defaults(current)
    low = d.get(CONF_BUY_GRID_FEE_LOW)
    return vol.Schema(
        {
            vol.Optional(CONF_PRICE_VAT, default=float(d.get(CONF_PRICE_VAT) or 0)):
                selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=50, step=0.5, mode=selector.NumberSelectorMode.BOX
                    )
                ),
            vol.Optional(CONF_BUY_MARKUP, default=float(d.get(CONF_BUY_MARKUP) or 0)): _money(),
            vol.Optional(CONF_BUY_GRID_FEE, default=float(d.get(CONF_BUY_GRID_FEE) or 0)): _money(),
            vol.Optional(
                CONF_BUY_GRID_FEE_LOW,
                description={"suggested_value": low} if low is not None else None,
            ): _money(),
            vol.Optional(
                CONF_BUY_ENERGY_TAX, default=float(d.get(CONF_BUY_ENERGY_TAX) or 0)
            ): _money(),
        }
    )


def normalize_buy(user_input: dict) -> dict:
    def num(key):
        try:
            return max(0.0, float(user_input.get(key) or 0))
        except (TypeError, ValueError):
            return 0.0

    low = user_input.get(CONF_BUY_GRID_FEE_LOW)
    try:
        low = None if low in (None, "") else max(0.0, float(low))
    except (TypeError, ValueError):
        low = None
    return {
        CONF_PRICE_VAT: num(CONF_PRICE_VAT),
        CONF_BUY_MARKUP: num(CONF_BUY_MARKUP),
        CONF_BUY_GRID_FEE: num(CONF_BUY_GRID_FEE),
        CONF_BUY_GRID_FEE_LOW: low,
        CONF_BUY_ENERGY_TAX: num(CONF_BUY_ENERGY_TAX),
        # The old single addition is replaced by the parts.
        CONF_PRICE_ADDITION: 0.0,
    }


_HOURS = [f"{h:02d}:00" for h in range(24)]
_END_HOURS = [f"{h:02d}:00" for h in range(1, 25)]


def sell_schema(current: dict, labels: dict) -> vol.Schema:
    """Electricity price, page 3: what a sold kWh earns, and the grid
    company's high-load hours."""
    d = price_defaults(current)
    window = price_settings({**d, CONF_BUY_MARKUP: 0}).window
    months = [str(m) for m in range(1, 13) if m in window.months]
    days = [WEEKDAY_KEYS[i] for i in range(7) if i in window.weekdays]
    start = f"{window.start:02d}:00"
    end = f"{(window.end or 24):02d}:00"
    return vol.Schema(
        {
            vol.Optional(
                CONF_SELL_BENEFIT_HIGH, default=float(d.get(CONF_SELL_BENEFIT_HIGH) or 0)
            ): _money(),
            vol.Optional(
                CONF_SELL_BENEFIT_LOW, default=float(d.get(CONF_SELL_BENEFIT_LOW) or 0)
            ): _money(),
            vol.Optional(
                CONF_SELL_ADDITION, default=float(d.get(CONF_SELL_ADDITION) or 0)
            ): _money(-10),
            vol.Optional(CONF_PEAK_MONTHS, default=months): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": str(m), "label": labels["months"][m - 1]}
                        for m in range(1, 13)
                    ],
                    multiple=True,
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            vol.Optional(CONF_PEAK_WEEKDAYS, default=days): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": key, "label": labels["weekdays"][i]}
                        for i, key in enumerate(WEEKDAY_KEYS)
                    ],
                    multiple=True,
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            vol.Optional(CONF_PEAK_START, default=start): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=_HOURS, mode=selector.SelectSelectorMode.DROPDOWN
                )
            ),
            vol.Optional(CONF_PEAK_END, default=end): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=_END_HOURS, mode=selector.SelectSelectorMode.DROPDOWN
                )
            ),
            vol.Optional(
                CONF_PEAK_HOLIDAYS_LOW, default=window.holidays_low
            ): selector.BooleanSelector(),
        }
    )


def normalize_sell(user_input: dict) -> dict:
    def num(key, minimum=0.0):
        try:
            return max(minimum, float(user_input.get(key) or 0))
        except (TypeError, ValueError):
            return 0.0

    months = [
        str(m) for m in user_input.get(CONF_PEAK_MONTHS) or []
        if str(m).isdigit() and 1 <= int(m) <= 12
    ]
    days = [d for d in user_input.get(CONF_PEAK_WEEKDAYS) or [] if d in WEEKDAY_KEYS]
    start = user_input.get(CONF_PEAK_START)
    end = user_input.get(CONF_PEAK_END)
    return {
        CONF_SELL_BENEFIT_HIGH: num(CONF_SELL_BENEFIT_HIGH),
        CONF_SELL_BENEFIT_LOW: num(CONF_SELL_BENEFIT_LOW),
        CONF_SELL_ADDITION: num(CONF_SELL_ADDITION, -10.0),
        CONF_PEAK_MONTHS: sorted(months, key=int),
        CONF_PEAK_WEEKDAYS: [d for d in WEEKDAY_KEYS if d in days],
        CONF_PEAK_START: start if start in _HOURS else "06:00",
        CONF_PEAK_END: end if end in _END_HOURS else "22:00",
        CONF_PEAK_HOLIDAYS_LOW: bool(user_input.get(CONF_PEAK_HOLIDAYS_LOW, True)),
    }


def _labels(hass) -> dict:
    lang = (getattr(getattr(hass, "config", None), "language", None) or "en")
    return _LABELS["sv"] if str(lang).startswith("sv") else _LABELS["en"]


def devices_list_schema(
    labels: dict, devices: list[dict], save: bool, only: str | None = None
) -> vol.Schema:
    """The list's actions; ``only`` = a type (the Cars list, v0.17.0)."""
    options = [
        {"value": "done", "label": labels["save"] if save else labels["done"]},
        {"value": "add", "label": labels["add_car"] if only == DEVICE_TYPE_CAR else labels["add"]},
    ]
    shown = [
        (index, device) for index, device in enumerate(devices)
        if only is None or device[CONF_DEVICE_TYPE] == only
    ]
    for index, device in shown:
        options.append(
            {"value": f"edit:{index}", "label": labels["edit"].format(name=device[CONF_DEVICE_NAME])}
        )
    for index, device in shown:
        options.append(
            {"value": f"remove:{index}", "label": labels["remove"].format(name=device[CONF_DEVICE_NAME])}
        )
    return vol.Schema(
        {
            vol.Required(_DEVICE_ACTION, default="done"): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options, mode=selector.SelectSelectorMode.LIST
                )
            )
        }
    )


def devices_text(labels: dict, devices: list[dict], only: str | None = None) -> str:
    """The list shown above the actions."""
    if only is not None:
        devices = [d for d in devices if d[CONF_DEVICE_TYPE] == only]
        if not devices:
            return labels["no_cars"] if only == DEVICE_TYPE_CAR else labels["none"]
    if not devices:
        return labels["none"]
    return "\n".join(
        f"- {d[CONF_DEVICE_NAME]} ({labels[d[CONF_DEVICE_TYPE]]})" for d in devices
    )


def device_schema(labels: dict, current: dict | None = None) -> vol.Schema:
    current = current or {}
    return vol.Schema(
        {
            vol.Required(
                CONF_DEVICE_TYPE, default=current.get(CONF_DEVICE_TYPE) or DEVICE_TYPES[0]
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[{"value": t, "label": labels[t]} for t in DEVICE_TYPES],
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            vol.Required(
                CONF_DEVICE_NAME, default=current.get(CONF_DEVICE_NAME) or ""
            ): str,
        }
    )


def device_entities_schema(
    device_type: str,
    current: dict | None = None,
    labels: dict | None = None,
    color: str | None = None,
    errors: dict | None = None,
    items: list[Candidate] | None = None,
) -> vol.Schema:
    """The entities (and for a battery its fixed facts) of a device type,
    prefilled with the current mapping. Heat pumps and EV chargers start
    with their colour (v0.50.0; ``color`` = the free one for a new device)."""
    current = current or {}
    fields: dict[Any, Any] = {}
    legacy_phases = bool(current.get(CONF_BATTERY_PHASE_POWERS[0]))
    hidden = () if legacy_phases else (CONF_BATTERY_PHASE_POWERS[0], CONF_BATTERY_PHASE_INVERT)
    for key in DEVICE_TYPE_KEYS[device_type]:
        if key in hidden:
            continue
        marker, sel = _entity_field(key, current, _DOMAINS[key], key in REQUIRED_KEYS, items)
        fields[marker] = sel
    for key in DEVICE_TYPE_BOOL_KEYS.get(device_type, ()):
        if key in hidden:
            continue
        fields[vol.Optional(key, default=bool(current.get(key)))] = selector.BooleanSelector()
    for key, choices in DEVICE_TYPE_CHOICE_KEYS.get(device_type, {}).items():
        value = current.get(key) if current.get(key) in choices else choices[0]
        fields[vol.Required(key, default=value)] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[{"value": c, "label": (labels or {}).get(c, c)} for c in choices],
                mode=selector.SelectSelectorMode.LIST,
            )
        )
    for key in DEVICE_TYPE_LIST_KEYS.get(device_type, ()):
        # Several sensors (one per roof plane) are summed.
        value = entity_list(current.get(key))
        description = {"suggested_value": value} if value else None
        fields[vol.Optional(key, description=description)] = _entity_selector(
            key, current, SENSOR_DOMAINS, items, multiple=True
        )
    for key in DEVICE_TYPE_NUMBER_KEYS.get(device_type, ()):
        default, low, high, step = _BATTERY_NUMBERS[key]
        value = current.get(key)
        fields[vol.Optional(key, default=default if value is None else value)] = (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=low, max=high, step=step, mode=selector.NumberSelectorMode.BOX
                )
            )
        )
    # Last: the device's colour on the page (v0.50.0).
    if device_type in COLOR_TYPES:
        value = valid_color(current.get(CONF_DEVICE_COLOR)) or valid_color(color) or COLOR_NAMES[0]
        fields[vol.Required(CONF_DEVICE_COLOR, default=value)] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    {"value": c, "label": (labels or {}).get(f"color_{c}", c)}
                    for c in COLOR_NAMES
                ],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )
    return grouped_schema(f"device_{device_type}", fields, current, errors)


def normalize_device_entities(device_type: str, user_input: dict) -> tuple[dict, dict]:
    """Return (entities, errors). Cleared fields are stored as None."""
    data: dict[str, Any] = {
        key: user_input.get(key) or None for key in DEVICE_TYPE_KEYS[device_type]
    }
    for key in DEVICE_TYPE_BOOL_KEYS.get(device_type, ()):
        data[key] = bool(user_input.get(key))
    for key, choices in DEVICE_TYPE_CHOICE_KEYS.get(device_type, {}).items():
        value = user_input.get(key)
        data[key] = value if value in choices else choices[0]
    for key in DEVICE_TYPE_LIST_KEYS.get(device_type, ()):
        data[key] = entity_list(user_input.get(key)) or None
    for key in DEVICE_TYPE_NUMBER_KEYS.get(device_type, ()):
        default = _BATTERY_NUMBERS[key][0]
        value = user_input.get(key)
        data[key] = float(default if value is None else value)
    if device_type in COLOR_TYPES:
        data[CONF_DEVICE_COLOR] = valid_color(user_input.get(CONF_DEVICE_COLOR))
    return data, device_errors(device_type, data)


class _UnitCheck:
    """The entities each form lists and the check when it is saved
    (v0.126.0): the list can not catch a sensor that was picked before or
    one Home Assistant's form lets through."""

    def _items(self) -> list[Candidate]:
        return candidates(
            self.hass, {d for domains in _DOMAINS.values() for d in domains}
        )

    def _wrong(self, data: dict) -> list[dict]:
        return wrong_picks(data, lambda entity: candidate(self.hass, entity))


class _DeviceSteps(_UnitCheck):
    """The device list, shared by the config flow and the options flow."""

    _devices: list[dict] | None = None
    _editing: int | None = None
    _pending: dict | None = None
    _save_label = False
    _only: str | None = None        # the Cars list (v0.17.0)

    def _seed_devices(self) -> list[dict]:
        if self._devices is None:
            self._devices = devices_from_config(self._base())
        return self._devices

    def _base(self) -> dict:
        raise NotImplementedError

    async def _async_devices_done(self):
        raise NotImplementedError

    def _device_data(self) -> dict:
        """The device list for the entry. The single heat pump keys of
        v0.1.0-v0.7.0 and the solar / battery keys of v0.2.0-v0.12.0 are
        cleared: the list holds them now."""
        data: dict[str, Any] = {CONF_DEVICES: list(self._seed_devices())}
        data.update({key: None for key in HEAT_PUMP_KEYS})
        data.update({key: None for key in LEGACY_SOLAR_KEYS + LEGACY_BATTERY_KEYS})
        data[CONF_HOUSE_DEVICES_MOVED] = True
        return data

    async def async_step_devices(self, user_input: dict | None = None):
        devices = self._seed_devices()
        if user_input is not None:
            action = str(user_input.get(_DEVICE_ACTION, "done"))
            if action == "add":
                self._editing, self._pending = None, None
                if self._only is not None:
                    return await self.async_step_device_name()
                return await self.async_step_device()
            if action.startswith("edit:"):
                index = int(action.split(":", 1)[1])
                if 0 <= index < len(devices):
                    self._editing, self._pending = index, None
                    return await self.async_step_device()
            elif action.startswith("remove:"):
                index = int(action.split(":", 1)[1])
                if 0 <= index < len(devices):
                    devices.pop(index)
            elif action == "done":
                return await self._async_devices_done()
        labels = _labels(self.hass)
        return self.async_show_form(
            step_id="devices",
            data_schema=devices_list_schema(labels, devices, self._save_label, self._only),
            description_placeholders={"devices": devices_text(labels, devices, self._only)},
        )

    async def async_step_device_name(self, user_input: dict | None = None):
        """A new device of a set type (the Cars list): only its name."""
        devices = self._seed_devices()
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input.get(CONF_DEVICE_NAME) or "").strip()
            error = name_error(name, [d[CONF_DEVICE_NAME] for d in devices], self._only)
            if error:
                errors[CONF_DEVICE_NAME] = error
            else:
                self._pending = {CONF_DEVICE_NAME: name, CONF_DEVICE_TYPE: self._only}
                return await self._async_step_entities(None)
        return self.async_show_form(
            step_id="device_name",
            data_schema=vol.Schema({vol.Required(CONF_DEVICE_NAME, default=""): str}),
            errors=errors,
        )

    async def async_step_device(self, user_input: dict | None = None):
        devices = self._seed_devices()
        current = devices[self._editing] if self._editing is not None else None
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input.get(CONF_DEVICE_NAME) or "").strip()
            device_type = user_input.get(CONF_DEVICE_TYPE)
            others = [
                d[CONF_DEVICE_NAME] for i, d in enumerate(devices) if i != self._editing
            ]
            error = name_error(name, others, device_type)
            if error:
                errors[CONF_DEVICE_NAME] = error
            if device_type not in DEVICE_TYPES:
                errors[CONF_DEVICE_TYPE] = "type_required"
            elif type_error(device_type, devices, self._editing):
                errors[CONF_DEVICE_TYPE] = type_error(device_type, devices, self._editing)
            if not errors:
                self._pending = {CONF_DEVICE_NAME: name, CONF_DEVICE_TYPE: device_type}
                return await self._async_step_entities(None)
            current = {**(current or {}), CONF_DEVICE_NAME: name, CONF_DEVICE_TYPE: device_type}
        return self.async_show_form(
            step_id="device",
            data_schema=device_schema(_labels(self.hass), current),
            errors=errors,
        )

    async def _async_step_entities(self, user_input: dict | None):
        pending = self._pending or {}
        device_type = pending.get(CONF_DEVICE_TYPE, DEVICE_TYPES[0])
        devices = self._seed_devices()
        current = devices[self._editing] if self._editing is not None else {}
        errors: dict[str, str] = {}
        wrong: list[dict] = []
        if user_input is not None:
            user_input = flatten(user_input)
            entities, errors = normalize_device_entities(device_type, user_input)
            wrong = self._wrong(entities)
            if wrong and not errors:
                errors = {wrong[0]["key"]: "wrong_unit"}
            if not errors:
                if self._editing is None:
                    slug = make_slug(
                        pending[CONF_DEVICE_NAME],
                        device_type,
                        [d[CONF_DEVICE_SLUG] for d in devices],
                    )
                else:
                    slug = current[CONF_DEVICE_SLUG]
                device = clean_device(
                    {**pending, CONF_DEVICE_SLUG: slug, **entities}
                )
                if device_type in COLOR_TYPES and not device.get(CONF_DEVICE_COLOR):
                    device[CONF_DEVICE_COLOR] = free_color(devices, skip=self._editing)
                if self._editing is None:
                    devices.append(device)
                else:
                    devices[self._editing] = device
                self._editing, self._pending = None, None
                return await self.async_step_devices()
            current = user_input
        return self.async_show_form(
            step_id=f"device_{device_type}",
            data_schema=device_entities_schema(
                device_type,
                current,
                _labels(self.hass),
                free_color(devices, skip=self._editing),
                errors,
                self._items(),
            ),
            errors=form_errors(f"device_{device_type}", errors),
            description_placeholders={
                "name": pending.get(CONF_DEVICE_NAME, ""), "wrong": wrong_text(wrong),
            },
        )

    async def async_step_device_heat_pump(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)

    async def async_step_device_ev_charger(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)

    async def async_step_device_car(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)

    async def async_step_device_other(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)

    async def async_step_device_solar(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)

    async def async_step_device_battery(self, user_input: dict | None = None):
        return await self._async_step_entities(user_input)


class _HouseSteps(_UnitCheck):
    """The price, grid and main fuse pages (v0.122.0), shared by the config
    flow, where each leads to the next, and the options flow, where each
    part is saved on its own."""

    _data: dict[str, Any]

    def _current(self) -> dict:
        raise NotImplementedError

    async def _async_price_done(self):
        raise NotImplementedError

    async def _async_grid_done(self):
        raise NotImplementedError

    async def _async_fuse_done(self):
        raise NotImplementedError

    def _show_checked(self, form: str, schema: vol.Schema, wrong: list[dict]):
        """A form of the house, with an error for a wrong unit."""
        errors = {wrong[0]["key"]: "wrong_unit"} if wrong else {}
        return self.async_show_form(
            step_id=form,
            data_schema=schema,
            errors=form_errors(form, errors),
            description_placeholders={"wrong": wrong_text(wrong)},
        )

    async def async_step_price(self, user_input: dict | None = None):
        """The price sensor; without one there are no parts to set."""
        current, wrong = self._current(), []
        if user_input is not None:
            data = normalize_price(user_input)
            wrong = self._wrong(data)
            current = {**current, **data}
        if user_input is not None and not wrong:
            self._data.update(data)
            if not self._data[CONF_PRICE_SENSOR]:
                return await self._async_price_done()
            return await self.async_step_prices()
        return self._show_checked("price", price_schema(current, self._items()), wrong)

    async def async_step_prices(self, user_input: dict | None = None):
        """The parts of the buy price (v0.40.0), then the sell price."""
        if user_input is not None:
            self._data.update(normalize_buy(user_input))
            return await self.async_step_prices_sell()
        return self.async_show_form(
            step_id="prices", data_schema=buy_schema(self._current())
        )

    async def async_step_prices_sell(self, user_input: dict | None = None):
        if user_input is not None:
            self._data.update(normalize_sell(user_input))
            return await self._async_price_done()
        return self.async_show_form(
            step_id="prices_sell",
            data_schema=sell_schema(self._current(), _labels(self.hass)),
        )

    async def async_step_grid(self, user_input: dict | None = None):
        if user_input is not None:
            data = normalize_grid(flatten(user_input))
            wrong = self._wrong(data)
            if not wrong:
                self._data.update(data)
                return await self._async_grid_done()
            current = {**self._current(), **data}
        else:
            current, wrong = await async_energy_prefill(self.hass, self._current()), []
        return self._show_checked("grid", grid_schema(current, self._items()), wrong)

    async def async_step_fuse(self, user_input: dict | None = None):
        current, wrong = self._current(), []
        if user_input is not None:
            data = normalize_fuse(flatten(user_input))
            wrong = self._wrong(data)
            if not wrong:
                self._data.update(data)
                return await self._async_fuse_done()
            current = {**current, **data}
        return self._show_checked(
            "fuse", fuse_schema(current, _labels(self.hass), self._items()), wrong
        )


class PowerPilotConfigFlow(_HouseSteps, _DeviceSteps, config_entries.ConfigFlow, domain=DOMAIN):
    """Set up PowerPilot."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict | None = None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            self._data[CONF_NAME] = user_input.get(CONF_NAME) or DEFAULT_NAME
            return await self.async_step_price()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Optional(CONF_NAME, default=DEFAULT_NAME): str}
            ),
        )

    def _base(self) -> dict:
        return self._data

    _current = _base

    async def _async_price_done(self):
        return await self.async_step_grid()

    async def _async_grid_done(self):
        return await self.async_step_fuse()

    async def _async_fuse_done(self):
        return await self.async_step_devices()

    async def _async_devices_done(self):
        self._data.update(self._device_data())
        if mobile_notify_services(self.hass):
            return await self.async_step_notifications()
        return self._create()

    async def async_step_notifications(self, user_input: dict | None = None):
        """The phones, last; left out while Home Assistant knows none."""
        if user_input is not None:
            self._data[CONF_NOTIFY_SERVICES] = list(user_input.get(CONF_NOTIFY_SERVICES) or [])
            return self._create()
        return self.async_show_form(
            step_id="notifications", data_schema=notify_schema(self.hass, self._data)
        )

    def _create(self):
        return self.async_create_entry(title=self._data[CONF_NAME], data=self._data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return PowerPilotOptionsFlow(config_entry)


def mobile_notify_services(hass) -> list[str]:
    """The mobile app notify services (like EV Smart Charger)."""
    services = hass.services.async_services().get("notify", {})
    return sorted(s for s in services if s.startswith("mobile_app_"))


def notify_schema(hass, current: dict) -> vol.Schema:
    chosen = [s for s in (current.get(CONF_NOTIFY_SERVICES) or []) if s]
    options = sorted(set(mobile_notify_services(hass)) | set(chosen))
    return vol.Schema({
        vol.Optional(CONF_NOTIFY_SERVICES, default=chosen): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=options, multiple=True, mode=selector.SelectSelectorMode.LIST,
            )
        ),
    })


class PowerPilotOptionsFlow(_HouseSteps, _DeviceSteps, config_entries.OptionsFlow):
    """Configure: one part at a time."""

    _save_label = True

    def __init__(self, config_entry) -> None:
        # Not self.config_entry: newer Home Assistant makes it a read-only
        # property, and assigning it fails (500 when opening Configure).
        self._entry = config_entry
        self._data: dict[str, Any] = {}

    def _current(self) -> dict:
        return {**self._entry.data, **self._entry.options, **self._data}

    def _base(self) -> dict:
        return {**self._entry.data, **self._entry.options}

    def _save(self, data: dict):
        """Keep what this walk did not touch."""
        return self.async_create_entry(
            title="", data={**self._entry.options, **data}
        )

    async def async_step_init(self, user_input: dict | None = None):
        return self.async_show_menu(
            step_id="init",
            menu_options=["price", "grid", "fuse", "devices", "cars", "notifications"],
        )

    async def _async_price_done(self):
        return self._save(self._data)

    _async_grid_done = _async_price_done
    _async_fuse_done = _async_price_done

    async def async_step_cars(self, user_input: dict | None = None):
        """Only the cars (v0.17.0, like Configure -> Cars in EV Smart Charger)."""
        self._only = DEVICE_TYPE_CAR
        return await self.async_step_devices()

    async def _async_devices_done(self):
        return self._save(self._device_data())

    async def async_step_notifications(self, user_input: dict | None = None):
        """The phones that get PowerPilot's notifications (v0.22.0)."""
        if user_input is not None:
            return self._save({CONF_NOTIFY_SERVICES: list(user_input.get(CONF_NOTIFY_SERVICES) or [])})
        return self.async_show_form(
            step_id="notifications", data_schema=notify_schema(self.hass, self._current())
        )
