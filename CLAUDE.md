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
  `select.powerpilot_inverter_profile` and the websocket
  `powerpilot/inverter_profiles`), the switches in `switch.py` (a heat
  pump's switches, `battery_covers_ev`, `debug_log`, `notify_<event>`,
  `live_<case>`, `simple_view_lock`, `solar_learning`, an EV charger's `_quick_plan`, which
  only sets the weekly planner's own settings) and an import of an export
  file (sets only these, a device mode at most Shadow). The panel may call
  `number.set_value` / `select.select_option` / `switch.turn_on` /
  `switch.turn_off` on them, and on nothing else.
- Panel layout: a device's tab holds everything for that device (heat
  pump: mode, Auto / Manual, schedule, outdoor limit, run hours; home
  battery: mode, strategy, planner settings, plan against outcome) and its
  planned run. Device tabs look as alike as possible where the function is
  the same (function before design): the same header (`_heroCard`), one
  order (the device, its plan, its direct controls, its weekly planner,
  what it gave, Settings last), a Settings card named Settings with Mode
  first, one weekly planner (`_weekPlanner`). The Overview, top to bottom: the house (with the main fuse row under
  the picture), each EV charger's card, energy statistics, plan against
  outcome, the price chart, the devices. Controls are allowed there where
  the user wants them (today each charger's card with Force charging, its
  current and target); picking a day or month is navigation. PowerPilot
  always plans (no main mode); Stop charging is on the charger's tab. The
  Reports tab (Advanced) holds the monthly report (Month / Year) and the
  report on demand. The Settings tab holds what spans devices: the
  automation on / off per device (first), view, the health card, house
  picture, price chart, battery covers EV, notifications,
  debug log, and, for administrators only, export / import and delete
  history.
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
  `.setting-group`); a setting that does nothing in the current choice is
  left out (e.g. the outdoor limit's temperature while the limit is off,
  Solar charging outside the Solar surplus profile).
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

- `__init__.py` — setup, builds the hub, creates PowerPilot's own device
  first (`_create_main_device`; the devices name it by registry id,
  `device.via_link`: `via_device_id` where Home Assistant has it, else
  `via_device`), forwards platforms, removes the registry entries of
  removed entities (`_remove_old_ev_entities`) and of removed devices,
  registers the sidebar panel (`panel_custom`, static path
  `/powerpilot_static`, `_panel_hash` over every frontend file; skipped
  when the frontend is not loaded, e.g. in tests) and the dashboard cards
  (`_async_register_cards`, `frontend.add_extra_js_url`).
- `hub.py` — `PowerPilotHub`: tracks mapped entities, re-reads prices
  (10 min, on change; the core Nord Pool service only when due,
  `price.price_read_due`; every 30 s up to 10 min while it has none, on
  Home Assistant started and on the Nord Pool service registered), builds
  snapshots, notifies entities. A state change refreshes at most every
  `REFRESH_MIN_SECONDS` (2 s, pure `refresh_gate.py`; a late change gets
  one refresh when the wait is over); while an EV charger in Control
  charges or wants to, every change refreshes at once
  (`_follow_every_change`). Buy / sell prices are worked out once per
  price read (`price.PriceCache`, `_prices_version`). Each part of a
  refresh runs in `_guard(area, what)`: a failure never stops the others
  and is logged once, then once an hour (`problems.py`); `_problem` /
  `_solved` for failures caught elsewhere. Also: settings, meters, solar,
  weather, health. The hub is split in mixins:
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
  (an EV charger's status `charger_status`: charging / connected / no_car /
  complete / offline from its status words, else idle), the migration of
  the single heat pump of v0.1-v0.7 and of solar / battery of v0.2-v0.12 to
  devices (until the list is saved, `CONF_HOUSE_DEVICES_MOVED`),
  `effective_config` (the devices back to the flat solar / battery keys
  the house reader and planner read; solar powers and forecasts summed).
- `device_reader.py` — `DeviceReader` for EV chargers, solar, the home
  battery and other devices. `heat_pump.py` — `HeatPumpReader` (pure
  helpers, `energy_to_kwh`, `power_to_w`; power from an optional current
  sensor, `power_from_current`: A × 230 V × phases × power factor, the
  heat pump's `heat_pump_phases` / `heat_pump_power_factor`; order power
  sensor, current, energy meter; `MEASURED_SOURCES`).
- `device_settings.py` — base for a device's own setting entities (kept
  over restarts, `hub.set_device_setting`).
- `device_colors.py` — pure: each heat pump's and EV charger's colour on
  the page (`PALETTE`, `free_color`, `assign_colors`).
- `config_flow.py` — name → grid meter (optional outdoor temperature
  sensor and weather entity) → price → devices (a list: add / change /
  remove; name → type → that type's entities; types heat pump, EV charger,
  car, solar, home battery (one, with its size and powers), other). The
  options flow opens with a menu: Devices (the list only), Cars, All
  settings (`house`: grid → price), Prices (`prices` → `prices_sell`: the buy and sell parts
  and the high-load window), Notifications; all store in
  `entry.options` (merged over `entry.data`), keeping what they did not
  touch. A field a device cannot do without is `vol.Required`
  (`REQUIRED_KEYS`); where one of two fields is needed both labels end in
  " *" and their descriptions say so.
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
  keeps today's known prices), `PriceCache` (`buy_quarters` /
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
- `grid_energy.py` — pure: bought and sold from the grid's optional
  import / export energy meters. `MeterDelta` turns readings into
  increases (reset, noise, jumps; keeps the entity it read, so a meter
  swap is a new start), `energy_changes` (kWh per hour from the recorder's
  sums), `energy_dashboard_grid` (the Energy dashboard's grid meters, a
  suggestion in the grid step), `DayEnergy` (a meter's increases since
  midnight: a device's Energy today), `PowerDay` (a heat pump without an
  energy meter: its measured power since midnight). Without meters the grid power is
  integrated.
- `solar_meters.py` — pure: `SolarMeter`, a solar device's produced today /
  in all from the daily sensor and / or the lifetime total, the missing one
  worked out (seeded once from statistics,
  `hub._async_seed_solar_totals`). Status attributes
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
  `powerpilot.history` / `powerpilot.days`), `pick_legacy` (an older file
  named after an entry id), `VERSIONS` / `MIGRATIONS` / `migrate` (a newer
  file raises `NewerFile`), `backup_name`. `data_store.py` — HA glue:
  `PowerPilotStore` (migrates, copies a newer or unreadable file to `.bak`
  before writing over it), `new_store`, `async_open`. Nothing is deleted
  on removing the integration; a new entry adopts the files. A test or code
  that reads the storage uses `store_key`.
- `day_history.py` — pure: history per day. `HourMeter` measures the hour
  in progress, `DayLog` keeps every finished hour per local day for 365
  days (saved after each hour and on unload) with the battery planner's
  planned / actual / saving and each decision's basis (`planned_kwh`,
  `plan_soc_start`, `plan_load_kwh`, `plan_solar_kwh`) and per quarter
  (`QUARTER_LOG_KEYS`: `q_price`, `q_sell`, `q_flows` from
  `FlowMeter.quarters`, merged over a restart). `stats_hours`
  builds hours from Home Assistant's hourly statistic means, `build_day`
  merges them (the log's hour wins from half an hour covered).
  `day_view.py` — websocket commands: `powerpilot/day`, `notices`,
  `month`, `outcome`, `health`, `report`, `inverter_profiles`,
  `delete_history` (`require_admin`).
- `lts_backfill.py` — pure: hours missing or short in the day log (Home
  Assistant down) corrected from the energy meters' hourly sums
  (`hours_to_check`: last 24 h, finished 10 min ago; only when every
  configured meter part has its sum, `missing_parts`, else retried;
  battery from the level where its meters lack statistics or contradict
  it, `with_soc_battery`, `soc_checked`; a battery without meters from
  its level, `level_battery`, the day log's levels where the planner has
  none, `level_kwh`; `apply_lts`, `fit_flows`; `repair_hours` corrects
  older such hours from the level when the day log is read). The
  hub runs it at minute 12 of each hour (`async_backfill`) and corrects the
  battery plan's outcome (`BatteryPlanner.correct_hour`,
  `savings.correct_actual`).
- `day_outcome.py` — pure: plan against outcome for the whole house per
  day. `DeviceHours` (each EV charger's / heat pump's hour: kWh, the plan
  when the hour began, Eco held in Control; `hub._device_readings`), kept
  in the day log under `devices`; `summarize` (battery saving, solar /
  house against the hour-start basis, devices, `reasons` by money).
  `hub.day_outcome`, the Overview's `_outcomeCard`.
- `history_wipe.py` — pure: delete PowerPilot's own history, all or before
  a local day. Categories `plan`, `measured`, `battery_cost`,
  `load_profile`, `notices`; never settings, devices or HA's statistics.
  `BatteryPlanner.wipe`, `hub.delete_history`, the page's `_wipeCard`
  (asks for the typed word, holds redraws while open).
- `data_transfer.py` — pure: export / import of settings and learning
  (`build_export`, `check_file` with `TransferError` codes,
  `learning_data`, `merge_config`: an entity from the file only where it
  exists here, devices by slug, returns what to pick again;
  `entity_steps`: mode capped at Shadow, `_quick_plan` left out).
  `data_transfer_view.py` — HTTP views `/api/powerpilot/export` /
  `/api/powerpilot/import` (admins), `async_import` (unload,
  `.before_import.bak`, write files, update options, set up, set
  entities). The page's `_xferCard`.
- `problems.py` — pure: `ProblemLog`, one entry per failing area
  (`failed` → `"first"` / `"repeat"` once per `REPEAT_SECONDS` / None;
  `ok`; `active` for the health card).
- `health.py` — pure: the health card. `check(HealthInput)` → findings
  (`entity_missing`, `entity_unavailable`, `no_price_sensor`,
  `prices_missing`, `tomorrow_missing`, `weather_no_forecast`,
  `notify_missing`, `meter_stalled`, `failing`; `STARTUP_GRACE_MINUTES`),
  `MeterWatch` (meters standing still while the power adds up to
  `STALL_KWH`). `hub.health`, `hub._watch_meters`.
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
- `inverter_learning.py` — pure: learning from the inverter's own AI.
  `InverterLearning` (the user's profiles: free name + compared strategy,
  at most 8; each profile's lessons, 60 days), `lesson` (the hour-start
  decision replayed on the real hour against what the AI did, `gain` in
  money), `patterns_of`, `suggest`, `suggestions` (none whose suggested value's
  own lessons point back by more money, `points_back`), `summarize` (plan sensor attribute
  `inverter_learning`). The page's `_inverterCard` and `_learningCard`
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
  surplus), `apply_ceiling` (the main fuse), `QuickPlan`. Force charging
  keeps the keys `boost` / `boost_amps` / `boost_target`.
  `charge_planner.py` and `fuse_math.py` are EV Smart Charger's (v2.56.0)
  planner and fuse logic, verbatim. The hub reads the fuse (phase current
  sensors, else the grid power split evenly), shares the room between
  chargers by priority and, in Control only, sets the current (`number` /
  `input_number`) and on / off (`switch` / `input_boolean`).
- The one-tap charge plan: `switch.powerpilot_<slug>_quick_plan`
  ("Charge plan for tomorrow"): on → `hub.quick_charge_plan` →
  `QuickPlan.start` sets tomorrow's (today before 04:00) car ready, ready
  time `quick_time` (select, 10:00) and target `quick_target` (number,
  80 %); the day is given back after the ready time (`QuickPlan.update`,
  only values still as set; off → `QuickPlan.finish`), kept in the history
  store (`quick`).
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
- `cars.py` — pure: cars as devices (type `car`), the guest (`GUEST_CAR`),
  the car chosen per charger (`resolve_active`), `CarAutoSelect`.
- `phases.py` — pure: per-phase values from a sensor's L1 / L2 / L3
  attributes, current from power per phase.

### Heat pump

- `heat_pump_schedule.py` — pure: `ScheduleSettings` (mode, Auto / Manual,
  run hours, outdoor limit, start / stop per weekday), Auto = the day's
  cheapest hours, Manual = windows per weekday; shown in Shadow and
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
  classes whose methods are copied onto `PowerPilotPanel.prototype`
  (`house.js`, `prices.js`, `settings.js`, `devices.js`, `month.js`,
  `device-tab.js`, `outcome.js`). A new part goes in `PARTS` and
  `tests/panel_source.py` (`PANEL_FILES`). Tests read the page with
  `panel_text()`.
- Tabs: Overview (house with the main fuse row `_fuseRow`, EV charger
  cards, energy statistics with cost tiles (`_costTiles`) and Sankey, plan
  against outcome, price chart, devices), one per device (or one Devices
  tab with a dropdown above three devices), Reports (Advanced: month card)
  and Settings (automation card `_autoCard` first). Texts EN / SV, language from the HA user.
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
  `.np-chart`; no redraw while a finger drags, `_drag` / `DRAG_HOLD_MS`).
  The 15 min view (`_quarterMode`, `_quarterFrame`, `_quarterLine`,
  `np-qstrip`, `_resolutionToggle`); the level line and device rows stay
  per hour. Battery quarters: per quarter outcome in the 15 min view,
  split strip and "Also charged" (`_alsoText`) in the 60 min view;
  "Covers the house + sells" (`_coversAndSells`, `_bothBar`).
- Redraws: every PowerPilot setting entity (`_settingIds`) and the layout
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
  main fuse row only with `show_fuse`, then also in Simple).
  `_range === "today"` cuts `_planChart` to today. The cards follow the
  Home Assistant theme (`.shell.embed.ha`, `--ppx-*`) unless
  `appearance: powerpilot`; option `view` (simple / advanced / follow the
  user). Visual editors (`…-card-editor`), `window.customCards`. Display
  only.
- `brand/` — the integration's icon (`icon.png` 256 px, `icon@2x.png`
  512 px, `icon.svg` source).

## Tests

CI (GitHub Actions) runs `pytest` with
`pytest-homeassistant-custom-component==0.12.49` (Home Assistant 2023.1.7).
Locally (about two minutes): `uv venv -p 3.10 .venv && VIRTUAL_ENV=.venv uv
pip install -r requirements_test.txt "setuptools<70"`, then
`.venv/bin/python -m pytest -q`.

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
