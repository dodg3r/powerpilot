# PowerPilot

House energy overview and planner for Home Assistant.

PowerPilot reads your house — solar, grid, home battery, EV and heat pump —
and shows it in one place: a house with live energy flows and a price chart
that marks what the planner would do (charge battery, discharge, idle, charge
car, heat).

> **Version 0.1 is read only.** PowerPilot never sends a command to any
> device. Your existing apps and integrations keep control, so warranties are
> not affected. Control will come later, device by device, when you decide.

## Status

| Module | State |
| --- | --- |
| Generic heat pump | Read only (0.1) |
| House view with energy flows | Planned |
| Price chart with planned decisions | Planned |
| Home battery | Planned (read and shadow mode) |
| EV | Planned (moves in from EV Smart Charger) |

## Installation

Private for now. Copy `custom_components/powerpilot` to your Home Assistant
`custom_components` folder and restart, then add **PowerPilot** under
Settings → Devices & services.

## Heat pump

Works with any brand: you pick the entities its integration offers.

| Role | Entity | Required |
| --- | --- | --- |
| Running | switch, binary_sensor, input_boolean, sensor | Yes, when any other role is mapped |
| Eco mode | switch, binary_sensor, input_boolean, select, sensor | No |
| Indoor temperature | sensor | No |
| Outdoor temperature | sensor | No |
| Power (W or kW) | sensor | No |
| Energy (kWh, increasing meter) | sensor | No |

- Running understands on/off, text states such as `heating` / `idle` /
  `standby`, and numbers (above 0 = running, e.g. compressor frequency).
- Eco is on when the state is on, or when a mode name contains `eco`.
- Without a power sensor the power is derived from the energy meter.

Entities:

- `sensor.powerpilot_heat_pump_status` — `off`, `on`, `eco` or `unknown`,
  with temperatures, power and energy as attributes
- `sensor.powerpilot_heat_pump_power` — W (attribute `source`: sensor,
  energy, off or none)
- `sensor.powerpilot_heat_pump_energy_today` — kWh since midnight

Change the mapping any time under the integration's **Configure**.

## License

MIT. Parts of PowerPilot are based on
[EV Smart Charger](https://github.com/antbald/ha-ev-smart-charger) by Antonio
Baldassarre.
