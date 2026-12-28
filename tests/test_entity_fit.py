"""Which entities fit which field (pure, ``entity_fit.py``)."""
from __future__ import annotations

import pytest

from custom_components.powerpilot import config_flow
from custom_components.powerpilot.const import (
    CONF_CAR_CONNECTION,
    CONF_CAR_SOC,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_STATUS,
    CONF_GRID_EXPORT_ENERGY,
    CONF_GRID_POWER,
    CONF_HP_ECO,
    CONF_HP_RUNNING,
    CONF_PHASE_CURRENTS,
    CONF_PHASE_EXPORTS,
    CONF_PHASE_POWERS,
    CONF_PRICE_SENSOR,
    CONF_SOLAR_FORECAST_TODAY,
    DEVICE_TYPES,
)
from custom_components.powerpilot.entity_fit import (
    AMPS,
    CURRENT,
    ENERGY,
    FIELD_KINDS,
    PERCENT,
    POWER,
    PRICE,
    TEMPERATURE,
    Candidate,
    fits,
    fitting,
    unit_fits,
    wrong_picks,
    wrong_text,
)


@pytest.mark.parametrize("kind, good, bad", [
    (ENERGY, ["kWh", "Wh", "MWh", "kwh"], ["W", "kW", "mWh", "SEK", "kWh/h"]),
    (POWER, ["W", "kW", "MW"], ["kWh", "mW", "A", "VA"]),
    (CURRENT, ["A", "mA", "kA"], ["W", "Ah"]),
    (AMPS, ["A"], ["mA", "W"]),
    (PERCENT, ["%"], ["kWh", "A"]),
    (TEMPERATURE, ["°C"], ["°F", "%"]),
    (PRICE, ["SEK/kWh", "EUR/MWh", "öre/kWh", "kr / kWh"], ["kWh", "SEK", "W"]),
])
def test_units(kind, good, bad):
    assert all(unit_fits(kind, unit) is True for unit in good)
    assert all(unit_fits(kind, unit) is False for unit in bad)
    assert unit_fits(kind, None) is None and unit_fits(kind, " ") is None


def test_without_a_unit():
    assert not fits(ENERGY, Candidate("sensor.sql", "12"))
    assert not fits(POWER, Candidate("sensor.sql", "12"))
    # Nothing is known of an entity that is unavailable right now.
    assert fits(ENERGY, Candidate("sensor.meter", "unavailable"))
    # Helpers and selects often have no unit.
    assert fits(PERCENT, Candidate("input_number.level", "50"))
    assert fits(AMPS, Candidate("select.current", "10"))
    # One sensor with a value per phase; a price list without a unit.
    phases = {"L1": 1.0, "L2": 2.0, "L3": 3.0}
    assert fits(AMPS, Candidate("sensor.fuse", "3", None, phases))
    assert not fits(ENERGY, Candidate("sensor.fuse", "3", None, phases))
    assert fits(PRICE, Candidate("sensor.prices", "3", None, prices=True))


def test_the_list_keeps_what_is_picked():
    items = [
        Candidate("sensor.meter", "10", "kWh"),
        Candidate("sensor.power", "10", "W"),
        Candidate("number.meter", "10", "kWh"),      # not the field's domain
    ]
    key = CONF_GRID_EXPORT_ENERGY
    assert fitting(key, ["sensor"], items) == ["sensor.meter"]
    assert fitting(key, ["sensor"], items, "sensor.power") == ["sensor.meter", "sensor.power"]
    # A picked entity that is gone too, and several in one field.
    assert fitting(CONF_SOLAR_FORECAST_TODAY, ["sensor"], items, ["sensor.gone"]) == [
        "sensor.gone", "sensor.meter",
    ]
    assert fitting(CONF_CHARGER_STATUS, ["sensor"], items) is None


def test_wrong_picks():
    items = {i.entity_id: i for i in (
        Candidate("sensor.power", "25", "W"),
        Candidate("sensor.plain", "25"),
        Candidate("sensor.prices", "1", "SEK", prices=True),
    )}
    data = {
        CONF_GRID_EXPORT_ENERGY: "sensor.power", CONF_GRID_POWER: "sensor.power",
        CONF_CAR_SOC: "sensor.plain", CONF_PRICE_SENSOR: "sensor.prices",
        CONF_SOLAR_FORECAST_TODAY: ["sensor.gone", "sensor.power"],
    }
    wrong = wrong_picks(data, items.get)
    assert {w["key"] for w in wrong} == {CONF_GRID_EXPORT_ENERGY, CONF_SOLAR_FORECAST_TODAY}
    assert wrong_text(wrong[:1]) == "sensor.power: W → kWh / Wh / MWh"


def test_every_sensor_field_has_a_kind():
    """A new field that can pick a sensor or a number gets a unit, or is one
    of the few known to read a text, on / off or any number."""
    no_unit = {CONF_CHARGER_STATUS, CONF_CAR_CONNECTION, CONF_HP_RUNNING, CONF_HP_ECO}
    schemas = [config_flow.grid_schema(), config_flow.fuse_schema(), config_flow.price_schema()]
    schemas += [config_flow.device_entities_schema(kind, {}) for kind in DEVICE_TYPES]
    seen = set()

    def walk(schema):
        for marker, part in schema.schema.items():
            inner = getattr(getattr(part, "schema", None), "schema", None)
            if str(marker).startswith("group_") and inner:
                walk(part.schema)
            elif isinstance(part, config_flow.selector.EntitySelector):
                domains = set(part.config.get("domain") or [])
                if domains & {"sensor", "number", "input_number"}:
                    seen.add(str(marker))

    for schema in schemas:
        walk(schema)
    assert seen - set(FIELD_KINDS) == no_unit
    assert {CONF_CHARGER_CURRENT, *CONF_PHASE_CURRENTS, *CONF_PHASE_POWERS, *CONF_PHASE_EXPORTS} <= seen
