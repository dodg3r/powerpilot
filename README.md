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
| Price chart (price + addition, VAT) | Read only (0.2) |
| Home battery planner | Shadow mode (0.3): the plan is shown, nothing is sent |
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
- **The electricity price** from the current hour on, with a price scale
  (highest / middle / lowest) on the right. Tap a bar to read its price.
  With the battery planner each bar has the colour of the plan's decision:
  purple = charge from the grid, yellow = charge from solar, green = the
  battery covers the house, grey = rest. The last few hours are dimmed.
  **Details** adds the planned battery level as a line, the outcome of past
  hours (a strip under each bar), the lowest, average and highest price and
  the estimated saving.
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

## Home battery planner (shadow mode)

PowerPilot plans when the home battery should charge, rest or cover the
house, from the electricity price. **Shadow mode: the plan is only shown;
nothing is sent to the battery.** The battery's own app keeps control.

Needs the battery level (house step), a price sensor and, in the battery
step:

| Setting | Notes |
| --- | --- |
| Battery size (kWh) | Usable capacity. 0 = no planner |
| Largest charge power (kW) | The lower of the battery's and the inverter's limit when charging |
| Largest discharge power (kW) | The same when discharging |
| Solar forecast today / tomorrow | Optional, kWh for the whole day (Forecast.Solar, Solcast, …). Pick one sensor per roof direction; they are added up |

Settings that change over time are number entities, changed on the
PowerPilot page's Settings tab (− / +) or anywhere in Home Assistant. They are kept over
restarts and the plan uses a change at once:

| Entity | Notes |
| --- | --- |
| `number.powerpilot_min_battery_level` | Lowest level the plan keeps (%). Default 10 |
| `number.powerpilot_max_battery_cycles` | At most this many times the battery size taken out per calendar day, counting what was already taken out today. 0 = no limit |
| `number.powerpilot_min_price_spread` | Per kWh. Grid charging only when the dearer hour it covers saves at least this much after losses. Solar surplus is not affected. 0 = off |

The battery's mode is `select.powerpilot_battery_mode`, also on the
Settings tab: **Read** (default) only shows the battery, **Shadow** plans
and shows the plan. Control is not offered; nothing is sent to the battery.

The Overview tab shows **plan against outcome** for the last 14 days: what
the plan counted on saving and what the battery really saved, from the
meters (grid cost without the battery minus the real grid cost).

How it plans, for every known price hour from now on:

- It looks for the cheapest way through the hours: charging from the grid
  in cheap hours and covering the house in dear ones, with a 90 % round-trip
  efficiency. Energy left at the end counts at the median price, so the
  battery is neither emptied nor filled up just because the price list
  ends.
- Discharging only covers the house's own use; nothing is sold.
- The house's use is estimated per hour of the day from the measured hours.
  The first measurement of an hour replaces the start value (1 kW), later
  ones weigh less and less, down to 20 %. Hours not measured yet use the
  average over all hours.
- With a solar forecast, the day's total is spread over the daylight hours
  and solar beyond the house's use charges the battery for free.
- The plan is made again every 5 minutes, on a new hour and on new prices.
- Each finished hour is recorded: what the plan said and what the battery
  really did (from its average power).

`sensor.powerpilot_battery_plan` — the decision for the current hour
(`idle`, `charge`, `solar`, `discharge`), with the reason, the hours, the
past hours, the estimated house use and the estimated saving as attributes.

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
