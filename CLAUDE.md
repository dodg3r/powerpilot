# CLAUDE.md

Guidance for Claude Code working in this repository.

## Project

**PowerPilot** — a Home Assistant custom integration (domain `powerpilot`)
that will become a complete house energy system: a dashboard with the house
and its energy flows, a price chart with the planner's decisions, and modules
for heat pump, home battery, EV and more.

Planning document (Swedish): "PowerPilot – plan" in Claude Docs.

## Rules

- **Read only until the maintainer decides otherwise.** No module sends a
  command to a device. Control code may be written, but only behind a per
  device mode (Read / Shadow / Control) that defaults to Read, and Control is
  not offered in the UI yet. Reason: warranties of battery and heat pump.
- Every brand keeps its own Home Assistant integration; PowerPilot only reads
  their entities and lets the user pick them in the config flow.
- Code, comments, README, changelog and release notes in English. UI texts
  EN and SV (`strings.json`, `translations/en.json`, `translations/sv.json`).
- Keep logic that can be pure in pure modules (`heat_pump.py` helpers) and
  test it without Home Assistant.

## Layout

- `__init__.py` — setup, builds the hub, forwards platforms
- `hub.py` — `PowerPilotHub`: tracks mapped entities, builds snapshots,
  notifies entities
- `heat_pump.py` — generic heat pump reader (`HeatPumpReader`, pure helpers)
- `config_flow.py` — name step + heat pump step; options flow stores a
  changed mapping in `entry.options` (merged over `entry.data`)
- `sensor.py` — heat pump status / power / energy today

## Tests

CI (GitHub Actions) runs `pytest` with
`pytest-homeassistant-custom-component==0.12.49` (Home Assistant 2023.1.7).

## Releases

Bump `const.VERSION` and `manifest.json`, add a changelog entry below, open a
PR, merge when CI is green. The maintainer creates the tag and the GitHub
release (release notes in English).

## Changelog

### v0.1.0
- Repository, hub and config flow.
- Generic heat pump (read only): running, eco, indoor / outdoor temperature,
  power (or derived from the energy meter), energy meter. Sensors: status,
  power, energy today.
