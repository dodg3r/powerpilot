# Changelog

PowerPilot's changes, newest first. Release notes on GitHub are written
from these entries (in English).

## v0.131.0
- Fixed: **the charge plan chart with a ready time several days away.** It
  showed every hour until the ready time (154 for six days), so on a phone the
  bars got no width and the hour labels ran out of the card. A ready time more
  than 48 hours away no longer stretches the chart (`ev_charge.shown_hours`,
  `SHOWN_WINDOW_MAX`): it shows its usual 24 hours and every known price, hours
  without a price hatched. Nothing else in the chart changed.
- **A plan that waits for prices says when it is made**, e.g. "planned Thu
  around 13:00", on the charge plan and in the charger's header
  (`plan_expected_at`, sensor attribute of the same name). Once that time has
  passed without prices the old text shows. When the car charges is unchanged.

## v0.130.0
- **The main fuse knows which phases buy and which sell.** With the power per
  phase picked (Configure → Main fuse), a phase that consumes power counts
  with its whole current, also while the house sells in total; before, it was
  read too low and the car could get too much. A phase that sells gives the
  chargers room also while the house buys in total. For a sensor that only
  shows consumed power, what a phase at zero sells is worked out from the
  grid's total (`fuse_math.phase_directions`); what is uncertain counts as
  load. Without the power per phase: as before.
- **Returned power per phase** (`phase_export_l1` / `_l2` / `_l3`, optional):
  what each phase sells is then measured, and a steady selling phase whose
  returned power still moves is not taken for a frozen one.
- **A phase that sells shows 0 A** in the main fuse row and the load balancing
  card, no minus. `sensor.powerpilot_main_fuse` is 0 at the lowest; its
  attribute `phases` keeps the sign.

## v0.129.0
- **No false "reading stands still" from a steady load.** Three new optional
  fields, Configure → Main fuse → power per phase (`phase_power_l1` / `_l2` /
  `_l3`), let `fuse_watch.PhaseWatch` judge each phase by its current and its
  power: a current that stands still while the power moves a little is a
  steady load. A power more than 1.5 A (345 W) away for 60 s without the
  current moving shows a frozen current sensor, after 2 minutes instead of 5.
  Both still, or no power sensors: as before.
- Fixed: no minus sign in front of a zero ("−0.0 kWh", "−0.00") on the page
  and the dashboard cards.

## v0.128.2
- **Fixed: a car that comes home with a low level is charged for the next
  ready time.** A car still at its target when a ready time passed counted as
  done for the next one too, and stayed so after a drive. "Target reached" now
  holds only while the car is plugged in; unplugged, its level decides. A
  plugged-in car that drops a percent still does not start again. Needs the
  charger's status sensor, which tells that the car is unplugged.
- The notice "car ready" comes again when such a car has been charged.

## v0.128.1
- **Tested on a new Home Assistant too** (2026.10.4, Python 3.14), beside the
  oldest supported (2023.1). `requirements_test_new.txt`.
- **The page and the dashboard cards are tested in real browsers**
  (`browser_tests/`, Chromium and WebKit): every tab, card and editor draws,
  every control only sets PowerPilot's own settings, and redraws never move
  the page. Their house comes from the real integration
  (`tests/test_whole_house.py`: every device type run for a day and a half).
- Fixed on newer Home Assistant: the debug log is on from the very start when
  it was on before the restart.
- Fixed on newer Home Assistant: history written by a newer PowerPilot is read
  after going back to an older version, instead of starting empty.
- Fixed: the Reports tab no longer fails while PowerPilot starts again.

## v0.128.0
- **The EV charge plan per hour or per quarter hour**, chosen per charger:
  Settings → the charger → Charge plan settings → "Plan per"
  (`select.powerpilot_<charger>_plan_step`). Hour is the default and works as
  before.
- **Quarter hour** picks the cheapest quarters before the ready time and holds
  them together in passes: a new pass or a pause must save more than 1 in the
  price's currency (`charge_planner.pick_quarters`). A started quarter is
  finished, and nothing is planned past the ready time. A car without a level
  gets the 20 cheapest quarters.
- **With only hourly prices the plan is per hour**, whatever is chosen; the
  setting says so.
- **The charge plan's chart shows quarters** when the plan does, and the next
  charge is shown as e.g. 01:15–04:30 (page, cards and live activities). The
  price chart's 15 min view marks the charger's quarters.
- With a plan per quarter hour, what the charger took is costed at the
  quarter's price (Charged today, the monthly report).
- The plan sensor has `plan_step`, `planned_step_min` and `planned_quarters`;
  `planned_hours` stays a list of hours.

## v0.127.0
- **The house picture can show the spot price** in its heading
  (`select.powerpilot_house_price_basis`, Settings → General → House picture,
  "Show price as": Buy price (default) / Spot price). With spot only the plain
  spot price now shows (without VAT), no sell price. Its own choice, apart
  from the price charts'; plans and costs keep the buy price
  (`_housePriceBasis`).
- **House card**: option `price_basis` (buy / spot, empty = the page's choice
  for the house picture), as on the price card.
- **A spot price now is coloured by the day's spot prices**, in the house
  picture and above the price charts (price sensor attributes `spot_level`,
  `spot_quarter_level`). Above the charts the colour came from the buy price,
  which can differ with a grid fee for high load hours.

## v0.126.0
- **Setup and Configure list only the entities that fit each field**, by unit:
  energy fields Wh / kWh / MWh, power fields W / kW / MW, phase currents A, a
  battery level %, temperatures °C, the price sensor a price per kWh / MWh or
  a price list (`entity_fit.py`). A sensor without a unit is left out of the
  energy and power lists; one already picked always stays in its list. A
  charger's status, a car's connection and a heat pump's running / Eco state
  have no unit to go by and list what they did.
- **A wrong unit is refused when the form is saved**, with the entity, its
  unit and the units the field reads.
- **A wrong unit picked before is no longer counted.** A power sensor picked
  as the export meter was read as kWh, and each of its changes added to the
  energy sold. It now counts as no meter (the power counts instead) and the
  Health card says so.
- **An energy meter's increase is counted only if it is possible** in the time
  since it last moved: at most 5 kWh plus 100 kW for that time (before: up to
  200 kWh at any moment).
- **Delete history without a date also starts today's numbers over** (bought
  and sold, solar, battery, each device's energy today).

## v0.125.0
- **Plan against outcome counts an EV charger's planned charging once.** Each
  hour of the live charge plan was logged as it began. When the car did not
  charge in a planned hour, the need moved to a later hour and was counted
  again, so a day could show several times the real need. The outcome is now
  compared with the plan from when the car was plugged in (`ev_basis.py`),
  made again only for a new ready time, target or car, or when a level that
  was unknown is read. Nothing is planned while no car is plugged in.
- **A car without a level shows "need unknown"** in place of planned kWh.
- **Energy a car did not take is no longer shown as money gained.** A
  charger's amount is only the price difference on what it did charge.
- Days already logged keep their planned kWh. The charging itself and the
  battery plan are unchanged.

## v0.124.0
- **A connected car says when it is ready**, also without a car-ready day or
  Force charging: "Connected · Fully charged" at 100 %, at its own charge limit
  or when it takes no more, and "Connected · Target reached (80 %)" at or above
  the target. The target is Force charging's while it charges, the charge
  plan's, else the weekly planner's for today. It shows in the car's and the
  charger's header, the Overview, the Simple view and the cards. Display only:
  the charging is unchanged (`cars.level_state`).

## v0.123.0
- **PowerPilot knows when a car is full, also without its sensors**
  (`car_full.py`). The car's own level decides whenever it can be read. For a
  guest or a silent car the charger's readings do: no power for a minute while
  it says charging, a pause by the car followed by `finishing` or lasting 10
  minutes, or "complete" for a minute. The page then says "Fully charged"
  until the cable is out, also when the charger goes back to `preparing`, over
  a short `available`, lost contact and a restart. Before, such a car read as
  waiting and got new start commands.
- **A full car ends the charge plan and the charger is turned off**, so it can
  not start drawing in the expensive hours.
- **Force charging stays on until the car is unplugged**, also when the car is
  full or the target is reached. Before, it turned itself off at the target. A
  full car may take power again while it is on. Without a charger status sensor
  it still turns off at the target.
- **A guest charges until it is full.** Its 5 cheapest hours are no longer
  picked again among the hours left; if they are not enough it goes on until
  the ready time. Guest is picked by itself when a car is plugged in while all
  own cars are away, and the earlier car comes back afterwards.
- **A car whose level was never read** gets its last one from Home Assistant's
  history, plus what the charger has given it since. A car with a silent
  location reads "Unknown", not "Away".
- **The charger's own status in a tile** in the charger's header (its tab and
  the device card).
- No start is sent while a charger says `finishing` or just after `available`,
  and lost contact with the charger is no longer taken for an unplugged car.

## v0.122.0
- **The car's sensors may go silent.** When a car's level or connection is
  unavailable, PowerPilot keeps the car on its charger and plans from the last
  level it read plus what has been charged since, also over a restart
  (`car_memory.py`). The plan runs until its target, or until the charger
  says the charging is complete. The page says the level is the last known
  one and when it was read. Before, the car was charged like a guest (the 5
  cheapest hours) while its level was missing.
- **The setup in a logical order**: name, electricity price (now with what
  you pay and earn on top of the spot price, before only under Configure),
  grid, main fuse on its own page, devices (type first) and phones. Configure
  has the same parts, each saved on its own; "All settings" is gone. On Home
  Assistant 2024.7 and later the long forms are split in groups, and the
  ones only some houses need are folded. Existing choices are kept.
- **Clearer setup texts**: when solar's "Energy today", a heat pump's "Eco
  mode" and the outdoor temperature are needed; 15-minute prices and heat pump
  control are described as they work.
- **Hours the price limit stops show in the heat pump's chart**, as the
  outdoor limit's hours already did. The run hours are unchanged.

## v0.121.0
- **A whole device in one dashboard card.** The PowerPilot device card has a
  new option, "Show the whole device" (`whole: true`): everything on the
  device's tab, in the same order and with the same controls. It is drawn by
  the tab's own method (`_deviceWhole`), so it follows the tab in later
  versions. A tap on a value goes to its setting in the card; "More settings"
  opens the PowerPilot page. In Simple view it shows no settings. Cards
  without the option are unchanged.
- **The large price now matches the chart.** It could be 0.01 off (2.14
  against 2.13), since it was rounded twice. The house picture's price and
  solar's "Use now" are corrected the same way. Plans were never affected.

## v0.120.0
- **Quicker to set times in the weekly planners** (a heat pump's From / Till,
  a charger's Ready by). Tap the time to pick it: the phone's own time wheel,
  or type it on a computer ("14:00", "1430", "14"), rounded to the nearest
  quarter. Hold − or + to go an hour at a time; a tap is still 15 min.
- **A heat pump's run that passes midnight says so**: the next day's name, or
  "midnight" at 00:00, under Till. The schedule itself is unchanged.
- **Every device has a colour dot** in the device lists: the battery, solar
  and others use their type's usual colour, where the place was empty.
- **Solar's daily energy sensor may start over late.** One that keeps
  yesterday's value until the inverter wakes showed yesterday's production
  as today's. With a lifetime total set too, today now comes from the total
  until the daily sensor has started over (`solar_meters.py`).

## v0.119.0
- **The price now on the plan charts**: large at the top right of the EV
  charger's charge plan, the heat pump's schedule and the battery's plan,
  as on the price chart, on the device tabs and the dashboard cards (also
  the charge plan card's "Chart only"). Buy or spot as the chart shows,
  green or red by its level. These charts are per hour, so it is the
  hour's price.
- **A dashboard no longer jumps up in the companion app** on an iPad or
  iPhone. The device cards and the load balancing card were for a moment
  without height when they were drawn again (WebKit lays out a size
  container before its content), so the page became too short and was
  scrolled up. A card, and the PowerPilot page, now keeps its height until
  the new content is laid out (`_swap`).

## v0.118.0
- **Tomorrow's prices survive a restart.** When the price sensor first
  answers with today only, tomorrow's saved prices are kept until it has
  tomorrow itself, and the prices are read again every 30 s for up to 10 min
  until none is missing. The battery plan, charge plan and Eco hours use
  the same prices.
- **A health line on top of the Overview** ("2 things to check", red for an
  error, orange for a warning), only while the Health card finds something;
  a tap opens Settings → Maintenance. Advanced view only.
- **Learn from the heat pump** (`switch.powerpilot_<slug>_eco_learn`, on):
  how much less the heat pump uses during Eco and how much more after it is
  learnt from its own hours (`eco_learning.py`) and used in the battery plan
  and the monthly report's estimate. Until it is certain enough the numbers
  set before count; the page says so. Off: set the numbers yourself. The day
  log now keeps each hour's outdoor temperature (`outdoor_c`).
- **Quiet nights** (`switch.powerpilot_quiet_nights`, on, 22:00 to 07:00):
  notifications arrive without sound or vibration. The main fuse still
  sounds unless `switch.powerpilot_quiet_fuse_sound` is off. An iPhone
  always sounds when a live activity starts, so a new one waits until the
  night is over there.
- **New notification: Something is wrong (health)**
  (`switch.powerpilot_notify_health`, on), when the health turns red, with what is wrong, once per fault.

## v0.117.0
- **No "Everyday settings" heading.** The groups on a device's tab are cards
  of their own with their own names: Charge plan settings (EV charger),
  On / off settings and Eco settings (heat pump).
- "Charge plan current" is now called "Charge plan max current" (the main
  fuse can lower it). Only the name; `number.powerpilot_<slug>_night_amps`
  and its value are unchanged.
- **No Eco where Eco is not used.** With the control type On / off only, a
  heat pump's Eco reading no longer shows in the house picture, its header,
  the device lists and the Simple view.
- **The ring in a device's header has colour.** Its empty part has a light
  tone of the device's own colour instead of grey, and the filled part glows
  more. Also on the dashboard cards and the load balancing card.

## v0.116.0
- **"Charge on solar surplus" instead of the charging profile.** The choice
  Manual / Solar surplus on an EV charger's tab is now an on / off toggle
  under Settings → the charger, Solar charging. On = `solar_surplus` (the
  default), off = `manual`; the behaviour, the entity
  `select.powerpilot_<slug>_profile` and each charger's current choice are
  unchanged. What off means for a charge started by hand is behind the "i".
- The line under the weekly planners' title is gone (EV charger and heat
  pump).

## v0.115.0
- **The Settings tab in groups.** A row of buttons on top picks what is
  shown, so the common cards are no longer under every device: **General**
  (automation, view, house picture, price chart, battery covers EV; opens
  first), **Notifications** (phone notifications, recent notices, live
  activities), **Maintenance** (health, export / import, debug log, delete
  history) and one per device with its one-time settings. A device's "More
  settings" link and a tap on a value open its button.
- The inverter profiles moved from the battery's tab to the battery's
  settings, under the strategy.
- A heat pump's "Everyday settings" show which entity Control switches, or
  that none is picked, only behind the "i". The health card now reports a
  heat pump in Control without its on / off or Eco entity
  (`no_power_entity`, `no_eco_entity`).

## v0.114.0
- **Settings → Devices: what is set once has moved there.** A device's tab
  is now for reading and daily use; its one-time settings sit in a new
  Devices card on the Settings tab, one button per device
  (`frontend/panel/device-settings.js`):
  - heat pump: mode, control type, fewer Eco hours in the cold, Eco's
    numbers in the battery plan;
  - EV charger: mode, the charge plan's sun and battery limits, Solar
    charging's fine-tuning;
  - home battery: mode, strategy, the planner's numbers, and the card
    "Learnt from the inverter's AI";
  - solar: Correct the solar forecast; car: priority.
- The device's tab keeps the rest under "Everyday settings" (was
  Settings): a heat pump's schedule, limits, Eco on / off and hours; a
  charger's car, profile, current and Keep weekly charging. The inverter
  profile stays on the battery's tab.
- A link last on each tab opens the device's settings, and a tap on a value
  whose setting moved (usable energy, priority) goes there, also from a
  dashboard card. No entity has changed.
- The reserve for own use sits with the strategy also under the inverter's
  own AI.

## v0.113.1
- **Fix: the main fuse's values vanished in a calm house.** v0.113.0 took
  a meter that reported nothing for 2 min as frozen, also without a car
  charging. Many sensors only report a change, so a house at a steady 1 A
  lost its phase values until the next change and a charge could not
  start. A reading is now judged only while a charger draws, and the waits
  count from when it began (`fuse_watch.PhaseWatch`). A reading found
  frozen during a charge stays so until it moves.

## v0.113.0
- **The home battery gets 10 s to back off** (`fuse_watch.BatteryBackoff`).
  With "The battery balances against the main fuse itself" its grid
  charging was credited back without a limit, so a phase could stay up to
  the hard limit above the fuse if the battery did not lower it. Now a
  phase above the fuse (+0.5 A) for 10 s ends the credit and the chargers
  are lowered at once, until the battery stops charging from the grid or
  for 10 min. The wait before a decrease is 10 s too (was 15 s). A slow
  meter must be read again first, at most 30 s.
- **A missing or frozen phase is a fault** (`fuse_watch.PhaseWatch`). With
  phase sensors a phase without a reading was guessed from the grid power,
  and a frozen reading was trusted (the charger could even be raised). Now
  both drop the chargers to their lowest current and stop them after 2 min.
  Frozen = no report from the meter for 2 min, or a phase the charger
  draws on unchanged for 5 min; a steady but healthy phase is trusted
  again when it moves, and for twice as long (at most 8 / 20 min). Health
  finding `phase_frozen`; main fuse sensor attributes `frozen_phases` and
  `battery_backed_off`.
- **A stop also lowers the current** to the charger's lowest: at once when
  the main fuse stops it, else when it still runs 30 s later.
- **Home Assistant stopping** lowers every running charger in Control to
  its lowest current (load balancing on "Show and limit"). A charge
  started by hand gets its current back after the start.

## v0.112.1
- **Fix: a setting's value tapped on a dashboard card now scrolls to the
  setting.** The PowerPilot page opened at the device's tab but stayed at
  its top: Home Assistant draws a panel before it puts it on the page, and
  the page looked for the group only then. It now looks again until the
  group is on screen (at most 5 s), scrolls the element that really
  scrolls (in Home Assistant a container outside the panel; checked again
  after 0.7 s and put in place if a redraw stopped it) and the glow lasts
  over a redraw. Taps on the tab itself use the same scroll. The
  glow is a plain blue ring (2 s), also in browsers without `color-mix`.
- **Priority only with two chargers or more.** The priority only decides
  which charger gives way first at the main fuse, so with one EV charger
  the charge plan's Priority value and the car's Priority setting are not
  shown (`_manyChargers`). The setting keeps its value and shows again
  with a second charger.

## v0.112.0
- **A tap on a setting's value goes to the setting.** Values that show a
  setting open the device's tab scrolled to the group that sets it, which
  glows a moment (no motion with reduced motion): a heat pump's run hours
  and price limit (On / off settings), its Eco tile and "Eco at most"
  (Eco settings), a charger's ready time, target and the target under its
  ring (the weekly planner), its priority (the car's Priority), the home
  battery's "Usable above the lowest level" (Planner settings). On the
  page it scrolls within the tab; on a dashboard card it opens the
  PowerPilot page there. Advanced view only (Simple shows no device
  settings). Groups carry `data-anchor`, values `_gotoAttr`.

## v0.111.0
- **Load balancing card.** A new dashboard card,
  `custom:powerpilot-fuse-card` ("PowerPilot load balancing"), draws the
  main fuse like a device's header so it stacks with the device cards:
  the circle shows the most loaded phase against the fuse (green, orange
  from 80 %, red over the fuse), the tiles each phase's current, the
  status line the load balancing mode (or "Over the fuse"), and the phase
  bars (house and EV chargers) sit under it. Read only, also in Simple
  view. The header's drawing is shared (`_hero`).
- **Solar's worth, tidier.** "What the solar is worth" (the solar tab and
  the device card) shows the prices now as two tiles, "Use now" and "Sell
  now", in the row with "Used at home today", in place of the cramped
  "Now: use … · sell …" line.

## v0.110.0
- **Today's prices survive a restart.** With a price sensor that lists
  only from now on (1KOMMA5°'s `forecast`), the price chart's hours before
  a restart were empty for the rest of the day, and Eco and the heat pump's
  Auto picked among the remaining hours only. Today's and tomorrow's known
  prices (hours and quarters) are now kept in the history file and put back
  before the first price read; new prices still win. Prices kept for
  another price sensor are not used.
- **Starts on the saved prices.** When they cover the hour now, the plans
  and the chart start on them at once and the price sensor is read beside
  the setup, so a slow price source does not hold up the start.
- The quick re-reads at start still run until the sensor has given prices,
  also when restored ones are shown meanwhile.

## v0.109.0
- **Controls box on the charger's device card.** The charger's device card
  (`below: force`, the key unchanged so a card that has it keeps it) shows
  the grey Controls box from the charger's tab in place of the coloured
  Force charging box: Stop charging and Force charging, each in its own
  box with a toggle, and the current and target. In Simple view the box
  shows without Stop charging.
- **New look for Controls.** The Controls box (`_evControlsCard`, the same
  on the charger's tab and the card) has a small caption over each name
  ("Stop and hold", "High priority", "Charges at", "Stops at the target"),
  the hint in the heading, and the current and target side by side with
  wide steppers, stacked on a narrow card or phone.
- **Toggle on the Overview.** The Overview charger card's Force charging
  is a toggle in place of the Start / Stop button; the box keeps its
  colour.

## v0.108.0
- **Force charging on the device card.** An EV charger's device card
  (dashboard and your own Overview) can show its Force charging box under
  the picture (`below: force`, after its plan as on its tab): start /
  stop, current and target, the same box as on the charger's card on the
  Overview (`_forceBox`, shared). Shown in Simple view too, like the
  charger's card.

## v0.107.0
The device card, round two.
- **Auto / Manual on the card.** A heat pump's device card (dashboard and
  your own Overview) can show its schedule choice Auto / Manual (`below:
  schedule`, first), as on its tab: Advanced view only, and only while the
  schedule is used. Manual shows the weekly planner under it when that is
  picked too. The heat pump is the only device with this choice.
- **Weekly planner on a narrow card.** While the device card is narrower
  than 768 px (a dashboard section is about 500 px) the weekly planner
  shows one card per day, as on a phone, instead of seven columns that ran
  into each other.

## v0.106.0
The heat pump's on / off and Eco settings are kept apart.
- The heat pump's Settings card has one group **On / off settings**
  (schedule, run hours, price limit, outdoor limit, the on / off entity)
  and one **Eco settings** (Eco hours, fewer when cold, the Eco entity, Eco
  in the battery plan). The control type picks what shows: Eco only = the
  Eco group, On / off only = the on / off group, Both = both. Only the page
  changes; every setting works as before and keeps its value while hidden.

## v0.105.0
Price limit for the heat pump, and the price chart goes back to now.
- **Only when price is below** (heat pump, Auto schedule, under Run hours
  per day; off by default): with it on, the heat pump is planned only in
  hours under the **price limit**. Run hours per day is then the most it
  runs; a day with too few hours under the limit gets fewer, or none.
  `switch.powerpilot_<slug>_price_limit`,
  `number.powerpilot_<slug>_max_price` (default 1.00, in the price's
  unit). Compared with the same price Auto picks on: the buy price, or the
  lower price of an hour with forecast solar surplus. New schedule reason
  `price_limit`. Like the run hours it is used with the control types
  On / off only and Both, not with Eco only.
- **Price charts on touch**: when a finger that was dragged along or held
  on the chart is lifted, the readout goes back to now, as when a mouse
  leaves the chart. A quick tap still stays on its hour.

## v0.104.0
Your own Overview.
- **Customise** (top right of the Overview, Advanced view only) opens an
  edit mode: the cards on the Overview in their order, each with move up
  / move down / remove (on a computer also drag), and the cards that can
  be added: energy statistics, plan against outcome, this month's saving,
  each EV charger's card and a **device card** per device (the header of
  its tab, as the dashboard device card, a tap opens the tab).
- A device card can show its own cards **under the picture**: plan,
  weekly planner, what it gave (as the dashboard device card,
  `DEVICE_SECTIONS`; the parts are now drawn by the panel's
  `_deviceSection`, shared with the card).
- Kept per Home Assistant user in the frontend's user data
  (`powerpilot_overview`), like the Simple / Advanced view, with a copy
  in the browser; every change is kept at once. **Back to standard** drops
  it. No saved layout = the Overview as before. A removed device's card
  goes away; a new device or a card of a later version is offered under
  Add, never put in by itself.
- The Simple view keeps its fixed cards.

## v0.103.0
Device cards for dashboards.
- **PowerPilot device card** (`custom:powerpilot-device-card`): any
  device's header from its tab on the PowerPilot page (the circle with the
  level or the power now, the name, the status line and the tiles), for
  every device type: home battery, EV charger, heat pump, solar, car and
  others. The editor picks the device among all of them.
- **Under the picture** (`below`): the device's own cards in its tab's
  order. Heat pump and EV charger: its plan with the price chart and its
  weekly planner (the heat pump's only with a manual schedule); home
  battery: its plan and what it gave; solar: what it gave. The weekly
  planner can be changed in the card, like on the device's tab (only
  PowerPilot's own settings, Advanced view only).
- A narrow card (half a column, a phone) puts the circle on top and the
  tiles in one row, by the card's own width.
- A tap on the header opens the device's tab on the PowerPilot page (like
  the house card). Theme / PowerPilot design, Simple / Advanced, price
  basis and title work as on the other cards.

## v0.102.2
Cleanup, nothing new on the page: the large files split by area.
- **Panel parts.** `devices.js`, `prices.js`, `settings.js` and the
  entry file's view and lane methods are split into `chart.js` (the price
  chart drawer, device rows, `_planChart`), `day.js` (picking a day, a past
  day), `energy.js` (cost tiles, Sankey), `controls.js` (setting rows,
  steppers, toggles, groups, the weekly planner), `heat-pump.js`, `ev.js`
  (charger, car, fuse row), `battery.js` (battery settings, the inverter's
  AI, learning), `solar.js` and `simple.js` (the view, plain lines). Each
  part imports only the constants it uses. The page renders the same
  markup as before on every tab, device and card.
- **Battery planner.** The hour's readings are `battery_hour.HourAverage`
  (pure, tested: `measured` with the meters winning, `quarter_prices`,
  `stored_kwh`); the solar forecast per hour is `solar_forecast.py`
  (`solar_by_hour`, `forecast_kwh`, `sun_times`, `local_hour`, also used by
  the hub's solar learning, which had its own copy of `local_hour`);
  `_plan` runs in steps (`_plan_hours`, `_plan_rows`, `_decide`).
  `battery_plan.py` goes from 1255 to 1046 lines.
- **Tests** slice a panel method with `panel_source.between`, which stops
  at the end of the method's file.

## v0.102.1
Cleanup, nothing new on the page.
- **One battery column for the price charts.** The Overview's price card
  and a past day drew the battery plan's bars, the outcome strip, the
  legend and the lowest / average / highest tiles each from its own copy;
  they now share `_batteryCol`, `_actionLegend`, `_priceStats` and
  `_stats` (also used by the charge plan, heat pump and battery plan
  cards). The hour labels under every chart follow one rule (`_tick`:
  every third clock hour, fourth over 24 columns), so a chart that starts
  at any hour, a DST day and the 15 min view label alike. The start of the
  hour now has one helper (`_hourStart`). The 60 / 15 min and Buy / Spot
  toggles are drawn by one `_chartToggle` for the page and the price card.
- **Value readers.** `battery_energy`, `price_source` and `weather` use
  `values.state_number` instead of their own copies; `values.rounded`
  replaces three `_round` copies.
- **Removed:** `price_source.prices_from_attributes` and
  `async_read_prices` (only the tests used them) and four unused page
  texts.
- **Docs:** CLAUDE.md shortened again; README updated for the
  notifications, live activities, the battery strategy on its tab and the
  heat pump's weekly planner.

## v0.102.0
- **Quarters in the day log.** Each hour keeps its four quarters' buy and
  sell price (`q_price`, `q_sell`) and its 5-minute split added up per
  quarter (`q_flows`, kWh per path), merged over a restart inside the
  hour. Nothing on the page changes.
- **Battery comparison per quarter** (`tools/battery_compare.py`, not part
  of the integration): an hour with quarters is costed per quarter for all
  three: the real battery by its meters, PowerPilot's hour decision split
  over the quarters the way PowerPilot carries it out, and hindsight
  planned one quarter at a time. An older hour is costed at the hour's
  price for all three; before, the real battery kept its quarter-priced
  money while PowerPilot and hindsight were on the hour's price. The report
  gives how many hours were compared per quarter and what the real quarter
  prices gave in the others.

## v0.101.0
- **Live activities on the phone.** A card on the lock screen that keeps
  itself up to date while something goes on: an iPhone Live Activity
  (iOS 17.2 and Home Assistant 2026.7 or later) or an ongoing Android
  notification with a progress bar (a status bar chip from Android 16),
  through the Home Assistant mobile app (`live_update` with a fixed `tag`;
  `clear_notification` ends it). Sent to the phones picked for the
  notifications (`live_activity.py`, the hub's `_send_live`).
  - EV charging (on): one card per charger, the car, kW, level → target,
    ready time, the charge plan's hours and the price now, a countdown to
    the ready time; from the start until the car is ready or unplugged.
  - Also while the car waits for the charge plan (off): the card starts at
    plug-in and counts down to the first planned hour.
  - The home battery sells or charges from the grid (on): kW, the price,
    "As planned until" when the plan agrees, the level. It only shows what
    the battery does; nothing is sent to the battery.
  - Heat pump Eco hours (off): only in Control, while PowerPilot has set
    Eco; counts down to the end of the Eco hours.
  - Only when the phone is home (on): a card starts only while the phone's
    `device_tracker` is home (unknown counts as home); a card already shown
    follows to the end.
  - Like EV Smart Charger: pushed only when what it shows changes (at most
    every 30 s) or with new numbers / a 5 % level step (at most every
    5 min), quiet updates, a short hold before a card ends (90 s, the
    battery 3 min) and 2 min before a new one for the same tag. Cards are
    ended when PowerPilot unloads.
  - Switches `switch.powerpilot_live_charging`, `_live_charging_waiting`,
    `_live_battery`, `_live_heat_pump_eco`, `_live_only_home`, and a
    "Live activities on the phone" card in Settings (a case for a device
    the house lacks is left out).
## v0.100.0
- **Battery from its level in corrected hours.** An hour Home Assistant was
  down in part is corrected from the energy meters' hourly statistics. A
  home battery without energy meters was measured by its power only for
  the minutes Home Assistant ran, so such an hour could show the battery
  and the house near 0 while the level fell 14 %. The battery's level at
  both ends of the hour now gives its energy, and the house use follows.
  Where the planner kept no level for the hour before (Home Assistant was
  down at its end), the day log's levels are used.
- **Earlier hours repaired.** Hours corrected before this version whose
  battery contradicts its level are corrected from the level once, when
  the day log is read (grid and solar kept; marked `soc_fix`).
- **No more flip-flopping suggestions.** "Learnt from the inverter's AI"
  no longer suggests a change (for example min price spread 0.25 → 0.20)
  when the lessons learnt on the suggested value point back to today's by
  more money; Applying it only made the other value suggest the way back.
- **Battery plan readout.** The battery tab's plan chart named the hour's
  action twice ("Sells to the grid Sells to the grid"); it now says it
  once, as "PowerPilot's suggestion: …" under the inverter's own AI.
- `tools/README.md`: the day log file is `.storage/powerpilot.days` since
  v0.86.0.

## v0.99.0
- **Device tabs look alike.** Every device opens with the same header: a
  circle, its name, a status line and tiles with numbers only (the state
  is no longer repeated in a tile). The home battery, car and EV charger
  keep their level ring; a heat pump, solar panels and other devices show
  their power now in the circle with today's energy under it (solar fills
  the circle with produced today against the forecast).
- **One order on every device tab:** the device, its plan, what controls
  it now (an EV charger's Force charging), its weekly planner, what it
  gave, and its settings last (the home battery's settings were in the
  middle).
- **Battery plan card.** The home battery's tab gets a plan card like the
  other devices: what it does now, the plan over the prices and the hours
  per action, with the weather in the plan (was its own card), the
  outdoor temperature and the temperature effect (were header tiles).
- **Plan cards.** The heat pump's "Schedule" card is "Planned run". On
  the EV charger's tab the charge plan leaves out what the header shows
  (car, its level and target, the charger's state, charged today, now in
  the header); the dashboard card keeps them.
- **Settings cards.** Always named "Settings" with Mode first: the EV
  charger's "Basics" is "Mode" and its car moves into Charge plan; the
  car's priority and the solar forecast correction sit in a Settings card
  of their own.
- **Battery strategy on the battery's tab.** The PowerPilot AI strategy is
  picked in the battery's settings (Strategy), no longer on the Settings
  tab. The wear cost per sold kWh is in the planner box while the
  strategy in use sells. The inverter's AI card keeps its profile, links
  and note together.
- **Heat pump weekly schedule.** The manual schedule is a weekly planner
  like the EV charger's (days as columns, On / From / Till, All days,
  today in blue, a day that is off greyed, − / + in 15 minutes; a card
  per day on a phone).
- **Mode badges only in the Overview's device list.** Read / Shadow /
  Control is gone from the price chart, the charge plan, the heat pump's
  plan, the inverter's AI card and the automation card; the system pill
  ("Controls devices") at the top right is gone.
- **Price chart.** No "Battery now … · PowerPilot's suggestion" line
  under the inverter's own AI (the readout and legend say it). The day
  sits in the same spot for every day, and a "Now" button back to today
  shows on another day (also in Energy statistics).
- **Main fuse row.** No "The charger can get X A" line.

## v0.98.0
- **Chart legends always shown.** The colour legend under every chart, in
  the page and the dashboard cards, is always visible; the card's (i) now
  shows or hides only explanatory text.
- **No "Tap a bar".** The hint is gone from every chart's readout.
- **Charge plan chart.** A cheapest hour no longer says "Cheapest hours"
  after its time in the readout; the legend always names Planned charging
  and Cheapest hours.
- **Main fuse row.** "Headroom" becomes "The charger can get 14 A" ("The
  chargers can get" with more than one; the room on the most loaded phase,
  the chargers' own current not counted). The home battery's
  self-balancing note sits behind the (i); the House / EV chargers legend
  is always shown.
- **Device settings in groups.** Heat pump: Mode and control, Schedule,
  Outdoor temperature (the temperature only while the limit is on), Eco
  (its settings only while Eco is on) and Eco in the battery plan. EV
  charger: Force charging with its current and target in one box; Basics,
  Charge plan and Solar charging (only with the Solar surplus profile).
  Home battery: mode, strategy and the planner's settings in one card
  instead of three.

## v0.97.1
- **Two-day price card is lower and plainer.** The readout no longer
  says "The 5 cheapest hours" (once some of them have passed, fewer than
  five bars show); the legend under the chart, "Cheapest hours", is now
  always shown. The Buy / Spot buttons sit in the heading row next to the
  price, so the card takes less height, and they are hidden in the Simple
  view (the card's own price option decides there).

## v0.97.0
- **Current sensor for a heat pump.** A heat pump without a power sensor
  or energy meter can now be given a current sensor (A; mA is converted)
  in its device setup, with its phases (1 or 3, default 3) and power
  factor (cos φ, default 0.95). The power is current × 230 V × phases ×
  power factor; on three phases the current is per phase, and a sensor
  with L1 / L2 / L3 attributes gives each phase on its own. The power
  sensor wins over the current, the current over a power derived from the
  energy meter (status attribute `power_source` = `current`). Like a power
  sensor, a power of at least 300 W counts as running, and the power while
  running is learnt from it.
- **Energy today without an energy meter.** A heat pump with a power or
  current sensor but no energy meter now counts its Energy today from the
  power since midnight (`grid_energy.PowerDay`, kept over a restart). An
  energy meter still wins wherever it is set.
- The heat pump's tab shows such a power as "≈ 2.2 kW" under
  "Power (from current)".

## v0.96.0
- **Main fuse on the house card.** The dashboard card
  `custom:powerpilot-house-card` has a new option `show_fuse` ("Show the
  main fuse under the picture" in its editor, off by default): the main
  fuse row from the Overview (L1-L3 against the fuse, headroom, the
  chargers' share) under the picture. It follows the fuse sensor live and
  shows in the Simple view too, since the card asks for it.

## v0.95.1
- **Prices form texts fit the 1KOMMA5° sensor.** The buy page said to
  enter 0 % VAT when the price sensor already includes VAT, which is wrong
  for 1KOMMA5°: PowerPilot turns its full price back into the spot price,
  so VAT, energy tax and the other parts are entered as with Nord Pool.
  The page and the VAT hint now say so (EN / SV), and the price sensor
  step names forecast price lists such as 1KOMMA5°.

## v0.95.0
- **1KOMMA5° price sensor.** A price sensor with a `forecast` attribute
  (a list of `{start, end, price}` from now on, as the 1KOMMA5° Heartbeat
  integration's current electricity price has) is now read; before, the
  page said the sensor has no price list PowerPilot can read. Only
  today's and tomorrow's entries are used. Nord Pool's `raw_today` /
  `today` lists win when a sensor has both. A weather-style forecast
  (no price key) is not taken for prices.
- **Today's past prices are kept between reads.** A read keeps today's
  known prices before the first new one (`keep_known_prices`), so a
  source that lists only from now on does not empty the chart's past
  hours. With quarter prices an hour's price is the mean of all its
  quarters, also those kept from earlier reads. After a restart such a
  source has no earlier hours of today until the next day.
- **Back to the spot price.** 1KOMMA5°'s price is
  `(spot + grid_costs) × (1 + vat_rate)`, and the sensor shows
  `grid_costs` and `vat_rate` for the price now. With both, the list is
  turned back into spot prices (`forecast_to_spot`), so the price parts
  under Configure → Prices, the sell price and the spot chart work as
  with Nord Pool. Without them the price is read as it is.

## v0.94.5
- **Only the learnt solar forecast is shown.** The solar row under the
  house picture no longer shows the raw forecast ("forecast 1.8 kWh")
  under tomorrow's learnt figure, and neither does the solar learning
  card's Today / Tomorrow tiles. Every solar forecast on the page (the
  solar row's today and tomorrow, the device lines, the solar tab's
  tiles) now goes through `_solarForecast`: the learning's correction of
  the day's total scaled onto the raw figure, the forecast as it stands
  while nothing is learnt or learning is off. The learning card's
  forecast-against-produced chart is unchanged.

## v0.94.4
- **Two-day price card starts at the hour now** (was today 00), to the
  end of the last day with prices. The cheapest hours are still picked
  from every hour read since today 00, so they stay put until new prices
  come.

## v0.94.3
- **Spot price now in the heading on Tomorrow.** With Spot and Tomorrow
  picked, the price card's heading showed "–": it took the price from the
  day shown, which has no column for now. It now comes from the price
  sensor (`_spotNow`: the quarter's in the 15 min view, else the hour's).

## v0.94.2
- **Price card: two days in one chart.** New card options `two_days`
  ("Today and tomorrow in one chart (like the charge plan)") and
  `cheapest_hours` (default 5): today 00 to the end of the last day with
  prices in one chart, the past hours dimmed, and the n cheapest of all
  those hours (past ones too) in purple, so they only move when new prices
  come (`_twoDayCard`). Buy / Spot works there too. `_planChart` takes
  `nowIdx` and dims past columns.

## v0.94.1
- **Buy / Spot on the price chart itself.** The price card on a dashboard
  has a Buy / Spot toggle next to 60 / 15 min (also in the Simple view);
  a tap changes only that card, which starts from its `price_basis`
  option, else the page's choice (`_basisToggle`, `_basis`). The page's
  price chart has the same toggle (Advanced), which sets
  `select.powerpilot_price_chart_basis`.

## v0.94.0
- **Spot price in the price charts.** New select
  `select.powerpilot_price_chart_basis` (Settings → Price chart, "Show price
  as": Buy price (default) / Spot price). With Spot price every price chart
  (the Overview, the device plans, a past day, 15 min) shows the price
  sensor's plain spot price (Nord Pool: without VAT); the title says "Spot
  price", the readout shows only the spot price (no sell price), and the
  cheapest third is worked out on the spot prices. Plans, costs and the
  house picture's heading keep the buy price.
- The spot charts have their own ceiling and green line:
  `number.powerpilot_price_chart_spot_ceiling` (default 1.5, step 0.25)
  and `number.powerpilot_price_chart_spot_green_line` (0 = none, step
  0.05). Settings → Price chart shows the pair for the price picked.
- The price sensor's `hours` / `earlier` carry each hour's `spot` and
  `quarters` a `spot` series; `powerpilot/day` gives each hour's
  `spot_price`, worked back from its buy price with today's price parts
  (`price.with_spot_prices`).
- Dashboard cards (price, charge plan, heat pump): option `price_basis`
  (empty = as on the page, `buy`, `spot`; editor "Price shown").
- A grey axis line too close to the green line to read is left out.

## v0.93.5
- **The inverter's own AI shows as Shadow.** With the battery strategy
  "Inverter's own AI" the battery's mode in effect is now Shadow (Read
  since v0.69.0): PowerPilot plans in the background, shows its
  suggestion and learns from the AI. Nothing else changes: still no plan
  decision, no plan notices and nothing sent to the battery
  (`planner.battery_mode`). The panel says "Shadow (learns from the AI)"
  on the automation card, the inverter card on the battery's tab and the
  price chart; the battery's automation switch is disabled there (Simple
  view: hidden), since the strategy decides.

## v0.93.4
- **Outdoor temperature from the weather entity.** With only a weather
  entity picked (no outdoor temperature sensor and no heat pump outdoor
  sensor), the house picture showed no outdoor temperature. Now
  `hub.outdoor_temp()` falls back to the weather entity's `temperature`
  attribute (°F turned into °C), else the forecast for the hour now
  (`weather.current_temp`). The same value reaches the house use estimate
  and the plan. A picked sensor still wins.

## v0.93.3
- **Main fuse row says less.** The load balancing mode line ("Load
  balancing: shows and limits") is gone from the row under the house
  picture, and "Free for the chargers" is now "Headroom" ("Fritt
  utrymme" in Swedish). The `mode` attribute stays on the fuse sensor.

## v0.93.2
- **The battery plan comes back with the battery level.** When the level
  is missing at a plan (after a restart, before the sensor has a value, or
  for a moment), the plan sensor says `no_soc` and the price chart shows no
  plan. It waited for the 5-minute timer even after the level came back;
  now it plans again on the first reading with a level
  (`BatteryPlanner.update`).
- **The price card's footnote follows the battery mode**: the Shadow note
  only in Shadow, the suggestion note with the inverter's own AI, none in
  Read (it said "Shadow mode" next to the "Read mode" badge).

## v0.93.1
- **House card in Neon glass matches the other cards.** Only the picture
  sits on its dark blue stage (a rounded frame); the heading, the solar
  row and the main fuse row are on the card's own background, which
  follows the theme like every other card (was dark blue all over, also in
  a light theme). The other devices' chips under the picture use the
  normal chip style.

## v0.93.0
- **Reports tab** (Advanced, between the device tabs and Settings): the
  monthly report (`_monthCard`, Month / Year, "Download report") moved off
  the Overview. A missing month sensor shows "Nothing counted yet". The
  report form holds redraws on this tab. Simple keeps `_simpleMonthCard`.
- **Main fuse row under the house picture** (`_fuseRow`, `data-part`
  `fuse-row` in the live house card): phases against the fuse, the room
  for the chargers per phase (`fuse.perPhase`, label "Free for the
  chargers"), status, load balancing mode as text lines, the priority
  order. `_loadBalanceCard` removed. Not in Simple, not on
  `powerpilot-house-card`.
- **Automation card first on Settings** (was on the Overview); Settings
  follows each device's live sensors for it.
- **Overview order**: house, charger cards, energy statistics, plan
  against outcome, price chart, devices. The rule "no controls on the
  Overview except on / off" is gone (user); the charger card's Force
  charging stays.

## v0.92.2
- **Cleanup, nothing changes on the page, in the plans or in control.**
- `hub.py` (1 815 lines) split further like v0.61.0: `history_control.py`
  (`HistoryMixin`: history over a restart, the day log, hours from the
  long-term statistics, delete history) and `notice_control.py`
  (`NoticeMixin`: the notices' views, delivery to the phones, the logbook,
  `LOGBOOK_NAME`). `hub.py` keeps setup, prices, refresh, meters, solar,
  weather and health (1 250 lines). Tests that fake the clock also patch
  `notice_control.time`.

## v0.92.1
- **Cleanup, nothing changes on the page or in the plans.**
- The main mode PowerPilot AI / Manual (removed in v0.73.0) left the
  battery planner and the hub: `planner.MAIN_MODE_*`, `REASON_MANUAL`,
  `no_plan_reason`, `BatteryPlanner.main_mode` / `set_main_mode` and its
  Manual branch, `hub.main_mode`, the panel's "manual, no plan" reason.
- Dead code removed: `planner._hour_flows`, `history_wipe.DATED`,
  `inverter_learning.PATTERNS`, `Problem.logged_count`, unused imports,
  four panel texts never shown (`strategyTitle`, `ecoMark`,
  `ev.readyTime`, `ev.readyDay`). The EV import threshold default comes
  from `solar_charge.IMPORT_THRESHOLD_W` (one 50 W, was two).
- `values.py`: the small value readers that were copied into many modules
  (about 20 `_number` / `_num`, `_when`, `_stat_time`, `parse_time`) live
  once, with tests (`tests/test_values.py`). A stored NaN or infinity now
  reads as missing everywhere, and a state of "nan" as no number.
- CLAUDE.md describes the code as it is now (the history is here) and the
  README lost its version table and the "since 0.xx" notes; stale parts
  fixed (the price chart, the Simple view, Energy statistics, the house
  picture, the Overview's controls).

## v0.92.0
- **Plan against outcome for the whole house** (`day_outcome.py`, the
  Overview's `_outcomeCard` under Energy statistics, the same day,
  websocket `powerpilot/outcome`): the home battery's planned against
  measured saving, the solar and house use the battery plan counted on
  (the hour-start basis, without chargers that have a plan) against what
  came, each EV charger's planned kWh and cost against what it charged,
  each heat pump's Eco hours planned against held (known in Control), and
  why the day differed (`reasons`, the effect in money at each hour's price,
  the largest first: solar less / more than the forecast, the house more /
  less than estimated, a charger more / less than planned or in other hours,
  Eco hours not held or outside the plan). `DeviceHours` measures each
  charger and heat pump per hour (its power over time, its plan when the
  hour began, Eco held); the day log keeps it under `devices` (merged over
  a restart, its plan removed by Delete history's plan category). Advanced
  only.
- **Health card on the Settings tab** (`health.py`, `_healthCard`, websocket
  `powerpilot/health`, Advanced): picked entities missing or unavailable
  (15 min; unknown 60 min; the price sensor an error), no price sensor, no
  price for the hour now, tomorrow's prices missing from 14:30, a weather
  entity without a forecast, a picked phone whose notify service is gone,
  an energy meter that stands still while its power says 1 kWh went through
  (`MeterWatch`; until it moves that energy counts as zero), and parts of
  PowerPilot that keep failing. Nothing about entities or prices in the
  first 5 minutes after a start. Read only.
- **A failing part is logged once, not every refresh** (`problems.py`,
  `hub._guard`): each part of a refresh (meters, solar, schedules, cars, EV
  charging, the battery plan, Eco, the day log, notices, ...) runs in a
  guard; its first failure is logged with the traceback, a part that keeps
  failing again once an hour with its count, and a part that works again
  once at info level. Before, the traceback was written on every refresh
  (every 2 s) for as long as it failed. Price reads, the logbook and the
  phones are counted the same way; failures that were silent (sunrise /
  sunset, the weather service, the Energy dashboard suggestion, the
  registry lookup for Nord Pool) now say so in the debug log.
- **The page in modules** (no build step): `powerpilot-panel.js` keeps the
  panel's core (setup, drawing, wiring, live values) and loads its parts
  from `frontend/panel/` (`core.js` constants and pure helpers, `text.js`,
  `style.js`, `house.js`, `prices.js`, `settings.js`, `devices.js`,
  `month.js`, `device-tab.js`, `outcome.js`), each with the panel's own
  `?v=&h=` query so a new version is always loaded; the panel hash covers
  every file. The page draws exactly as before. Tests read every file
  through `tests/panel_source.py`.

## v0.91.1
- **Charts no longer jump when you read another hour or day.** The text
  over a chart (the price chart's readout in every price chart, the
  monthly report's day line) took as many lines as the hour or day needed,
  so moving the mouse or a finger over the chart pushed it up and down.
  Now the readout keeps the height of its tallest text (`_fitReadouts`,
  called from `_wire`: every text it can show is measured once in a hidden
  copy of the same width, cached per width and texts, and sets its
  `min-height`; a `ResizeObserver` measures again on a new width). Also on
  the dashboard cards.

## v0.91.0
- **An hour that covers the house and sells is named for both** (price
  chart, readout, "Battery now", the battery's tab): the planner names an
  hour Sell when more of the battery's energy goes to the grid than to the
  house (`planner._label`), so a large battery (11 kW against a house using
  1.5 kWh/h) showed only turquoise Sell hours and looked as if the house got
  nothing, while a smaller battery in a house using more never showed Sell
  although it sold some. Now an hour where the battery gives the house and
  sells at least 0.1 kWh each (`BOTH_MIN_KWH`) is called "Covers the house +
  sells", its bar is green for the house's share at the bottom and
  turquoise above (`.np-bar.both`, `--both`), the readout says "To the
  house X kWh · sold Y kWh" and the legend has the key. The plan itself is
  unchanged. `planner.battery_to_house`; plan sensor hours
  `battery_house_kwh`; the hour-start decision keeps `house_kwh` /
  `sold_kwh` (history and day log `plan_house_kwh` / `plan_sold_kwh`), so
  past hours and past days are drawn the same way.

## v0.90.1
- **Dragging along a price chart no longer stops after a few seconds**
  (the page and the dashboard cards): a redraw was held only 3 s
  (`HOLD_MS`) after a finger went down, so Home Assistant's next state
  update replaced the chart under the finger and the drag stopped until the
  finger was lifted. Now no redraw happens while a finger drags along a
  chart (`_drag`, `DRAG_HOLD_MS` 60 s as a safety limit, `_held`); the page
  catches up on release.
- **Heat pump Eco always in the price readout:** a chart with a heat pump's
  Eco hours keeps its Eco line in every column's readout, with a grey dot
  where the hour has no Eco and the heat pump's colour where it has
  (`_chartLanes` `off`, `.dev-mark.off`; the heat pump chart: `ecoShown`),
  so the readout no longer jumps while you drag.

## v0.90.0
- **Green line in the price charts** (`number.powerpilot_price_chart_green_line`,
  `number.PriceLineNumber`, on the main device; Settings → Price chart,
  "Green line at", step 0.25, 0 = no line, the default): a clear green line
  across every price chart (the Overview, a past day, the heat pump and
  charge plan charts and the dashboard cards) at this price, so everyone at
  home sees at a glance whether the price is under it. Drawn over the bars
  with its price on the right in green (`_priceScale`, `_greenLine`,
  `.np-gridline.green`); the grey whole-kr line at the same price is left
  out; a line above the ceiling lifts the scale's top to it. Only the page
  reads it; the dashboard cards redraw on a change. Included in export /
  import like the other settings.

## v0.89.0
- **Monthly report as a revenue calendar** (`_monthCard`,
  `_monthCalendar`, `_yearCard` in `powerpilot-panel.js`), in place of the
  thin daily bars: Month shows the weeks Monday to Sunday, each day with
  its amount, green when it saved and red when it cost more, the colour
  stronger the larger the amount; days still to come are empty and today
  carries a dot. A tap (or a mouse over a day) reads the day above the
  calendar: the date, saved or cost more, and its parts (home battery, each
  device). Year shows each month's total (the months PowerPilot keeps); a
  tap opens that month. Arrows step through the months (or years) in place
  of the dropdown.
- The report's days carry their parts (`month_report._day_entry`: `seen`,
  `battery`, `devices`), in `sensor.powerpilot_month_saving`'s `days` and
  the `powerpilot/month` websocket.
- The info text explains a red day: the home battery is counted hour by
  hour, so a day it mostly fills up for the next day can cost more, and the
  saving shows on the day the energy is used.
- **Price chart readout:** a mouse leaving a price chart takes the readout
  back to the hour (or quarter) now; on touch it stays where the finger was
  lifted, as before (`_wire`, `_selected` keeps the fallback as `home`).

## v0.88.0
- **Fixed price axis in every price chart** (the Overview, a past day, the
  heat pump and charge plan charts and the dashboard cards; one drawer,
  `_priceScale`, pure `chartScale` in `powerpilot-panel.js`): the bars run
  from 0 to a ceiling, `number.powerpilot_price_chart_ceiling` (Settings →
  Price chart, default 3, in the price sensor's unit, kept over a restart,
  only the page reads it). Before, the axis ran from the day's lowest to its
  highest price, so a cheap day looked as tall as a dear one.
- A price above the ceiling raises the top in whole steps (1 kr for a
  ceiling of 1-9.5, 10 for 10-95, 0.1 below 1); the raised top line is
  orange with an arrow. Today and Tomorrow share one scale (the Overview
  takes both days, a plan chart all its hours, also when a card shows today
  only).
- Axis lines at whole steps (0, 1, 2, 3 kr) instead of the day's max / mid /
  min. A negative price adds room below 0 in half steps, only on such a day:
  a solid zero line, bars under it point down and the 15 min line is filled
  to it (`_barStyle`, `_quarterLine`).

## v0.87.0
- **Export / import** (Settings, administrators only; `data_transfer.py`,
  `data_transfer_view.py`): download "Settings only" or "Settings and
  learning" as one JSON file (`GET /api/powerpilot/export`), import it here
  or in another Home Assistant (`POST /api/powerpilot/import`, `?check=1`
  reads it first; HTTP since a year's day log is larger than a websocket
  message may be). Settings = Configure (grid, prices, devices,
  notifications) and PowerPilot's own number / select / switch entities by
  unique id without the entry id; learning = the history file and the day
  log with their versions (migrated on import, a newer file refused). An
  entity id or notify service from the file is used only where it exists
  here, else this house's pick is kept; what is left is listed to pick again
  under Configure → Devices. Devices are matched by slug; this house's other
  devices are kept. A device mode comes in at most as Shadow (an import never
  turns Control on); the one-tap charge plan switch is not imported.
  Importing unloads PowerPilot, keeps a copy of the files
  (`.before_import.bak`), writes the learning, stores the merged setup, sets
  up again and sets the setting entities.
- **Report on demand** (`period_report.py`, websocket `powerpilot/report`):
  "Download report" on the monthly report card; this month, last month or
  any dates (up to 366 days, the day log's days); CSV (`;` and a decimal
  comma in Swedish, for Excel) or a page to print / save as PDF. Saved per
  device (battery, EV chargers, heat pumps, Shadow apart), bought / sold kWh
  and money, net cost and average price, solar produced / used at home /
  sold and its worth, the battery charged / discharged, in all and per day.
  `month_report.summarize_days` is shared with the monthly report.
- **Solar row** (change backlog): "Produced today" keeps its own column on
  a phone too (the row is a grid of equal columns), the bar has a marker at
  100 % of the forecast (the scale reaches the larger of produced and
  forecast) and the share is written out ("142 % of 30.0 kWh forecast").

## v0.86.0
- **Learning survives a reinstall** (`data_files.py`, `data_store.py`):
  PowerPilot's storage files have fixed names (`.storage/powerpilot.history`
  and `powerpilot.days`, were `powerpilot.<entry id>.*`). A new entry takes
  over this entry's old file on update, else the newest one an earlier entry
  left (the integration removed and added again); others are left alone
  and logged. Nothing is deleted on removal (Delete history still deletes).
- **The battery planner's learning in the history file**: load profile,
  plan history, days and battery cost (`BatteryPlanner.dump` /
  `restore_dump`, history key `planner`); the plan sensor's restored
  attributes are only read when the file has none (an update).
- **Versions and migration**: each file has a version
  (`data_files.VERSIONS`, `MIGRATIONS` step by step). A file from a newer
  PowerPilot is read as it is and copied to `<file>.v<N>.bak` first; an
  unreadable file to `<file>.broken.bak`, before anything writes over it.
- **Debug log in `/config/powerpilot_logs`** (was
  `custom_components/powerpilot/logs`, which an update through HACS
  replaces); old day files are moved (`debug_log.move_logs`).
- **Solar: energy today and total** (change backlog): a solar device has an
  optional daily energy sensor (`solar_energy_today`, starts over each day)
  beside the lifetime total. Produced today under the house picture comes
  from it at once. With only one the other is worked out
  (`solar_meters.SolarMeter`: today from the total's increase since
  midnight, or the total counted from the daily sensor's increases, seeded
  once from its statistics sum). Status attributes `produced_today_kwh` /
  `produced_total_kwh`; the device's Energy today sensor uses the daily
  sensor; the energy counting uses the total, else the daily sensor.

## v0.85.0
- **Fewer Eco hours when it is cold** (heat pump tab, off by default):
  `switch.powerpilot_<slug>_eco_cold_limit` and
  `number.powerpilot_<slug>_eco_min_outdoor` (default -20 °C). The day's
  Eco hours shrink on a straight line from the maximum at 0 °C to none at
  the limit, by the day's mean outdoor temperature from the weather
  forecast (`heat_pump_eco.cold_eco_hours`, `plan_eco(day_counts=)`,
  `weather.day_means`). The schedule sensor has `eco_cold_limit`,
  `eco_min_outdoor_temperature`, `eco_day_hours` and
  `day_mean_temperatures`. Heat pump control is unchanged: only the Eco
  entity, only in Control.
- **The weather shows**: the outdoor temperature now in the house
  picture's heading (house sensor `outdoor_now`), a dashed temperature line
  with the coldest and warmest hour over the price chart (details; price
  sensor `temps`), the temperature in the chart's readout also without a
  battery, and a "Weather in the plan" card on the battery tab (the house
  use the next 24 hours, its mean temperature and the learnt kW per degree
  colder).
- **Solar forecast learning** (`solar_learning.py`, `report_control.py`):
  each finished day the forecast the night's plan used (the last value
  before 06:00) is compared with what the panels produced per hour (the
  day log). Learnt: a factor real / forecast per kind of day (dull, mixed,
  clear; weighted by age, 0.5-1.5, from 7 days), the day's shape per clock
  hour against the sine (shade, roof direction) and, from 10:00, today's
  rest follows the day so far (half way). The battery plan, the solar
  surplus and the heat pumps use the corrected forecast
  (`hub.solar_forecast_by_hour`, `BatteryPlanner.solar_source`,
  `battery_plan.solar_by_hour(learning=, so_far=)`). At start, up to 30
  missing days are filled from the recorder's history of the forecast
  sensors. `switch.powerpilot_solar_learning` "Correct the solar forecast"
  (on; kept in the history store). The solar tab has a "Forecast against
  outcome" card (14 days, the verdict, today's and tomorrow's corrected
  forecast); the solar row under the house shows tomorrow corrected with
  the forecast under it. House sensor attribute `solar_learning`.
- **Monthly report** (`month_report.py`, `ev_saving.py`): what PowerPilot
  saved per month and device. The home battery: the day log's measured
  saving. EV chargers in Control (with a status sensor): each session from
  plug-in to unplug against charging at once from the plug-in at full
  power; on both sides solar surplus costs the sell price, the rest the
  buy price, so moving charging off the sun counts as a loss. Heat pumps in
  Shadow / Control: Eco's estimate per hour (`eco_load_cut` at each hour's
  price; Shadow is "would have saved" and not in the total). Solar's worth
  is shown on its own and never counted as a saving. Kept in the history
  store (`SavingsLedger`, open sessions); "Delete history" → measured also
  deletes the savings (and with no date the solar learning). New
  `sensor.powerpilot_month_saving` (this month so far; devices, solar
  worth and last month as attributes), websocket `powerpilot/month`, an
  Overview card "Monthly report" (month picker, total, bars per day, a tile
  per device) and one line in the Simple view.
- **Monthly notice** `monthly_report` on the 1st from 08:00 with last
  month's total, each device and the solar worth, once per month
  (`switch.powerpilot_notify_monthly_report`, on).

## v0.84.0
- The **gabled house and the villa are removed** as house pictures. Neon
  glass (default) and the 3D house remain (`select.powerpilot_house_style`
  options `neon` / `iso`). A saved gabled house or villa comes back as Neon
  glass after the update, and a `powerpilot-house-card` with `style: gabled`
  or `style: villa` follows the page's picture. Their drawings
  (`_gabledArt`, `_villaArt`, `_villaPainting` and helpers), layouts, flat
  labels and styles are gone from the panel.
- The **price now is coloured against the whole calendar day** (00-24):
  green in the day's cheapest third, red in its most expensive third,
  neutral in between. Before, it was judged against the hours from now on,
  so after a cheap night a middling morning price could turn green. The
  price sensor has the new attributes `level` (the hour now among the day's
  hours) and `quarter_level` (the quarter now among the day's quarters,
  used in the 15 min view), from `price.day_level`. The planners and the
  chart's purple cheapest hours ahead are unchanged.
- An EV charger's start / stop button press that the charger's integration
  reports as **"Command ... is still pending"** (no answer before its
  timeout, seen with an OCPP RemoteStartTransaction) is no longer logged as
  a failed `button.press`. It is not a rejection either: the press counts,
  the readings (or the 180 s wait) decide, and it is logged at info
  (`charger.press_pending`).

## v0.83.1
- No more `via_device` deprecation warning in Home Assistant 2026.9 and
  later. PowerPilot's own device is created first (`_create_main_device`
  in `__init__.py`) and each device hangs under it by its registry id
  (`via_device_id`, `device.via_link`). Older Home Assistant versions,
  which have no `via_device_id`, keep `via_device`. The old way stops
  working in Home Assistant 2027.8.

## v0.83.0
- The home battery's **level in the house picture**: Neon glass and the 3D
  house draw it as a gauge on the battery's box (`levelGauge`: filled to
  the level, a bright top line, quarter marks, light running up while it
  charges and down while it discharges, nothing moves with reduced motion;
  was eight / five lights). Every style's battery label gets a level bar
  under its text (`_isoChip(level)`, the flat styles' labels), also in
  `powerpilot-house-card`. At `LEVEL_LOW` (15 %) or less the level is red
  (`levelColor`), also in the gabled house's and the villa's battery. The
  picture is drawn again per percent and when the direction changes.
- A device's **Energy today** (`sensor.powerpilot_<slug>_energy_today`)
  adds up the meter's increases since midnight (`grid_energy.DayEnergy`)
  instead of the meter now less its reading at midnight. Picking another
  energy meter in Configure (for example a lifetime total in the place of
  the inverter's own meter) put the whole difference between the two
  meters on today; now the new meter's first reading is a new starting
  point and today's sum so far is kept. A reset or a jump of more than
  200 kWh between two readings never counts either.
- The fix also cleans today's value of a sensor that already jumped: a
  midnight reading from before v0.83.0 is used only when the gain from it
  is believable (0-200 kWh), else today starts over from the first reading.
- Every energy meter reading (`MeterDelta`: the grid's import / export
  meters, solar and the home battery's meters, a charger's meter) now
  remembers which entity it came from, kept over a restart: a reading of
  another entity is a new starting point, never energy. Solar and the
  battery were already safe; the grid meters and a charger's meter were not.

## v0.82.0
- New house picture **Neon glass** (`neon`, SV "Neonglas"), the default
  for `select.powerpilot_house_style`: the 3D house's parts and places
  drawn as a glass house with glowing edges on a lit floor grid in the
  dark, solar panels that glow while they produce (with a sheen), a slim
  power pole with a light ring, the home battery as a tower with its level
  in eight lights, the heat pump with a spinning fan and an Eco light, and
  a sleek car at the charger (glass cabin, glowing rims, a light bar in
  front and its beam on the floor, red lights behind, a pulsing charge
  port and a glow under it while it charges). The card is always dark,
  with glass labels that carry a line in their flow's colour.
- Richer flows in Neon glass: each flow runs along the floor to a core
  inside the house (it shows through the glass, with a ripple) and is
  drawn as a soft glow, a thin core line, running light and glowing dots;
  more dots, faster and wider with more power, in the flow's direction.
  An idle flow is a faint dashed line. Nothing moves with reduced motion.
- The 3D house, the gabled house and the villa stay as choices on the
  Settings tab and in the house card's editor (`style: neon`). A house
  picture already picked is kept: pick Neon glass on the Settings tab to
  see it.

## v0.81.0
- Solar under the house picture (Overview and the house dashboard card,
  every house style): **Produced today** with a bar against today's
  forecast ("of 14.2 kWh forecast"), **Forecast tomorrow** and **Total
  produced**, in larger figures than the old line. Produced today is the
  solar used at home plus the solar sold today (the energy meters where
  set, as in the energy statistics). Total produced is the solar devices'
  energy meter reading, shown only when every solar device has an energy
  meter picked in Configure → Devices. Summed over the solar devices; each
  figure only where it exists. The forecast line in the 3D house's heading
  (v0.76.0) moved here.

## v0.80.0
- The charge plan dashboard card can show the chart alone: **Chart only**
  in the card's editor (`chart_only: true`, SV "Bara grafen"). The card
  keeps its title, the price chart with the planned charging, the readout
  (tap or drag to read an hour), the ready time line and the legend, like
  the price card; the status lines and the detail tiles under the chart
  are left out. Default off: the card is as before.

## v0.79.0
- "Charge plan for tomorrow" is a switch instead of a button
  (`switch.powerpilot_<charger>_quick_plan`), so it can be turned both on
  and off from a dashboard. On sets tomorrow's car ready, ready time and
  target as before; off gives the day its own values back at once (a value
  changed by hand in between is kept). The switch turns itself off once the
  ready time has passed. Its attributes are `ready_by` and `target`.
- The old button `button.powerpilot_<charger>_quick_plan` is removed from
  Home Assistant at start; a dashboard card that used it needs the switch.
- README: the dashboard example uses the switch with `tap_action: toggle`.

## v0.78.0
- New dashboard card **PowerPilot house** (`custom:powerpilot-house-card`,
  SV "PowerPilot huset"): the Overview's house picture with its energy
  flows (solar, battery, grid, heat pump, EV charger and the other devices),
  live like the PowerPilot page, with the price heading of the 3D house.
- The card shows the house picture chosen on the page, or its own:
  **House picture** in the card's editor (`style: iso / gabled / villa`).
  It also has the cards' usual title, view and appearance settings.
- A tap on a device in the picture opens that device's tab on the
  PowerPilot page. The card only shows; it calls no service.
- The charge plan's action line is short: "Charger off" / "Charger 10 A"
  (SV "Laddare av" / "Laddare 10 A"), was "Sets the charger to off"; in
  Shadow "Would be: charger off".

## v0.77.0
- New button per EV charger, **Charge plan for tomorrow**
  (`button.powerpilot_<charger>_quick_plan`, SV "Laddplan till i morgon"),
  made to be put on a dashboard. One tap sets tomorrow in the weekly planner
  to car ready, ready time 10:00 and target 80 %. A tap before 04:00 plans
  for the same morning.
- It is a one-off: once the ready time has passed, the day gets back the
  car ready, ready time and target it had before (a value changed by hand
  in between is kept), so the weekly planner stays as it was. Kept over a
  restart. A new tap for another day gives the earlier day back first.
- The time and the target are settings on the charger:
  `select.powerpilot_<charger>_quick_time` (default 10:00) and
  `number.powerpilot_<charger>_quick_target` (default 80 %). The button's
  attributes show the plan it set (`active`, `ready_by`, `target`).
- The button changes only PowerPilot's own settings; nothing is sent to the
  charger by the button itself.

## v0.76.0
- Overview, 3D house: the heading shows the solar forecast under the buy
  and sell price: "Solar today 14.2 · tomorrow 8.1 kWh" (SV "Sol i dag …
  · i morgon … kWh"), summed over the solar devices. Shown only when a
  solar device has a forecast; tomorrow only when its forecast gives one.

## v0.75.1
- Charge plan card: "Main fuse allows" (SV "Säkringen tillåter") shows
  what the main fuse leaves the charger (its ceiling from load balancing,
  at most the charger's highest current), not the current the charger is
  set to. Before, a charger waiting for cheaper hours showed 0 A there
  while the load balancing card said there was room (for example 22 A).

## v0.75.0
- Main fuse notices: "Main fuse: chargers stopped" is sent only when a
  charger PowerPilot controls was charging and load balancing stopped it.
  Before, it was sent whenever a phase went above the hard limit, also when
  no car was plugged in and nothing was stopped.
- New notice "Main fuse: phase above the limit" (SV "Huvudsäkring: fas över
  gränsen") for a phase above the hard limit when no charger was stopped:
  no charger was charging, so load balancing had nothing to lower, or the
  chargers charging are not controlled by PowerPilot. Its own on / off
  switch (`switch.powerpilot_notify_fuse_overload`, on by default) and a
  line under Phone notifications.
- Both notices name the phase and its current ("L1 reached 30.8 A, above
  the hard limit (30 A)"), and the debug log writes the same when the hard
  limit is passed and when it clears.
- Load balancing card: "A phase is above the hard limit." instead of
  "chargers stopped".

## v0.74.2
- Settings, Recent notices: the list keeps where you scrolled to when the
  page draws again (a new notice, a setting changed, a reading updated).
  Before, it jumped back to the newest notice at the top, which made older
  notices hard to read.

## v0.74.1
- 3D house: the home battery's box always shows its level on the small line,
  also while it rests ("Battery · idle · 97 %"). When the house reading has no
  level for a moment, the battery device's own level is used; before, the box
  fell back to "Battery · Idle" without the level.
- 3D house heading: the electricity price number is green in the day's
  cheapest hours and red in its most expensive ones (the price sensor's hour
  level), neutral in between. Colour only, no word; the sell price stays
  neutral.
- Price card: the price now has the same green / red colour, and the Simple
  view's "Cheap now" / "Expensive now" line and "Next cheap hour" are removed
  (cheap is a matter of opinion; colour only).

## v0.74.0
- 3D house: the home battery's box shows its power as the big value, like
  the other boxes, and "Battery · discharging · 97 %" (SV "Batteri · laddar
  ur · 97 %") on the line under it.
- Automation card on a phone (up to 600 px wide): the mode badge sits on its
  own line under the device's name and the state on its own line under it,
  so nothing wraps into or overlaps the state any more.
- EV charger line in the Automation card and the Simple view's Devices card:
  only what happens, without "Planned charging: …". "EX90 · not connected",
  "EX90 · waiting" (plugged in, nothing planned), "Charging 01–04" (planned),
  "Charging now · 7.2 kW · 3.1 kWh" (charging; kWh charged today). The car
  is the charger's chosen car by its own name.
- Settings: "Battery covers EV charging" and its "Whole system" card show
  only when PowerPilot plans the home battery (battery mode not Read,
  strategy not the inverter's own AI) and both a home battery and an EV
  charger are set up. Hidden, the switch keeps its value.

## v0.73.0
- The main mode PowerPilot AI / Manual is removed (`select.powerpilot_main_mode`,
  its Overview card and Manual's card with each charger's Stop / Force
  charging). PowerPilot always plans; a saved Manual becomes PowerPilot AI
  and the old entity is removed from the registry. The battery strategy
  stays on the Settings tab, Stop charging on the charger's tab and Force
  charging on the charger's card. The plan sensor has no `main_mode`
  attribute any more.
- 3D house: the home battery's label says "charging" / "discharging"
  (SV "laddar" / "laddar ur") instead of "in" / "out". The heading shows the
  buy price now and the sell price under it, without the cheap / expensive
  word (the level is relative to the day and read wrong at high prices).
- Overview: "Bought and sold" is merged into Energy statistics: one heading
  and one day picker, three tiles on top (Cost: bought less sold with both
  under it; Average price paid; Battery saved, only with a home battery),
  the Sankey unchanged. The "Now: buy · sell" line, the kWh tiles and
  Buying now / Selling now are gone.
- Charger card: a mode badge between the power and the status: Force
  charging, Charge plan 22–00 / Charging by plan, Solar, Stopped,
  Automation off (Read), Waiting for prices, else a grey "Charging: Off".

## v0.72.0
- Overview: a new house picture, the 3D house (`select.powerpilot_house_style`
  option `iso`, the default for new installs; the gabled house and the
  villa stay). An isometric house drawn by PowerPilot (`_isoArt`, `_isoCar`)
  with the power pole, solar panels, the home battery (its level in five
  lights), the heat pump's outdoor unit (fan turning while it runs), the
  charger on the wall and the car while one is plugged in; only what
  exists is drawn. Each part has a label box (`_isoChip`) instead of text
  under it; the heat pump's says Off / On / Eco (Eco in green). The
  charger's label shows its status, power, the car's level, what it
  charged today and its cost and the next planned charge
  (`_isoChargerChip`). The card's heading has the price now and its level.
- Overview: a card per EV charger under the house (`_chargerCard`, also in
  the Simple view): status (Charging / Waiting with a plan / Fully charged /
  No car ...), power, the car's level against its target and ready time,
  charged today with its cost, the next planned charge ("01–04", "now–04")
  and Force charging with Start / Stop and its current and target. It
  calls only `switch.turn_on` / `turn_off` and `number.set_value` on the
  charger's own settings; a charger not in Control says Force charging
  only charges in Control.
- Boost is called Force charging. Its keys stay `boost` / `boost_amps` /
  `boost_target`, so the entity ids and their restored states stay. The
  old Force charging (the highest current, no target), "Force off at
  unplug" and the Boost schedule (switch, start, end) are removed, from the
  code and from Home Assistant's entity registry (`_OLD_EV_KEYS`). Stop and
  Force charging turn each other off. The charger tab always shows Force
  charging's current and target.
- `sensor.powerpilot_<slug>_charged_today` has the attribute `cost`: each
  part at the buy price when it was charged (no cost while no price is
  known), kept over a restart (`ChargedToday.cost`).
- The Overview's main mode card no longer shows the battery strategy line
  ("Strategy … Change under Settings"); the strategy is on the Settings tab.

## v0.71.0
- What the battery did is measured per quarter of an hour
  (`quarter_outcome.py`). Before, an hour's outcome was one word from the
  battery's net power over the whole hour, so a ten-minute charge inside an
  hour that otherwise covered the house vanished. Now the battery planner
  sums charging and discharging (each on its own), import, export and
  solar per quarter from the power readings and, where set, the energy
  meters (`QuarterMeter`). Each past hour in the plan sensor's `history`
  and the day log gets `actual_q` (the outcome per quarter),
  `charged_kwh` / `discharged_kwh` (gross) and `also` (the battery also
  moved the other way in the hour: how much, in which quarters); the plan
  history also gets `soc_q` (the level at each quarter's end).
- Price chart: in the 15 min view each past quarter shows its own outcome
  (the hour's "followed" mark only on the quarters that did what the hour
  did); in the 60 min view an hour whose quarters differ shows its four
  quarters side by side in the outcome strip, and the readout says e.g.
  "Also charged 1.1 kWh 17:30–17:45". The battery level line follows the
  level per quarter in past hours. The past day view gets the split strip
  and the readout too.
- With every quarter measured, an hour's measured saving is summed quarter
  by quarter at each quarter's own price, and the battery's cost per kWh
  counts the gross charging per quarter at its quarter's price (a charge
  inside a discharging hour was not counted as a purchase at all). Cycles
  per day were already exact (the 5-minute split).
- Learning from the inverter's AI costs each hour quarter by quarter: the
  AI on the grid it really used per quarter, PowerPilot's decision spread
  over the quarters (covering by each quarter's need, solar charging by
  its surplus, the rest evenly).
- Heat pump Eco: "Less use the hour after Eco" (`eco_after_kwh`) counted
  the wrong way round. After Eco the house and the water are cooler and
  the heat pump runs flat out to catch up, so the battery plan now adds
  "Extra use after Eco" (`number.powerpilot_<slug>_eco_rebound_kwh`, 0.5
  kWh in all) spread evenly over "Hours the extra use spreads over"
  (`number.powerpilot_<slug>_eco_rebound_hours`, 1–6, default 1). An hour
  that is Eco itself takes no share. The old number entity is removed.
  `eco_cut_kwh` below zero is more use ("Eco +0.5" in the readout).

## v0.70.0
- With the battery strategy "Inverter's own AI" the price chart (Overview
  and the price card) shows PowerPilot's suggestion again: the plan made in
  the background with the active inverter profile's strategy, per hour and,
  on quarter prices, per quarter. It is named "PowerPilot's suggestion" in
  the legend, the readout and next to "Battery now". Past hours show what
  the battery really did with the outcome strip and its mismatch marks, as
  before. The plan sensor keeps no decision (state unknown, reason
  `inverter_ai`), so there are still no plan notices and nothing is sent to
  the battery; new attributes `suggestion` and `suggestion_action`. The
  learning is unchanged.

## v0.69.0
- The battery strategy "Inverter's own AI" is Read (was Shadow since
  v0.44.0): no battery plan on the Overview or the price chart, no
  "plan changed" / "not following the plan" notices
  (`planner.battery_mode`, `no_plan_reason` → `inverter_ai`). The battery
  mode select follows the strategy at once. The battery's tab shows what
  the battery earned per day (plan against outcome without the plan bars).
- Inverter profiles: inverters name their modes differently, so the user
  makes profiles on the battery's tab, each a free name (e.g. "Profit Max",
  "Egen förbrukning") and the PowerPilot strategy it is compared with
  (Self-use First / Balanced Energy / Profit Max; default profile "Profit
  Max"). `select.powerpilot_inverter_profile` picks the profile in use (by
  name, also for automations); add / change / remove / pick over the
  websocket `powerpilot/inverter_profiles` (PowerPilot's own setting). At
  most 8; removing a profile removes its lessons. Kept in the history
  store (`history.py`, `inverter`).
- Learning in the background (pure `inverter_learning.py`): the battery is
  still planned with the profile's strategy (`BatteryPlanner.plan_spec`,
  hour lock included), and every finished hour PowerPilot's hour-start
  decision is replayed from the real start level on the hour's real house
  use, solar and prices (`replay_hour`) and compared with what the
  inverter's AI did (from the level, else its meter; selling when it
  exported more than the solar left over). `gain` = how many kr the AI did
  better, energy left in the battery at the day's median buy price after
  losses. Lessons per profile, 60 days, with the settings they were learnt
  on. `summarize` adds them up per pattern (sold, skipped sell, charged,
  skipped charge, covered the house, held), with the clock hours and the
  hours with quarter prices; `suggest` turns a clear pattern (at least
  4 hours, 2 kr, 60 % on the same side) into one change per setting: min
  price spread ±0.05, max cycles +0.5 when the cycle limit held PowerPilot
  back, wear cost ±0.05, Profit Max when the compared strategy never
  sells. Suggestions only after 48 hours over 3 days on today's settings
  (`needs_data` before). The battery's tab shows the card "Learnt from the
  inverter's AI" (also later with PowerPilot's own strategy); Apply sets
  the PowerPilot setting (`number.set_value`, the strategy select or the
  profile's strategy). Nothing changes by itself.
- Plan sensor attribute `inverter_learning`. Delete history's "plan"
  category also deletes the lessons (the profiles stay).

## v0.68.0
- Delete history (Settings, administrators only, `_wipeCard`): deletes
  PowerPilot's own history for a fresh start after a warning and the typed
  word ("delete" / "radera"). Pick what goes, all preselected: plan against
  outcome and savings (the savings per day, the planner's hour history and
  each logged hour's plan, its basis and saving; the measured hour stays),
  measured hours and battery cycles (the day log's hours; a past day is
  then built from Home Assistant's long-term statistics, outcome without a
  plan, and the last 24 hours are refilled from the energy meters'
  statistics as before), the battery's cost per kWh, the learnt house use
  per hour and the recent notices. "Only before" a date keeps that day and
  later; the cost and the profile go as a whole. Settings, devices and Home
  Assistant's statistics are never touched. Pure `history_wipe.py`
  (`clean_request`, `wipe_day_log`, `wipe_days`, `wipe_timed`),
  `BatteryPlanner.wipe`, `hub.delete_history` and the websocket command
  `powerpilot/delete_history` (`require_admin`). While the form is open the
  page does not redraw on state changes, so what was typed stays.

## v0.67.0
- Battery plan: the hour's lock holds in the last minutes of an hour. With
  a cycle limit the planner moves the battery in 20 level steps (some
  0.76 kWh on a 15 kWh battery); the minutes left of an hour could not fit
  a step, so the plan rested and the lock broke (22:59 and 23:57 between
  two charging hours on 2 December 2026). A locked charge the held plan can
  not fit a step for now stands while the battery is not really full
  (`hour_lock.fits_no_step`, `as_locked`).
- "Battery full" / "empty" break the lock only in the locked direction and
  only at the battery's real level (`LIMIT_MARGIN` 0.5 %,
  `really_full` / `really_empty`, `needs_held_plan(soc=, spec=)`): 98 %
  rounded to the top step no longer stops a discharging hour (06:52 on
  3 December 2026); it is compared with covering the house as usual.
- Battery notices follow the hour's decision, not the quarter's. An hour
  planned on quarter prices charges only in its cheapest quarters; the
  plan notice now says when (`planner.quarter_windows`, "It does so
  22:45–23:00."), "Next change at" counts hours with the hour's decision,
  and resting (or moving the hour's way) in a quarter the hour does not use
  is not "not following the plan" (`BatteryView.quarter_action`,
  `windows`). The plan sensor's state stays the quarter's.

## v0.66.0
- Simple and Advanced view. Settings → View (`_viewCard`) picks Simple or
  Advanced per Home Assistant user, kept in the frontend's user data
  (`frontend/get_user_data` / `set_user_data`, key `powerpilot_view`; a
  copy per user in the browser, `powerpilot-view-<user>`). Without a
  choice administrators see Advanced, other users Simple. Simple: the
  house view, the price chart (60 min, today / tomorrow, no details) with
  cheap / normal / expensive now in words and the next cheap hour
  (`_priceLevelLine`), one plain line per device (`_plainLine`) with the
  automation on / off (`_simpleDevicesCard`), the Manual card in Manual;
  no device tabs, no explanations (i), the Settings tab with the view only.
  New `switch.powerpilot_simple_view_lock` (PowerPilot's own setting,
  restored, off by default): users who are not administrators always see
  Simple, without on / off switches or the Settings tab; only
  administrators see and change it. Dashboard cards get View in their
  editor (`view: simple / advanced`, empty = follow the user).
- Heat pump with the control type Both: Eco is only planned in the hours
  the heat pump runs, never in the hours the schedule turns it off
  (`heat_pump_power.off_hours`, `plan_eco(off_hours=)`); the dearest run
  hours get the Eco instead.
- Price chart 15 min: the whole chart was purple. The stepped line and its
  fill are neutral now, like the hour bars; the cheapest third of the
  quarters from now on is purple (as the cheap hours, `level` in
  `_quarterFrame`), or with the battery plan each quarter's action colour
  (charge / solar / discharge / sell), like the 60 min bars.

## v0.65.3
- Price charts: drag a finger along the chart to read the columns (hour
  or quarter), no need to lift and tap again. Touch pointers on
  `.np-chart` follow the finger by its x position (`_wire`); the card's
  `touch-action: pan-y` keeps vertical page scroll. The page, the price
  card and the plan charts share it.

## v0.65.2
- Dashboard cards follow the Home Assistant theme by default: the card
  background, text, secondary text, lines, corners, shadow, border, font
  and the accent (60 / 15 min, Details, the (i) when open) come from the
  theme's variables (`--ha-card-background`, `--primary-text-color`,
  `--primary-color`, `--ha-card-border-radius` …, read on the host as
  `--ppx-*` before the shell sets its own). The data colours (charge,
  solar, sell, energy boxes, device colours) stay. New editor setting
  Appearance (`appearance`): Home Assistant theme (default, also for
  existing cards) or PowerPilot design (`powerpilot`, the page's look as
  before). The sidebar page keeps its own design.

## v0.65.1
- The price chart's 15 min button only flickered: the page only sets its
  own selects from a list (`_selectOption`), and the resolution select was
  not on it. The list is now `SELECTS_OWN` (house picture, price chart
  resolution, battery strategy, main mode) plus each device's selects.
- Energy statistics: a box nothing went through in the period (0.00 kWh,
  e.g. Solar on a dark day) is greyed out (`flow-node.empty`).
- New dashboard card `powerpilot-price-card` (PowerPilot price chart): the
  Overview's price chart alone, today and tomorrow, day arrows, 60 / 15 min
  and Details. Editor: the battery plan in the chart or prices only
  (`show_plan`), the resolution shown first (`resolution`: as on the page,
  hour, quarter), title. Its 60 / 15 min buttons are the card's own
  (`_resolution`, `data-card-res`): display only, no service is called.

## v0.65.0
Quarter-hour prices: the price chart can show 15-minute prices, and the
battery plan charges and discharges in an hour's cheapest and dearest
quarters. With the change backlog: a sanity check of corrected battery
hours against the battery's level, and the comparison tool's new options.
- The price reader keeps quarter-hour prices where the price sensor gives
  them (Nord Pool `raw_today` / `raw_tomorrow` entries every 15 minutes,
  plain lists of 92-100 values, the core Nord Pool service):
  `price_source.quarter_prices`, `points_from_attributes`,
  `async_read_price_points` (hourly, quarters, source; `async_read_prices`
  wraps it). Hourly prices give no quarters and everything runs on hours
  as before. The hub keeps them (`_raw_quarters`, `keep_known_prices`) and
  `PriceCache` works out their buy / sell prices
  (`buy_quarters` / `sell_quarters`).
- `sensor.powerpilot_price` gets `quarters` (compact: `start` = local
  midnight today, `step` 15, `buy` / `sell` lists, None where unknown;
  `price.quarter_series`, not recorded) and `quarter_price` (the quarter
  now). The state stays the hour's price.
- `select.powerpilot_price_resolution` (Hourly 60 min / Quarter-hour
  15 min, default hourly, restored; EN / SV): only the page reads it.
- Price chart (Overview): a 60 min / 15 min toggle next to the day
  navigation, greyed when the sensor only has hourly prices. 15 min shows
  the whole calendar day (00-24) as a stepped price line with a soft fill
  (flat over each quarter, the past dimmed, the quarter now dashed), and
  the battery plan as a strip under it, per quarter. Tap reads a quarter
  (21:00-21:15). The level line, the device rows and the outcome strip
  stay per hour. 60 min is unchanged.
- Battery plan on quarter prices (`planner.py`): `PlanHour.quarters`
  (buy, sell, share of an hour). The plan keeps one decision per hour,
  but an hour's energy is split over its quarters (`split_quarters`): a
  charge takes the cheapest stored kWh first (solar surplus at its sell
  price, then the grid at its buy price plus the minimum spread), a
  discharge the most valuable first (the house's need at the buy price,
  then selling at the sell price less wear), each quarter at most a
  quarter of the battery's power. `hour_flows` costs each quarter at its
  own prices; the house use, solar and EV are spread evenly, so a resting
  hour costs as on the hourly price (`idle_cost`). `PlannedHour.quarter_kwh`
  keeps the split, `plan_cost` / `plan_saving` count it. The hour now keeps
  only its quarters left (`remaining_quarters`); `cover_first_hour` splits
  too. A short dip (a quarter well below its hour) is now worth charging in.
- `BatteryPlanner` builds an hour's quarters when all four have a price
  (`_hour_quarters`), plans again when they change, puts `quarter_kwh` on
  the plan sensor's hours and the decision now is the quarter's
  (`quarter_action`: an hour that charges only in its cheapest quarter
  rests in the others), so the notices follow the quarter. The hour lock,
  the hour-start decision, plan against outcome and the day log stay per
  hour.
- The day log's bought / sold money counts each kWh at the quarter's
  price (`HourMeter.add(price_now=, spot_now=)`); the hour's price stays
  the hour's.
- Backlog: an hour corrected from the long-term statistics no longer
  books the battery and the house as ~0 when the battery meters' sums
  contradict the battery's level (`lts_backfill.battery_contradicts`,
  `soc_checked`: the level moved at least 1 kWh and the sums are more than
  0.8 kWh, or half, away); the level's figure is used and logged.
- Backlog, `tools/battery_compare.py`: hours whose battery energy
  contradicts the level change are left out and listed
  (`without_contradictions`, report `period.contradictory_hours`);
  `--from` takes a clock time (`2026-12-02T09:00`); `--wear-cost` for the
  hindsight plan (report `battery.wear_cost`).

## v0.64.0
A test tool that compares PowerPilot's battery decisions with what the
battery's own AI really did, over a month or any period, and a day log
that keeps what each decision was made on.
- `tools/battery_compare.py` (not part of the integration; Home Assistant
  never loads it) reads the day log (`.storage/powerpilot.<entry>.days`)
  and writes `report.html` (overview, sv / en), `report.json` (every hour
  and figure) and `report.md` (the findings with their definitions). It
  compares three runs of the same hours on the real house use, solar and
  prices: the battery as it was (`actual`), PowerPilot's hour-start
  decisions replayed on a simulated battery (`powerpilot`) and the
  planner's best plan with perfect knowledge (`hindsight`, the yardstick
  and per-hour referee: same / PowerPilot right / AI right / neither).
  Also: savings against no battery, the most common differences, at
  which clock hours and in which third of the day's prices each one
  charges and discharges, the price in and out per kWh, cycles, the
  average level per clock hour, the days either one did better and the
  forecast errors. The battery's size and powers are given as arguments
  or estimated from the log. See `tools/README.md`.
- The battery plan's hour-start decision keeps what it was made on
  (`planner.hour_start_plan(basis=)`, `BASIS_KEYS`): the level then and
  the hour's house use and solar it counted on. The plan sensor's
  `history` entries and the day log's hours get `planned_kwh`,
  `plan_soc_start`, `plan_load_kwh` and `plan_solar_kwh`
  (`day_history.PLAN_BASIS_KEYS`), so a wrong decision can be told apart
  from a forecast that missed.

## v0.63.0
EV chargers with start / stop buttons (Growatt THOR): a press is
confirmed by the charger's own readings, and the buttons are never
pressed over and over. Chargers with a switch are not changed.
- A start press counts as confirmed when the charger shows an open
  session or more than 200 W, a stop press when it shows no open session
  and at most 200 W. Until then the pressed state counts for
  `BUTTON_CONFIRM_S` (180 s; was a fixed 60 s, after which a start whose
  power showed up late could be pressed again).
- An unconfirmed press is tried again after 180 s, at most
  `BUTTON_MAX_PRESSES` (3) times in a row; then that button is not pressed
  again until the charger's status word changes or the other button is
  wanted (`ChargerMemory.presses` / `failed`, `note_readings`), and the
  hub sends the new notice `charger_no_response` ("Charging did not
  start" / "did not stop", `switch.powerpilot_notify_charger_no_response`).
- A rejected press that says the charger is already there ("already
  active", "no active transaction", "not connected"; `rejection_state`,
  like EV Smart Charger) is logged as info instead of a warning, and that
  button is not pressed again until the readings show it or the status
  changes (`press_rejected`, no notice).

## v0.62.1
Fixes for an EV charger: no battery cycles sensor, and a status in plain
words.
- FIX: v0.62.0 gave EV chargers the home battery's
  `sensor.powerpilot_<slug>_cycles_today` ("Cycles today", the battery's
  value). The sensor is created for the home battery only again, and the
  charger's leftover entity is removed from the entity registry at setup
  (`cycles_today` in `_OLD_EV_KEYS`).
- An EV charger's status sensor uses EV Smart Charger's states instead of
  charging / idle: `charging` (above 100 W), and with a status sensor
  `connected` ("Car connected" / "Bil ansluten"), `no_car` ("No car" /
  "Ingen bil"), `complete` ("Fully charged" / "Fulladdad") and `offline`
  ("No contact" / "Ingen kontakt") from the charger's own status words
  (`charger.py`'s lists, the same as EV Smart Charger's). Without a status
  sensor `idle` ("Not charging" / "Laddar inte"). Own translation key
  `ev_charger_status`, so the charger no longer reads "Vilar" like the
  battery. The raw word stays in the attribute `charger_status`.
- The charge plan sensor gains `charger_state`; the panel's charge plan
  card shows it in words (it showed the raw status word), and the
  charger's state texts on the page match Home Assistant's.

## v0.62.0
The README says PowerPilot is under active development, and the change
backlog.
- README: a warning at the top that PowerPilot is under active
  development and not yet recommended for installation; installation
  through HACS as a custom repository described.
- EV chargers no longer get `sensor.powerpilot_<slug>_energy_today`
  ("Energy today"): `charged_today` counts the same from the charger's
  meter or its power, and without a meter "Energy today" was always
  unknown. Its leftover entity is removed from the entity registry at
  setup (`_OLD_EV_KEYS` in `__init__.py`); the panel no longer shows the
  tile or watches the entity for chargers.
- Heat pump schedule sensor: with the control type Eco only (the default)
  the heat pump runs every hour, so the state is `eco` / `normal`
  ("Eco now" / "Normal now", "Eco nu" / "Normal nu") instead of "Should
  run" / "Should not run". With On / off or Both it stays `run` / `off`.
  The schedule's own state is the new attribute `plan_state`; the hub's
  on / off control still goes by the plan. Pure `schedule_state` in
  `heat_pump_power.py`.

## v0.61.0
Cleanup, no new features: `hub.py` (2 483 lines) split in four modules,
the code moved as it was.
- `device.py`: `Device` and `CarChoice` (a device's reader, settings,
  plans, a charger's charging state and Control steps). `number.py`,
  `select.py`, `sensor.py`, `switch.py` and `device_settings.py` import
  `Device` from it.
- `ev_control.py`: `EvControlMixin`, the hub's EV chargers, cars and main
  fuse (`_update_ev`, `_update_cars`, `_fuse_readings`, the battery's
  balancing, `_async_run_steps`, `_ev_charging`, ...).
- `heat_pump_control.py`: `HeatPumpControlMixin`, Eco hours and Eco / on
  / off Control (`_update_eco`, `_control_eco`, `_control_power`,
  `CONTROL_STARTUP_GRACE_SECONDS`).
- `hub.py` (about 1 500 lines) keeps setup, prices, refresh, history, the
  day log, the statistics correction and notices;
  `PowerPilotHub(EvControlMixin, HeatPumpControlMixin)`.
- Every indented line of the old `hub.py` is in one of the four files
  (checked line by line); only imports changed. Tests patch `time` in all
  four modules and `CONTROL_STARTUP_GRACE_SECONDS` in
  `heat_pump_control`. An unused import in `device_reader.py` removed.

## v0.60.0
Cleanup, no new features: the panel's price chart is drawn by one set of
methods instead of three near-copies.
- `_priceCard` (Overview), `_priceDayCard` (a past day) and `_planChart`
  (heat pump schedule, charge plan, dashboard cards) each built the scale,
  the dashed price lines, the tapped column, the columns with their title
  and hour tick and the readout / chart / legend themselves. They now use
  `_priceScale`, `_selected`, `_priceBars` and `_priceChart` and only draw
  what is inside a column and what sits around the chart.
- Checked with the same states before and after: the chart markup is the
  same (whitespace aside) and the screenshots of the Overview (today,
  details, tomorrow), a past day, the heat pump, charge plan and battery
  tabs and the dashboard cards are pixel for pixel the same.

## v0.59.0
Cleanup from the review of v0.58.0, no new features.
- README: the EV charger's "Charge plan" row and the sentence about a
  linked charge plan sensor removed (the EV Smart Charger link went in
  v0.55.0); the feature table has v0.56.0-v0.59.0.
- Dead code removed: `hub.has_solar_meter`, `battery_plan.MODE_SHADOW`.
  The panel's comment on the extra EV lane says what it is for now (EV
  charging the battery plan counts that no charger's own plan lists).
- Tests per module: `test_lts_backfill_and_cards.py` split into
  `test_lts_backfill.py` and `test_cards.py`; `test_ev_boost_and_spike.py`
  folded into `test_ev_charge.py` (Stop / Force, settings, Boost schedule)
  and `test_solar_charge.py` (solar ceiling, drop delay, spike). New
  `test_device_reader.py` (charger L2 / L3, phase attributes, battery sign,
  solar forecasts, car limit, live power).
- CLAUDE.md: the layout describes the code as it is now, without "since
  vX" history (that is in this file); the Settings tab's contents brought
  up to date; release notes live only in `.github/release-notes`.

## v0.58.0
- **The energy in the battery keeps what it cost, across days**
  (`battery_cost.py`, the case from 2026-11-30: Monday showed +5.08 kr
  although the battery saved 39.83 kr in Monday's hours). Before, plan
  against outcome valued the energy the battery gained or lost in a day at
  that day's own charging price, or at the day's average price on a day
  without charging. Energy charged at about 1.53 on Sunday night and used
  on Monday then counted at Monday's average (3.63): -34.75 kr, and Sunday
  looked like a loss. Now `BatteryPlanner` keeps a running average cost per
  kWh of the energy in the battery (`cost_after`): a charge mixes in (grid
  at the buy price, solar at the sell price it gave up, `charge_split`),
  discharging leaves at the average, and the battery never has to be empty.
  Each finished hour is worth `stored_after * avg_after - stored_before *
  avg_before` (`hour_value`, from the level and the battery size); the day
  adds the hours up (`savings.add_hour(stored_value=, cost_avg=)`, marked
  `cost_basis`). The plan side is the same value plus the energy the plan
  counted on more or less than happened, at the average. The average is
  kept in the plan sensor (`battery_cost_per_kwh`) and, after an update,
  starts from the latest day's `carry_price`. A day begun by an older
  version goes on from its value so far.
- **Hours corrected from the statistics only when every meter has them**
  (the case from 2026-11-30 13-14: two restarts, and the correction at
  14:12 wrote back the 0.13 kWh measured after them because only the solar
  meter had statistics for the hour). `hub.async_backfill` now corrects an
  hour only when every configured meter part has its hourly sum
  (`lts_backfill.missing_parts`; a part with several meters only where all
  of them have it); else it logs which meters are missing ("Hour ... not
  corrected yet: no statistics for ...") and tries again next hour, within
  the 24 hours it looks back. Battery meters without statistics take the
  battery's energy from its level at the end of the hour before and of this
  one (`BatteryPlanner.soc_battery_kwh`, `lts_backfill.with_soc_battery`,
  `battery_cost.battery_from_stored`). `BatteryPlanner.correct_hour` also
  moves the day's stored battery energy and its value by what the level
  says the hour really gained or lost (`savings.correct_stored`; history
  entries keep `stored_kwh` and `cost_avg`), not only the saving.

## v0.57.0
- **Live values follow the meters every second** (the user: "a normal
  Lovelace card updates every second"). New websocket subscription
  `powerpilot/live` (`live_view.py`, pure `live.py`): on every change of a
  mapped meter, at most once per `LIVE_SECONDS` (1 s), the hub reads the
  house and the devices' power sensors again (`hub.live_values`,
  `HeatPumpReader.live_power_w` / `DeviceReader.live_power_w`) without
  planning, counting or writing anything, and sends the values. The
  backend's 2 s refresh gate is unchanged. The page subscribes while it is
  open (`_subscribeLive`; the dashboard cards do not) and puts the live
  powers over the house sensor's (`_liveHouse`, `_liveDevice`, stale after
  15 s). The house view and "Bought and sold" now are live cards
  (`data-live-card`): a live value builds them again and swaps only the
  parts that changed (`data-part`, `data-sig`; `_patchLive`,
  `_patchParts`): labels, chips, flows whose direction or speed changed
  (speed in steps of 0.5 kW so meter noise does not restart the dots). A
  part that comes or goes draws the whole page.
- **Hour lock compares "cover the house" as it really runs**
  (`hour_lock.cover_first_hour`): in the minutes left the battery delivers
  exactly what the house needs (as far as its power, level and the day's
  cycles allow) and the rest of the day is planned from that level over the
  same hours. Before, the held plan had to move a whole level step (a 40th
  or a 20th of the battery); the part beyond the house's need vanished from
  the cost and made breaking the lock look like a gain (1.29 kr at 10:45 on
  2026-12-01). `LOCK_MIN_GAIN` stays 1 kr.
- **Plan against outcome**: "Outcome against plan" shows "–" when the plan
  is near zero or the outcome is on the other side of the line (it showed
  -278 %), and today's column is marked "in progress" / "pågår".

## v0.56.0
- **The battery plan keeps the hour's decision** (the change backlog, the
  case from 2026-12-01: discharge at 08:00, rest at 08:15, then "not
  following the plan" at 08:25):
  - The hour now is planned only for the minutes left of it
    (`planner.remaining_hour`, `plan_battery(first_fraction=)`). Before, it
    was planned as a full hour from the level the battery had already
    reached during it, which counted part of the hour twice and tipped near
    ties.
  - The first decision of an hour is locked for the rest of the hour (pure
    `hour_lock.py`). A new plan may change it only when the battery is full
    or empty, the battery mode, main mode, strategy or a planner setting
    changed, the hour's price changed, or the new decision saves at least
    1 kr more than a plan held to the locked one (`LOCK_MIN_GAIN`,
    `plan_battery(first_action=)`). The "not following the plan" and "plan
    changed" notices therefore follow the locked decision, like plan
    against outcome. After a restart the lock starts from the kept
    hour-start plan.
  - This replaces the decision of 2026-11-28 not to lock the hour.
- **The page shows a tap at once**: the notification switches, the battery
  strategy, the main mode, the house picture and a car's priority were not
  among the entities the page follows, so a tap showed only on the next
  house reading (1-2 s). Every PowerPilot setting entity is now followed.
- **The page draws less**: a new house reading (every 2 s, more often while
  a charger in Control charges) drew the whole page again. Now a changed
  setting or layout draws at once, while live values (power, plan, prices,
  device sensors) draw it at most every 5 s (`LIVE_MS`), and only those the
  open tab shows (a device's tab its own sensors, Settings the house and
  the plan).
- **Dashboard cards draw only for their own values**: the heat pump card
  follows its schedule, status and the price, the charge plan card its
  charge plan, charged today and the price, the energy card the house
  (`_cardLiveIds`).

## v0.55.0
- **Cleanup, no new features** (the maintainer's code review, items 1-7
  and 10):
  - **Nord Pool is asked only when prices are missing** (the change
    backlog): the core Nord Pool service was called (today and tomorrow)
    every 10 minutes and on every change of the price sensor. Now it is
    asked at start, on a new day, when the hour now has no price and, from
    12:45 until tomorrow's prices come, at most every 10 minutes (pure
    `price.price_read_due`). A sensor with price lists in its attributes
    (Nord Pool from HACS) is still read on every change, which is a local
    read. The quick re-reads at start (v0.12.0) are unchanged.
  - **Fewer refreshes**: the hub worked everything out (prices, schedules,
    Eco, the day log, notices, every PowerPilot sensor and so the page) on
    every state change of every mapped entity, several times a second with
    inverters that update often. A state change now refreshes at most every
    2 seconds (`REFRESH_MIN_SECONDS`, pure `refresh_gate.py`); a change
    inside that time gets one refresh when the 2 seconds are over, with the
    latest states. While an EV charger in Control charges or wants to,
    every change still refreshes at once, so the main fuse and solar
    charging react as before. The timers, settings and new prices refresh
    at once as before.
  - Buy and sell prices are worked out once per price read
    (`price.PriceCache`), not on every refresh.
  - **The link to EV Smart Charger's charge plan sensor is removed** (the
    maintainer is shutting that integration down): the EV charger's field
    "Charge plan" (`charge_plan`), `ev_plan.planned_charging`, the status
    sensor's `planned_hours` / `planned_kwh` and the page's "Auto (EV Smart
    Charger)" label are gone. The battery plan always counts PowerPilot's
    own charge plan (chargers in Shadow / Control); a stored `charge_plan`
    is ignored and dropped when the device is saved.
  - Dead code removed: `const` `DEFAULT_PRICE_ADDITION`,
    `DEFAULT_PRICE_VAT`, `DEFAULT_BATTERY_MAX_CYCLES`,
    `DEFAULT_BATTERY_MIN_SPREAD`, `HP_STATES`, `device_type_fields`,
    `DEVICE_STATE_CHARGING` / `_IDLE`; `heat_pump_eco` `COVER_SHARE`,
    `ECO_CONTROL_DOMAINS`; `price_source.async_read_hourly_prices`;
    `fuse_math` `hold_remaining` / `increase_remaining` /
    `decrease_remaining`; `house.flow_direction`,
    `day_history.spot_from_total`, `price.total_price` / `total_prices`
    (only their own tests used them).
  - The changelog moved from `CLAUDE.md` to `CHANGELOG.md`.
- Tests: NEW `tests/test_price_source.py` (price parsing, where prices come
  from, Nord Pool not asked on every change), `tests/test_charge_planner.py`,
  `tests/test_refresh_gate.py`; `price_read_due` / `PriceCache` in
  `tests/test_price.py`. The version-named test files are renamed by topic
  (`test_ev_charging_rules.py`, `test_ev_boost_and_spike.py`,
  `test_plan_against_outcome.py`, `test_device_colors.py`,
  `test_battery_cycles.py`, `test_energy_meters.py`,
  `test_lts_backfill_and_cards.py`; v0.54.0's moved into `test_price.py`).
  The EV-in-the-battery-plan test uses PowerPilot's own charge plan.

## v0.54.0
- **The price chart shows whole calendar days** (the maintainer's
  request): "Today" was a rolling window (the last 3 past hours, 12 with
  Details, then every known hour into tomorrow), so it lacked the
  morning and ran into tomorrow. Today is now 00-24: the past hours are
  dimmed and show what really happened (the plan's kept hours with their
  outcome strip; hours the plan did not keep take their price from the
  price sensor; hours without a price are the hatched "not known yet"
  bars), the hours ahead show the plan. Once tomorrow's prices are out
  the forward arrow opens **Tomorrow** (I morgon) on its own page, 00-24;
  the back arrow from today still steps to past days. A DST day has its
  23 or 25 hours. Only the view is cut: the battery plan, Eco hours and
  charge plans still run over every known hour. Min / average / max under
  Details are the shown day's. The other cards' day arrows are unchanged
  (they stay on today). EN / SV.
- `sensor.powerpilot_price` has a new attribute `earlier` (the known
  hours of the 24 before the current one: `start`, `price`, `sell`; not
  recorded), pure `price.earlier_hours`.
- Tests: NEW `tests/test_v0540_price_day.py`.

## v0.53.0
- **Dashboard cards** (the maintainer's request): PowerPilot's own cards
  for any dashboard, under Add card as "PowerPilot …":
  - **PowerPilot heat pump schedule** (`custom:powerpilot-heat-pump-card`):
    the heat pump tab's schedule card with its price chart and Eco hours.
  - **PowerPilot charge plan** (`custom:powerpilot-charge-plan-card`): the
    charger tab's charge plan with its chart and tiles.
  - **PowerPilot energy statistics** (`custom:powerpilot-energy-card`): the
    Overview's Sankey, with day arrows also on today.
  The cards are drawn by the page's own methods and styles (the panel
  module now exports `PowerPilotPanel`, `STYLE`, `TEXT`; the event wiring
  moved to `_wire`), so they look the same. The title gets the device's
  name in front ("Heat pump · Schedule"). A visual editor picks the device,
  the hours shown (today and tomorrow / today only, `range`), a title and
  the day arrows (`day_nav`). Display only: settings and controls stay on
  the page. Loaded automatically on every frontend page
  (`frontend.add_extra_js_url`, `powerpilot-cards.js?v=&h=&c=`), no
  dashboard resource by hand. EN / SV.
- **Hours lost while Home Assistant was down are corrected** from the
  energy meters' long-term statistics (the change backlog): about ten
  minutes after each hour (minute 12) PowerPilot reads the hourly sums of
  the configured energy meters (grid import / export, solar, the battery's
  charged / discharged) and corrects every hour of the last 24 that is
  missing from the day log or measured shorter than 59 minutes (the hours
  Home Assistant was down, and the hour it came back in, which got all the
  energy the meters counted meanwhile). Each metered part gets the exact
  total, the money, the battery's net and the house use follow, and the
  5-minute split keeps its shape scaled to the totals (iterative
  proportional fitting; an hour without a split is split on its amounts).
  The battery plan's outcome and measured saving for the hour, and its day
  in plan against outcome, follow too. Each hour is corrected once (`lts`
  in the day log); older days are left as they are. Energy statistics,
  cycles, used at home / sold and Bought and sold read the corrected hours.
  Pure `lts_backfill.py`; nothing without energy meters.
- Tests: NEW `tests/test_v0530_cards_lts.py`.

## v0.52.0
- **Heat pump: the pump and Eco apart** (the maintainer's request): the
  combined status ("Eco · Off") made a pump standing still read as Eco
  turned off. The pump now has its own words, Running / Stopped ("Går" /
  "Står still"), and Eco is said on its own, Eco on / Eco off ("Eco på" /
  "Eco av", only with an Eco entity). The Overview's heat pump node has two
  lines ("Stopped", then "Eco on" with Eco in green), the heat pump's tab
  two tiles (Pump, Eco) instead of one, and the Automation and Devices rows
  say "Pump stopped · Eco on". The status sensor keeps its states (off /
  on / eco / eco_off, so automations keep working) under its own
  translation key `heat_pump_status` ("Pump står still · Eco på"); the
  schedule sensor's states are "Should run" / "Should not run" ("Ska gå" /
  "Ska inte gå"). `sensor.powerpilot_house` `devices` has `eco` for heat
  pumps. The house view's fan also follows the status (it looked for a
  "running" state that never came).
- **Energy meters win over power sensors everywhere** (the maintainer's
  rule): a power sensor can update slowly (a solar power sensor counted
  0.0025 kWh of a day the production meter put at 0.21 kWh), an energy
  meter is exact. Wherever an energy meter is set, its increases now count
  the energy; the power sensor only shows the live value and counts when
  no meter is set (pure `energy_meters.py`: `MeterSet`, `power_parts`,
  `choose`):
  - Solar: the solar devices' energy meters (every solar device must have
    one, else the power counts for all).
  - Home battery: new optional device fields **Battery charged energy
    meter** / **Battery discharged energy meter**
    (`battery_charge_energy` / `battery_discharge_energy`), each used on
    its own.
  - The grid's meters (v0.33.0) now also feed the energy statistics'
    5-minute split, not only Bought and sold.
  - Where: the day log (solar, battery, house use from the parts), the
    energy statistics (`FlowMeter.add_kwh`: a part a meter gave something
    for in a 5-minute bucket counts the meter), cycles, "used at home /
    sold today" for solar and the battery (now from the flows, each hour at
    its own prices, `energy_flow.flow_worth`; the power counters remain
    without the grid), the battery plan's outcome and the house use it
    learns (`_HourAverage.add_kwh` / `metered`), the house use learnt
    without a battery plan (`HourlyLoad`), the EV charger's Charged today
    (its energy meter's increases, last reading kept over a restart,
    attribute `source`) and past days from Home Assistant's statistics
    (the meters' hourly sums). The last readings are kept over a restart
    in the history store (`energy_meters`), same day only.
- **Energy statistics: every box, always** (the maintainer's request, like
  the inverter apps): Solar, Battery and Grid on the left and Battery,
  Load and Grid on the right are always drawn, with 0.00 kWh when nothing
  went through them; Solar only with solar and Battery only with a home
  battery. The flows now fill each box from top to bottom at both ends
  (each end takes its share of its own box's height; a box raised to its
  smallest height left a gap below the bands).
- FIX: **the hour of a restart lost its first part in the energy
  statistics.** When the part measured before a restart had no 5-minute
  split, the merged hour kept only the new part's flows. That part is now
  split on its hourly amounts and added (`day_history._with_flows`).
- The word "Eco" in a tile's label is green too.
- Tests: NEW `tests/test_v0520_meters_eco.py`.

## v0.51.0
- **Battery cycles per day** (the maintainer's request): how many full
  cycles the home battery does each day, counted as the energy taken out
  of the battery over its size (a 10 kWh battery delivering 5 kWh = 0.5
  cycles). Taken from the day log's 5-minute split (battery to house +
  battery to grid, v0.46.0), so charging and discharging in the same hour
  both count; hours without it use the hour's net battery energy. Pure
  `battery_cycles.py`.
- New `sensor.powerpilot_<slug>_cycles_today` (Cycles today / Cykler i
  dag, `total_increasing`, so Home Assistant keeps its history) on the
  home battery device, with `discharged_today_kwh`, `capacity_kwh`,
  `average_cycles` (finished days) and `days` (the last 30 days: `date`,
  `discharged_kwh`, `cycles`).
- The battery's tab has a card "Battery cycles" under What the battery is
  worth: the last 14 days as bars, the battery plan's "Max cycles per day"
  as a dashed line when set, and tiles Today (with kWh out), the average
  and the plan's limit; the explanation behind the (i). Only with a home
  battery; it asks for the battery size when none is set. EN / SV.
- The battery size now counts also without a battery plan (no price
  sensor): `hub.battery_capacity_kwh` falls back to the device's size, so
  the stored and usable kWh show there too.
- Tests: NEW `tests/test_v0510_battery_cycles.py`.

## v0.50.0
- **Followed above the bars, controlled below** (the maintainer's request):
  in the Overview's price chart the thin outcome strip (what the battery
  did, red edge when it did not follow the plan) moved from under each past
  bar to a row above the bars, still only with Details. A past day's chart
  has it above too. Under the bars is now only what PowerPilot controls or
  plans: each device's Eco hours and planned charging.
- **Each heat pump and EV charger has its own colour** (pure
  `device_colors.py`): six colours that leave out the ones the chart
  already uses (orange, pink, blue, sand, lime, grey). A new device gets
  the first colour no other device has; setups from before v0.50.0 get
  theirs in list order (`assign_colors` in `devices_from_config`). It can
  be changed under Configure -> Devices (the device's last field
  `color`, EN / SV). `sensor.powerpilot_house` `devices` has `color`.
- Page: a coloured dot left of the device's name in Automation and
  Devices; under the price chart's bars one row per device in its colour
  and in the device list's order (`_deviceLanes`), so marks in the same
  hour never overlap; the legend names each row ("Heat pump: Eco",
  "Garage: charging") and tapping an hour lists each device with its dot.
  The device rows' small strips and the heat pump tab's Eco marks use the
  device's colour. The word "Eco" stays green. EV charging the battery
  plan counts from a linked charge plan sensor without a lane keeps a
  blue row. The price lines follow the bars' own area. EN / SV.
- Tests: NEW `tests/test_v0500_device_colors.py`.

## v0.49.0
- FIX: **the hour 23-24 lost its price every night.** At midnight the price
  read holds only the new day (Nord Pool), and the battery plan closed the
  finished hour by looking its price up in that read: the hour 23-24 got no
  price (hatched in the Overview's price chart) and no measured saving. The
  battery plan now keeps the buy and sell price it saw while the hour ran
  and uses them when the read no longer has the hour (`_HourAverage.price`
  / `sell`).
- FIX: **notices never reached Home Assistant's logbook** ("Writing to the
  logbook failed: 'PowerPilotHub' object has no attribute 'name'", logged
  for every notice since v0.27.0). The logbook entry is now named
  "PowerPilot" (`hub.LOGBOOK_NAME`). The phones and Recent notifications
  were not affected.
- FIX: **plan against outcome compares with the same plan as the red
  edge.** An hour's planned saving came from the last plan made in it.
  When the battery charged beyond the plan (run by hand), the plan was made
  again, said rest and dropped the charging cost, while the outcome counted
  it, so the outcome looked worse than the plan by the charging. The
  planned saving (and the planned battery energy) now come from the plan
  the hour began with (`hour_start_plan` keeps `saving` and `battery_kwh`;
  history `saving_planned`).
- **Energy left in the battery counts** in plan against outcome. Each hour
  is valued on its own, so charging tonight for tomorrow's expensive hours
  cost today and saved tomorrow, and a day ending fuller than it began
  looked dear. Each day now sums the energy the battery gained or lost
  (measured from its level and size, `stored_kwh`; planned from each
  hour's start plan, `stored_kwh_plan`) and values it at what the day's
  charging cost per kWh (`carry_price`: grid charging at the buy price,
  solar charging at the sell price it gave up; the day's average price
  without charging): `stored_value` / `stored_value_plan`. The page adds
  them to the plan's and the outcome's day; `planned` / `actual` stay the
  bare hour sums, and days from before v0.49.0 show them as before. Pure
  `charge_split`, `carry_price` in `savings.py`. The card's explanation
  says so. EN / SV.
- Tests: NEW `tests/test_v0490_saving_fixes.py`.

## v0.48.0
- **The rest of EV Smart Charger's charging logic** (points 7-9 of the
  audit and the manual profile; the maintainer said build it all):
  - **Fast response to a sudden load** (EV Smart Charger v2.8.0): while
    charging on solar, buying more than `number.powerpilot_<slug>_import_threshold`
    (50 W) for `number.powerpilot_<slug>_spike_delay` (10 s, 0 = off)
    lowers the current in ONE step to what the import leaves
    (current - (import + 100 W) / volts), or stops below the lowest level
    (then the 120 s restart block). Not when the solar production fell
    (a cloud: less than the production when it began less max(300 W,
    15 %), left to the drop delay), not while waiting for the charger, at
    most once per 30 s. The import the dead band allows at the lowest
    level is not counted (`SolarCharge._spike`, pending `spike`).
  - **Solar drop delay** is a setting:
    `number.powerpilot_<slug>_solar_drop_delay` (30 s, 5-600).
  - **Solar max current** `number.powerpilot_<slug>_solar_max_amps`
    (16 A): solar charging never goes above it (`max_a`).
  - **Boost schedule** (`switch.powerpilot_<slug>_boost_schedule`,
    `select.…_boost_start` / `_boost_end`, 22:00-06:00, past midnight when
    the end is before the start): Boost runs in the window
    (`ev_charge.in_boost_window`, `plan_ev(scheduled_boost=)`, ranked as
    Boost for the fuse) until its target or an unplug ends that window.
  - **At unplug** (after the 60 s blink grace): Boost turns off, and
    Force too with `switch.powerpilot_<slug>_force_auto_off` (off).
  - **Stop and Force exclude each other**: turning one on turns the
    other off (`EvSettings.set`).
  - **Profile Manual leaves hand-started charging alone** (as EV Smart
    Charger): in Control, a charger PowerPilot did not start is not
    turned off when nothing is wanted; only the main fuse still lowers or
    stops it. Charging PowerPilot started it still stops
    (`Device.owned` / `hands_off`). Stop charging still stops it.
- Charge plan attributes: `boost_schedule`, `boost_start`, `boost_end`,
  `scheduled_boost`, `force_auto_off`, `hands_off`, `solar_max_amps`,
  `solar_drop_delay`, `spike_delay`, `import_threshold`. The charger's tab
  has the Boost schedule and Force off at unplug under Controls and the
  four new settings. Entity names and page texts EN / SV.
- Tests: NEW `tests/test_v0480_evsc_rest.py`.

## v0.47.0
- **EV charging details from EV Smart Charger** (the maintainer asked for
  an audit of EV Smart Charger's charging logic; points 1-6 of the
  findings, the rest is in the backlog):
  - **No repeated commands** (EV Smart Charger v2.53.2 / v2.26.0): the hub
    plans on every meter update, and Control used to send off / on / the
    current again every time the charger did not show it yet (an OCPP
    switch that keeps reading "on" after a stop). Now a stop or the same
    current is not sent again within 30 s and a start within 60 s
    (`charger.RESEND_*`, `ChargerMemory.on_sent_at` / `off_sent_at` /
    `current_sent_at`). A stop right after a start, a different current
    and the Tuya stop -> set -> start sequence go at once.
  - **Frozen charger current** (v2.53.2): OCPP keeps the charger's current
    at its last value after a session. With the switch reading off and the
    measured power at or below 200 W the main fuse counts the charger's
    current as 0 (`charger.charger_current_counts`,
    `Device.fuse_phase_currents`); before, the house load looked lower and
    the fuse room larger than it was.
  - **A status blink is not an unplug** (v2.26.0): a charging session
    survives "not connected" (or an unavailable status) for 60 s
    (`ev_charge.ConnectGrace`); the plan, not the page's `connected`,
    uses it.
  - **A started planned hour stays planned** (v2.20.0): the hour where
    planned charging started is passed to `build_plan` as `committed`
    (`Device.committed`, cleared on a new deadline or an unplug; plan
    attribute `committed`) and keeps the plan live.
  - **A plan without prices** (v2.21.0 / v2.25.1): when the plan goes live
    without every price (the sunset fallback) hours without a price may be
    planned, latest first, so missing prices never leave the car empty
    (plan attribute `unpriced`). Within 10 minutes of a start and without
    any price the plan waits (`startup_grace`, `ev_charge.STARTUP_GRACE_S`).
  - **Solar charging waits for the charger** (v2.40.0): for 60 s after the
    charger's status turns to or from charging, and after each change solar
    charging makes itself, no change is made (`SolarCharge.settle`,
    pending `settle`; the surplus timers keep running). Charging that stops
    (whoever stopped it) blocks a solar start for 120 s, a plug-in for 30 s
    (`SolarCharge.block_start`). SuspendedEVSE holds solar charging as it
    is (pending `charger_paused`). Page texts EN / SV.
- Tests: NEW `tests/test_v0470_evsc_parity.py`; the unknown-price case in
  `test_ev_charge.py` and the solar stop in `test_ev_integration.py`
  follow the new rules.

## v0.46.0
- **Energy statistics** (the maintainer's request, the look of the
  Sigenergy app's energy flow chart): a new Overview card under Bought and
  sold with a Sankey chart of the day: where the energy came from on the
  left (Solar, Battery, Grid) and where it went on the right (Battery,
  Load, Grid), each box with its kWh and, when tall enough, its share, and
  curved see-through flows coloured from source to target. The header
  says "Estimated split · 5-minute data" (hourly data / both when a day
  has hours split per hour). Tapping a box highlights it (white border),
  dims everything else, shows each of its flows' share of it, shows on the
  other boxes how much came from / went to it and adds a total below;
  tapping it again goes back. A past day (the day arrows) shows that day.
  Only boxes with energy are drawn, so a house without solar or a battery
  gets only what it has; nothing without a grid meter. EN / SV.
- The split (pure `energy_flow.py`): every 5 minutes the solar, battery
  charge / discharge, bought and sold energy is split: the house takes
  solar first, then the battery, then the grid; the battery charges from
  what solar has left, then from the grid; sold energy is solar's leftover
  first, then the battery's. `HourMeter` keeps the 5-minute split, each day
  log hour has `flow_<source>_<target>`; hours from before v0.46.0 and
  hours from Home Assistant's statistics are split on their hourly
  amounts. `sensor.powerpilot_house` has `flows_today`, the day view
  `flows` (`flows` in kWh per path, `data` `5min` / `hour` / `mixed`).

## v0.45.0
- **Explanations behind an (i)** (the maintainer's request): every card's
  explanatory texts, setting help texts and chart legends (and the
  price chart's "tap a bar" hint) are hidden until the round (i) next to
  the card's title is tapped; tapping it again hides them. Warnings,
  errors, missing-entity hints and live states stay visible. Which cards
  are open is remembered per browser (`localStorage`
  `powerpilot-explain`, per tab and card title). In the panel an
  explanation is any element with the class `xp`; `_mountExplain` adds the
  button to each card that has one.
- **Plan against outcome** rebuilt: wide bars with the amount on each,
  days as "Fri 27" / "Fre 27", a zero line with days that cost more than
  they saved drawn below it (striped), and three tiles: the plan's and the
  outcome's totals as "Saved 3.94 kr" / "Cost 2.07 kr" (red) instead of a
  bare signed amount, and "Outcome against plan" (share of the plan when
  the plan expected a saving, else better / worse by an amount). "kr" in
  Swedish for SEK. More than 7 days: one decimal and only the outcome bars
  labelled. EN / SV.

## v0.44.0
- **Main mode PowerPilot AI / Manual** (the maintainer's decision): new
  `select.powerpilot_main_mode` (`ai` default / `manual`), picked at the
  top of the Overview (the maintainer's exception to "no controls on the
  Overview"). PowerPilot AI plans the house as before. Manual: the user
  steers; the battery gets no plan (reason `manual`), the Overview shows
  "Manual controls" (each EV charger's Stop / Boost / Force) above the
  automation switches, devices keep their own mode and the strategy is
  kept for when AI is picked again. Pure `no_plan_reason` in `planner.py`.
- **Inverter's own AI** ("Växelriktarens AI"), a fourth strategy
  (`inverter`): the manufacturer's AI (for example Sigenergy's) runs the
  battery. The battery is then always in Shadow (the maintainer's
  decision; Read / Shadow is not offered, pure `battery_mode`): PowerPilot
  plans it as Self-use First (never sells) to compare with what the
  inverter's AI really does, and plans EV charging and heat pumps as
  before. The battery's tab shows "PowerPilot against the inverter's AI"
  in the place of the mode (today's hours that followed the plan; the
  price chart's plan bars, outcome strip and red edges as before).
- The strategy moved to the Settings tab as the card "PowerPilot AI" with
  the reserve for own use and the wear cost (system-wide, since the
  inverter usually runs both the solar panels and the battery), hidden in
  Manual. The battery's tab names the strategy with "Change under
  Settings" (Manual: "no battery plan"). The plan sensor has `main_mode`.
  EN / SV.

## v0.43.0
- **Battery strategy** (the maintainer's request): new
  `select.powerpilot_battery_strategy` on the home battery's tab with
  **Self-use First** (default, the plan as before: the battery only covers
  the house and never sells), **Balanced Energy** (the house first, but the
  battery may also sell to the grid when the sell price less wear beats
  keeping the energy, never below the new
  `number.powerpilot_battery_reserve_level`, 50 %) and **Profit Max** (the
  plan goes for the most money: charge on cheap hours, discharge to the
  house and the grid on the most profitable hours, down to the lowest
  level). New `number.powerpilot_battery_wear_cost` (0.10 per kWh the
  battery sells). Pure in `planner.py` (`BatterySpec.strategy`,
  `reserve_soc`, `wear_cost`): with a selling strategy the planner has a
  second cost row where battery energy beyond the house's need is exported
  at the sell price less wear, used for moves that end at or above the
  level it may sell to. The battery still never offers Control: the
  strategy only changes the plan, the chart and the notices.
- New plan action `sell` ("Sell to the grid" / "Sälj till nätet", reason
  `sell_hour`), its own colour in the price chart and legend (only when
  the strategy sells or an hour sells), followed by discharging. Battery
  plan hours have `export_kwh` and `battery_export_kwh` (the readout says
  "Battery sells 2.0 kWh"); the plan sensor has `strategy`, `reserve_soc`,
  `wear_cost`. The Overview's battery row names the strategy. EN / SV.
- **Notification switches only turn off the phones** (the maintainer's
  request): every notice is now kept in Recent notifications and the
  logbook also when its kind is off; it is marked "Not sent to the phones:
  turned off for this kind" (`phone_off`). The switches are named "Phone
  notification: …" / "Mobilnotis: …" (entity ids unchanged) and the card
  "Phone notifications" / "Mobilnotiser". EN / SV.

## v0.42.0
- **Heat pump Eco is corrected whoever set it** (the maintainer's
  decision). In Control, Eco on outside the Eco hours is turned off also
  when PowerPilot did not set it (by hand, an automation or the heat pump
  itself), back to the normal option, with the same confirmation and
  retries (then "still in Eco", once until it leaves Eco). Eco already on
  when an Eco hour starts counts as PowerPilot's and is taken away when
  the hour ends. Eco turned off by hand during an Eco hour is still left
  alone until the period ends; Read and Shadow never send anything. The
  on / off control is unchanged (`corrects_foreign`). The heat pump's tab
  says "PowerPilot is taking it out of Eco" (Shadow: "would take it out
  of Eco in Control").
- At most Eco hours per day now goes up to 24 (was 12).
- Every "Eco" on the PowerPilot page is green (`_eco`): the Eco lines and
  hours, the legends, settings, notes, chips, device states and rows, the
  badge and the notification names.

## v0.41.1
- FIX: heat pump Eco could stay on after the Eco hours. PowerPilot let go
  of an Eco it had set as soon as it *sent* the command to take it out of
  Eco, without checking that the entity followed, and stored that over a
  restart. A Home Assistant restart (or a command that did not arrive)
  right at the end of an Eco period left the heat pump in Eco while
  PowerPilot showed Eco off. An Eco period that ended before a sent Eco
  showed up, or a restart before it showed up, lost it the same way.
- Now PowerPilot keeps its claim on an Eco it sent until the entity is
  seen out of Eco again, also over a restart. Taking it out of Eco is
  checked like setting it: not followed within 2 minutes, sent again (3
  more times), then the notification "<heat pump>: still in Eco"
  (`switch.powerpilot_notify_heat_pump_eco`). A late Eco after the period
  is still given back. After a restart the entity's real state decides:
  Eco outside the Eco hours is given back, a missing Eco inside them is
  sent again. Only a clear change by hand (Eco turned off after it was
  seen, or Eco PowerPilot never sent) is left alone. The same holds for
  the on / off control (turned on again and checked, "could not be turned
  on"). Heat pump Control waits 30 seconds after start so synced entities
  and PowerPilot's settings are back first; an entity that is unavailable
  decides nothing.
- The heat pump's tab says "In Eco outside the Eco hours" with
  "PowerPilot is taking it out of Eco" or "not set by PowerPilot, so it is
  left alone". New schedule attributes `eco_actual`, `eco_outside_hours`;
  `eco_control` can be `releasing`. EN / SV.

## v0.41.0
- **Heat pump Eco on the day's most expensive hours.** Eco is for saving
  electricity on expensive hours, not only for the home battery: with at
  most N Eco hours per day, the N most expensive hours of each calendar
  day get Eco, with or without a home battery and whatever the battery
  plan covers (v0.35.0-v0.40.0: only expensive hours the battery could not
  cover). The day's hours are picked among all its known hours, the past
  ones included, so the picks stay put as the day goes on. Control,
  Shadow, the confirmation and retries, hand changes and the battery
  plan's Eco cuts are unchanged. Pure `plan_eco` in `heat_pump_eco.py`
  (reasons `dearest`, `not_now`, `none_left`, `no_prices`, `off`,
  `read_mode`); the schedule sensor's `eco_uncovered` is gone.
- Texts: the switch is now "Eco on expensive hours" / "Eco vid dyra
  timmar" (entity id unchanged), and so are the chart legends (were "Eco
  (the battery cannot cover)" / "Eco (batteriet räcker inte)"). EN / SV.
- **No run hours with Eco only.** With the control type Eco only (the
  default) the heat pump runs every hour, so its tab hides the schedule
  (Auto / Manual, run hours, the week, the outdoor limit) and says why;
  its chart shows only the prices and the Eco hours, the stats the Eco
  hours ahead and the most per day, and the Overview's device row the Eco
  hours with a green strip. New schedule attribute `schedule_used`.
- Configure → Prices: the grid fee says it applies to every hour you buy;
  the low-load grid fee is marked "time tariff only" and says to leave it
  empty for most contracts. EN / SV.

## v0.40.0
- **Real buy and sell prices, without helpers.** The price sensor still
  gives the spot price; what a kWh really costs and earns is set under the
  new **Configure → Prices** (two pages):
  - Buying: spot × (1 + VAT) + supplier markup + grid fee + energy tax.
    The amounts are entered with VAT, as on the bills; an optional
    low-load grid fee for a time tariff.
  - Selling: spot (without VAT) + the grid company's grid benefit
    (nätnytta), high load or low load, + an optional other addition per
    sold kWh.
  - High load: months, weekdays, from / until (hourly, past midnight
    when the end is before the start) and public holidays as low load
    (Swedish holidays and Midsummer, Christmas and New Year's Eve). The
    defaults are Ellevio's: weekdays 06–22, November to March. A new setup
    starts from the maintainer's Tibber + Ellevio numbers (VAT 25 %, markup
    0.125, grid fee 0.26, energy tax 0.45, grid benefit 0.063 / 0.051).
  Pure `PriceSettings` / `PeakWindow` / `price_settings` in `price.py`.
- The setup's and All settings' price step only picks the sensor. A setup
  from before v0.40.0 keeps exactly its price ((spot + addition) × (1 +
  VAT), sold at the spot price) until Prices is saved; the form then starts
  from the old addition as the markup with VAT (same buy price).
- **The sell price is used wherever power is sold**: Sold and the day
  history (also past days from the statistics: the spot price is worked
  back from the buy price), the solar and battery worth, solar surplus
  hours for heat pumps on Auto and EV chargers, and the battery plan:
  exported solar earns the sell price (`PlanHour.sell_price`), so storing
  solar costs what it would have sold for, and the plan's saving and the
  measured saving count lost or won sales (`actual_saving` /
  `planned_saving` take the sell price). Planning against the buy price
  is unchanged.
- New `sensor.powerpilot_sell_price` (Säljpris) with `spot`,
  `grid_benefit`, `sell_addition`, `high_load`. `sensor.powerpilot_price`
  (the buy price) has new attributes `spot`, `sell`, `parts` and `sell` per
  hour; battery plan hours have `sell`; day log hours have `sell`.
- PowerPilot page: tapping an hour in the price chart also shows the sell
  price ("Sell 1.06 kr/kWh" / "Sälj"). The Bought and sold, solar and
  battery notes say buy price and sell price. EN / SV.

## v0.39.0
- **Past battery hours are judged against the plan from when the hour
  began.** The plan is made again during an hour (every 5 minutes, on new
  prices, after the battery did something off plan), and a past hour used
  to show and judge the last plan made in it. A battery discharged off
  plan earlier in the day made the plan think the battery would be empty
  sooner; when it still lasted and covered the house, the hour got a red
  edge for a plan made after the fact. The first decision made for each
  hour is now kept (pure `hour_start_plan` in `planner.py`, kept over a
  restart as the battery plan's `hour_plan` attribute) and the past bar
  and the red edge follow it. Planning itself is unchanged (the hour now
  is still planned again during the hour).
- **A battery that lasted longer is not a miss.** An hour the plan rested
  only because it expected the battery to be empty (`battery_low`) and the
  battery still covered the house counts as followed; the readout says
  "The battery lasted longer than the plan expected" (pure
  `lasted_longer`). A rest to save the battery for dearer hours is still a
  miss when the battery discharges.
- Battery plan history: each hour has `planned_reason` and `planned_last`
  (the last decision made in the hour) and `lasted_longer`; the day log
  keeps `planned_reason`. The legend says "Bar: the plan when the hour
  began".
- **Two kinds of heat pump Control** (the maintainer's decision): new
  `select.powerpilot_<slug>_control_type` "Control" with **Eco only**
  (default), **On / off only** and **Both**. Eco works as before. On / off
  turns the heat pump off outside its run hours (the schedule: the day's
  cheapest hours on Auto, the week on Manual) and on again when a run hour
  comes, through the new optional device field **On / off control**
  (`heat_pump_power_control`: a switch / input_boolean, or a climate
  entity whose HVAC mode goes to off and back). Like Eco it counts only
  once the entity shows off, retries every 2 minutes (3 more times, then
  the new notification "Heat pump could not be turned off",
  `switch.powerpilot_notify_heat_pump_power`), turns on only a heat pump
  it turned off itself (to its earlier HVAC mode, kept over a restart),
  leaves one turned on by hand alone until the next run hour, waits 10
  minutes between off periods and turns it on at once when Control is
  left. Never off while the hour now has no price. With On / off only
  there are no Eco hours. Pure `heat_pump_power.py`.
- Schedule sensor: new attributes `control_type`, `power_entity`,
  `power_want_off`, `power_set_by_powerpilot`, `power_control`. The heat
  pump's tab has the control type under the mode (with which entity it
  switches, or a hint to pick one), "Off outside the run hours" with what
  Control did, and the Eco settings only when Eco is used. The badge says
  "Controls the heat pump". EN / SV.
- Heat pump texts follow the mode: in Control the schedule says "Will run
  now" / "Ska gå nu" and "Will run" / "Ska gå", and Eco "sets Eco" /
  "sätter Eco" (or that no Eco entity is picked); "Would run" / "Skulle
  gå" and "would set Eco" / "skulle sätta Eco" only in Shadow. The Auto
  note says the heat pump "is planned to run". EN / SV.

## v0.38.0
- **Running in Eco is normal.** Eco is a saving mode, not off: the heat
  pump runs in shorter intervals and lowers its setpoint. While Eco is on
  the heat pump's tab no longer says "Would not run now" next to a heat
  pump that runs; it says "Eco now" and, while it runs, "runs in shorter
  intervals, as it should in Eco".
- **Eco in the battery plan.** The battery plan counts on a little less
  house use during each Eco hour and clearly less in the hour after an Eco
  period (the house sits at the lowered setpoint, the main saving). New
  numbers `number.powerpilot_<slug>_eco_during_kwh` (0.2 kWh per hour) and
  `number.powerpilot_<slug>_eco_after_kwh` (0.5 kWh), on the heat pump's
  tab with a home battery. Counted only in Control with an Eco control
  entity, and not for the hour now when Eco was not followed or was turned
  off by hand; never below zero. Whether an hour is covered is still
  judged on the house use before Eco, so Eco's saving does not undo its
  own hours (pure `eco_load_cut` / `add_cuts` in `heat_pump_eco.py`).
- New attributes: each battery plan hour `eco_cut_kwh` (the price chart's
  Details readout says "House 2.6 kWh (Eco −0.5)"); the schedule sensor
  `eco_during_kwh`, `eco_after_kwh`, `eco_in_battery_plan`. EN / SV.

## v0.37.0
- **Heat pump Eco is checked.** In Control, Eco now counts as set only
  once the Eco control entity shows Eco. A command the entity does not
  follow within 2 minutes (a failed service call, or an integration that
  did not change) is sent again, at most 3 more times; then PowerPilot
  gives up for that Eco period and sends a new notification "Heat pump
  Eco could not be set" (`switch.powerpilot_notify_heat_pump_eco`, on).
  Only Eco turned off after the entity showed it counts as a change by
  hand, which is left alone until the Eco period ends (v0.35.0 could not
  tell a hand change from a command that never arrived). New schedule
  attribute `eco_control` (`owned` / `pending` / `by_hand` / `failed` /
  `idle`); the heat pump's tab says "sent, waiting for the heat pump",
  "the heat pump did not go to Eco" or "turned off by hand, left alone".
- Heat pump status: Eco while the heat pump stands still (for example
  because it has reached its temperature) is the new state `eco_off`,
  shown as "Eco · Off" / "Eco · Av" (was "Off"); Eco while running is
  "Eco · Running" / "Eco · Går".
- The EV charger needed no change: in Control every round reads the
  charger's switch, current and session and sends again whatever differs,
  so a charger turned on by hand while PowerPilot wants it off is turned
  off again at once.

## v0.36.0
- **Energy left in the home battery in kWh.** The level in percent times
  the battery size set in PowerPilot gives the energy in the battery (pure
  `battery_energy.py`: `stored_kwh`, `usable_kwh` above the plan's lowest
  level, `with_energy` for plan hours). Nothing without a battery size.
- PowerPilot page, kept to a few places: the home battery's level ring
  says "6.5 / 10 kWh" under the percentage and its tiles have "Usable
  above lowest level"; tapping an hour in the price chart with Details on
  says "Battery after the hour: 65 % (6.5 kWh)" (also measured past
  hours). The house view and the readout without Details are unchanged.
  EN / SV.
- New attributes: `sensor.powerpilot_house` `battery_energy_kwh`; the
  battery's status sensor `capacity_kwh`, `stored_kwh`, `usable_kwh`;
  each hour of the battery plan's `hours` and `history` has `soc_kwh`.

## v0.35.0
- **Heat pump Eco when the home battery runs short.** When the home
  battery does not have the energy for every expensive hour (it ran short,
  or the plan saves it for dearer hours), the heat pump goes to Eco on the
  expensive hours the battery leaves to the grid, so less is bought at the
  highest prices. Expensive = the dearest third of the known hours;
  covered = the battery plan gives at least 80 % of what the house needs
  from it (new `covered` on each battery plan hour). Without a home
  battery every expensive hour counts; a home battery in Read (no plan)
  gives no Eco hours. At most `number.powerpilot_<slug>_eco_max_hours`
  (3) per day, the dearest first; `switch.powerpilot_<slug>_eco_expensive`
  (on) turns it off (pure `heat_pump_eco.py`).
- **Control for heat pumps** (the maintainer's decision): the heat pump's
  mode is Read (default) / Shadow / Control. Control only switches the new
  optional device field **Eco control** (a switch / input_boolean turned
  on, a select / input_select set to its option containing "eco", or a
  climate entity's Eco preset) from the heat pump's own integration, and
  sets it back to what it was afterwards (kept over a restart). It only
  gives back an Eco it set itself, leaves a change made by hand alone and
  sends at most one command per 10 minutes (leaving Control gives back at
  once). The schedule (run hours) is still only shown. Without an Eco mode
  entity the Eco control entity gives the heat pump's Eco status.
- Schedule sensor: new attributes `eco_expensive`, `eco_max_hours`,
  `eco_now`, `eco_reason`, `eco_hours`, `eco_uncovered`, `eco_entity`,
  `eco_set_by_powerpilot`; each hour has `eco`. The schedule is now also
  made in Control.
- PowerPilot page: the heat pump's tab has Control in its mode, the Eco
  settings (with which entity it switches, or a hint to pick one), "Eco
  now" or the Eco hours under the schedule, and green marks under the Eco
  hours in its price chart. The Overview's price chart marks the heat
  pumps' Eco hours (legend "Heat pump Eco") and the device rows say "Eco
  17–19". The badge says "Controls heat pump Eco" / "Controls devices".
  EN / SV.

## v0.34.0
- **No hourly prices: the page says why and how to fix it.** When the
  price sensor exists but has no price list PowerPilot can read (no
  `today` / `tomorrow` or `raw_today` / `raw_tomorrow` attributes, and no
  prices from the Nord Pool service on this Home Assistant; price source
  `unsupported`), the price card shows an orange warning "No hourly prices
  from <sensor>" instead of "Waiting for prices…". It explains the usual
  cause (the core Nord Pool sensor synced from another Home Assistant with
  Remote Home Assistant: the state comes along, the prices only exist
  through the service where the integration is installed) and the fix
  (install Nord Pool on this Home Assistant, or pick a sensor with today /
  tomorrow attributes, such as Nord Pool from HACS).
- Text review, English and Swedish (page, setup, entity names and states,
  notifications). Clearer word order and full sentences; "cannot";
  Swedish uses "i dag" / "i morgon" / "i går", "klartid", "hemmabatteri"
  (was also "husbatteri"), "elbilsladdare", "brytare" for switch and the
  mode names Läsa / Skugga / Styra everywhere. The setup's first step no
  longer says PowerPilot never sends a command (an EV charger in Control
  is controlled). State texts: the heat pump schedule's `run` is
  "Running" / "Går"; the charge plan's `charge` / `solar` / `idle` are
  "Charging" / "Charging on solar" / "Not charging". The price step
  explains which sensors work (core Nord Pool on this instance, sensors
  with price lists) and that 15-minute prices are averaged per hour.
  Keys and meaning are unchanged.
- README: the grid's energy meters (0.33), the price sensor requirements
  (Nord Pool from HACS, core Nord Pool on the same instance, synced
  sensors, 15-minute prices) and the recent versions in the status table.

## v0.33.0
- **Bought and sold from the grid's energy meters.** New optional fields
  in the grid step: the grid's import and export energy meters (kWh,
  always increasing, the same meters the Energy dashboard uses; picked from
  the Energy dashboard as a suggestion when the setup has never had them).
  When set, "Bought / Sold today" and every hour in the day history are
  counted from the meters' increases at the hour's total price (sold at
  the spot price): exact, and the last reading is kept over a restart, so
  energy bought while Home Assistant was down is still counted (same day).
  Past days read the meters' hourly sums from the long-term statistics.
  Without meters the grid power is integrated as before; one meter works
  too (the other direction from the power). `grid_today` has a new
  `source` (`meter` / `mixed` / `power`), said under Bought and sold. A
  setup with only the meters (no grid power sensor) shows Bought and sold
  too (pure `grid_energy.py`).
- Charge plan chart: shows the same window as the heat pump schedule, at
  least 24 hours from now, with hours whose price is not published yet as
  the hatched "Price not known yet" bars (was cut at the last known price).
  Those hours are never planned or cheapest (`ev_charge.SHOWN_HOURS_MIN`).
- Swedish: the last English word on the page (the charger's "switch" in the
  control text) is now "brytare"; every text in the page, the setup, the
  entity names and states and the notifications has its Swedish version.

## v0.32.0
- FIX: the battery level line in the price chart jumped up at the hour
  now as if the battery had charged, while the plan rested. The planner
  works on a grid of levels and never below the lowest level, so a battery
  at 4 % with a lowest level of 10 % was drawn resting at 10 %. The plan's
  hours now carry the real level while the plan rests from now on, and the
  first hour that changes the level starts from it (pure `shown_levels` in
  `planner.py`, used for `soc` / `soc_start` in the battery plan's
  `hours`).
- Price charts (the Overview, a past day, the charge plan and the heat
  pump schedule): an hour whose price is not published yet is a faint
  hatched placeholder over the whole height instead of a tiny bar that
  looked like very cheap power; the legend says "Price not known yet" /
  "Pris inte känt än" and so do the readout and the tooltip.
- Charger hero: the inner home battery ring (an EV Smart Charger leftover)
  shows only when the home battery is set to cover the car
  (`switch.powerpilot_battery_covers_ev`); otherwise the ring is the car's.
- Charge plan chart: every hour with a known price is shown, also after
  the ready time (was cut at it); the ready time is a green line with its
  label ("Ready Sat 07:00" / "Klar lör 07:00"). Charge plan `hours` run past
  the deadline (pure `shown_hours` in `ev_charge.py`), each with
  `after_deadline`; those hours are never planned or cheapest.

## v0.31.0
- The charger's charge plan shows a **price chart** like the Overview's
  instead of the bare hour strip (`_evChart`): bar height is the hour's
  price with the price scale, planned charging filled purple (yellow on
  solar), the cheapest hours only outlined so they no longer look like
  planned charging, the sunny-day reserve striped, the hour now framed and
  the chart ending at the ready time (said in the legend). Tap a bar (or
  hover with a mouse) to read the price, the time, planned charging or
  cheapest hour and the car's kWh. No Details here.
- A heat pump's schedule gets the same price chart (`_hpChart`): run
  hours filled purple (yellow on solar), hours held back by the outdoor
  limit outlined in yellow. Both use `_planChart`, the Overview chart's
  design for any device that runs by price.
- Hovering with a mouse over a bar also reads it in the Overview's price
  chart.

## v0.30.0
- **The charge plan is made before the car is plugged in.** The chosen
  car's level, target and ready time are known from its sensors, so
  `plan_ev` now works out the energy needed and the planned hours also
  without the plug. Only charging itself waits for it (reason `no_car`,
  nothing is wanted). The charger's plan says "Charges from <time> once
  the car is plugged in", the battery plan counts the planned charging
  ahead and the plug-in notice (which needs the energy needed) now works.
- Overview price chart: the EV charging mark under the bars comes from the
  chargers' own charge plans (new charge plan attribute
  `planned_kwh_by_hour`), so it shows also without a home battery and
  before the car is plugged in; tapping an hour shows the car's kWh also
  without Details. A charger in Read is not marked.
- Price chart (past hours): the bar shows what the plan wanted and the
  thin strip under it what the battery really did; an hour where the
  battery did not follow the plan gets a red edge and the readout says
  "Followed the plan" / "Did not follow the plan" (v0.20.0-v0.29.0
  coloured past bars by the outcome, so the plan could not be seen). Pure
  `followed_plan` / `with_followed` in `planner.py`, served as `followed`
  in the battery plan history and the day view; below 100 W the battery
  counts as resting, like the battery notifications.

## v0.29.0
- **Per-phase values from a sensor's attributes** (`phases.py`, like EV
  Smart Charger's charger current): a sensor whose L1 / L2 / L3
  attributes hold each phase (OCPP's Power Active Import and Current
  Import) is read per phase without separate L2 / L3 sensors:
  - the charger's power sensor gives its power and current per phase
    (power / 230 V), used by load balancing and shown; new charge plan
    attribute `charger_phase_w`;
  - the charger's current sensor gives its current per phase (EV Smart
    Charger), ahead of the power per phase; one current sensor without
    attributes still counts for every phase;
  - one main fuse phase current sensor with the attributes gives all three
    phases;
  - the home battery's power sensor with the attributes gives its power
    per phase for self-balancing (`battery_balance_source` `attributes`).
  When the state is about zero the phases read zero (chargers leave the
  attributes at their last value). Phases about a thousand times the state
  are taken as W beside a state in kW.
- Configure: a field that is the total or L1 is followed directly by its
  L2 and L3 (marked optional): the charger's charging power and measured
  current, the home battery's power, the main fuse's currents. The home
  battery's power is now "Battery power (total, or L1)" with L2 and L3
  beside it (summed, and used per phase when it balances against the
  fuse); the "Battery grid power L1-L3" fields are gone. A setup with the
  three separate phase sensors of v0.18.0-v0.28.0 keeps working and shows
  its old L1 field until it is cleared.
- Bought and sold: the live tiles say "Buying now" / "Selling now" ("Köper
  nu" / "Säljer nu").
- The charger's weekly planner takes EV Smart Charger's layout: the days as
  columns (M-S) with the rows EV target, Car ready and Ready by (- / + by
  15 minutes), an "All days" toggle for car ready, today in blue and the
  explanation below; one card per day on a phone.

## v0.28.0
- **Charger priority when the current runs short.** When the room under
  the main fuse does not cover everything, PowerPilot lowers in this
  order: the house is never lowered, the home battery first lets go of its
  grid charging (as before, credited with its 15 s grace), heat pumps keep
  their power (not controlled) and the EV charger with the lowest priority
  is lowered first, down to its lowest current, then paused; then the
  next one. The hard limit (fuse + 10 A) still stops every charger at once.
- The priority belongs to the car: new
  `select.powerpilot_<car>_priority` (High / Normal / Auto, default Auto)
  on the car's tab. Auto puts the car with the least time left to its
  ready time first (ahead of Normal cars); an Auto car without a ready time
  or that needs nothing ranks as Normal. Boost and Force count as High. The
  guest ranks as Auto. Ties keep the device list order
  (`charger_priority.py`).
- A charger whose automation is off (Read, the switch on the Overview)
  takes no part in load balancing: its current counts as house load and it
  gets no share of the room.
- PowerPilot page: the main fuse card says "Room for automation" and lists
  the chargers in priority order (from two chargers); a charger's plan
  shows its place ("2 of 2 · ready in 5 h") and says when it was lowered
  for a car with higher priority. The car's tab has the priority.
- Charge plan sensor: new attributes `priority`, `priority_rank`,
  `priority_why`, `priority_hours_left`, `fuse_offered_a`,
  `fuse_gave_way`, `fuse_excluded`. `sensor.powerpilot_main_fuse`: new
  attribute `priority_order`. A car's status sensor: `priority`.
- **Swedish everywhere**: entity names follow Home Assistant's language
  (English / Swedish, picked at setup, entity ids unchanged;
  `entity_names.py`), and the states of the selects (mode, schedule mode,
  profile, priority, house picture) and of the status, schedule, charge
  plan and battery plan sensors are translated (`entity` in the
  translation files). Setup, the page and the notifications were already
  in both languages.

## v0.27.0
- **Recent notifications** on the Settings tab: the latest 30
  notifications of the kinds that are on, newest first, with time, title
  and the whole text, so a missed one can be read again. Kept over a
  restart (in the history store). Notices are kept also when no phone is
  picked (marked "not sent"). Each one is also written to Home Assistant's
  logbook. New websocket command `powerpilot/notices`.
- Required fields in Configure are marked: the heat pump's running entity
  is a required field (Home Assistant shows an asterisk and refuses the
  form without it). Where one of two fields is needed (power or energy
  meter for EV chargers, solar and other devices; power or level for the
  home battery) both labels end in " *" and the descriptions say which
  other field will do. The price sensor stays optional but now says that
  the price chart and every plan need it.
- Home battery balancing against the main fuse works with **one power
  sensor**: without the three phase sensors the battery's own power
  sensor is split over three phases, and only what comes from the grid is
  credited (the battery's charging, at most the grid import). The phase
  sensors still win when all three are set. `sensor.powerpilot_main_fuse`
  has a new attribute `battery_balance_source` (`phases` / `total`).

## v0.26.0
- Notifications for the home battery, to check by hand that it does what
  the plan wants while it is in Shadow (and run by hand):
  - **Battery plan changes** (`switch.powerpilot_notify_battery_plan`, on):
    the plan's decision for now changed (charge from the grid / charge
    from solar / cover the house / rest). Says why (cheap hour, expensive
    hour, …) and the price, what the battery does now (charging /
    discharging / idle, kW, level) and whether that matches, and when the
    plan changes next. Held 2 min, at most every 10 min; a change held
    back by the gap is sent when it is over if it still holds. Only while
    the battery is in Shadow.
  - **Battery not following the plan**
    (`switch.powerpilot_notify_battery_mismatch`, on): the battery has not
    done what the plan wants for 10 min, once per plan decision. Charge
    wants charging, cover the house wants discharging, rest wants idle;
    charge from solar is also met by idle (less sun than forecast). Below
    100 W the battery counts as idle.
  - **Battery starts charging / discharging / rests**
    (`switch.powerpilot_notify_battery_state`, **off** by default since a
    battery on self-consumption flips often): held 2 min, at most every 10
    min. Works in Read too.
- Nothing for the state found at start; EN / SV texts. The battery stays
  read only.

## v0.25.0
- The PowerPilot page takes EV Smart Charger's design ("Liquid Aurora",
  replacing the plain Home Assistant cards): an aurora background with two
  slow glow blobs and a grain, glass cards with uppercase titles, pill tabs
  with a green dot on the open one, metric tiles with a coloured corner,
  iOS toggles (green; red for Stop / Force, orange for Boost), − value +
  steppers, blue chips for a choice, every setting in its own control
  card and the weekly planner as one row per day with today in blue. The
  system font, light and dark follow Home Assistant's theme.
- The tabs of an EV charger, a car and the home battery open with EV Smart
  Charger's hero: a ring with the level (charger: the car's level with a
  mark at the target, the home battery as an inner violet ring; car: its
  level with a mark at its charge limit; battery: its level), the status
  line and the tiles beside it. A banner on top while something happens:
  car charging (green, flowing), charge plan running (indigo), Boost
  (orange), Stop / Force / paused by the main fuse (red).
- Everything else works as before: the house pictures (also the painted
  villa), the flows, the price chart with its strip, history per day, the
  automation switches and the tabs. Home Assistant's colours inside the
  page follow the design, so the house picture and the charts take it over.

## v0.24.0
- History per day: the price chart and **Bought and sold** on the Overview
  have arrows to step back day by day (up to 365 days) and forward to
  today; tap the date to go back to today. A past day shows each hour's
  price (bars coloured by what the battery did, the outcome strip under
  them), the day's lowest / average / highest price, house use and solar,
  and bought and sold (kWh and money), the net cost, the average price paid
  and what the battery saved. Today stays the live view.
- PowerPilot keeps a day log (`day_history.py`, HA storage
  `powerpilot.<entry>.days`, 365 days): every finished hour with its
  price, bought and sold, solar, house use, the battery and what the plan
  planned and the battery did.
- Days before the day log (and hours it missed) come from Home Assistant's
  long-term statistics: the hourly means of `sensor.powerpilot_price`,
  `sensor.powerpilot_house` and the mapped grid, solar and battery meters.
  Bought and sold are estimated from them; the card says which source a
  day comes from. Works with only a price sensor (the price chart then).
- New websocket command `powerpilot/day` (`date`: YYYY-MM-DD) for the page.
  The manifest adds `websocket_api` (dependency) and `recorder` (after
  dependency).

## v0.23.0
- House picture: the **Villa** is painted instead of drawn. Soft light and
  shading, a light brick wall with texture, snow lying on the roof and
  curling over the eaves, warm lit windows and downlights under the eaves,
  a snowy forest and falling snow behind the house, snowbanks with blue
  shadows and a slightly hand-painted edge and grain. Light theme shows a
  winter day, dark theme the blue hour; without snow (April to October)
  the roof has dark tiles, the ground is a lawn and the trees are green.
  The flows, the positions and what is drawn (only what exists) are as
  before.
- The painting is one SVG image, built again only when what it shows
  changes (theme, snow, lit windows, which devices exist, sun); its
  filters run once, not on every frame of the flow dots. The fan, the
  string lights, the battery level and the charger light are drawn live on
  top. Labels in the house view have a halo so they stay readable on the
  picture.

## v0.22.0
- History is kept over a restart (Home Assistant storage,
  `powerpilot.<entry>.history`, written at most once a minute and when Home
  Assistant stops): the house use per clock hour learnt without a battery
  planner (also the hour in progress), today's counters (solar and battery
  used at home, bought and sold; same day only), each heat pump's power
  when it runs and each charger's target reached (`history.py`).
- Notifications to the Home Assistant mobile app: pick the phones under
  **Configure → Notifications**; each kind has
  `switch.powerpilot_notify_<event>` (on by default) on the Settings tab:
  charging started / stopped (held 60 s, at most every 10 min per
  charger), car ready, target at risk (≥ 1 kWh short, once per ready time),
  plug in the car (from 20:00, chargers with a status sensor), main fuse
  stopped the chargers (hard limit) and tomorrow's prices missing (from
  15:00). Nothing for the state found at start; EN / SV texts
  (`notices.py`).

## v0.21.0
- House picture: a new style **Villa** for the house on the Overview, drawn
  after the maintainer's own house: a low, wide house with a hipped roof,
  a light brick upper floor with dark shutters, a basement floor with small
  windows, three chimneys, an entrance with a lamp and an outdoor stair
  with blinking string lights. The grid is the electrical cabinet in front
  (with a white fence), the heat pump stands at the basement wall, the
  battery hangs by the entrance and the charger and car stand beside the
  stair. Snow on the roof and the ground from November to March.
- New `select.powerpilot_house_style` (Gabled house / Villa, kept over
  restarts), chosen on the Settings tab. The gabled house stays the
  default.

## v0.20.0
- The house view on the Overview is a drawn house: the grid pylon, solar
  panels on the roof (and the sun while they produce), the home battery on
  the wall with its level, the heat pump's outdoor unit (its fan turns
  while it runs) and the car at its charger. Dots run along each flow in
  its direction, faster with more power, and keep their pace over updates;
  the windows light up while the house uses power. Only what exists is
  drawn; other devices are listed as chips under the house (tap to open).
- Bought and sold: one card on the Overview with bought and sold now and
  today (kWh and money, bought at the total price, sold at the spot price)
  for the whole house. "Sold now" / "Sold today" left the solar and battery
  tabs, since the meter can not tell which source sells; "used at home"
  stays there. `sensor.powerpilot_house`: new attribute `grid_today`
  (`import_kwh`, `import_cost`, `export_kwh`, `export_value`).
- Automation card: every heat pump, the home battery and every EV charger
  has an on / off switch (off = Read, on = the mode it had before: Shadow
  by default, Control for a charger that was in Control). Only
  PowerPilot's own mode selects are changed.
- Price chart: a past bar has the colour of what the battery did (the
  outcome, like the strip under it), not of what was planned, and the
  legend explains the strip in Details.

## v0.19.1
- FIX: the battery level line in the price chart looked about half an hour
  early. Each hour's level at the end of the hour was drawn at the middle of
  its bar, and the first hour had no starting point. The line now runs from
  each hour's start level (new `soc_start` in the battery plan's `hours`) at
  the bar's left edge to its end level at the right edge.
- FIX: a dropdown on the PowerPilot page could close by itself before a
  choice was made: a state change re-rendered the page and replaced the
  open select. Renders now wait while a select has focus (at most 30 s) and
  catch up when it loses focus or changes.
- Planner test: the battery is saved for a dearer evening when the morning
  is cheaper.

## v0.19.0
- PowerPilot has an icon: the energy hub (sun, battery, car and heat around
  a lightning bolt) in `custom_components/powerpilot/brand/` (`icon.png`
  256 px, `icon@2x.png` 512 px, SVG source) and at the top of the README.
- FIX: solar "Sold now" and "Sold today" counted all export as solar, so a
  home battery selling to the grid was booked as sold solar (and the solar
  used at home came out too low). Export is now solar only up to what the
  solar has left after the house; the rest is the battery's.
- Battery tab: a new card "What the battery is worth" with the battery
  used at home and sold, now and today (kWh and money: at home at the total
  price, sold at the spot price).
- `sensor.powerpilot_house`: new attributes `solar_export_w`,
  `battery_home_w`, `battery_export_w` and `battery_today`;
  `solar_self_use_w` and `solar_today` follow the split. `export_w` stays
  the whole export.

## v0.18.0
- Solar surplus charging like EV Smart Charger (`solar_charge.py`): the car
  may take what is sold, what it already takes and what the home battery
  charges (less what it discharges). Start at 6.5 A per phase, keep
  charging down to 5.5 A, both moved by
  `number.powerpilot_<slug>_solar_start_offset` (−4 … +4 A, 0.5 A
  steps). A start and every raise wait 60 s (one level at a time), a lower
  current or a stop 30 s, a new start 120 s after a stop; in the dead band
  a charger at its lowest current keeps it, one above it goes a level down
  and one that is off starts at the lowest after 120 s. With a home battery
  `number.powerpilot_<slug>_battery_first` (0 %): below that level the
  battery keeps its solar charging (100 = always).
- Load balancing modes (grid step): **Show and limit** (default, as
  before), **Only show** (the room is worked out and shown as
  `fuse_would_a`, the chargers are not limited) and **Off** (no fuse sensor).
  New hard limit above the fuse (`fuse_hard_trip`, 10 A): a phase above
  fuse + it stops the chargers at once. An increase now waits until the room
  has held for 60 s (EV Smart Charger v2.26.0).
- Home battery: **balances against the main fuse itself** with its grid
  power per phase L1-L3 (and an invert box); its grid charging is credited
  back before the chargers are limited and a lower current waits 15 s for
  its power sensor (EV Smart Charger v2.53.0 / v2.56.0). All three phases
  are needed (`battery_phase_required`).
- `sensor.powerpilot_<slug>_charged_today`: the charger's power integrated
  every 10 s (a gap counts at most 50 s), from midnight, kept over a restart.
- Charge plan sensor: new attributes `fuse_mode`, `fuse_would_a`,
  `solar_offset`, `battery_first`, `spare_w`, `battery_reserved_w`,
  `battery_first_active`, `surplus_a`, `solar_a`, `solar_target_a`,
  `solar_pending`, `solar_pending_s`, `start_threshold_a` / `_w`,
  `stop_threshold_a`. `sensor.powerpilot_main_fuse`: `mode`,
  `hard_limit_a`, `hard_trip`, `battery_self_balancing`, per phase
  `battery_flex_a`.
- PowerPilot page: the charger's plan shows the solar surplus against what a
  start needs, what solar charging is about to do with a countdown, "home
  battery first", charged today and, in Only show, what load balancing
  would allow; its settings have the solar start threshold and home battery
  first. The main fuse card shows the mode, a hard limit trip and the
  self-balancing battery.
- FIX: the charger's plan said "stop" for the fuse only on a state that
  never occurs; it now does for a hard trip, a fuse stop and its hold.

## v0.17.0
- Cars, like EV Smart Charger's car profiles: a new device type **Car**
  (battery level, charge limit, location, connection; battery size, 60
  kWh), also under the new **Configure → Cars**. The car's sensors left the
  charger: a v0.16.0 charger with a car level gets a car "Car" with that
  level and size. A car may not be called Guest.
- Every charger has `select.powerpilot_<slug>_car`: **Guest** (a car
  without sensors, always there, charged on the 5 cheapest hours) and the
  cars. Automatic selection: a car that comes home and is plugged in
  becomes the car on the charger (one charger: always; several: the first
  whose car is not itself home and plugged in). A car's status sensor says
  `connected` / `home` / `away` and which chargers it is on.
- The charger like EV Smart Charger: model Generic or Tuya (6, 8, 10, 13,
  16, 20, 24, 32 A; a lower current while charging goes stop, set, start),
  on / off with a switch **or start / stop buttons** (both needed,
  `buttons_both_required`), the current as number / input_number / select
  / input_select, charging power L2 / L3 (summed) and the charger's
  measured current L1-L3 (the main fuse counts it as the charger's part).
  The charger status says whether a car is plugged in (Tuya, OCPP words).
  Button chargers: a press counts for 60 s, then the session status, then
  the power; no start press during a session, no stop press without one.
- Weekly planner per charger: car ready, ready time and target per weekday
  (`switch.…_<day>_ready`, `select.…_<day>_ready_time`,
  `number.…_<day>_target`), keep weekly charging. The charge plan runs to
  the next car-ready day at the charge plan current (`number.…_night_amps`),
  goes live when the prices reach the deadline or at the sunset before it,
  keeps the night before a sunny day as a reserve
  (`number.…_solar_skip_kwh`, 15 kWh) and latches target reached per
  deadline. No car-ready day: the 5 cheapest hours are shown, solar only.
- Boost (`switch.…_boost`, `number.…_boost_amps` / `_boost_target`, turns
  itself off at its target), Stop charging (`switch.…_stop`), Force
  charging (`switch.…_force`) and the charging profile
  (`select.…_profile`: solar_surplus / manual). Order: Stop > no car >
  Force > Boost > planned hour > solar surplus > idle.
- Removed: `number.…_target_soc`, `select.…_ready_by`,
  `switch.…_solar_charging` (removed from the entity registry at start).
- PowerPilot page: the charger's tab has Controls (Stop, Boost with its
  current and target, Force), the weekly planner, the settings (mode, car,
  profile, charge plan current, keep weekly, skip night before sunny day)
  and a charge plan with the cheapest hours, the target, the ready day, the
  charger's status and the sunny-day reserve. The car's tab shows its level,
  limit, battery and charger.

## v0.16.0
- EV charging moves in from EV Smart Charger. An EV charger device gets
  its own mode Read (default) / Shadow / **Control**
  (`select.powerpilot_<slug>_mode`), a target level
  (`number.powerpilot_<slug>_target_soc`, 80 %), a ready-by time
  (`select.powerpilot_<slug>_ready_by`, 07:00) and solar charging
  (`switch.powerpilot_<slug>_solar_charging`, on). The energy the car
  misses is placed on the cheapest hours before the ready-by time; an hour
  with forecast solar surplus counts at what the solar would sell for, so
  the car moves onto the sun when that is cheaper. Outside those hours the
  car takes live solar surplus. New device fields: car battery level, the
  charger's current setting and on / off, and the fixed facts car battery
  size, phases, lowest and highest current.
- Control is offered for EV chargers only (the maintainer's decision): it
  sets the charger's current (lower at once, higher at most every 30 s)
  and turns it on and off. Shadow shows what it would set. The home
  battery and heat pumps stay read only.
- Load balancing on the main fuse: new grid fields main fuse (A), fuse
  margin (A, default 1) and phase current sensors L1-L3 (else the grid
  power split over three phases). EV Smart Charger's fuse logic (lower at
  once on an overload, stop far over the fuse, ramp up slowly, fail safe
  on missing data) limits the chargers, which share the room in list
  order. New `sensor.powerpilot_main_fuse`.
- `sensor.powerpilot_<slug>_charge_plan`: state `charge` / `solar` /
  `paused` / `idle`, with the reason, the plan, `want_a`, `current_a`,
  `fuse_state` and the hours. Without a linked charge plan sensor the own
  plan is the car's load in the battery plan.
- PowerPilot page: the charger's tab has its charge plan (hours ahead,
  car level, energy needed, what it wants and what the fuse allows, "would
  set" / "sets") and its settings; the Overview has a main fuse card (each
  phase's current against the fuse, the chargers' part, the room left) and
  the Automation card lists chargers in Shadow / Control. The badge says
  "Controls EV charging" when a charger is in Control.
- FIX: switching tabs sometimes took two taps. A state change between
  press and release re-rendered the page and replaced the pressed button;
  renders now wait while a pointer is down (at most 3 s) and catch up on
  release.

## v0.15.1
- FIX: the sentence under the house said "The sun covers the house" when
  the sun gave 40 W and the battery 2 kW. The source that gives the house
  the most now names the sentence (sun, battery or bought power); a second
  source is named only from a quarter of the house's use, largest first
  ("The house runs on the battery and the sun"). New situation codes
  `solar_battery_help`, `solar_grid`, `battery_export`, `battery_grid`,
  `battery_solar`, `grid_solar`, `grid_battery_help`.
- The grid counts as buying / selling only from 50 W (the sentence and the
  grid node), so it no longer flips around 0.

## v0.15.0
- Solar surplus steers the heat pumps. With solar panels (with or without
  a battery) PowerPilot forecasts the surplus per hour (the solar forecast
  spread over the day minus the house use estimate, which follows the
  outdoor temperature). A heat pump on Auto counts the part of its power
  the surplus covers at what that solar would sell for (the spot price),
  so its run hours move onto the sun when that is cheaper than the
  cheapest grid hours. The heat pump's power is learnt from its power
  sensor (2 kW until seen). Without a battery planner the hub learns the
  house use per clock hour itself (not kept over restarts yet).
- What solar is worth: the solar tab shows the solar used at home today
  (worth the total price) against the solar sold (worth the spot price),
  the price to use and to sell now, and the surplus left of the day with
  its worth either way. `sensor.powerpilot_house`: new attributes
  `export_price`, `solar_today`, `solar_surplus_today`, `surplus_hours`.
- `sensor.powerpilot_<slug>_schedule`: new attributes `solar_hours` and
  `running_kw`; each hour has `surplus_kwh` and `effective_price`. The
  schedule marks run hours on solar in yellow.
- Overview: a new Automation card lists the devices on automation (heat
  pump or home battery in Shadow, an EV charger with a charge plan), what
  they draw now in total, each one's status, power and planned run (and
  hours on solar); the rest are listed as read only. No controls.
- EV charging is still planned by EV Smart Charger; PowerPilot moves it
  onto solar once EV moves in as a Shadow module.

## v0.14.1
- FIX: after an update the PowerPilot page could keep running the old
  panel until a hard refresh (Home Assistant reconnects without reloading
  the page, and a custom element can not be defined twice). The old panel
  showed solar and the home battery twice in the house view (also as plain
  devices). The panel's element name now carries the file's hash, so a new
  version always takes over.
- FIX: a heat pump drawing at least 300 W (from its power sensor) counts as
  running, so the page no longer shows "Off" next to 1.8 kW when the
  running sensor says off.

## v0.14.0
- The house use estimate follows the outdoor temperature. The profile
  keeps the temperature each clock hour was learnt at and learns how much
  more the house uses per degree colder (one slope, fitted on each hour's
  surprise, old hours fading out; used once at least 24 hours with enough
  temperature spread are seen; heating only). A profile learnt in mild
  weather no longer lags behind a cold snap.
- New optional fields in the grid step (Configure → All settings): outdoor
  temperature sensor (else the first heat pump's outdoor sensor) and a
  weather entity with a forecast (hourly if offered, else daily). The
  battery plan uses the forecast temperature for each hour ahead, the
  temperature now where the forecast does not reach.
- `sensor.powerpilot_battery_plan`: new attributes `outdoor_temperature`
  and `load_slope_kw_per_c`; each hour has `temp`; `load_profile` keeps the
  temperatures and the fit over restarts.
- PowerPilot page: the battery's tab shows the outdoor temperature and the
  use per degree colder once learnt; in the price chart's details, tapping
  an hour also shows the outdoor temperature the plan counts on.

## v0.13.0
- Modular: nothing needs solar panels or a home battery. The setup is name
  → grid meter (optional) → price → devices; the house step only has the
  grid meter and the battery step is gone.
- **Solar panels** are a device type: power and / or energy meter, solar
  forecast today / tomorrow (one sensor per roof direction). Several solar
  devices are added up (a hybrid inverter is one solar and one battery
  device). Status `producing` / `idle`, with the forecasts.
- **Home battery** is a device type (one): power, level, invert, and its
  fixed facts size, largest charge and discharge power. Status
  `charging` / `discharging` / `idle`, with `level`. It plans when it has
  the level, the size, both powers and a price sensor.
- Solar and battery set up before become the devices "Solar" (`solar`) and
  "Battery" (`battery`). The battery mode, planner settings and plan sensor
  keep their entity ids and move to the battery device. Saving the device
  list clears the old keys.
- PowerPilot page: the battery's tab has its mode, planner settings and plan
  against outcome (moved from the Settings tab and the Overview); the solar
  tab shows the forecast, the solar used at home and what is sold. The
  house view draws solar and the battery only when they exist, and the
  Devices card shows the battery's plan now and the solar forecast. The
  Settings tab keeps only battery covers EV and the debug log.
- `sensor.powerpilot_house`: new attributes `solar_self_use_w` and
  `export_w` (also without a battery).
- Price chart readout: the bare percentage after the decision now says
  what it is: "Battery after the hour 85 %" (the plan's level at the end of
  a coming hour) or "Battery at the end of the hour 85 %" (measured, past
  hours).

## v0.12.0
- FIX: after a restart the price chart often said "No prices yet" although
  the price sensor had prices. The sensor (Nord Pool, or one synced from
  another Home Assistant) is often not ready when PowerPilot starts, and the
  next read came only when the sensor changed or after 10 minutes. Now, as
  long as there are no prices, PowerPilot re-reads every 30 seconds for up
  to 10 minutes, when Home Assistant has started and when the Nord Pool
  service appears.
- An empty price read keeps the prices already known for today and later,
  so a short drop does not blank the chart and the plans.
- The page tells why there are no prices: no price sensor picked, waiting
  for the sensor, or waiting for prices from it. `sensor.powerpilot_price`
  has a new attribute `price_sensor`.
- Debug log to a file, like EV Smart Charger: `switch.powerpilot_debug_log`
  (Settings tab → Troubleshooting, off by default) writes everything
  PowerPilot logs to `custom_components/powerpilot/logs/<YYYY-MM-DD>.log`,
  one file per day, 14 days kept. Price reads, retries and changes of the
  battery plan and heat pump schedules are logged. Home Assistant's own log
  keeps its level.

## v0.11.0
- PowerPilot page layout: each heat pump's settings (mode, Auto / Manual,
  run hours, the week, outdoor limit) moved from the Settings tab to the
  heat pump's own tab, below its schedule. The Settings tab keeps only
  system-wide settings (battery mode, planner settings, battery covers EV).
- The Devices card on the Overview shows when each device is planned to
  run: a heat pump in Shadow with its planned hours, "planned until" and the
  next run, an EV charger with its planned charging, each with a small
  strip of the hours ahead. No controls on the Overview.
- Heat pump schedule: "Planned today" is replaced by the planned hours over
  every hour with a known price (at least a day ahead, so it grows when
  tomorrow's prices arrive around 13:00), shown as "Planned until <day
  time>". `sensor.powerpilot_<slug>_schedule` has new attributes
  `planned_hours` and `planned_until` (`planned_today` stays).

## v0.10.0
- An EV charger device can link a **charge plan** sensor (EV Smart
  Charger's `sensor.…evsc_night_charge_plan`). Its planned hours (`planned`,
  at `power_kw`, else 11 kW) are an extra load in the battery plan; the car
  takes solar surplus first, then the grid.
- The home battery does not discharge into the car by default; new
  `switch.powerpilot_battery_covers_ev` (Settings tab) lets it.
- The charger's measured power is taken out of the house use the profile
  learns, so the car is not counted twice.
- A new charge plan makes the battery plan again at once.
- `sensor.powerpilot_battery_plan`: new attributes `ev_kwh` and
  `covers_ev`; each hour has `ev_kwh`. The charger's status sensor has
  `planned_hours` and `planned_kwh`.
- PowerPilot page: charging hours are marked under the price bars (with a
  legend), tapping an hour shows the car's kWh, and the charger's tab shows
  the planned charging.

## v0.9.0
- Heat pump schedule in shadow mode, per heat pump device: mode Read
  (default) / Shadow (`select.powerpilot_<slug>_mode`, Control is not
  offered) and schedule Auto / Manual (`select.powerpilot_<slug>_schedule_mode`).
  Auto: `number.powerpilot_<slug>_run_hours` hours per calendar day on the
  day's cheapest hours. Manual: like the charging days in EV Smart Charger,
  a switch per weekday (`switch.powerpilot_<slug>_monday` …) with a start
  and a stop time (`select.powerpilot_<slug>_monday_start` / `_stop`, every
  15 minutes; a stop before the start runs past midnight).
- Both can be limited to "only below outdoor temperature"
  (`switch.powerpilot_<slug>_outdoor_limit`,
  `number.powerpilot_<slug>_max_outdoor_temp`, default 5 °C), using the
  heat pump's outdoor temperature now.
- `sensor.powerpilot_<slug>_schedule`: `run` / `off` (would the heat pump
  run now), reason, the hours ahead and the planned hours today. Nothing is
  sent to the heat pump. All settings are kept over restarts.
- PowerPilot page: each heat pump has its own card on the Settings tab
  (mode, Auto / Manual, run hours or the week, outdoor limit), and its tab
  shows the schedule ahead.

## v0.8.0
- Devices, like the cars in EV Smart Charger: Configure → Devices → Add a
  device → name → type (heat pump, EV charger, other) → that type's
  entities. Devices can be changed or removed in the same list. The setup
  ends with the device list instead of the heat pump step.
- Configure opens with a menu: Devices or All settings (house meters,
  price, battery planner).
- Each device is its own Home Assistant device with
  `sensor.powerpilot_<slug>_status`, `_power` and `_energy_today`. The slug
  is made from the name when the device is added and stays when it is
  renamed. EV charger: power and / or energy meter plus an optional status
  sensor; status `charging` / `idle`. Other: power and / or energy meter;
  status `on` / `off`. A removed device leaves Home Assistant with its
  entities.
- The heat pump set up before v0.8.0 becomes the device "Heat pump" (slug
  `heat_pump`), so its entity ids and history stay.
- PowerPilot page: one tab per device between Overview and Settings (a
  single Devices tab with a dropdown above three devices), a Devices card
  on the Overview (tap a row to open it) and up to three devices in the
  house view. `sensor.powerpilot_house` has a new attribute `devices`.

## v0.7.0
- PowerPilot page: two tabs, Overview and Settings (remembered per
  browser). The planner settings moved to Settings; Overview only shows
  the house, the price chart, plan against outcome and the heat pump.
- Battery mode `select.powerpilot_battery_mode`: Read (default) or Shadow,
  on the Settings tab. Read shows the battery without a plan (reason
  `read_mode`) but keeps learning the house use; Shadow plans as before.
  Control is not offered.
- Plan against outcome per day: for each finished hour, what the plan
  counted on saving and what the battery really saved from the meters
  (grid cost without the battery minus the real grid cost). Last 30 days in
  the plan sensor's `days` attribute (kept over restarts); a card on the
  Overview shows the last 14 days. Past hours in `history` have
  `saving_planned` and `saving_actual`.
- `sensor.powerpilot_battery_plan` attribute `mode` follows the battery
  mode.

## v0.6.0
- Planner settings moved from Configure to number entities, changed on the
  PowerPilot page with − / + (the EV Smart Charger pattern) or anywhere in
  Home Assistant: `number.powerpilot_min_battery_level`,
  `number.powerpilot_max_battery_cycles`, `number.powerpilot_min_price_spread`.
  Kept over restarts; a change plans again at once. Values set in v0.5.0
  are the start values.
- Configure keeps only fixed facts. The single largest power is split into
  largest charge power and largest discharge power; the planner uses each
  in its own direction. An entry from v0.3.0-v0.5.0 uses the old value for
  both until it is changed.
- `sensor.powerpilot_battery_plan`: `max_kw` is replaced by `max_charge_kw`
  and `max_discharge_kw`.

## v0.5.0
- Battery planner settings: **max battery cycles per day** (the plan takes
  at most cycles × battery size out of the battery per calendar day,
  counting what the battery already delivered today; 0 = no limit) and
  **minimum price spread** for grid charging (each kWh charged from the
  grid costs this much more in the plan, so small price gaps are skipped;
  solar surplus is not affected; 0 = off).
- With a cycle limit the planner also tracks the energy taken out so far in
  the day, on 20 battery levels instead of 40 to stay fast.
- New reason `cycle_limit` when the plan rests because the day's cycles are
  used. `sensor.powerpilot_battery_plan` has new attributes `max_cycles`,
  `min_spread` and `discharged_today_kwh`.

## v0.4.0
- The battery planner estimates the house's use per hour of the day
  instead of one average for all hours. The first measured hour replaces
  the start value (1 kW), later hours weigh 1/2, 1/3 … down to 20 %;
  hours not measured yet use the shared average. The profile is kept over
  restarts (a v0.3.0 average seeds the shared average).
- Solar forecast today / tomorrow accept several sensors (one per roof
  direction), which are added up. A single sensor set up in v0.3.0 keeps
  working.
- `sensor.powerpilot_battery_plan`: `load_kw` is now the estimate for the
  current hour; new attributes `load_average_kw` and `load_profile`; each
  hour in `hours` has `load_kwh`.
- PowerPilot page: in the details view, tapping an hour also shows the
  estimated house use and solar the plan counts on.

## v0.3.0
- Home battery planner in shadow mode: new setup step (battery size, largest
  power, lowest level, solar forecast today / tomorrow). It plans charge
  from the grid / charge from solar / cover the house / rest per hour from
  the total price, the estimated house use and the solar forecast. Nothing
  is sent to the battery.
- `sensor.powerpilot_battery_plan`: the decision now, the reason, the hours
  ahead, the past hours (plan against outcome), estimated house use and
  saving.
- The price chart on the PowerPilot page is rebuilt on the EV Smart Charger
  design: price scale, tap a bar to read price and decision, bars coloured
  by the plan's decision, past hours dimmed. Details: planned battery level
  line, outcome strip, saving.

## v0.2.1
- FIX: opening Configure gave a 500 error on newer Home Assistant. The
  options flow assigned `self.config_entry`, which is a read-only property
  there; it now keeps the entry as `self._entry`.

## v0.2.0
- House meters step: grid (net, or import + export, invert), solar, battery
  power (invert) and level. `sensor.powerpilot_house` = solar + grid −
  battery, the flows as attributes, plus a situation code.
- Price step: price sensor, addition per kWh and VAT.
  `sensor.powerpilot_price` = total price now, the hours from now on with a
  low / normal / high level as attributes.
- PowerPilot page in the sidebar: the house with animated energy flows, the
  price chart (details toggle) and the heat pump. Read only.

## v0.1.0
- Repository, hub and config flow.
- Generic heat pump (read only): running, eco, indoor / outdoor temperature,
  power (or derived from the energy meter), energy meter. Sensors: status,
  power, energy today.
