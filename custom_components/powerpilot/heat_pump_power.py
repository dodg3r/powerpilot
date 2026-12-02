"""Heat pump on / off by the schedule (v0.39.0).

Pure, no Home Assistant. A heat pump has two kinds of Control, picked with
``select.powerpilot_<slug>_control_type``:

- ``eco`` (default): only Eco on expensive hours the home battery cannot
  cover (``heat_pump_eco.py``). Never turns the heat pump off; for a heat
  pump that must keep running in winter.
- ``onoff``: only on / off. The heat pump is turned off outside its run
  hours (the schedule: the day's cheapest hours on Auto, the week on
  Manual) and turned on again when a run hour comes.
- ``both``: Eco and on / off. Eco is only planned in the hours the heat
  pump runs (v0.66.0, ``off_hours``): a heat pump that is off has no Eco.

On / off switches only the entity the user picked from the heat pump's own
integration (``heat_pump_power_control``: a switch / input_boolean, or a
climate entity whose HVAC mode is set to off and back). It works like the
Eco control (``EcoControl``): "off" takes the place of "Eco". Off counts as
set only once the entity shows it (sent again every 2 minutes, at most 3
more times), PowerPilot only turns on again a heat pump it turned off
itself (to the HVAC mode it had), a heat pump turned on by hand is left
alone until the next run hour and at least 10 minutes pass between two off
periods. It never turns the heat pump off while the hour now has no known
price (no schedule to go by).
"""
from __future__ import annotations

from datetime import datetime

from .heat_pump import _norm
from .heat_pump_eco import EcoControl

CONTROL_ECO = "eco"
CONTROL_ONOFF = "onoff"
CONTROL_BOTH = "both"
CONTROL_TYPES = (CONTROL_ECO, CONTROL_ONOFF, CONTROL_BOTH)
DEFAULT_CONTROL_TYPE = CONTROL_ECO

# A climate entity is turned on again to the first of these it offers when
# its HVAC mode before is not known.
_ON_MODES = ("heat", "heat_cool", "auto")


def controls_eco(control_type: str | None) -> bool:
    """Does Control switch Eco with this control type."""
    return (control_type or DEFAULT_CONTROL_TYPE) in (CONTROL_ECO, CONTROL_BOTH)


def controls_onoff(control_type: str | None) -> bool:
    """Does Control turn the heat pump on / off with this control type."""
    return control_type in (CONTROL_ONOFF, CONTROL_BOTH)


def wants_off(plan_state: str | None, price_known: bool) -> bool:
    """Should the heat pump be off now: the schedule says it would not run
    this hour, and the hour has a known price (else there is no schedule
    to go by and the heat pump stays on)."""
    return bool(price_known and plan_state == "off")


def off_hours(control_type: str | None, rows: list[dict]) -> frozenset[datetime]:
    """The hours the schedule turns the heat pump off, where Eco is not
    planned (v0.66.0). Only with the control type Both: with Eco only the
    heat pump runs every hour, with on / off only there is no Eco. An hour
    without a known price is never off (``wants_off``)."""
    if not (controls_onoff(control_type) and controls_eco(control_type)):
        return frozenset()
    out: set[datetime] = set()
    for row in rows or []:
        if row.get("price") is None or float(row.get("run") or 0) > 0:
            continue
        start = row.get("start")
        try:
            out.add(start if isinstance(start, datetime) else datetime.fromisoformat(start))
        except (TypeError, ValueError):
            continue
    return frozenset(out)


def schedule_state(
    control_type: str | None, plan_state: str | None, eco_now: bool
) -> str | None:
    """The schedule sensor's state (v0.62.0). With on / off control the
    run hours matter: ``run`` / ``off``. With Eco only the heat pump runs
    every hour, so the state tells Eco: ``eco`` in an Eco hour, else
    ``normal``."""
    if controls_onoff(control_type):
        return plan_state
    if plan_state is None:
        return None
    return "eco" if eco_now else "normal"


def entity_is_off(domain: str, state: str | None) -> bool | None:
    """Is the on / off entity off now; None when unknown."""
    text = _norm(state)
    if text is None or text in ("unknown", "unavailable"):
        return None
    if domain in ("switch", "input_boolean", "climate"):
        return text == "off"
    return None


def power_command(
    domain: str, on: bool, restore_to: str | None = None, modes: list | None = None
) -> tuple[str, str, dict] | None:
    """(domain, service, data without entity_id) that turns the heat pump
    on / off; None when the entity cannot do it."""
    if domain in ("switch", "input_boolean"):
        return domain, "turn_on" if on else "turn_off", {}
    if domain == "climate":
        names = [m for m in (modes or []) if isinstance(m, str)]
        if not on:
            return domain, "set_hvac_mode", {"hvac_mode": "off"}
        if restore_to and restore_to != "off" and (not names or restore_to in names):
            return domain, "set_hvac_mode", {"hvac_mode": restore_to}
        for wanted in _ON_MODES:
            if wanted in names:
                return domain, "set_hvac_mode", {"hvac_mode": wanted}
        return domain, "turn_on", {}
    return None


class PowerControl(EcoControl):
    """Turns the heat pump off outside its run hours in Control, without
    fighting the user. ``EcoControl`` with off in the place of Eco: call
    ``step(active, want_off, domain, is_off, state, hvac_modes, mono)``."""

    # A heat pump turned on by someone else is left alone (v0.42.0 is about
    # Eco only).
    corrects_foreign = False

    def _send_eco(self, domain: str, options: list | None, mono: float):
        command = power_command(domain, False, None, options)
        if command is None:
            return None
        self.pending = True
        self.claimed = True
        self.sent_at = mono
        self.tries += 1
        return command

    def _back_command(self, domain: str, options: list | None):
        return power_command(domain, True, self.restore_to, options)
