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
| Devices: heat pumps, EV chargers and other devices, a tab each | Read only (0.8) |
| Heat pump schedule: Auto (cheapest hours) / Manual (per weekday) | Shadow mode (0.9): shown, nothing is sent |
| PowerPilot page in the sidebar: house with energy flows | Read only (0.2) |
| Price chart (price + addition, VAT) | Read only (0.2) |
| Home battery planner | Shadow mode (0.3): the plan is shown, nothing is sent |
| EV: EV Smart Charger's charge plan as a load in the battery plan | Read only (0.10) |
| EV control | Planned (moves in from EV Smart Charger) |

## Installation

Private for now. Copy `custom_components/powerpilot` to your Home Assistant
`custom_components` folder and restart, then add **PowerPilot** under
Settings → Devices & services.

## The PowerPilot page

PowerPilot adds its own page to the sidebar:

- **The house** with solar, grid, home battery and up to three devices
  around it. The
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
- **The devices**: one row per device on the Overview with when it is
  planned to run (tap to open it), and one tab per device with everything
  for that device: status, power, energy today, its planned run and, for a
  heat pump, its schedule and settings. With more than three devices there
  is one **Devices** tab with a dropdown instead.
- **Settings**: only system-wide settings (battery mode, planner settings,
  battery covers EV).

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

At start the price sensor is often not ready yet (Nord Pool still loading,
or a sensor synced from another Home Assistant not connected yet).
PowerPilot then re-reads it every 30 seconds for up to 10 minutes, when
Home Assistant has started and when the Nord Pool service appears. A read
that comes back empty keeps the prices already known for today and later.
The page says whether no sensor is picked or it is waiting for the sensor;
`sensor.powerpilot_price` has the attributes `source` and `price_sensor`.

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
| `switch.powerpilot_battery_covers_ev` | May the battery discharge into the car in planned charging hours (see below). Default off |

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
- **EV charging** (0.10): an EV charger device with a **charge plan**
  sensor (EV Smart Charger's `sensor.…evsc_night_charge_plan`) adds its
  planned hours as a load (the plan's `power_kw`, else 11 kW). The car takes
  solar surplus first, then the grid. By default the battery does not
  discharge into the car; turn on `switch.powerpilot_battery_covers_ev` to
  let it. That charger's measured power is taken out of the house use the
  profile learns, so the car is not counted twice.
- The plan is made again every 5 minutes, on a new hour, on new prices and
  on a new charge plan.
- Each finished hour is recorded: what the plan said and what the battery
  really did (from its average power).

`sensor.powerpilot_battery_plan` — the decision for the current hour
(`idle`, `charge`, `solar`, `discharge`), with the reason, the hours, the
past hours, the estimated house use and the estimated saving as attributes.

## Devices

Heat pumps, EV chargers and other devices are added under **Configure →
Devices**, like the cars in EV Smart Charger: **Add a device** → a name and a
type → the entities of that type. Devices can be changed or removed in the
same list. Each device becomes its own device in Home Assistant with three
sensors, named from a slug made of the name when the device is added (the
slug stays when the device is renamed):

- `sensor.powerpilot_<slug>_status`
- `sensor.powerpilot_<slug>_power` — W (attribute `source`: sensor, energy,
  off or none)
- `sensor.powerpilot_<slug>_energy_today` — kWh since midnight

Without a power sensor the power is derived from the energy meter.

The heat pump set up before 0.8.0 becomes the device "Heat pump" with the
slug `heat_pump`, so its entities (`sensor.powerpilot_heat_pump_status` ...)
keep their ids and history.

### Heat pump

Works with any brand: you pick the entities its integration offers.

| Role | Entity | Required |
| --- | --- | --- |
| Running | switch, binary_sensor, input_boolean, sensor | Yes |
| Eco mode | switch, binary_sensor, input_boolean, select, sensor | No |
| Indoor temperature | sensor | No |
| Outdoor temperature | sensor | No |
| Power (W or kW) | sensor | No |
| Energy (kWh, increasing meter) | sensor | No |

- Running understands on/off, text states such as `heating` / `idle` /
  `standby`, and numbers (above 0 = running, e.g. compressor frequency).
- Eco is on when the state is on, or when a mode name contains `eco`.
- Status: `off`, `on`, `eco` or `unknown`, with temperatures, power and
  energy as attributes.

#### Schedule (shadow mode)

Each heat pump has its own settings on its own tab of the PowerPilot
page, below the schedule (also entities, kept over restarts):

| Setting | Entity |
| --- | --- |
| Mode: Read (default) / Shadow | `select.powerpilot_<slug>_mode` |
| Schedule: Auto / Manual | `select.powerpilot_<slug>_schedule_mode` |
| Auto: run hours per day (on the day's cheapest hours) | `number.powerpilot_<slug>_run_hours` |
| Manual: the weekday on / off | `switch.powerpilot_<slug>_monday` … `_sunday` |
| Manual: start / stop time (every 15 minutes) | `select.powerpilot_<slug>_monday_start` / `_stop` … |
| Only below outdoor temperature | `switch.powerpilot_<slug>_outdoor_limit` |
| Outdoor temperature limit (°C) | `number.powerpilot_<slug>_max_outdoor_temp` |

A stop before the start runs past midnight. The outdoor limit uses the
heat pump's outdoor temperature now for every hour ahead.

`sensor.powerpilot_<slug>_schedule` shows whether the heat pump would run
now (`run` / `off`, nothing in Read), with the reason (`auto`, `manual`,
`outdoor_limit`, `no_prices`), the hours ahead, the planned hours today
(`planned_today`) and the planned hours over every hour with a known price
(`planned_hours`, up to `planned_until`; at least a day ahead, more once
tomorrow's prices are in).
The heat pump's tab on the page draws the hours ahead. Nothing is sent to
the heat pump.

### EV charger

| Role | Entity | Required |
| --- | --- | --- |
| Charging power (W or kW) | sensor | Power or energy |
| Charger status | sensor, binary_sensor, select | No |
| Energy (kWh, increasing meter) | sensor | Power or energy |
| Charge plan (e.g. EV Smart Charger's `sensor.…evsc_night_charge_plan`) | sensor | No |

Status: `charging` (above 100 W), `idle` or `unknown`; the charger's own
status is the attribute `charger_status`. With a charge plan the status
sensor also has `planned_hours` and `planned_kwh`, and the battery plan
counts those hours as a load (see the battery planner).

### Other

A power sensor and / or an energy meter. Status: `on` (above 5 W), `off` or
`unknown`.

More entities:

- `sensor.powerpilot_house` — what the house uses (W); the flows and the
  device list (`devices`) are attributes
- `sensor.powerpilot_price` — total price now; the hours are attributes

Change the mapping any time under the integration's **Configure**: it
opens with a menu, **Devices** (only the device list) or **All settings**
(house meters, price, battery planner).

## Debug log

`switch.powerpilot_debug_log` (PowerPilot page, Settings tab →
Troubleshooting) writes everything PowerPilot logs, debug included, to
`custom_components/powerpilot/logs/<YYYY-MM-DD>.log`: one file per day,
the last 14 days are kept. Home Assistant's own log is not flooded. When it
was on before a restart, it is on again before the first price read, so the
start is in the file too. The path of today's file is the switch's
`log_file` attribute. Off by default.

## License

MIT. Parts of PowerPilot are based on
[EV Smart Charger](https://github.com/antbald/ha-ev-smart-charger) by Antonio
Baldassarre.
