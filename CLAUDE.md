# CLAUDE.md

Guidance for Claude Code working in this repository. It describes the code
as it is now; what changed per version is in `CHANGELOG.md`.

## Project

**PowerPilot** — a Home Assistant custom integration (domain `powerpilot`)
that will become a complete house energy system: a dashboard with the house
and its energy flows, a price chart with the planner's decisions, and modules
for heat pump, home battery, EV and more.

Planning document (Swedish): "PowerPilot – plan" in Claude Docs.

## Rules

- **Read only until the maintainer decides otherwise.** No module sends a
  command to a device, except, in the mode Control:
  - an EV charger: its current and on / off only;
  - a heat pump: its user-picked Eco entity on the day's most expensive
    hours, and its user-picked on / off entity outside its run hours, only
    when the control type `select.powerpilot_<slug>_control_type` says
    On / off or Both. The default is Eco only, since a heat pump cannot be
    turned off in winter.

  Control code lives behind a per device mode (Read / Shadow / Control)
  that defaults to Read. Control is offered for EV chargers
  (`EV_MODES_OFFERED`) and heat pumps (`HP_MODES_OFFERED`); the home
  battery uses `DEVICE_MODES_OFFERED` and never offers Control (its
  warranty). The panel never calls a device service itself; Control is
  carried out by the hub.
- The battery strategy "Inverter's own AI" is Shadow ("learns from the
  AI"; the battery's automation switch is disabled): no plan decision, no
  plan notices. PowerPilot plans in the background with the inverter
  profile's strategy, learns from it and shows that plan in the price
  chart as "PowerPilot's suggestion" (plan sensor `suggestion`,
  `suggestion_action`; the state stays unknown so no notice follows it).
- PowerPilot's own settings are not device control: the planner and heat
  pump number entities (`number.py`, also
  `number.powerpilot_price_chart_ceiling` / `_green_line` / `_spot_ceiling`
  / `_spot_green_line`), the mode /
  schedule / time selects (`select.py`, also
  `select.powerpilot_inverter_profile`, `_quiet_start` / `_quiet_end` and the websocket
  `powerpilot/inverter_profiles`), the switches in `switch.py` (a heat
  pump's switches, `battery_covers_ev`, `debug_log`, `notify_<event>`,
  `live_<case>`, `quiet_nights`, `quiet_fuse_sound`, `simple_view_lock`, `solar_learning`, an EV charger's `_quick_plan`, which
  only sets the weekly planner's own settings) and an import of an export
  file (sets only these, a device mode at most Shadow). The panel may call
  `number.set_value` / `select.select_option` / `switch.turn_on` /
  `switch.turn_off` on them, and on nothing else.
- Panel layout (user, v0.114.0): a device's tab is for reading and daily
  use (its planned run, results, and what is changed in use: a heat pump's
  Auto / Manual, schedule, limits, Eco on / off and hours; a charger's
  Stop / Force charging, weekly planner, car, current). What is set once sits on the Settings tab under the
  device's button
  (`device-settings.js`: mode, control type, Eco in the cold and in the
  battery plan, solar charging on / off (a charger's `profile` select,
  `_optionToggle`) and its fine-tuning, a charger's `plan_step`, the battery's strategy,
  inverter profiles (`_inverterProfiles`),
  planner numbers and `_learningCard`, solar learning, a car's priority).
  A new device setting goes to one of the two, never both. Device tabs look as alike as possible where the function is
  the same (function before design): the same header (`_heroCard`), one
  order (the device, its plan, its direct controls, its weekly planner,
  what it gave, its everyday settings (a card per group, `_groupCard`), the link to its settings
  (`_setupLink`) last), Mode first in its settings, one weekly
  planner (`_weekPlanner`). The standard Overview, top to bottom: the house (with the main fuse row
  under the picture), each EV charger's card, energy statistics, plan
  against outcome, the price chart, the devices (`overviewDefault`), with the health
  line (`_healthLine`, Advanced only) on top while something is wrong; each
  user can build their own in the Overview's edit mode (Advanced only,
  `overview.js`). Controls are allowed there where
  the user wants them (today each charger's card with Force charging, its
  current and target); picking a day or month is navigation. PowerPilot
  always plans (no main mode); Stop charging is on the charger's tab. The
  Reports tab (Advanced) holds the monthly report (Month / Year) and the
  report on demand. The Settings tab (v0.115.0) has a row of buttons on
  top (`_setupTabs`, the open group `_setupGroup`) and shows only the
  picked group: General (first: the automation on / off per device, view,
  house picture, price chart, battery covers EV), Notifications (phones,
  recent notices, quiet nights, live activities), Maintenance (health card, debug log
  and, for administrators only, export / import and delete history) and
  one per device (`_deviceSettingsCard`). A new card goes in one group.
- Simple / Advanced view per Home Assistant user (frontend user data
  `powerpilot_view`; no choice = Advanced for admins, Simple else). Simple:
  house, each EV charger's card, price chart (60 min; the price now green /
  red by its level, no words), one plain line per device with its
  automation on / off; Settings holds only the view.
  `switch.powerpilot_simple_view_lock` holds non-admins on Simple without
  on / off switches. A new page part belongs to Advanced unless it is plain
  enough for the family.
- No "cheap / expensive" words next to prices anywhere; colour only.
- A device's mode (Read / Shadow / Control) shows as a badge only in the
  Overview's device list (`_modeBadge`), on no card and not as a page-wide
  pill.
- A chart's colour legend (`np-legend`) is always shown, in every card and
  view; the card's "i" (class `xp`) shows or hides only explanatory text.
- A device's settings sit in groups (`_group`: a box with a small heading,
  `.setting-group`; on a device's tab a card, `_groupCard`); a setting that does nothing in the current choice is
  left out (e.g. the outdoor limit's temperature while the limit is off,
  solar charging's fine-tuning while it is off). A heat pump's on / off
  settings (schedule, run hours, price and outdoor limit) and its Eco
  settings are two groups that never mix, each shown only when the control
  type uses it; with On / off only no Eco reading shows anywhere
  (`_ecoShown`).
- A value that shows a setting goes to it (v0.112.0): `_gotoAttr(slug,
  anchor)` on the value (stats' and tiles' third item), `data-anchor` on
  the group (`_group(title, body, anchor)`) or card; `_goSetting` opens
  the device's tab, or the Settings tab for an anchor in `SETUP_ANCHORS`,
  and `_showGoto` scrolls there and glows
  (`goto-flash`); a card hands it to the page through `GOTO_KEY`.
  Advanced only. A new value that is a setting gets one.
- Text that appears or disappears must never move a chart: readouts
  reserve their tallest text's height (`_fitReadouts` in `_wire`). New
  readout-like text over a chart goes there too.
- Modular: nothing needs solar or a battery. The base setup is the price
  sensor (needed for the price chart) and optionally the grid / main fuse
  meter; solar panels, the home battery and everything else are devices.
  The page and the planners show / run only what exists. Solar without a
  battery is a common, first-class case.
- Configured energy meters (kWh) win over power sensors for every energy
  value; power only for live W and as a fallback.
- When we make a change, include everything in the change backlog (user
  rule; the backlog lives in project memory).
- Fixed facts (battery size, charge / discharge power) belong in the config
  flow; settings that change over time are number / select / switch
  entities. Home Assistant 2023.1 has no `time` platform: times are selects
  with 15-minute options.
- Every brand keeps its own Home Assistant integration; PowerPilot only reads
  their entities and lets the user pick them in the config flow.
- Code, comments, README, changelog and release notes in English. UI texts
  EN and SV (`strings.json`, `translations/en.json`, `translations/sv.json`,
  the panel's `frontend/panel/text.js`).
- Keep logic that can be pure in pure modules (no Home Assistant import)
  and test it without Home Assistant. Small value readers (`number`,
  `state_number`, `iso_time`, `stat_time`, `parse_time`) live in
  `values.py`; do not copy them into a module.

## Layout

### Setup, hub and devices

- `__init__.py` — setup: builds the hub, creates PowerPilot's own device
  first (the devices link to it, `device.via_link`), forwards platforms,
  removes registry entries of removed entities and devices, registers the
  sidebar panel (`panel_custom`, static path `/powerpilot_static`,
  `_panel_hash` over every frontend file; skipped without the frontend,
  e.g. in tests) and the dashboard cards (`_async_register_cards`).
- `hub.py` — `PowerPilotHub`: tracks mapped entities, re-reads prices
  (10 min and on change; the core Nord Pool service only when due,
  `price.price_read_due`; every 30 s while it has none), builds snapshots,
  notifies entities. A state change refreshes at most every
  `REFRESH_MIN_SECONDS` (2 s, pure `refresh_gate.py`), at once while an EV
  charger in Control charges (`_follow_every_change`). Buy / sell prices
  are worked out once per price read (`price.PriceCache`). Each part of a
  refresh runs in `_guard(area, what)`: a failure never stops the others
  (`problems.py`). The hub is split in mixins:
  - `ev_control.py` — `EvControlMixin`: EV chargers, cars, the main fuse,
    Control's charger steps.
  - `heat_pump_control.py` — `HeatPumpControlMixin`: Eco hours, Eco and
    on / off Control, `CONTROL_STARTUP_GRACE_SECONDS` (30).
  - `report_control.py` — `ReportMixin`: solar learning
    (`solar_forecast_by_hour`, the only solar forecast the hub and the
    battery plan use; `async_backfill_solar_learning` from the recorder),
    EV charger sessions (`_update_ev_sessions`, `_end_session`; only
    chargers with a status sensor, booked only in Control), Eco's estimate
    per hour, `month_report`, `month_saving`, the 1st-of-month notice.
  - `history_control.py` — `HistoryMixin`: history over a restart (save at
    most once a minute, restore), the day log (`_update_day_log`,
    `_device_readings`, `day_outcome`, `worth_today`, `flows_today`,
    `battery_cycles`), hours from the long-term statistics
    (`async_backfill`, `_async_seed_solar_totals`) and `delete_history`.
  - `notice_control.py` — `NoticeMixin`: `HouseView` / `BatteryView` for
    `notices.Notifier`, delivery to the phones, the logbook
    (`LOGBOOK_NAME`) and `RecentNotices`.

  A test that fakes the clock patches `time` in `hub`, `device`,
  `ev_control`, `heat_pump_control` and `notice_control`.
- `device.py` — `Device` (one device's reader, settings, plans and a
  charger's charging state; the platforms import it from here),
  `CarChoice`.
- `devices.py` — pure device list helpers: slugs, validation, statuses
  (`charger_status` from a charger's status words), the migration of
  v0.1-v0.12 heat pump / solar / battery keys to devices
  (`CONF_HOUSE_DEVICES_MOVED`), `effective_config` (the devices back to
  the flat solar / battery keys the house reader and planner read).
- `device_reader.py` — `DeviceReader` for EV chargers, solar, the home
  battery and other devices. `heat_pump.py` — `HeatPumpReader`: power from
  the power sensor, else a current sensor (`power_from_current`: A × 230 V
  × phases × power factor), else the energy meter.
- `device_settings.py` — base for a device's own setting entities (kept
  over restarts, `hub.set_device_setting`).
- `device_colors.py` — pure: each heat pump's and EV charger's colour on
  the page (`PALETTE`, `free_color`, `assign_colors`).
- `config_flow.py` — name → price (`price` sensor, `prices` buy parts,
  `prices_sell` sell parts and the high-load window; the parts only with a
  sensor) → `grid` (meter, weather, outdoor temperature) → `fuse` →
  devices (a list; type, then name; solar, home battery (one, with its size
  and powers), heat pump, EV charger, car, other) → phones (only when Home
  Assistant has any). The options flow's menu has the same parts, each saved
  on its own (`_HouseSteps`, `_DeviceSteps` are shared). `FORM_GROUPS`: each
  long form's groups and field order (`section`, Home Assistant 2024.7;
  older gets the same fields flat); a new field goes in a group there and
  its texts under both `data` and `sections` (tested). Groups come nested:
  `flatten`. All store in
  `entry.options` (merged over `entry.data`). A field a device cannot do
  without is `vol.Required` (`REQUIRED_KEYS`); where one of two is needed
  both labels end in " *".
- `entity_fit.py` — pure: which entities fit which field, by unit
  (`FIELD_KINDS`, `UNITS`): what a field lists (`fitting`, a picked entity
  always stays), the check on save (`wrong_picks`, form error `wrong_unit`)
  and the unit readers' check. A wrong unit is never counted
  (`hub._meter`: no meter, so the power counts), a missing one is read as
  before. A new entity field gets a kind there (tested).
  `entities_now.py` — Home Assistant's entities as it looks at them.
- `entity_names.py` — pure: Swedish entity names (`localize_entities`,
  called by each platform before adding).

### Platforms

- `sensor.py` — house (with the `devices` list), price, sell price,
  battery plan, month saving, and per device (its own HA device)
  `sensor.powerpilot_<slug>_status` / `_power` / `_energy_today` (not for
  the battery or EV chargers), `_cycles_today` (home battery),
  `_charged_today` and `_charge_plan` (EV chargers), the heat pump schedule
  sensor (`eco` / `normal` with Eco only, `schedule_state`).
- `number.py` — planner settings (min battery level, max cycles per day,
  min price spread, reserve, wear cost), restored over restarts, a change
  plans again at once; `PriceCeilingNumber`
  (`number.powerpilot_price_chart_ceiling`, on the main device) and
  `PriceLineNumber` (`number.powerpilot_price_chart_green_line`, 0 = no
  line), and the spot charts' own `SpotCeilingNumber` / `SpotLineNumber`
  (`_spot_ceiling`, `_spot_green_line`), read only by the page.
- `select.py` — battery mode (Read / Shadow) and strategy,
  `select.powerpilot_house_style` (neon (default) / iso; anything else
  restores as neon; only the page reads it),
  `select.powerpilot_house_price_basis` (buy / spot in the house picture's
  heading, only the page and the house card read it),
  `select.powerpilot_price_resolution` (hour / quarter, only the page reads
  it), `select.powerpilot_price_chart_basis` (buy / spot, only the page
  reads it), the inverter profile, device modes, schedules and times. The battery
  mode, planner numbers and plan sensor keep their entity ids and sit on
  the battery device (`hub.battery_device_info`).
- `switch.py` — a heat pump's outdoor limit and weekday switches, the EV
  weekly planner, `QuickPlanSwitch`, and PowerPilot's own switches (see
  Rules).

### Prices

- `price.py` — buy and sell prices from their parts (`PriceSettings`:
  buy = spot × (1 + VAT) + markup + grid fee (high / low load) + energy
  tax, all with VAT; sell = spot + grid benefit (high / low load) + sell
  addition; `PeakWindow` months / weekdays / hours / Swedish holidays,
  Ellevio's by default; `price_settings` reads the entry), levels
  (`day_level`: against the calendar day 00-24, the price sensor's `level`
  / `quarter_level`), chart snapshot, `keep_known_prices` (an empty read
  keeps today's known prices, a read with only today keeps tomorrow's;
  `prices_complete` ends the quick re-reads after a start; `dump_known_prices` / `load_known_prices` keep
  them over a restart in the history file, key `prices`, same sensor only),
  `PriceCache` (`buy_quarters` /
  `sell_quarters`), `quarter_series` (the price sensor's compact `quarters`
  and `quarter_price`).
- `price_source.py` (from EV Smart Charger) — reads the price sensor:
  hourly prices and, where the sensor has them, quarter-hour prices
  (`quarter_prices`, `async_read_price_points`); also a `forecast` list
  from now on (1KOMMA5°, `forecast_points`; back to spot with the
  sensor's `grid_costs` / `vat_rate`, `forecast_to_spot`), whose past prices
  `price.keep_known_prices` keeps for the rest of today.

### House, energy and history

- `house.py` — grid / solar / battery reader and flow math (pure helpers).
- `live.py` — pure: `live_values` (house powers, battery level, each
  device's power), `LIVE_SECONDS` (1). `live_view.py` — websocket
  subscription `powerpilot/live`: on every change of
  `hub.live_entities()`, at most once a second, sends `hub.live_values()`
  (meters read again, nothing planned or written).
- `energy_meters.py` — pure: energy meters win over power sensors
  (`MeterSet` per part, `power_parts`, `choose`: the meter's kWh where it
  gave something, else the power's). The hub reads the solar devices' and
  the battery's meters every refresh (`hub._energy_delta`) and feeds the
  hour meter, the 5-minute split, the battery plan and `HourlyLoad`.
- `grid_energy.py` — pure: bought / sold from the grid's optional import /
  export meters (else the grid power integrated): `MeterDelta` (readings
  to increases; a meter swap is a new start; an increase counts only if
  possible since the meter last moved, `MAX_BURST_KWH` + `MAX_POWER_KW` × time), `energy_changes`,
  `energy_dashboard_grid` (a suggestion in the grid step), `DayEnergy` (a
  device's Energy today), `PowerDay` (a heat pump without a meter).
- `solar_meters.py` — pure: `SolarMeter`, a solar device's produced today /
  in all from the daily sensor and / or the lifetime total, the missing one
  worked out (seeded once from statistics,
  `hub._async_seed_solar_totals`); a daily sensor still on yesterday's value
  gives way to the total until it starts over (`_shows_yesterday`). Status attributes
  `produced_today_kwh` / `produced_total_kwh`.
- `solar_surplus.py` — pure: surplus per hour (solar forecast minus house
  use), effective price for a load, `SolarDay` / `BatteryDay` (used at home
  / sold today and their worth), `GridDay`, `HourlyLoad` (house use learnt
  without a battery planner), `PowerWhileRunning`, `split_export` (export
  is solar only up to what the solar has left after the house).
- `energy_flow.py` — pure: where the energy went (Sankey). `split` (the
  house takes solar, then the battery, then the grid; the battery charges
  from solar's leftover, then the grid; sold is solar's leftover, then the
  battery's), `FlowMeter` (per 5-minute bucket, kept in the day log as
  `flow_<source>_<target>`), `hour_flows` / `day_flows`.
- `load_profile.py` — pure house-use estimate per clock hour (24 values
  plus a shared average) with the outdoor temperature each hour was learnt
  at and one heating slope (kW per °C colder, fitted on each hour's
  surprise, only once enough varied hours are seen); `estimate(hour,
  temp)`.
- `weather.py` — pure: outdoor temperature per hour ahead from a weather
  entity's forecast (hourly / 3-hourly, else daily high-low middle),
  `day_means`. The hub reads the `forecast` attribute or
  `weather.get_forecasts`, every 30 min.
- `history.py` — pure: what is learnt and counted, kept over a restart in
  HA storage (`powerpilot.history`): `HourlyLoad`, the day counters, each
  heat pump's `PowerWhileRunning`, each charger's `TargetLatch`, the
  battery planner's learning (`planner`), the solar meters. The hub asks
  for a save at most once a minute and saves on unload.
- `data_files.py` — pure: the storage files' fixed names (`store_key`:
  `powerpilot.history` / `powerpilot.days`; code and tests use it),
  `pick_legacy`, versions and `migrate` (a newer file raises `NewerFile`).
  `data_store.py` — `PowerPilotStore` (migrates; a newer or unreadable
  file is copied to `.bak` first). Removing the integration deletes
  nothing; a new entry adopts the files.
- `day_history.py` — pure: `HourMeter` (the hour in progress), `DayLog`
  (every finished hour per local day, 365 days, with the battery plan's
  planned / actual / saving and its basis `plan_*`, and per quarter
  `QUARTER_LOG_KEYS`), `stats_hours` / `build_day` (hours from Home
  Assistant's statistics; the log's hour wins from half an hour covered).
  `day_view.py` — the websocket commands (`powerpilot/day`, `notices`,
  `month`, `outcome`, `health`, `report`, `inverter_profiles`,
  `delete_history`).
- `lts_backfill.py` — pure: hours missing or short in the day log (Home
  Assistant down) corrected from the energy meters' hourly sums once every
  configured meter part has one (`hours_to_check`, `missing_parts`); the
  battery from its level where its meters lack or contradict statistics,
  or it has none (`with_soc_battery`, `level_battery`); `repair_hours`
  fixes older such hours when the day log is read. Run at minute 12 of
  each hour (`hub.async_backfill`), also correcting the battery plan's
  outcome (`BatteryPlanner.correct_hour`).
- `day_outcome.py` — pure: plan against outcome for the whole house per
  day. `DeviceHours` (each EV charger's / heat pump's hour: kWh, the plan
  when the hour began, Eco held in Control; `hub._device_readings`), kept
  in the day log under `devices`; `summarize` (battery saving, solar /
  house against the hour-start basis, devices, `reasons` by money).
  `hub.day_outcome`, the Overview's `_outcomeCard`.
- `ev_basis.py` — pure: `PlanBasis` per charger, the charge plan from the
  plug-in that `day_outcome` compares with, so a need counts once per ready
  time however often the live plan moves it (taken again for a new ready
  time, target or car, or when an unknown level is read; `plan_unknown`
  without a level; history store `basis`). Energy not charged is no money:
  a charger's amount is `ev_moved` only.
- `history_wipe.py` — pure: delete PowerPilot's own history, all or before
  a day, by category (`plan`, `measured`, `battery_cost`, `load_profile`,
  `notices`); never settings, devices or Home Assistant's statistics. `measured` without
  a date also starts today's counters over (`hub.today_wipes`).
- `data_transfer.py` — pure: export / import of settings and learning
  (`build_export`, `check_file`, `merge_config`: entities from the file
  only where they exist here, devices by slug; `entity_steps`: mode capped
  at Shadow). `data_transfer_view.py` — the admin HTTP views
  `/api/powerpilot/export` / `import` (`.before_import.bak` first).
- `problems.py` — pure: `ProblemLog`, a failing area logged once, then
  once per `REPEAT_SECONDS`; `active` feeds the health card.
- `health.py` — pure: the health card's findings (`check(HealthInput)`,
  `STARTUP_GRACE_MINUTES`), `MeterWatch` (a meter standing still while
  the power adds up to `STALL_KWH`) and `HealthWatch` (which red findings the
  phones are told of, once per fault; notice `health`, texts
  `notices.HEALTH_TEXTS`, areas named as in `text.js`).
- `debug_log.py` — pure debug log to `<config>/powerpilot_logs/<date>.log`
  (`move_logs` moves old files), 14 days, from a `QueueListener` thread;
  `switch.powerpilot_debug_log` turns it on (restored before the first
  price read).
- `values.py` — pure value readers shared by the modules (see Rules).

### Reports and savings

- `savings.py` — pure plan against outcome per day (last 30 days).
- `battery_cost.py` — pure: the running average cost per kWh of the energy
  in the battery, across days (`cost_after`, `hour_value`, `stored_value`,
  `cost_basis`); plan sensor `battery_cost_per_kwh`.
- `battery_energy.py` — pure: kWh in the battery from its level and size.
- `battery_cycles.py` — pure: cycles per day (energy out over the battery
  size), `cycle_days`, `average_cycles`.
- `ev_saving.py` — pure: a charging session against charging at once at
  full power from the plug-in (`EvSession`, `at_once`, `session_saving`).
- `month_report.py` — pure: `SavingsLedger` (per day and device: `saving`,
  `shadow`, `kwh`), `month_summary` (battery from the day log's
  `saving_actual`, devices from the ledger, solar worth never in the
  total), `months_offered`, `notice_due`. `sensor.powerpilot_month_saving`,
  the Reports tab's `_monthCard` (Month / Year with arrows, `_monthCalendar`
  a Monday-to-Sunday grid, `_yearCard`), the Simple view's
  `_simpleMonthCard`, notice `monthly_report`.
- `period_report.py` — pure: the report on demand (`period_bounds`,
  `period_summary`, `report_csv` with `;` and decimal comma in Swedish,
  BOM; `report_html` for print / PDF); `hub.period_report`.
- `quarter_outcome.py` — pure: what the battery did per quarter
  (`QuarterMeter`, `quarter_actions`, `also_moved`, `quarter_saving` /
  `quarter_charge` only when every quarter is measured, `learning_parts`,
  `history_fields`: `actual_q`, `charged_kwh`, `discharged_kwh`, `also`,
  plan history `soc_q`).

### Battery planner

- `planner.py` — pure battery planner (dynamic programming over the stored
  energy), solar spread, saving, outcome classification; an hour is judged
  against its decision from when it began (`hour_start_plan`). Strategies
  `self_use` / `balanced` / `profit` (the selling ones may export battery
  energy at the sell price less `wear_cost`, Balanced only above
  `reserve_soc`) and `inverter` (`battery_mode` → Shadow). Quarter prices:
  one decision per hour, its energy split over the quarters
  (`split_quarters`), each quarter costed at its own prices (`hour_flows`,
  `idle_cost`, `plan_cost`), `remaining_quarters`, `quarter_action` (the
  plan sensor's state). `battery_to_house` (plan hours
  `battery_house_kwh`, history `plan_house_kwh` / `plan_sold_kwh`; the page
  names an hour that does both "Covers the house + sells").
- `hour_lock.py` — pure: the hour's locked battery decision. The hour now
  is planned only for the minutes left (`remaining_hour`,
  `plan_battery(first_fraction=)`); its first decision stands unless the
  battery is full / empty in the locked direction at the real level
  (`LIMIT_MARGIN`), a setting or the hour's price changed, or a new
  decision saves `LOCK_MIN_GAIN` (1 kr) more (`plan_battery(first_action=)`).
  A locked discharge is compared with `cover_first_hour`; a locked charge
  with no level step left stands (`fits_no_step`, `as_locked`).
- `battery_plan.py` — `BatteryPlanner`: feeds the planner from Home
  Assistant (level, prices, house-use estimate, solar forecast, planned EV
  charging, Eco cuts), plans every 5 min / new hour / new prices / new
  charge plan, records each hour's outcome, learns from the inverter's AI
  (`learns`, `plan_spec`, `_learn`). The house use it learns leaves out
  the power of chargers with a charge plan. It never commands the battery.
  `_plan` in steps: `_plan_hours`, `plan_battery` + `_locked`, `_plan_rows`
  (the sensor's hours), `_decide`.
- `battery_hour.py` — pure: `HourAverage`, one hour's readings (mean
  powers, meters, level, prices, quarters); `measured` (meters win),
  `quarter_prices`, `stored_kwh`. `_close_hour` turns it into the outcome.
- `solar_forecast.py` — the solar forecast per hour (`solar_by_hour`, the
  forecast sensors summed, `forecast_kwh`; `sun_times`, `local_hour`),
  used by the battery plan and the hub's solar learning.
- `inverter_learning.py` — pure: learning from the inverter's own AI.
  `InverterLearning` (the user's profiles: free name + compared strategy,
  at most 8; each profile's lessons, 60 days), `lesson` (the hour-start
  decision replayed on the real hour against what the AI did, `gain` in
  money), `patterns_of`, `suggest`, `suggestions` (none whose suggested value's
  own lessons point back by more money, `points_back`), `summarize` (plan sensor attribute
  `inverter_learning`). The page's `_inverterProfiles` and `_learningCard`
  (Apply → `number.set_value` / strategy select).
- `solar_learning.py` — pure: the solar forecast learnt from what the
  panels gave (`note_forecast`, `learn_day`, `factor` per kind of day,
  0.5-1.5 from `MIN_DAYS`, `shape`, `spread_day`, `summary`). Kept in the
  history store with `enabled`.
- `ev_plan.py` — pure: `add_charging` (chargers' planned kWh per hour).
  `PlanHour.ev_kwh` takes solar surplus first; the battery covers it only
  with `switch.powerpilot_battery_covers_ev`.
- `tools/battery_compare.py` (not in the integration) — reads the day log
  file and writes a report (HTML / JSON / Markdown) comparing the battery
  as it was, PowerPilot's hour-start decisions hour by hour from the real
  level (`hour_by_hour`, `gain` per hour; the whole-period replay kept as
  `powerpilot_period`, rough) and the hindsight plan (per quarter, one
  step per quarter); an hour with quarters (`quarters_of`) is costed per
  quarter for all three (`cost_of`, `split_stored`), an older one at the
  hour's price for all three; `--from`, `--wear-cost`; tests in `tests/test_battery_compare.py`.

### EV charging

- `ev_charge.py` — pure: PowerPilot's own EV charging (from EV Smart
  Charger). `EvSettings` (mode, target, ready by, solar charging),
  `EvCharger`, `plan_ev` (missing energy on the cheapest hours before the
  deadline, surplus hours at their effective price, else live solar
  surplus), `apply_ceiling` (the main fuse), `QuickPlan`. `shown_hours`: the
  chart's hours, never stretched by a ready time over `SHOWN_WINDOW_MAX` (48 h)
  away; `plan_expected_at`: about when a plan waiting for prices is made (the
  page's `_evReason`). Force charging
  keeps the keys `boost` / `boost_amps` / `boost_target`.
  `plan_step` (`select.powerpilot_<slug>_plan_step`, hour default /
  quarter): per quarter (only with quarter prices, `plans_quarters`)
  `planned`, `cheapest` and `Device.committed` hold quarter starts
  (`EvPlan.step_min`; `planned_hours()`, `kwh_by_hour()`, `kwh_for_battery`
  for readers that count in hours), picked by `charge_planner.pick_quarters`
  (the cheapest quarters, each new pass costs `PASS_COST`). The page:
  `_planQuarters`, `_planStepSetting`.
  `charge_planner.py` and `fuse_math.py` are EV Smart Charger's (v2.56.0)
  planner and fuse logic (the limiter with `lower_now` / `reported_at`). The hub reads the fuse (phase current
  sensors, else the grid power split evenly), shares the room between
  chargers by priority and, in Control only, sets the current (`number` /
  `input_number`) and on / off (`switch` / `input_boolean`).
- `fuse_watch.py` — pure: `BatteryBackoff` (a self-balancing battery's
  credit ends when a phase stays above the fuse for `BACKOFF_S`, 10 s),
  `PhaseWatch` (a frozen phase reading is a missing one, judged only while
  a charger draws; a healthy steady phase gets more patience; with the
  meter's power per phase (`CONF_PHASE_POWERS`, optional, `PhasePower`) a
  still current whose power moves a little is a steady load, one whose power
  went away without it is frozen). `EvControlMixin._update_fuse_limit` uses both;
  a missing phase is never guessed from the grid power.
  Each phase's direction: `fuse_math.phase_directions` (consumed power per
  phase, returned power where picked (`CONF_PHASE_EXPORTS`), else worked out
  against the grid's total; what is uncertain counts as load; without the
  powers the whole house's direction). The page shows a selling phase as 0 A
  (`_phaseLoad`); the fuse sensor's `phases` keep the sign.
  `async_shutdown_chargers` lowers running chargers in Control to their
  lowest current when Home Assistant stops (`shutdown_amps` in the history
  store gives a hand-started charge its current back);
  `charger._lower_on_stop` is a stop's backup.
- The one-tap charge plan: `switch.powerpilot_<slug>_quick_plan`
  ("Charge plan for tomorrow"): on → `hub.quick_charge_plan` →
  `QuickPlan.start` sets tomorrow's (today before 04:00) car ready, ready
  time `quick_time` (select, 10:00) and target `quick_target` (number,
  80 %); the day is given back after the ready time (`QuickPlan.update`,
  only values still as set; off → `QuickPlan.finish`), kept in the history
  store (`quick`).
- `car_full.py` — pure: is the car on the charger full. `FullWatch` per
  charger: the car's own level decides whenever it is read; else the
  charger's readings, after the car has drawn (`charging` without power
  60 s, `SuspendedEV` then `finishing` or 10 min, "complete" 60 s; never
  `SuspendedEVSE` or PowerPilot's own stop). Latched until the cable is out
  60 s (`Device._watch_car`, which also turns Force charging off then and
  keeps `TargetLatch` cleared while the car is unplugged) or
  the car draws 10 min; `holds` = no start now. `plan_ev(full=)` gives
  reason `full`: the charger is off, except with Force charging on
  (`want_a` kept, state idle, `control_steps(no_start=)`). Also the hours a
  car without a level has charged (`hours_before`: the 5 cheapest are not
  picked again). `ForceTarget`: Force charging's reached target; the switch
  stays on. All in the history store (`full`, `force`, `guests`).
- `charger_priority.py` — pure: which charger gives way first when the
  fuse runs short (`rank_chargers`: Force charging and High, then Auto by
  time left, then Normal; Read chargers excluded), `offered_room`,
  `gave_way`.
- `solar_charge.py` — pure: EV Smart Charger's Solar Surplus
  (`spare_power`, `SolarCharge`: thresholds, dead band, start / raise /
  lower delays, restart block, `IMPORT_THRESHOLD_W`).
- `charger.py` — pure: EV Smart Charger's charger status words, model
  levels (generic / Tuya) and Control's steps (`control_steps`: switch or
  start / stop buttons, number or select current, Tuya stop-set-start,
  30 s raise limit). A button press is confirmed by the readings (open
  session or > 200 W) within `BUTTON_CONFIRM_S` (180 s), at most
  `BUTTON_MAX_PRESSES` (3), then `failed` (notice `charger_no_response`)
  until the status changes; a rejection saying the charger is already
  there stops further presses (`press_rejected`); "still pending" is no
  rejection (`press_pending`). The hub runs the steps in a task.
- `car_memory.py` — pure: a car whose sensors are silent. `CarMemory` (the
  last level read, when, plus what was charged since), `ChargeCounter` (kWh
  per charger and to which car), both in the history store. The hub puts the
  estimate in the car's snapshot (`_remember_cars`, `remembered`), so the
  plan reads one level; `TargetLatch.estimated` gives way when the car
  answers. A level never read comes from the recorder at the start
  (`HistoryMixin._async_recall_cars`, `last_number`, `charged_since`).
  `cars.match_known`: silent (None) is neither home nor away.
- `cars.py` — pure: cars as devices (type `car`), the guest (`GUEST_CAR`),
  the car chosen per charger (`resolve_active`), `CarAutoSelect`,
  `GuestPick` (the guest by itself, 5 min after the plug-in, only while every
  car is `surely_away`; the earlier car back when it leaves). A silent
  location is `unknown`, never `away`. `level_state`: a plugged-in car is
  `full` or at its `target` (`EvControlMixin.level_state`,
  `Device.shown_target`; the house sensor's `devices`), shown only; the page
  words a device's state through `_stateText` / `_levelText`.
- `phases.py` — pure: per-phase values from a sensor's L1 / L2 / L3
  attributes, current from power per phase.

### Heat pump

- `heat_pump_schedule.py` — pure: `ScheduleSettings` (mode, Auto / Manual,
  run hours, Auto's price limit, outdoor limit, start / stop per weekday),
  Auto = the day's cheapest hours (`price_limit` / `max_price`: only those
  under it, the run hours are then a maximum; `price_stopped` marks the hours
  only the limit stops), Manual = windows per weekday; shown in Shadow and
  Control, never sent. The Eco settings (`eco_expensive`,
  `eco_max_hours`) live here too.
- `heat_pump_eco.py` — pure: Eco on the `eco_max_hours` most expensive
  hours of each local calendar day (`plan_eco`; the day's past hours count
  so the picks stay put; `day_counts` from `cold_eco_hours`: full from
  0 °C, none at `eco_min_outdoor_c`, by the day's mean forecast
  temperature, behind `eco_cold_limit`). `EcoControl` switches the Eco
  entity (switch / input_boolean / select / input_select / climate preset,
  `eco_command`) in Control only: counted as set once the entity shows
  Eco (else sent again every 2 min, 3 retries, then `failed` and the
  `heat_pump_eco` notice), given back only what it set (to the earlier
  state; `claimed` / `releasing` / `release_failed`, `LATE_SECONDS`; after
  a restart the entity's real state decides), Eco outside the Eco hours
  taken away and Eco already on taken over (`corrects_foreign`), Eco
  turned off by hand during an Eco hour left alone, 10 min between Eco
  periods. `eco_load_cut` / `add_cuts`: Eco hours take `eco_during_kwh`
  off the house use in the battery plan and the hours after get
  `eco_rebound_kwh` spread over `eco_rebound_hours`
  (`hub.eco_load_cuts`, `BatteryPlanner.update(eco_cut=)`).
- `eco_learning.py` — pure: what Eco gives, learnt from the day log
  (`rows_from_log`, `fit`: each clock hour's own level, the outdoor
  temperature, Eco and the hours after; `EcoLearning`, kept in the history
  store). Used only once certain (`_certain`), through `Device.eco_effect`,
  behind `switch.powerpilot_<slug>_eco_learn`; the hub looks once a day
  (`HistoryMixin._update_eco_learning`). The day log keeps the hour's
  `outdoor_c` and a device's `off` for it.
- `heat_pump_power.py` — pure: what heat pump Control controls
  (`control_type`: `eco` default / `onoff` / `both`; with `both` no Eco in
  the hours the schedule turns it off, `off_hours`) and on / off by the
  schedule (`wants_off`, `power_command`, `PowerControl`: like
  `EcoControl` with off in the place of Eco, kept under `power`). A
  failure sends the `heat_pump_power` notice.

### Notices

- `notices.py` — pure (not `notify.py`: that is a notify platform name):
  `Notifier.check(HouseView)` → notices (charging started / stopped,
  target reached / at risk, plug in, hard trip (only when a controlled
  charger was stopped) else `fuse_overload` with phase and amps from
  `hub.fuse_trip`, prices missing, charger not responding; the home
  battery: decision changed, not following the plan (the hour's decision
  and its quarters, `planner.quarter_windows`), its own state), each once,
  nothing for the state found at start; `EVENTS_OFF_BY_DEFAULT`; EN / SV
  texts. Sent to the `notify.mobile_app_*` services picked under
  Configure → Notifications, each kind behind
  `switch.powerpilot_notify_<event>`. `RecentNotices` keeps the latest 30
  (history store); also written to the logbook.
- `quiet.py` — pure: Quiet nights (`QuietNights.silences`, `silent_data`:
  no sound on iPhone, a low-importance channel on Android). A live activity's
  start can not be silenced on an iPhone: `holds_start` makes it wait.
- `live_activity.py` — pure: live activities on the phones' lock screens
  (iPhone Live Activity / Android live update through the mobile app's
  `live_update`, a fixed `tag` per case, `clear_notification` to end).
  `cards` (EV charging per charger, optionally while waiting for the
  charge plan; the battery selling / charging from the grid,
  `battery_flow`; a heat pump's Eco in Control), `LivePhone` (per phone:
  start / update / clear, EV Smart Charger's push rules, end grace,
  restart cooldown, start only at home, `tracker_of`), `payload`. Switches
  `switch.powerpilot_live_<case>` (`LIVE_SETTINGS`), sent by
  `NoticeMixin._send_live`, cleared on unload; the Settings tab's
  `_liveCard`.

### Frontend

- `frontend/powerpilot-panel.js` — the sidebar panel (plain web component,
  no build step). The entry file keeps the class's core (setup, `_render`,
  `_wire`, live values, view) and loads `frontend/panel/*.js` with its own
  `?v=&h=` query (top-level `await import`; a part imports another only
  with `${Q}`): `core.js` (constants, pure helpers, house layouts),
  `text.js` (`TEXT`), `style.js` (`STYLE`) and the methods by area as
  classes whose methods are copied onto `PowerPilotPanel.prototype`:
  `house.js` (the house picture), `chart.js` (the price chart drawer and
  its device rows, `_planChart`), `prices.js` (the Overview's price card,
  15 min, two days), `day.js` (picking a day, a past day), `energy.js`
  (cost tiles, Sankey), `controls.js` (setting rows, steppers, toggles,
  groups, `_weekPlanner` and its times: `_wpTime`, `_wireTimes`, tap to
  pick, hold for an hour at a time, set through `_setTime`; pure
  `quarterTime` / `passesMidnight` in `core.js`), `devices.js` (the device list, the automation
  card), `heat-pump.js`, `ev.js` (charger, car, fuse row), `battery.js`
  (battery settings, the inverter's AI, learning), `solar.js`,
  `simple.js` (the view, plain lines), `settings.js` (the Settings tab),
  `device-settings.js` (its groups, `_deviceSetup` per type),
  `month.js`, `device-tab.js` (also `_deviceSection`, a device's plan /
  weekly planner / what it gave by `DEVICE_SECTIONS`, shared with the
  device card), `outcome.js`, `overview.js` (the user's own Overview:
  `_overviewBody`, the edit mode `_overviewEditor` / `_wireOverview`, kept
  per HA user in the frontend user data `powerpilot_overview` with a
  browser copy; pure `overviewDefault` / `overviewCatalog` /
  `overviewLayout` / `overviewMove` in `core.js`, tested in node by
  `tests/test_panel_own_overview.py`; no redraw while a row is dragged).
  A method name is unique over
  all parts. A new part goes in `PARTS` and `tests/panel_source.py`
  (`PANEL_FILES`). Tests read the page with `panel_text()` and slice a
  method with `between` (stops at the end of its file).
- Tabs: Overview (standard: house with the main fuse row `_fuseRow`, EV
  charger cards, energy statistics with cost tiles (`_costTiles`) and
  Sankey, plan against outcome, price chart, devices; or the user's own
  cards, also device cards and the month card), one per device (or one Devices
  tab with a dropdown above three devices), Reports (Advanced: month card)
  and Settings (in groups, General first). Texts EN / SV, language from the HA user.
  The page uses EV Smart Charger's design (`STYLE` tokens on `.shell`,
  `.shell.dark` from `hass.themes.darkMode`) and `_heroCard` for every
  device's header (a level ring for chargers, cars and the battery; the
  power now for the others, solar's ring = produced against the forecast).
  The battery's plan card `_batteryPlanCard` (with the weather in the
  plan); a heat pump's manual schedule `_hpWeekCard` and the EV charger's
  `_weeklyPlanner` both draw with `_weekPlanner`. Day navigation
  (`_dayNav`) sits left with a "Now" button on any other day.
- The house picture: `HOUSE_LAYOUTS` (where each part sits and where its
  flow runs) plus a drawing method per style, `HOUSE_STYLE_KEYS` `neon`
  (default: `_neonArt`, `_neonFlow` with `nx-*` classes, `_neonCar`,
  battery `levelGauge`, `NEON_HUB`; `_isoCard` adds `neon-card`: only the
  picture sits on a dark stage, the card follows the theme like the others) and `iso`
  (`isoPt` / `isoPath`, `_isoArt`, `_isoCar`, `_isoChip` /
  `_isoChargerChip`); `_houseStyle` turns anything else into `neon`. The
  heading shows the buy price and the sell price under it, coloured by
  `_priceTone`. `_solarStrip` under the picture (produced today against
  the forecast, tomorrow's forecast, total produced). A card per EV
  charger under the house (`_chargerCard`, `_chargerInfo`, `_nextCharge`,
  `_chargeBadge`; Force charging = the charger's `boost` switch and
  numbers). Nothing moves with reduced motion.
- Spot price charts: with `select.powerpilot_price_chart_basis` on spot
  (a card: `price_basis`, `_priceBasis`) every chart's columns take the
  price sensor's `spot` per hour (`_asSpot`, `_spotMap`; quarters'
  `spot` series, `_quarterSeries`; a past day's `spot_price` from
  `price.with_spot_prices`), no sell price, own ceiling and green line,
  title "Spot price" (`_priceTitle`). Plans and costs keep the buy price.
  The house picture's heading has its own choice (`_housePriceBasis`, the
  house card's `price_basis`; spot = no sell price line). A shown spot price
  is coloured by the price sensor's `spot_level` / `spot_quarter_level`.
  Buy / Spot toggle by the price chart (`_basisToggle`: the page's select,
  Advanced only; the price card's own `_basis`, also Simple).
- The price chart: one drawer for all charts. `_priceScale` (a fixed axis
  0 to the ceiling, raised in whole steps by a higher price, Today and
  Tomorrow share it, orange top line when raised, room below 0 only for
  negative prices; pure `chartScale`), `_greenLine`, `_selected` (the
  tapped column), `_priceBars` (the columns; `inner(..., style)`),
  `_priceChart` (readout, chart, legend); used by `_priceCard`
  (Overview), `_priceDayCard` (a past day) and `_planChart` (heat pump and
  charge plan). Always calendar days (Today 00-24, Tomorrow when its
  prices exist). Tap to read, drag a finger to read (touch pointers on
  `.np-chart`; no redraw while a finger drags, `_drag` / `DRAG_HOLD_MS`;
  lifted, the readout goes back to now like a mouse leaving, only a quick
  tap, `TAP_MS` / `TAP_MOVE_PX`, stays).
  The 15 min view (`_quarterMode`, `_quarterFrame`, `_quarterLine`,
  `np-qstrip`, `_resolutionToggle`); the level line and device rows stay
  per hour. Battery quarters: per quarter outcome in the 15 min view,
  split strip and "Also charged" (`_alsoText`) in the 60 min view;
  "Covers the house + sells" (`_coversAndSells`, `_bothBar`).
- The price now sits large at the top right of the price card
  (`_nowPriceTag`; the hour's own row, `_buyNow`, never the price sensor's
  rounded state) and of each device's plan card (`_planHead`; per hour,
  as those charts are).
- Redraws: a page or card puts its content in place through `_swap` only,
  which holds the element's height until the new content is laid out
  (WebKit lays out a size container without its content first, and the
  page would jump up). Every PowerPilot setting entity (`_settingIds`) and the layout
  draw at once; live values (`_liveIds`, only what the open tab shows) at
  most every `LIVE_MS` (5 s). Add a new setting entity's id to
  `_settingIds`, or a tap on it shows late. The house view is a live card
  (`data-live-card`) fed by `powerpilot/live`: each message builds it
  again and swaps only the changed `data-part`s (`_patchLive`), a flow by
  its `data-sig`; a part that comes or goes draws the whole page. A list
  keeps its scroll position over redraws (`data-keep-scroll`).
- `frontend/powerpilot-cards.js` — dashboard cards, each a subclass of the
  panel class that draws one card and wires it with `_wire`:
  `powerpilot-heat-pump-card`, `powerpilot-charge-plan-card`
  (`chart_only`), `powerpilot-energy-card`, `powerpilot-price-card`
  (`show_plan`, its own 60 / 15 min; `two_days` + `cheapest_hours`:
  `_twoDayCard`, the hour now to the end of tomorrow in one chart with the
  n cheapest of all hours read since today 00), `powerpilot-house-card` (live,
  `style` over the page's, a device tap opens the page at its tab, the
  main fuse row only with `show_fuse`, then also in Simple),
  `powerpilot-device-card` (any device's `_deviceCard` header, a tap opens
  its tab; `below` adds the tab's own cards per `DEVICE_SECTIONS`: `schedule`
  (a heat pump's Auto / Manual, Advanced only), `plan`, `force` (a
  charger's Controls box `_evControlsCard`, shared with its tab: Stop
  charging, Force charging with current and target; in Simple without
  Stop charging),
  `week` (with `schedule` and `force` the card parts that change settings:
  PowerPilot's own, as on the tab; `week` Advanced only), `value`; a narrow card stacks by a container
  query, its weekly planner one card per day under 768 px; `_withHero` keeps the charge plan's stats as on the tab;
  `whole` shows the whole tab instead, drawn by `_deviceWhole`, which `_deviceTab` uses too: a new part of a tab
  goes there and the card follows).
  `powerpilot-fuse-card` (load balancing: `_loadBalanceCard`, the main fuse as a
  device header via the shared `_hero`, the most loaded phase in the
  circle, L1-L3 tiles, `_fuseRow(t, true, false)` under it; also in
  Simple). `_range === "today"` cuts `_planChart` to today. The cards follow the
  Home Assistant theme (`.shell.embed.ha`, `--ppx-*`) unless
  `appearance: powerpilot`; option `view` (simple / advanced / follow the
  user). Visual editors (`…-card-editor`), `window.customCards`. Display
  only, except the device card's schedule, Force charging and weekly
  planner, and with `whole` all of its tab's controls.
- `brand/` — the integration's icon (`icon.png` 256 px, `icon@2x.png`
  512 px, `icon.svg` source).

## Tests

CI (GitHub Actions) runs `pytest` on the oldest supported Home Assistant
(2023.1.7, Python 3.10, `requirements_test.txt`) and a new one (2026.10.4,
Python 3.14, `requirements_test_new.txt`: raise the package and its
constraints link together), and the browser tests in Chromium and WebKit.
Locally: `uv venv -p 3.10 .venv && VIRTUAL_ENV=.venv uv pip install -r
requirements_test.txt "setuptools<70"`, then `.venv/bin/python -m pytest -q`;
the new one the same way with `-p 3.14` and its own file.

Browser tests (`browser_tests/`, Playwright from Python): install
`browser_tests/requirements.txt` in a 3.14 venv, then `pytest browser_tests`
(`CHROMIUM_PATH` for a Chromium already there, `POWERPILOT_BROWSERS` for
webkit). `home.js` stands in for Home Assistant's frontend and refuses any
service but PowerPilot's own settings; `conftest.py` has `show(...)`.
`tests/test_whole_house.py` runs a made-up house through the real
integration and writes the houses they show (`POWERPILOT_HOUSE_DIR` keeps
them between runs). A new websocket command goes in its `_answers`, a new
card in `CARDS` (`test_cards.py`), a new tab in `_every_place`
(`test_page.py`). Made-up names only: the repository is public.

Tests live per module or topic (`tests/test_<module>.py`), not per version.
`tests/conftest.py` sets `hub.REFRESH_MIN_SECONDS` to 0 so a test sees each
state change at once; `tests/test_refresh_gate.py` tests the gate itself.

## Releases

Bump `const.VERSION` and `manifest.json`, add an entry at the top of
`CHANGELOG.md`, add the English release notes as
`.github/release-notes/vX.Y.Z.md` (first line `# PowerPilot vX.Y.Z:
title`), open a PR, merge when CI is green. After the merge the Release
workflow (`.github/workflows/release.yml`) creates the tag `vX.Y.Z` on the
merge commit and the GitHub release, and marks it as latest. It also fills in
any older version that lacks a tag; existing tags are left alone. Without a
notes file it uses the version's CHANGELOG.md section. The notes live only
in `.github/release-notes` (no copy in the project's shared files).
