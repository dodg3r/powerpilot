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
| PowerPilot page in the sidebar: house with energy flows | Read only (0.2) |
| Price chart (price + addition, VAT) | Read only (0.2); planned decisions later |
| Home battery | Planned (read and shadow mode) |
| EV | Planned (moves in from EV Smart Charger) |

## Installation

Private for now. Copy `custom_components/powerpilot` to your Home Assistant
`custom_components` folder and restart, then add **PowerPilot** under
Settings → Devices & services.

## The PowerPilot page

PowerPilot adds its own page to the sidebar:

- **The house** with solar, grid, home battery and heat pump around it. The
  lines move in the direction the energy flows, with the power on each node
  and a sentence about what is happening ("The sun covers the house and the
  rest is sold").
- **The electricity price** from the current hour on: cheap hours green,
  expensive red, the current hour outlined. **Details** shows each hour's
  price and the lowest, average and highest.
- **The heat pump**: status, power, indoor and outdoor temperature.

Only what you map is shown.

## House meters

All optional; the house view needs the grid meter.

| Role | Notes |
| --- | --- |
| Grid power | Net, W or kW. Plus = buying. Tick "shows plus when selling" if yours is the other way round |
| Grid export power | Only if import and export are separate sensors |
| Solar power | W or kW |
| Battery power | W or kW, plus = charging (or tick the invert box) |
| Battery level | % |

The house consumption is worked out: solar + grid − battery charging.

## Electricity price

Pick a price sensor: the built-in Nord Pool integration, or a sensor with
`raw_today` / `raw_tomorrow` or `today` / `tomorrow` price lists. The chart
shows the total price per kWh: (price + addition) × (1 + VAT / 100). Put
energy tax, supplier markup and grid fee per kWh (excluding VAT) in the
addition.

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

More entities:

- `sensor.powerpilot_house` — what the house uses (W); the flows are
  attributes
- `sensor.powerpilot_price` — total price now; the hours are attributes

Change the mapping any time under the integration's **Configure**.

## License

MIT. Parts of PowerPilot are based on
[EV Smart Charger](https://github.com/antbald/ha-ev-smart-charger) by Antonio
Baldassarre.
