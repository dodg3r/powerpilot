# PowerPilot

House energy overview and planner for Home Assistant.

PowerPilot reads your house — solar, grid, home battery, EV and heat pump —
and shows it in one place: a house with live energy flows and a price chart
that marks what the planner would do (charge battery, discharge, idle, charge
car, heat).

> **Read only by default.** PowerPilot sends nothing to a device unless you
> pick the mode Control for it. Since 0.16 only EV chargers offer Control
> (their current and on / off); the home battery and heat pumps stay read
> only / shadow, so their warranties are not affected.

## Status

| Module | State |
| --- | --- |
| Generic heat pump | Read only (0.1) |
| Devices: heat pumps, EV chargers and other devices, a tab each | Read only (0.8) |
| Solar panels and the home battery as devices; nothing needs them | Read only (0.13) |
| Heat pump schedule: Auto (cheapest hours) / Manual (per weekday) | Shadow mode (0.9): shown, nothing is sent |
| PowerPilot page in the sidebar: house with energy flows | Read only (0.2) |
| Price chart (price + addition, VAT) | Read only (0.2) |
| Home battery planner | Shadow mode (0.3): the plan is shown, nothing is sent |
| EV: EV Smart Charger's charge plan as a load in the battery plan | Read only (0.10) |
| EV charging: target level, ready by, cheapest hours and solar surplus | Read / Shadow / Control (0.16) |
| Load balancing on the main fuse (per phase) | 0.16: limits the EV chargers' current |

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
- **Automation** (0.15): a card on the Overview with the devices
  PowerPilot runs on automation (a heat pump or the home battery in Shadow,
  an EV charger with a charge plan from EV Smart Charger), what they draw
  now in total and each one's planned run; the rest are listed as read
  only. No controls on the Overview.
- **The devices**: one row per device on the Overview with when it is
  planned to run (tap to open it), and one tab per device with everything
  for that device: status, power, energy today, its planned run and, for a
  heat pump, its schedule and settings, for the home battery its mode,
  planner settings and plan against outcome, for solar its forecast,
  self-use and export. With more than three devices there is one
  **Devices** tab with a dropdown instead. Solar and the battery are drawn
  in the house view only when they exist.
- **Settings**: only what spans devices (battery covers EV, debug log).

Only what you map is shown.

## Grid meter

PowerPilot is modular: the only thing it needs for its price chart is a
price sensor. Everything else is added only if you have it, and the page
and the planners adapt (solar without a battery, a battery without solar,
only an EV charger, ...). The base setup is the price and, optionally, the
grid (or main fuse) meter; the house view needs the grid meter. Solar
panels and the home battery are devices (see below).

| Role | Notes |
| --- | --- |
| Grid power | Net, W or kW. Plus = buying. Tick "shows plus when selling" if yours is the other way round |
| Grid export power | Only if import and export are separate sensors |
| Outdoor temperature | Optional. The house use estimate follows it (else the first heat pump's outdoor sensor) |
| Weather forecast | Optional weather entity; the battery plan counts on more use in colder hours ahead |
| Main fuse (A) | Optional (0.16). 0 = no load balancing |
| Fuse margin (A) | Room kept below the fuse, default 1 A |
| Phase currents L1-L3 | Optional current sensors (A). Without them the grid power is split evenly over three phases |

**Load balancing** (0.16): with a main fuse, `sensor.powerpilot_main_fuse`
shows the highest phase current, each phase, the room left for the EV
chargers and whether a phase is over the fuse. The chargers share the room
in their order in the device list. An overload lowers the current at once,
a phase far over the fuse stops charging, more current comes back slowly
(one step every 20 s) and data that goes missing drops the charger to its
minimum, then stops it (the fuse logic of EV Smart Charger).

The house consumption is worked out: solar + grid − battery charging.
`sensor.powerpilot_house` also has `solar_self_use_w` (solar used at home,
solar minus what is sold) and `export_w`, with or without a battery.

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

It runs when there is a **home battery device** with its level, size and
both powers, and a price sensor (see Home battery below). Solar forecasts
come from the solar devices.

Settings that change over time are number entities, changed on the
battery's tab of the PowerPilot page (− / +) or anywhere in Home Assistant. They are kept over
restarts and the plan uses a change at once:

| Entity | Notes |
| --- | --- |
| `number.powerpilot_min_battery_level` | Lowest level the plan keeps (%). Default 10 |
| `number.powerpilot_max_battery_cycles` | At most this many times the battery size taken out per calendar day, counting what was already taken out today. 0 = no limit |
| `number.powerpilot_min_price_spread` | Per kWh. Grid charging only when the dearer hour it covers saves at least this much after losses. Solar surplus is not affected. 0 = off |
| `switch.powerpilot_battery_covers_ev` | May the battery discharge into the car in planned charging hours (see below). Default off. On the Settings tab, since it spans two devices |

The battery's mode is `select.powerpilot_battery_mode`, on the battery's
tab: **Read** (default) only shows the battery, **Shadow** plans
and shows the plan. Control is not offered; nothing is sent to the battery.

The battery's tab shows **plan against outcome** for the last 14 days: what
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
- **Outdoor temperature** (0.14): the house uses more when it is cold. With
  an outdoor temperature (the sensor picked in Configure → All settings,
  else the first heat pump's outdoor sensor) PowerPilot also learns how
  much more the house uses per degree colder than when each hour was learnt
  (heating only, used once it has seen at least a day of hours with
  different temperatures). With a weather entity (hourly forecast if the
  integration offers one, e.g. Met.no; else daily) each hour ahead gets its
  forecast temperature, so a cold snap raises the expected use before the
  profile has caught up. `sensor.powerpilot_battery_plan` shows
  `outdoor_temperature`, `load_slope_kw_per_c` and each hour's `temp`.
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

Solar panels, the home battery, heat pumps, EV chargers and other devices
are added under **Configure → Devices**, like the cars in EV Smart Charger: **Add a device** → a name and a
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
keep their ids and history. Solar and the battery set up before 0.13.0
become the devices "Solar" (slug `solar`) and "Battery" (slug `battery`);
the battery's mode, planner settings and plan keep their entity ids
(`select.powerpilot_battery_mode`, `number.powerpilot_min_battery_level`,
`sensor.powerpilot_battery_plan` ...) and move to the battery device.

### Solar panels

Several solar devices are allowed (panels on several inverters); their
power and forecasts are added up. A hybrid inverter is one solar device and
one battery device from the same integration.

| Role | Entity | Required |
| --- | --- | --- |
| Solar power (W or kW) | sensor | Power or energy |
| Energy (kWh, increasing production meter) | sensor | Power or energy |
| Solar forecast today / tomorrow (kWh for the whole day, e.g. Forecast.Solar or Solcast) | one sensor per roof direction, added up | No |

Status: `producing` (above 30 W), `idle` or `unknown`, with
`forecast_today_kwh` and `forecast_tomorrow_kwh`. The solar tab shows the
forecast, the solar used at home now and what is sold now.

### Home battery

One home battery. Its fixed facts are set with its entities:

| Role | Entity / value | Required |
| --- | --- | --- |
| Battery power (W or kW, plus = charging; tick the invert box if yours is the other way round) | sensor | Power or level |
| Battery level (%) | sensor, number | Power or level; the planner needs it |
| Battery size (kWh) | usable capacity, 0 = no plan | For the planner |
| Largest charge / discharge power (kW) | the lower of the battery's and the inverter's limit | For the planner |

Status: `charging`, `discharging`, `idle` or `unknown`, with `level`. No
energy-today sensor. The battery's tab has its mode, planner settings and
plan against outcome (see Home battery planner above).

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

**Solar surplus** (0.15): with solar panels (a battery is not needed) Auto
counts an hour with forecast solar surplus (the solar forecast minus the
house use estimate) at what that solar would sell for (the spot price),
for the part of the heat pump's power the surplus covers. So the heat pump
is placed on the sun when that is cheaper than the cheapest grid hour. The
heat pump's power is learnt from its power sensor (2 kW until then). The
schedule shows those hours in yellow and `solar_hours` on the sensor; the
solar tab shows the solar used at home (worth the total price) against the
solar sold (worth the spot price), today and for the surplus left of the
day (`sensor.powerpilot_house`: `solar_today`, `solar_surplus_today`,
`export_price`, `surplus_hours`).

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
| Car battery level (%) | sensor, number, input_number | For PowerPilot's own plan |
| Charging current setting (A) | number, input_number | For Control |
| Charger on / off | switch, input_boolean | For Control |

Fixed facts: car battery size (kWh, 0 = no planned charging), phases (1 or
3), lowest and highest current (A).

Status: `charging` (above 100 W), `idle` or `unknown`; the charger's own
status is the attribute `charger_status`. With a charge plan the status
sensor also has `planned_hours` and `planned_kwh`, and the battery plan
counts those hours as a load (see the battery planner).

**PowerPilot's own charging** (0.16, from EV Smart Charger):

- `select.powerpilot_<slug>_mode`: Read (default), Shadow or **Control**.
- `number.powerpilot_<slug>_target_soc` (default 80 %),
  `select.powerpilot_<slug>_ready_by` (default 07:00, every 15 minutes) and
  `switch.powerpilot_<slug>_solar_charging` (on).
- The energy the car misses to the target is placed on the cheapest hours
  with a known price before the ready-by time, at the highest current. An
  hour with forecast solar surplus counts at what the solar would sell for.
  Outside those hours the car takes live solar surplus (what is sold now
  plus what the car already takes), from the lowest current up.
- The main fuse has the last word (see Grid meter).
- `sensor.powerpilot_<slug>_charge_plan`: `charge` (planned hour), `solar`,
  `paused` (the main fuse), `idle`; attributes `reason`, `car_soc`,
  `needed_kwh`, `deadline`, `planned_hours`, `planned_kwh`, `solar_hours`,
  `want_a` (before the fuse), `current_a` (after it), `fuse_state`,
  `setpoint_a` and `hours`.
- Shadow shows what PowerPilot would set. Control sets the charger's current
  (a lower current at once, a higher one at most every 30 s) and turns it on
  and off. Back to Read or Shadow, PowerPilot leaves the charger as it is.
- Without a linked charge plan sensor, PowerPilot's own plan is the car's
  load in the battery plan.

### Other

A power sensor and / or an energy meter. Status: `on` (above 5 W), `off` or
`unknown`.

More entities:

- `sensor.powerpilot_house` — what the house uses (W); the flows and the
  device list (`devices`) are attributes
- `sensor.powerpilot_price` — total price now; the hours are attributes

Change the mapping any time under the integration's **Configure**: it
opens with a menu, **Devices** (only the device list) or **All settings**
(grid meter, price).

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
