<img src="custom_components/powerpilot/brand/icon.png" alt="PowerPilot" width="96" align="right">

# PowerPilot

> [!WARNING]
> **Under active development, not yet recommended for installation.**
> PowerPilot changes often, settings and entities may change between
> versions without migration, and parts of it are only tested on the
> author's own houses. Install it only if you want to follow the
> development and can live with things breaking.

House energy overview and planner for Home Assistant.

PowerPilot reads your house — solar, grid, home battery, EV and heat pump —
and shows it in one place: a house with live energy flows and a price chart
that marks what the planner would do (charge battery, discharge, idle, charge
car, heat).

> **Read only by default.** PowerPilot sends nothing to a device unless you
> pick the mode Control for it. EV chargers offer Control (their current
> and on / off) and heat pumps (their Eco entity on the day's most
> expensive hours, and optionally on / off outside their run hours); the home
> battery stays read only / shadow, so its warranty is not affected.

## What it does

- **Devices**: heat pumps, EV chargers, cars, solar panels, a home battery
  and other devices, each with its own tab. Nothing needs solar or a
  battery; the base is the price sensor.
- **The PowerPilot page**: a house with live energy flows, a price chart
  with the planner's decisions, energy statistics, plan against outcome,
  history per day (365 days) and a monthly report. Simple and Advanced
  view per user. English and Swedish everywhere.
- **Home battery planner**: plans charge / discharge on the real buy and
  sell prices (per quarter where the price sensor has them) with a
  strategy (Self-use First, Balanced Energy, Profit Max, or the inverter's
  own AI, which PowerPilot learns from). Shadow only: nothing is sent.
- **EV charging** (from EV Smart Charger): target level, ready by, the
  cheapest hours and solar surplus, cars, a weekly planner, Force and Stop
  charging, load balancing on the main fuse per phase with charger
  priority. Read / Shadow / Control.
- **Heat pump**: a schedule (Auto / Manual) and Eco on the day's most
  expensive hours, fewer when it is cold. Read / Shadow / Control.
- **Learning**: house use per hour and outdoor temperature, the solar
  forecast against what the panels gave, the inverter's own AI.
- **Dashboard cards**, mobile app notifications, a health card, export /
  import of settings and learning, a debug log.

The changes per version are in [CHANGELOG.md](CHANGELOG.md).

## Installation

Not recommended yet (see the warning at the top). To try it anyway:

- **HACS**: HACS → ⋮ → Custom repositories → add
  `https://github.com/dodg3r/powerpilot` with the type **Integration**,
  then download PowerPilot and restart Home Assistant.
- **By hand**: copy `custom_components/powerpilot` to your Home Assistant
  `custom_components` folder and restart.

Then add **PowerPilot** under Settings → Devices & services. The setup asks
for a name, the electricity price (the sensor, then what you pay and earn on
top of the spot price), the grid, the main fuse, your devices and the phones
for notifications. Everything can be skipped and changed later under
**Configure**, which has the same parts. From Home Assistant 2024.7 the longer
forms are split in groups; the ones only some houses need are folded.

## The PowerPilot page

PowerPilot adds its own page to the sidebar:

- **The house**: the energy flowing live between the grid, the solar
  panels, the home battery, the heat pump, the car at its charger and the
  house, with a label at each part (grid with the buy and sell price now,
  solar, battery level, heat pump Off / On / Eco, house) and the charger's
  session (status, power, the car's level, charged today and its cost, the
  next planned charge). Only what you have is drawn. The Settings tab
  chooses the picture (`select.powerpilot_house_style`): **Neon glass**
  (default: a glass house on a lit floor, flows that run as light to a core
  inside the house; more and faster with more power) or the **3D house**,
  and the price in its heading (`select.powerpilot_house_price_basis`): the
  buy price with the sell price under it (default) or the plain spot price
  alone, whatever the price charts show.
  Under the picture a row shows the solar produced today against the
  forecast, tomorrow's forecast and the total produced. Under the house each EV charger has its own card: status, power,
  the car's level against its target, charged today (kWh and money at the
  buy price), the next planned charge and Force charging with its current
  and target.
- **Energy statistics**: tiles with the day's cost (bought less sold),
  the average price paid and, with a home battery, what it saved, over a
  Sankey of where the day's energy came from and went. Bought and sold are
  for the whole house (money: bought at the buy price, sold at the sell
  price), since the meter cannot tell whether the sun or the battery sells
  (`sensor.powerpilot_house`: `grid_today`). The figures come
  from the grid's energy meters when they are picked (exact, and energy
  bought while Home Assistant was down is still counted the same day);
  otherwise the grid power is integrated. The card says which source today
  comes from.
- **History per day**: the arrows on Energy statistics and the price
  chart step back day by day (up to 365 days). A past day shows each hour's
  price and what the battery did, and the day's bought and sold, net cost,
  average price paid and battery saving. PowerPilot keeps a day log; older days come from Home Assistant's long-term statistics
  (estimated from hourly means).
- **Plan against outcome**: under Energy statistics, for the same
  day: what PowerPilot planned against what happened for the whole house
  (the home battery's saving, the solar and house use the battery plan
  counted on, each EV charger's planned charging and cost from the plan made
  when the car was plugged in, each heat pump's Eco hours) and why the day differed, the largest effect in money first
  ("Solar gave 3.8 kWh less than the forecast −4.07 kr"). Today counts the
  finished hours so far.
- **Monthly report**: what PowerPilot saved per month and device,
  on the **Reports** tab and in `sensor.powerpilot_month_saving`: the home battery
  (measured), EV chargers in Control (each session against charging at once
  from the plug-in at full power, with solar counted on both sides) and
  heat pump Eco (an estimate). Solar's worth is shown on its own. A notice
  on the 1st at 08:00 sums up last month.
- **The electricity price** per calendar day (Today 00-24, Tomorrow once
  its prices are out), per hour or per quarter (60 / 15 min). The axis runs
  from 0 to a ceiling (`number.powerpilot_price_chart_ceiling`, raised in
  whole steps by a higher price); an optional green line marks a price
  (`number.powerpilot_price_chart_green_line`). Tap a bar, or drag a
  finger along the chart, to read its price (lift the finger after a drag
  and it shows now again).
  With the battery planner each bar has the colour of the plan's decision:
  purple = charge from the grid, yellow = charge from solar, green = the
  battery covers the house, grey = rest. The past hours are dimmed.
  **Details** adds the planned battery level as a line, the outcome of past
  hours (a strip under each bar; a past bar has the colour of what
  happened) and the estimated saving. Tapping an hour in Details also gives the battery
  level in kWh ("Battery after the hour: 65 % (6.5 kWh)").
- **Automation**: the first card under Settings, with the devices
  PowerPilot can run on automation (heat pumps, the home battery, EV
  chargers), what the automated ones draw now in total and each one's
  planned run. Each has a switch: off = Read, on = the mode it
  had before (Shadow by default, Control for a device that was in
  Control). On the Overview the EV chargers' cards (Force charging) are
  the controls.
- **Your own Overview**: **Customise** at the top of the Overview
  (Advanced view) picks which cards show and in which order: move a card
  up or down (or drag it with a mouse), remove it, or add one, also a
  card per device with its picture and, if you like, its plan, weekly
  planner or what it gave under it. Kept per Home Assistant user;
  **Back to standard** gives the standard Overview back. The Simple view
  keeps its fixed cards.
- **The devices**: one row per device on the Overview with when it is
  planned to run (tap to open it), and one tab per device with everything
  to read and use daily: status, power, energy today, its planned run and, for a
  heat pump, its schedule, for the home battery plan against outcome and
  what it is used for at home,
  for solar its forecast and self-use. With more than three devices there is one
  **Devices** tab with a dropdown instead. Solar and the battery are drawn
  in the house view only when they exist.
- **Settings**: a row of buttons on top: **General** (automation, view,
  house picture, price chart, battery covers EV), **Notifications**,
  **Maintenance** (health, export / import, debug log, delete history) and
  one per device with what is set once for it (its mode, a
  heat pump's control type, the battery's strategy and planner settings,
  solar charging's fine-tuning, a car's priority). The **Health** card says
  what is wrong now: a picked entity that is missing, unavailable or has a
  unit its field cannot read (it is not counted), no
  price for the hour now or tomorrow's prices late, a heat pump in Control
  without its on / off or Eco entity, a weather entity
  without a forecast, a phone whose notify service is gone, an energy meter
  that stands still while the power runs, or a part of PowerPilot that
  keeps failing (logged once in Home Assistant's log, then once an hour).
  While it finds something, one line on top of the Overview says how many
  things there are to check (red for an error, orange for a warning) and
  opens the card.

Only what you map is shown.

### Simple and Advanced view

Settings → **View** picks **Simple** or **Advanced**, kept per Home
Assistant user (in the frontend's user data, so it follows the user to
every browser and phone). Without a choice, administrators see Advanced and
everyone else Simple.

- **Simple**: the house with its live flows, the price chart (today and
  tomorrow, 60 min; the price now green or red by its level), one plain line per device ("Charges from 01:00, ready
  about 05:00", "Running normally · Eco 17–19", "55 % · Discharging") with
  its automation on / off switch, each charger's card with Force charging. No device tabs, no details, no explanations; the Settings tab
  holds only the view.
- **Advanced**: everything.

An administrator can turn on **Simple view for users who are not
administrators** (`switch.powerpilot_simple_view_lock`): those users then
always see Simple, without the on / off switches and the Settings tab.

## Dashboard cards

PowerPilot brings its own cards for any Home Assistant
dashboard. They are loaded automatically when the integration starts: no
dashboard resource to add by hand. Edit a dashboard, choose **Add card**
and search for **PowerPilot**:

| Card | Type | Shows |
| --- | --- | --- |
| PowerPilot heat pump schedule | `custom:powerpilot-heat-pump-card` | A heat pump's schedule and Eco hours over the price |
| PowerPilot charge plan | `custom:powerpilot-charge-plan-card` | An EV charger's charge plan over the price, with the car's level, target and ready time |
| PowerPilot energy statistics | `custom:powerpilot-energy-card` | Where the day's energy came from and went (Sankey), with day arrows |
| PowerPilot price chart | `custom:powerpilot-price-card` | The price chart only: today and tomorrow, 60 / 15 min, with or without the battery plan |
| PowerPilot house | `custom:powerpilot-house-card` | The Overview's house picture with its energy flows, live |
| PowerPilot device | `custom:powerpilot-device-card` | Any device's picture from its tab (level or power, status, figures), optionally with its plan, weekly planner or what it gave under it, or the whole device as on its tab |
| PowerPilot load balancing | `custom:powerpilot-fuse-card` | The main fuse like a device's picture: the most loaded phase against the fuse, each phase's current and the load per phase (house and EV chargers) |

The cards are the PowerPilot page's own cards. They follow
your Home Assistant theme by default (card background, text, lines, corners,
shadow, border, font and the accent colour of buttons and links; the chart's
data colours stay). Choose **Appearance: PowerPilot design** in a card's
editor (`appearance: powerpilot`) to keep the PowerPilot page's own look.
The PowerPilot page itself always keeps its design. Each has a visual editor: the
device (for the heat pump and charge plan cards), the hours shown (today and
tomorrow, or today only), an optional title and, for the energy statistics,
the day arrows. In YAML:

```yaml
type: custom:powerpilot-heat-pump-card
device: heat_pump      # the device's slug; empty = the first heat pump
range: today           # all (default) or today
title: Heat pump       # optional
appearance: powerpilot # optional: the PowerPilot design instead of the theme
view: simple           # optional: simple / advanced; empty = follow the user's view
```

Every card follows the user's Simple / Advanced view unless **View** in its
editor says otherwise: a family dashboard can use `view: simple` (no
explanations, no details, no 15 min, no past days).

```yaml
type: custom:powerpilot-price-card
show_plan: false       # prices only (default true: the battery plan's colours)
resolution: quarter    # hour / quarter; empty = as on the PowerPilot page
```

The price card's 60 / 15 min buttons only change that card.

```yaml
type: custom:powerpilot-house-card
price_basis: spot      # buy / spot; empty = as the page's house picture
```

```yaml
type: custom:powerpilot-charge-plan-card
device: garage         # the charger's slug; empty = the first EV charger
chart_only: true       # the chart alone: no status lines, no tiles under it
```

```yaml
type: custom:powerpilot-house-card
style: iso             # neon / iso; empty = as on the PowerPilot page
```

The house card follows the meters live, like the page. A tap on a device
in it opens that device on the PowerPilot page.

```yaml
type: custom:powerpilot-device-card
device: heat_pump      # any device's slug; empty = the first device
below:                 # optional: the device's own cards under the picture
  - schedule           # heat pump: Auto / Manual (Advanced view)
  - plan               # heat pump, EV charger, home battery: the plan with the price chart
  - force              # EV charger: Controls (Stop charging, Force charging with current and target); Simple without Stop charging
  - week               # heat pump (manual schedule), EV charger: the weekly planner
  # - value            # home battery, solar: what it gave
```

The device card shows the header of the device's tab for every type (home
battery, EV charger, heat pump, solar, car, other). A narrow card puts the
circle above the figures. A tap on the picture opens the device's tab.

```yaml
type: custom:powerpilot-device-card
device: heat_pump
whole: true            # everything on the device's tab, in the same order; `below` is then not used
```

With **Show the whole device** (`whole: true`) the card is the device's whole
tab, controls included, and follows it in later versions. It is tall: give it
a column or a view of its own. Simple view shows no settings.

```yaml
type: custom:powerpilot-fuse-card   # no options besides title, view and appearance
```

The load balancing card looks like a device card, so it stacks with them:
the circle is the most loaded phase against the main fuse (green, orange
from 80 %, red over the fuse), the tiles each phase's current, and the
phase bars (house and EV chargers) sit under it. It needs the main fuse
set in PowerPilot; without phase current sensors the phases come from the
grid power split evenly. It shows in Simple view too.

The cards only show: settings and controls stay on the PowerPilot page,
except on the device card, whose controls change PowerPilot's own settings as
on the device's tab.
After an update, reload the browser page once to get the new cards.

### One-tap charge plan for tomorrow

Each EV charger has a switch **Charge plan for tomorrow**
(`switch.powerpilot_<charger>_quick_plan`, SV "Laddplan till i morgon").
On sets tomorrow in the weekly planner to
car ready, ready time 10:00 and target 80 % (turned on before 04:00 it
plans for the same morning). It is a one-off: once the ready time has
passed the switch turns itself off and the day gets its own values back (a
value you changed by hand in between is kept), so the weekly planner is the
same as before. Turn it off earlier to give the day back at once. Change
the time and target with `select.powerpilot_<charger>_quick_time` and
`number.powerpilot_<charger>_quick_target`. The switch's attributes show
the plan it set (`ready_by`, `target`). The charger's mode must be Shadow
or Control for the plan to do anything. On a dashboard:

```yaml
type: button
entity: switch.powerpilot_garage_quick_plan
name: Ready tomorrow morning
icon: mdi:car-clock
show_state: true
tap_action:
  action: toggle
```

### Plan per hour or quarter hour

Settings → the charger → Charge plan settings → **Plan per**
(`select.powerpilot_<charger>_plan_step`). Hour (the default) charges in the
cheapest hours. Quarter hour charges in the cheapest quarters, held together
in longer passes: another pass or a pause must save more than 1 in the price's
currency. It needs a price sensor with quarter-hour prices; without them the
plan is per hour.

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
| Grid energy bought (kWh meter) | Optional. The grid's import energy meter (always increasing), the same one the Energy dashboard uses. Bought today and per hour are counted from it |
| Grid energy sold (kWh meter) | Optional. The grid's export energy meter. Sold today and per hour are counted from it |
| Outdoor temperature | Only needed without a heat pump's outdoor sensor or a weather entity. The house use estimate follows it |
| Weather forecast | Optional weather entity; the battery plan expects higher use in colder hours ahead |
| Main fuse (A) | Optional. 0 = no load balancing |
| Fuse margin (A) | Room kept below the fuse, default 1 A |
| Load balancing | Show and limit (default), only show, or off |
| Hard limit above the fuse (A) | A phase this far above the fuse stops the chargers at once, default 10 A |
| Phase currents L1-L3 | Optional current sensors (A). Without them the grid power is split evenly over three phases |
| Consumed power L1-L3 | Optional: the same meter's power per phase (W or kW; one sensor with L1 / L2 / L3 attributes gives all three). Tells whether a phase buys or sells, and a steady load from a frozen current sensor. Pick consumed power; a sensor that also shows sold power must show it as negative |
| Returned power L1-L3 | Optional: the same meter's returned (sold) power per phase. Without it, what a phase sells is worked out from the grid's total |

When the setup has never had the energy meters, the grid step suggests
the grid meters from the Energy dashboard. One meter works too: the other
direction then comes from the grid power. Past days read the meters'
hourly sums from Home Assistant's long-term statistics.

**Load balancing**: with a main fuse, `sensor.powerpilot_main_fuse`
shows the highest phase current, each phase, the room left for the EV
chargers (per phase) and whether a phase is over the fuse; the page shows
it as a row under the house picture. A phase that sells shows 0 A.
A current sensor does not tell its direction: with the meter's power per
phase picked, each phase that consumes power counts in full, also while the
house sells in total, and a phase that sells gives the chargers room, also
while the house buys. Where that is not certain the phase counts as load.
Without those sensors the whole house's direction counts for every phase.
The chargers share the room
by priority: when the current runs short the house is never lowered,
the home battery first lets go of its grid charging, heat pumps are not
touched and the charger with the lowest priority is lowered first (to its
lowest current, then paused). The priority belongs to the car
(`select.powerpilot_<car>_priority`: high, normal or auto; auto puts the
car with the least time left to its ready time first; Force charging counts
as high). A charger whose automation is off (Read) takes no part. An overload lowers the current at once,
a phase above fuse + the hard limit stops charging at once (with a 120 s
hold), more current comes back only once the room has held for 60 s (in one
step, to the lowest room seen meanwhile) and data that goes missing drops
the charger to its minimum, then stops it after 2 minutes (the fuse logic
of EV Smart Charger). One phase without a reading is enough. So is a
frozen one, judged only while a charger draws: no report at all from the
meter for 2 minutes, or a phase the charger draws on whose value has not
changed for 5 minutes. With the meter's power per phase picked too, a
current that stands still while its power moves a little is a steady load
and not frozen; a power that has gone more than about 350 W away for a
minute without the current moving shows a frozen one (from 2 minutes). A
steady but healthy phase moves when the charger is lowered; it is then trusted again
and for twice as long (at most 8 and 20 minutes). A frozen phase shows on
the Health card. When the fuse stops a charger its current is also set to
the lowest, in case it misses the stop (for any other stop when it still
runs 30 s later), and when Home Assistant stops normally a running charger
in Control goes to its lowest current first; a charge started by hand gets
its current back after the start. Nothing in Home Assistant helps in a
crash: only the charger's own protection does. With **Only show** the room is worked out and shown
(`fuse_would_a` on the charge plan) but the chargers are not limited;
**Off** has no load balancing and no fuse sensor.

The house consumption is worked out: solar + grid − battery charging.
`sensor.powerpilot_house` also has `solar_self_use_w` (solar used at home,
solar minus what is sold) and `export_w`, with or without a battery.

## Electricity price

Pick a price sensor. The price chart and every plan need it. PowerPilot
reads hourly prices for today and tomorrow from:

- **Nord Pool from HACS** and similar sensors with `raw_today` /
  `raw_tomorrow` attributes (lists of `{start, end, value}`).
- Sensors with plain `today` / `tomorrow` attributes: lists of 24 hourly or
  96 quarter-hourly prices from local midnight.
- Sensors with a `forecast` attribute (a list of `{start, end, price}`
  from now on), such as the **1KOMMA5° Heartbeat** integration's current
  electricity price. The list starts at the time now, so PowerPilot keeps
  today's earlier prices itself, also over a restart (only the time Home
  Assistant was down can be missing). 1KOMMA5°'s price includes its own parts and VAT; the
  sensor also shows them (`grid_costs`, `vat_rate`), so PowerPilot turns
  the list back into spot prices and the price parts under Configure →
  Electricity price apply as with Nord Pool. A sensor without those two attributes
  is read as it is: then set the parts it already includes to 0.
- **The core Nord Pool integration** (Home Assistant's built-in one). Its
  sensor has no price list, so PowerPilot asks the
  `nordpool.get_prices_for_date` service for today and tomorrow (price per
  MWh, converted to per kWh). This needs the integration **installed on the
  same Home Assistant** as PowerPilot: the service works from the sensor's
  config entry.

15-minute prices (Nord Pool since October 2025) are used where the sensor
has them; plans that work per hour use the hour's average.

### Buy and sell prices

The price sensor gives the spot price (Nord Pool: without VAT). What you
really pay and earn is set in the setup and under **Configure → Electricity price**, on the two
pages after the sensor; no
helpers are needed. Amounts are per kWh in the price sensor's currency
(kr: 0.125 = 12.5 öre).

- **Buying**: spot × (1 + VAT) + supplier markup + grid fee + energy tax.
  The markup, grid fee and energy tax are entered **with VAT**, as on the
  bills. With a time tariff the grid fee can have a lower low-load value.
- **Selling**: spot (without VAT) + the grid company's **grid benefit**
  (nätnytta) for the hour + any other addition per sold kWh (+ or −). No
  VAT.
- **High load**: months, weekdays, from / until (hourly; an end before the
  start runs past midnight) and whether public holidays are low load
  (Swedish holidays plus Midsummer, Christmas and New Year's Eve). The grid
  company decides these; the defaults are Ellevio's: weekdays 06–22,
  November to March.

Example (Tibber + Ellevio, SE3, November 2026): VAT 25 %, markup 0.125,
grid fee 0.26, energy tax 0.45; grid benefit 0.063 high load and 0.051 low
load. A spot price of 1.00 kr then costs 2.085 kr to buy and earns 1.063 kr
sold on a weekday at noon.

The buy price is what the price chart, the plans and Bought show
(`sensor.powerpilot_price`, with `spot`, `sell` and `parts` attributes and
`sell` per hour). The sell price (`sensor.powerpilot_sell_price`) is what
sold power earns in Sold, the solar and battery worth, solar surplus hours
for heat pumps and chargers, and in the battery plan: storing solar costs
what it would have sold for.

**A sensor synced from another Home Assistant** (Remote Home Assistant)
works when it carries the price lists as attributes (Nord Pool from HACS,
for example). A core Nord Pool sensor synced that way only brings its state:
there is no config entry and no service on this instance, so there are no
hourly prices. The page then says so ("No hourly prices from
…") with the fix: install Nord Pool on this Home Assistant and pick its
sensor, or pick a sensor with `today` / `tomorrow` attributes.

At start the price sensor is often not ready yet (Nord Pool still loading,
or a sensor synced from another Home Assistant not connected yet).
PowerPilot then re-reads it every 30 seconds for up to 10 minutes, when
Home Assistant has started and when the Nord Pool service appears. A read
that comes back empty keeps the prices already known for today and later.
The page says whether no sensor is picked, it is waiting for the sensor,
or the sensor has no hourly prices PowerPilot can read;
`sensor.powerpilot_price` has the attributes `source` (`attributes`,
`nordpool_service`, `not_mapped`, `sensor_missing` or `unsupported`) and
`price_sensor`.

## Home battery planner (shadow mode)

PowerPilot plans when the home battery should charge, rest or cover the
house, from the electricity price. **Shadow mode: the plan is only shown;
nothing is sent to the battery.** The battery's own app keeps control.

It runs when there is a **home battery device** with its level, size and
both powers, and a price sensor (see Home battery below). Solar forecasts
come from the solar devices.

Settings that change over time are number entities, changed under
Settings → the battery on the PowerPilot page (− / +) or anywhere in Home Assistant. They are kept over
restarts and the plan uses a change at once:

| Entity | Notes |
| --- | --- |
| `number.powerpilot_min_battery_level` | Lowest level the plan keeps (%). Default 10 |
| `number.powerpilot_max_battery_cycles` | At most this many times the battery size taken out per calendar day, counting what was already taken out today. 0 = no limit |
| `number.powerpilot_min_price_spread` | Per kWh. Grid charging only when the dearer hour it covers saves at least this much after losses. Solar surplus is not affected. 0 = off |
| `switch.powerpilot_battery_covers_ev` | May the battery discharge into the car in planned charging hours (see below). Default off. On the Settings tab, since it spans two devices |

The battery's mode is `select.powerpilot_battery_mode`, under
Settings → the battery: **Read** (default) only shows the battery, **Shadow** plans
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
- **Strategy** (`select.powerpilot_battery_strategy`): with
  **Self-use First** (default) discharging only covers the house's own use;
  nothing is sold from the battery. **Balanced Energy** also sells from
  the battery when the sell price, less the wear cost per sold kWh
  (`number.powerpilot_battery_wear_cost`), beats keeping the energy,
  but never below the reserve for own use
  (`number.powerpilot_battery_reserve_level`, 50 %). **Profit Max** sells
  down to the lowest level and only goes for the most money. **Inverter's
  own AI** leaves the battery to its manufacturer's AI.
  PowerPilot only reads the battery then (no battery plan, no plan
  notices). You make **inverter profiles** under Settings → the battery: a name of
  your own for the mode the inverter runs (inverters name their modes
  differently, e.g. "Profit Max" or "Self-consumption") and the PowerPilot
  strategy it is compared with; `select.powerpilot_inverter_profile` picks
  the one in use. In the background PowerPilot plans with that strategy
  and, per hour, replays its decision on what really happened and counts
  in money what the inverter's AI did better or worse, kept per profile
  for 60 days. Clear patterns (it charged when PowerPilot would not, it
  sold, ...) become suggested settings (min price spread, max cycles, wear
  cost, strategy) after 48 hours over 3 days on today's settings; a
  suggestion changes a PowerPilot setting only when you tap Apply. The strategy and what was learnt are under Settings → the battery. The battery
  is never controlled: the strategy changes the plan only. Solar the battery stores costs what it would have sold for (the
  sell price), so it stores solar only when a later hour is dearer
  after losses.
- The house's use is estimated per hour of the day from the measured hours.
  The first measurement of an hour replaces the start value (1 kW), later
  ones weigh less and less, down to 20 %. Hours not measured yet use the
  average over all hours.
- **Outdoor temperature**: the house uses more when it is cold. With
  an outdoor temperature (the sensor picked in Configure → Grid,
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
- **Solar forecast learning**: each day the forecast the night's plan
  used is compared with what the panels produced. PowerPilot learns how
  much the forecast misses on dull, mixed and clear days and how the sun
  spreads over the hours (shade, roof direction), and from 10:00 today's
  rest follows how the day has gone. The plan uses the corrected forecast
  after 7 days ("Correct the solar forecast" under Settings → the solar panels, on; the solar tab shows the
  forecast against the outcome).
- **Fewer Eco hours when it is cold** (Settings → the heat pump, off by
  default): the day's Eco hours shrink from the maximum at 0 °C to none at
  a limit (default -20 °C), by the day's mean forecast temperature.
- **EV charging**: an EV charger in Shadow or Control adds the
  planned hours of its own charge plan as a load. The car takes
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

Solar panels, the home battery, heat pumps, EV chargers, cars and other
devices are added under **Configure → Devices** (cars also under
**Configure → Cars**), like the cars in EV Smart Charger: **Add a device** → a type and a
name → the entities of that type. Devices can be changed or removed in the
same list. Each device becomes its own device in Home Assistant with up to
three sensors, named from a slug made of the name when the device is added (the
slug stays when the device is renamed):

- `sensor.powerpilot_<slug>_status`
- `sensor.powerpilot_<slug>_power` — W (attribute `source`: sensor, energy,
  off or none)
- `sensor.powerpilot_<slug>_energy_today` — kWh since midnight (not for
  the home battery or EV chargers, whose
  `sensor.powerpilot_<slug>_charged_today` counts the same)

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
| Energy today (kWh, starts over each day) | sensor | Power or energy |
| Total energy (kWh, lifetime production meter) | sensor | Power or energy |
| Solar forecast today / tomorrow (kWh for the whole day, e.g. Forecast.Solar or Solcast) | one sensor per roof direction, added up | No |

Status: `producing` (above 30 W), `idle` or `unknown`, with
`forecast_today_kwh`, `forecast_tomorrow_kwh` and
`produced_today_kwh` / `produced_total_kwh`. The daily sensor gives
"Produced today" under the house picture at once (a total built from the
Energy dashboard's statistics only moves once an hour). With only one of
the two the other is worked out: only the total, today is its increase
since midnight; only the daily sensor, PowerPilot counts the total itself,
started from the sensor's statistics sum where Home Assistant has one. With
both, a daily sensor that still shows yesterday after midnight gives way to
the total until it starts over. For
the energy counting the total wins, else the daily sensor. The solar tab shows the
forecast and the solar used at home now (what is sold is on the Overview).

### Home battery

One home battery. Its fixed facts are set with its entities:

| Role | Entity / value | Required |
| --- | --- | --- |
| Battery power (W or kW, plus = charging; tick the invert box if yours is the other way round) | sensor | Power or level |
| Battery level (%) | sensor, number | Power or level; the planner needs it |
| Battery size (kWh) | usable capacity, 0 = no plan | For the planner |
| Largest charge / discharge power (kW) | the lower of the battery's and the inverter's limit | For the planner |

**Balances against the main fuse itself** (like EV Smart Charger):
tick it for a battery with its own fuse control and map its grid power per
phase (L1-L3, plus = charging from the grid; an invert box for the other
way round). Its grid charging is credited back before the chargers are
limited (it will lower that itself), and a lower charger current waits
10 s for the battery's power sensor. A phase still above the fuse after
10 s means the battery did not back off: its charging then counts as house
load and the chargers are lowered at once, until it stops charging from
the grid (tried again after 10 min). A meter slower than 10 s gets until
its next reading, at most 30 s. A hard limit trip never waits.

Status: `charging`, `discharging`, `idle` or `unknown`, with `level`. No
energy-today sensor. The battery's tab shows its plan and plan against
outcome; its mode and planner settings are under Settings → the battery
(see Home battery planner above).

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
| Eco control (for Control) | switch, input_boolean, select, input_select, climate | No |

- Running understands on/off, text states such as `heating` / `idle` /
  `standby`, and numbers (above 0 = running, e.g. compressor frequency).
- Eco is on when the state is on, or when a mode name contains `eco`.
- Status: `off`, `on`, `eco` (Eco, running), `eco_off` (Eco, standing
  still) or `unknown`, with temperatures, power and
  energy as attributes. Without an Eco mode entity the Eco control entity
  tells whether the heat pump is in Eco.

#### Schedule (shadow mode)

Each heat pump has its own settings on the PowerPilot page: the schedule
and Eco's hours on its own tab, the rest under Settings → the heat pump (also
entities, kept over restarts):

| Setting | Entity |
| --- | --- |
| Mode: Read (default) / Shadow / Control | `select.powerpilot_<slug>_mode` |
| Schedule: Auto / Manual | `select.powerpilot_<slug>_schedule_mode` |
| Auto: run hours per day (on the day's cheapest hours) | `number.powerpilot_<slug>_run_hours` |
| Auto: only when price is below (off) | `switch.powerpilot_<slug>_price_limit` |
| Auto: price limit (1.00, in the price's unit) | `number.powerpilot_<slug>_max_price` |
| Manual: the weekday on / off | `switch.powerpilot_<slug>_monday` … `_sunday` |
| Manual: start / stop time (every 15 minutes) | `select.powerpilot_<slug>_monday_start` / `_stop` … |
| Only below outdoor temperature | `switch.powerpilot_<slug>_outdoor_limit` |
| Outdoor temperature limit (°C) | `number.powerpilot_<slug>_max_outdoor_temp` |
| Eco on expensive hours (on) | `switch.powerpilot_<slug>_eco_expensive` |
| At most Eco hours per day (3) | `number.powerpilot_<slug>_eco_max_hours` |
| Less use during Eco (0.2 kWh per hour) | `number.powerpilot_<slug>_eco_during_kwh` |
| Extra use after Eco (0.5 kWh in all) | `number.powerpilot_<slug>_eco_rebound_kwh` |
| Hours the extra use spreads over (1) | `number.powerpilot_<slug>_eco_rebound_hours` |
| Learn from the heat pump (on) | `switch.powerpilot_<slug>_eco_learn` |

Manual is set in a weekly planner like the EV charger's: a column per
weekday with on / off and the start and stop times in 15-minute steps
(All days sets every day at once; on a phone, one card per day). A stop
before the start runs past midnight; the next day then shows under Till.
Tap a time to pick it, or hold − / + for an hour at a time.
The outdoor limit uses the
heat pump's outdoor temperature now for every hour ahead.

**Price limit**: with "Only when price is below" on, Auto picks its run
hours only among the hours under the price limit. The run hours are then
the most it runs: a day with too few such hours gets fewer, or none. The
limit is compared with the buy price (an hour with solar surplus: with the
lower price below). `price_limit` is the schedule sensor's reason when only
the limit keeps the heat pump from running now. The hours only the limit stops
have their own mark in the chart ("Stopped by the price limit",
`price_stopped` in the sensor's `hours`).

**Solar surplus**: with solar panels (a battery is not needed) Auto
counts an hour with forecast solar surplus (the solar forecast minus the
house use estimate) at what that solar would sell for (the spot price),
for the part of the heat pump's power the surplus covers. So the heat pump
is placed on the sun when that is cheaper than the cheapest grid hour. The
heat pump's power is learnt from its power sensor (2 kW until then). The
schedule shows those hours in yellow and `solar_hours` on the sensor; the
solar tab shows the solar used at home today (worth the total price) and
the surplus left of the day (worth the spot price if sold) (`sensor.powerpilot_house`: `solar_today`, `solar_surplus_today`,
`export_price`, `surplus_hours`).

`sensor.powerpilot_<slug>_schedule` shows whether the heat pump would run
now (`run` / `off`, nothing in Read; with the control type Eco
only, where the heat pump runs every hour, `eco` / `normal` instead, and
the schedule's own run / off in the attribute `plan_state`), with the reason (`auto`, `manual`,
`price_limit`, `outdoor_limit`, `no_prices`), the hours ahead, the planned hours today
(`planned_today`) and the planned hours over every hour with a known price
(`planned_hours`, up to `planned_until`; at least a day ahead, more once
tomorrow's prices are in).
The heat pump's tab on the page draws the hours ahead. The schedule itself
is never sent to the heat pump.

#### Learn from the heat pump

What Eco gives (less use during it, more use after it) is learnt from the
heat pump's own use while **Learn from the heat pump** is on: the Eco hours,
and up to four hours after them, are compared with the same clock hour on
other days, with the outdoor temperature taken into account. It needs
Control with an Eco entity, the heat pump's power or energy and an outdoor
temperature, and usually a few weeks (at least 21 days and 40 Eco hours).
Until the values are certain enough the three numbers above count. The
battery plan and the monthly report use them; they never control the heat
pump. The Eco hours must move a little from day to day, else there is
nothing to compare with.

#### Eco on expensive hours

Eco saves electricity on the dearest hours. With `eco_max_hours` set to N,
the heat pump goes to Eco on the N most expensive hours of each calendar
day, with or without a home battery and whatever the battery plan covers.
The day's hours are picked among all its known hours, the past
ones included, so the Eco hours stay put as the day goes on.

With the control type **Eco only** (the default) the heat pump runs every
hour, so the run hours (Auto / Manual, outdoor limit) are not used: the
heat pump's tab hides them and its chart shows only the prices and the Eco
hours (`schedule_used` on the schedule sensor). They are used with On /
off only and Both.

In **Shadow** the Eco hours are only shown: green marks under the bars in
the heat pump's price chart and in the Overview's price chart, "Eco
17–19" on the Overview's device rows. In **Control** PowerPilot switches
the Eco control entity from the heat pump's own integration: a switch or
input_boolean is turned on, a select gets its option containing `eco`, a
climate entity its Eco preset. Afterwards it is set back to what it was
(kept over a restart). Eco counts as set only once the entity
shows it: a command it does not follow within 2 minutes is sent again, at
most 3 more times, then PowerPilot gives up for that Eco period and sends
the notification "Heat pump Eco could not be set"
(`switch.powerpilot_notify_heat_pump_eco`). PowerPilot only gives back an
Eco it set itself; Eco turned off by hand after it was set is left alone
until the Eco period ends. Between two Eco periods at least 10 minutes
pass (giving back when Control is left goes at once). Nothing else is sent
to the heat pump.

`sensor.powerpilot_<slug>_schedule` attributes: `eco_now`, `eco_reason`
(`battery_short`, `expensive`, `not_now`, `not_needed`, `no_battery_plan`,
`no_prices`, `off`), `eco_hours`, `eco_uncovered`, `eco_entity`,
`eco_set_by_powerpilot`, `eco_control` (`owned`, `pending`, `by_hand`,
`failed`, `idle`); each hour has `eco`. Each battery plan hour has
`covered` (0-1).

#### Eco in the battery plan

Eco is a saving mode, not off: the heat pump runs in shorter intervals and
lowers its setpoint, so running during Eco is expected and the heat pump's
tab says so instead of "Would not run now". The battery plan counts on a
little less house use during each Eco hour (`eco_during_kwh`, 0.2 kWh)
and more after an Eco period, when the house and the water are cooler and
the heat pump runs flat out to catch up (`eco_rebound_kwh`, 0.5 kWh in
all, spread evenly over `eco_rebound_hours` hours, 1 by default); never below zero. This
counts only in Control with an Eco control entity, where the Eco is really
set, and not for the hour now when the Eco was not followed or was turned
off by hand. Whether an hour is covered is still judged on the house use
before Eco, so Eco's own saving does not undo its hours. Each battery plan
hour has `eco_cut_kwh` (below zero = more use); the schedule sensor has
`eco_during_kwh`, `eco_rebound_kwh`, `eco_rebound_hours` and
`eco_in_battery_plan`.

### EV charger

| Role | Entity | Required |
| --- | --- | --- |
| Charger model: Generic (1 A steps) or Tuya (6, 8, 10, 13, 16, 20, 24, 32 A) | choice | Yes (Generic) |
| Charging power (W or kW; L1 or the total) | sensor | Power or energy |
| Charging power L2, L3 (summed) | sensor | No |
| Charger status (Tuya, OCPP, ...) | sensor, binary_sensor, select | No |
| Energy (kWh, increasing meter) | sensor | Power or energy |
| Charging current setting (A) | number, input_number, select, input_select | For Control |
| Charger on / off | switch, input_boolean | For Control: a switch ... |
| Start and stop charging | button, input_button | ... or both buttons |
| Charger current L1, L2, L3 (A, measured; one sensor counts for every phase) | sensor | No |

Fixed facts: phases (1 or 3), lowest and highest current (A). The car's
level and battery size belong to the car (below).

Status: `charging` (above 100 W), `idle` or `unknown`; the charger's own
status is the attribute `charger_status`. The battery plan counts the
charge plan's hours as a load (see the battery planner).

The charger status tells whether a car is plugged in: `charger_free`,
`available`, `disconnected`, `unplugged`, `not_connected`, `no_car`,
`no_vehicle` mean no car; `unavailable` / `unknown` is no car either. An
unknown word counts as a car that is plugged in. Without a status sensor
PowerPilot assumes a car is plugged in. The page shows the charger's own word
in a tile, "Charger status".

**Full car.** The car's own level decides whenever it can be read. Without one
(a guest, silent sensors) a car that has charged is full when

- it draws nothing for a minute while the status still says `charging`,
- it pauses by itself (`SuspendedEV`) and the charger then says `finishing`, or
  the pause lasts 10 minutes, or
- the charger says the charging is complete for a minute.

`SuspendedEVSE` (the charger's own pause) and a stop PowerPilot asked for never
count. The page then says "Fully charged" also when the charger goes back to
`preparing`, until the car is unplugged; a short `available`, lost contact or a
restart does not matter. A full car ends the charge plan and the charger is
turned off, so nothing is drawn in expensive hours. Only with Force charging on may it
take power again, e.g. for heating; after 10 minutes of that it no longer counts
as full. No start is sent to a full or pausing car, within 30 seconds of
`available`, or while a charger with buttons says `finishing`.

A plugged-in car that does not charge says so in words: "Connected · Fully
charged" (100 %, its own charge limit, or full as above) or "Connected · Target
reached (80 %)" (Force charging's target, the charge plan's, else the weekly
planner's for today). The house sensor's `devices` hold it as `level_state`
(`full` / `target`) and `level_target`.

**PowerPilot's own charging** (from EV Smart Charger):

- `select.powerpilot_<slug>_mode`: Read (default), Shadow or **Control**.
- `select.powerpilot_<slug>_car`: the car on the charger, **Guest** first
  (always there: a car without sensors) and then the cars.
- **Weekly planner**: per weekday `switch.powerpilot_<slug>_<day>_ready`
  (car ready, off), `select.powerpilot_<slug>_<day>_ready_time` (08:00,
  every 15 minutes) and `number.powerpilot_<slug>_<day>_target` (80 %).
  The deadline is the ready time of the next day with car ready on; days
  off are skipped. No such day in the coming week: no charge plan, the
  chart shows the 5 cheapest hours, the car only takes solar surplus.
- `switch.powerpilot_<slug>_keep_weekly` (on): off makes a car-ready day
  turn itself off once its ready time has passed (one-off days).
- **Charge plan**: the energy the car misses to the day's target (capped by
  the car's charge limit) at `number.powerpilot_<slug>_night_amps` (16 A),
  on the cheapest hours with a known price before the deadline. An hour
  with forecast solar surplus counts at what the solar would sell for. The
  plan goes live when the prices reach the deadline, or at the sunset
  before it. Before a sunny day (solar forecast at or above
  `number.powerpilot_<slug>_solar_skip_kwh`, 15 kWh, 0 = off, with at least
  two sun hours before the deadline) the dark hours of the night before are
  only a reserve. Target reached holds for that deadline (a 1 % drop does
  not restart); raising the target re-opens it. A car without a level (the
  guest) charges until it is full: the 5 cheapest hours first, then, if it
  still takes power, the hours left before the ready time.
- `select.powerpilot_<slug>_profile`: `solar_surplus` (default; the car
  takes live solar surplus outside the planned hours) or `manual`. On the
  page: "Charge on solar surplus" on / off, under Settings → the charger.
- **Solar surplus** (EV Smart Charger's rules): the car may take what
  is sold, what it already takes and what the home battery charges, less
  what the battery discharges. It starts at 6.5 A per phase of surplus and
  keeps charging down to 5.5 A, both moved by
  `number.powerpilot_<slug>_solar_start_offset` (−4 … +4 A). A start and
  every raise wait 60 s (a raise goes one level at a time), a lower current
  or a stop waits 30 s, and after a stop a new start waits 120 s. Between
  the thresholds a charger at its lowest current keeps it, and a charger
  that is off starts at the lowest current after 120 s. With a home battery,
  `number.powerpilot_<slug>_battery_first` (0 %) keeps the battery's solar
  charging for the battery while its level is below it (100 = always).
- `sensor.powerpilot_<slug>_charged_today`: the charger's power
  integrated every 10 s from midnight (kWh), kept over a restart.
- `switch.powerpilot_<slug>_stop` (Stop charging) and `_boost` (Force
  charging: `number.powerpilot_<slug>_boost_amps`
  until `_boost_target` or a full car, whatever the price; the switch stays
  on until the car has been unplugged for a minute. Without a charger status
  sensor it turns itself off at its target instead).
  Stop and Force charging are never on at once. `charged_today`
  has the attribute `cost` (each part at the buy price when charged).
- Order: Stop charging > no car plugged in > Force charging > a
  planned hour > solar surplus > idle. The main fuse has the last word (see
  Grid meter).
- `sensor.powerpilot_<slug>_charge_plan`: `charge`, `solar`, `paused` (the
  main fuse), `idle`; attributes `reason`, `car`, `car_soc`, `target_soc`,
  `ready_day`, `needed_kwh`, `deadline`, `plan_active`, `solar_skip`,
  `planned_hours`, `cheapest_hours`, `planned_kwh`, `want_a` (before the
  fuse), `current_a` (after it), `fuse_state`, `fuse_mode`, `fuse_would_a`,
  `connected`, `car_full`, `charger_status_entity`, `control` (switch / buttons), `model`, `week`, `hours` and
  the solar surplus (`spare_w`, `surplus_a`, `solar_a`, `solar_pending`,
  `solar_pending_s`, `start_threshold_a`, `stop_threshold_a`,
  `battery_reserved_w`, `battery_first_active`).
- Shadow shows what PowerPilot would set. Control sets the charger's current
  (a lower current at once, a higher one at most every 30 s; Tuya lowers
  with stop, set, start) and turns it on and off with the switch or the
  buttons. A pressed button counts for 60 s, then the session status
  (`charging`, `suspended_ev`, `suspended_evse` = on), then the measured
  power. No start press while a session is open and no stop press when none
  is open (the charger would reject them). Back to Read or Shadow,
  PowerPilot leaves the charger as it is.
- In Shadow and Control, PowerPilot's own charge plan is the car's load in
  the battery plan.

### Car

| Role | Entity | Required |
| --- | --- | --- |
| Battery level (%) | sensor, number, input_number | No (never read: charged like the guest) |
| Charge limit (%) | sensor, number, input_number | No |
| Location | device_tracker, person | No |
| Connection | sensor, binary_sensor | No |

Fixed fact: battery size (kWh, 60). A car may not be called Guest.

Status: `connected` (home and plugged in), `home`, `away` or `unknown`.
**Automatic selection**: a car whose mapped location says `home` and whose
connection says `connected` / `on` / `plugged_in` / `plugged` becomes the
car on a charger when it arrives (only the moment it starts to match, only
when one car arrives at once, not right after a start). With one charger it
always becomes that charger's car; with several, the first charger whose
car is not itself home and plugged in. A manual choice stays until then.
**Guest** is picked when a car has been plugged in for 5 minutes while the
location of every car says it is somewhere else (a car without a location, or
with a silent one, is never taken as away); the earlier car comes back when the
guest leaves.

**When the car's sensors go silent** (unavailable or unknown) the car stays
on its charger and PowerPilot goes on from the last level it read, also after a
restart. What the charger has given the car since then (its energy meter,
else its power) is added. The charge plan runs until the target is reached
that way, or until the car is full (see the EV charger). A car whose level was
never read gets its last one from Home Assistant's history (10 days). The page
says the level is the last known one and when it was read; the attributes are
`level_remembered`, `level_read`, `level_read_at` and `charged_since_kwh`.
When the car answers again its own level counts. If the car was driven while
its sensors were silent, the remembered level can be too high and the car is
charged less than the target.

### Other

A power sensor and / or an energy meter. Status: `on` (above 5 W), `off` or
`unknown`.

More entities:

- `sensor.powerpilot_house` — what the house uses (W); the flows and the
  device list (`devices`) are attributes
- `sensor.powerpilot_price` — total price now; the hours are attributes

Change the mapping any time under the integration's **Configure**: it
opens with a menu: **Electricity price**, **Grid**, **Main fuse**,
**Devices**, **Cars** and **Notifications**. Each part is saved on its own.

## Notifications

PowerPilot can send notifications to the Home Assistant mobile app.
Pick the phones under **Configure → Notifications** (the `notify.mobile_app_…`
services). Each kind can be turned off under Settings → Notifications
(`switch.powerpilot_notify_<kind>`, all on by default):

- **Charging started / stopped** (`charging`): an EV charger started or
  stopped charging (held for a minute, at most every 10 minutes per charger).
- **Car ready** (`target_reached`): the car reached its target before its
  ready time.
- **Target at risk** (`target_risk`): the planned hours before the ready time
  cannot give the car what it misses (at least 1 kWh short), once per ready
  time.
- **Plug in the car** (`plug_in`): from 20:00, the car is needed within a day,
  misses energy and is not plugged in (chargers with a status sensor).
- **Main fuse stopped the chargers** (`hard_trip`): a phase went above the
  hard limit and a charger in Control was stopped.
- **Main fuse phase above the limit** (`fuse_overload`): a phase went above
  the limit and there was no charger to lower (phase and amps in the text).
- **Tomorrow's prices missing** (`prices_missing`): from 15:00, once a day.
- **Battery plan changes** (`battery_plan`, Shadow), **Battery not following
  the plan** (`battery_mismatch`, after 10 minutes) and **Battery starts
  charging, discharging or resting** (`battery_state`, off by default).
- **Heat pump Eco could not be set** (`heat_pump_eco`) and **Heat pump could
  not be turned off** (`heat_pump_power`), in Control.
- **Charger did not respond** (`charger_no_response`): a start / stop press
  was not confirmed after three tries.
- **Monthly report** (`monthly_report`): on the 1st from 08:00.
- **Something is wrong** (`health`): the Health card has a red finding, with
  what is wrong. Once per fault; again only when it was gone and came back.
  Orange warnings are not sent.

Nothing is sent for the state found at start, and texts follow Home
Assistant's language (English or Swedish). The latest 30 notifications are
listed under Settings → Notifications → Recent notifications and written to Home
Assistant's logbook.

### Quiet nights

Settings → Notifications → Quiet nights (`switch.powerpilot_quiet_nights`, on
by default) takes the sound away between two times
(`select.powerpilot_quiet_start` / `_quiet_end`, 22:00 to 07:00). The
notifications still arrive, without sound or vibration. The main fuse's two
notifications sound anyway unless `switch.powerpilot_quiet_fuse_sound` is
off. On Android the quiet notifications use a channel of their own,
"PowerPilot quiet". A live activity already shown goes on without sound; a
new one starts without sound on Android, but an iPhone always sounds when a
live activity starts, so there it waits until the night is over.

### Live activities on the phone

The same phones can show a card on the lock screen that keeps itself up to
date while something goes on: an iPhone Live Activity (iOS 17.2 and Home
Assistant 2026.7 or later) or an ongoing Android notification. The
Settings tab turns each case on or off (`switch.powerpilot_live_<case>`):
EV charging (on; optionally also while the car waits for the charge plan),
the home battery selling or charging from the grid (on) and a heat pump's
Eco hours in Control (off). By default a card starts only while the phone
is home.

## Kept over a restart, a reinstall and a backup

PowerPilot keeps what it has learnt and counted in Home Assistant's storage
under `/config/.storage`:

- `powerpilot.history` (written at most once a minute and when Home
  Assistant stops): the house use per clock hour, the battery planner's
  load profile, plan against outcome and battery cost, the inverter AI learning, the
  solar forecast learning, the monthly savings, charging sessions, heat pump
  Eco / on-off state, recent notices, today's counters and the meters' last
  readings;
- `powerpilot.days`: every finished hour for 365 days.

These files have fixed names. **Removing the integration and
adding it again keeps them**: nothing is deleted on removal, and the new
entry takes over the files (also older files named after the entry's id; the newest is taken, the
others are left alone and logged). Settings → Delete history
deletes the history itself; the measured hours without a date also start
today's numbers over. The devices, prices and settings in Configure
are Home Assistant's config entry and are set up again after a removal.

Each file has a version; an older file is brought up to date when it is
read. A file PowerPilot cannot read, or one written by a newer PowerPilot
(after a downgrade), is copied to `<file>.broken.bak` / `<file>.v<N>.bak`
before it is written over.

A Home Assistant backup that includes the Home Assistant part (`/config`)
holds all of it, the debug log files too; PowerPilot is an integration,
not an add-on. Restoring such a backup on another machine brings
everything along.

## Debug log

`switch.powerpilot_debug_log` (PowerPilot page, Settings tab →
Troubleshooting) writes everything PowerPilot logs, debug included, to
`/config/powerpilot_logs/<YYYY-MM-DD>.log`: one file per day,
the last 14 days are kept. Home Assistant's own log is not flooded. When it
was on before a restart, it is on again before the first price read, so the
start is in the file too. The path of today's file is the switch's
`log_file` attribute. Off by default.

## License

MIT. Parts of PowerPilot are based on
[EV Smart Charger](https://github.com/antbald/ha-ev-smart-charger) by Antonio
Baldassarre.
