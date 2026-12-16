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
  command to a device, except an EV charger in the mode Control (decided by
  the maintainer for v0.16.0: the charger's current and on / off only) and
  a heat pump in the mode Control (decided by the maintainer for v0.35.0:
  only its user-picked Eco entity, on the day's most expensive hours (since
  v0.41.0; before, expensive hours the home battery could not cover); since v0.39.0, also by the maintainer's decision, its
  user-picked on / off entity outside its run hours, only when the control
  type `select.powerpilot_<slug>_control_type` says On / off or Both; the
  default is Eco only, since a heat pump cannot be turned off in winter).
  Control code lives behind a per device mode (Read / Shadow /
  Control) that defaults to Read. The home battery never offers Control.
  Reason: the battery's warranty. The battery strategy "Inverter's own AI"
  is Read (v0.69.0): no plan decision, no plan notices; PowerPilot plans in
  the background with the inverter profile's strategy and learns from it.
  Since v0.70.0 that plan is shown in the price chart as "PowerPilot's
  suggestion" (plan sensor `suggestion`, `suggestion_action`; state stays
  unknown so no notice follows it).
- PowerPilot's own settings (planner and heat pump number entities,
  `number.py`; mode / schedule / time selects, `select.py`; a heat pump's
  switches, `switch.powerpilot_battery_covers_ev` and
  `switch.powerpilot_debug_log`, `switch.powerpilot_notify_<event>`,
  `switch.powerpilot_simple_view_lock`, `switch.py`; the inverter
  profiles, `select.powerpilot_inverter_profile` and the websocket
  `powerpilot/inverter_profiles`, v0.69.0; an EV charger's
  `switch.powerpilot_<slug>_quick_plan`, `switch.py`, v0.79.0 (a button in
  v0.77.0), which only sets the weekly planner's own settings;
  `switch.powerpilot_solar_learning`, v0.85.0; `number.powerpilot_price_chart_ceiling`, v0.88.0; `number.powerpilot_price_chart_green_line`, v0.90.0; an import of an export
  file, v0.87.0, which sets only these and caps a device mode at Shadow)
  are not device control: the panel may call
  `number.set_value` / `select.select_option` / `switch.turn_on` /
  `switch.turn_off` on them, and on nothing else.
- Panel layout (v0.11.0): a device's tab holds everything for that device
  (heat pump: mode, Auto / Manual, schedule, outdoor limit, run hours; home
  battery: mode, planner settings, plan against outcome) and its planned
  run. The Overview shows only whole-house results (flows, price chart,
  when each device is planned to run); its only controls are the
  automation on / off switches per device (v0.20.0, the user's exception),
  and each EV charger's card with Force charging, its current and target
  (v0.72.0, the user's exception; no strategy line on the Overview since
  v0.72.0). The main mode PowerPilot AI / Manual and Manual's charger
  buttons are gone (v0.73.0): PowerPilot always plans; Stop charging is on
  the charger's tab. The
  battery strategy ("PowerPilot AI") is on the Settings tab (v0.44.0). The Settings
  tab holds only what spans devices (view, battery strategy, house picture,
  battery covers EV, notifications, debug log, export / import (v0.87.0)
  and delete history (v0.68.0), both administrators only, and the health
  card on top, v0.92.0).
- Simple / Advanced view (v0.66.0): per Home Assistant user (frontend user
  data `powerpilot_view`; no choice = Advanced for admins, Simple else).
  Simple: house, each EV charger's card, price chart (60 min; the price now
  green / red by its level, no words, v0.74.1), one plain line per device with its automation
  on / off; Settings holds only the view. `switch.powerpilot_simple_view_lock`
  holds non-admins on Simple without on / off switches. A new page part
  belongs to Advanced unless it is plain enough for the family.
- Modular (v0.13.0): nothing needs solar or a battery. The base setup is
  the price sensor (needed for the price chart) and optionally the grid /
  main fuse meter; solar panels, the home battery and everything else are
  devices. The page and the planners show / run only what exists. Solar
  without a battery is a common, first-class case.
- When we make a change, include everything in the change backlog (user
  rule; the backlog lives in project memory).
- Mode per device: Read (default) / Shadow. Control is offered for EV
  chargers (`EV_MODES_OFFERED`) and heat pumps (`HP_MODES_OFFERED`, Eco
  only); the battery uses `DEVICE_MODES_OFFERED` (no Control). The panel never calls a device
  service itself; Control is carried out by the hub.
- Fixed facts (battery size, charge / discharge power) belong in the config
  flow; settings that change over time are number / select / switch
  entities. Home Assistant 2023.1 has no `time` platform: times are selects
  with 15-minute options.
- Every brand keeps its own Home Assistant integration; PowerPilot only reads
  their entities and lets the user pick them in the config flow.
- Code, comments, README, changelog and release notes in English. UI texts
  EN and SV (`strings.json`, `translations/en.json`, `translations/sv.json`).
- Keep logic that can be pure in pure modules (`heat_pump.py` helpers) and
  test it without Home Assistant.

## Layout

- `__init__.py` — setup, builds the hub, creates PowerPilot's own device
  first (v0.83.1, `_create_main_device`: the devices name it by registry id,
  `device.via_link`: `via_device_id` where Home Assistant has it, else
  `via_device`), forwards platforms, registers the
  sidebar panel (`panel_custom`, static path `/powerpilot_static`; skipped
  when the frontend is not loaded, e.g. in tests)
- `hub.py` — `PowerPilotHub`: tracks mapped entities, re-reads prices
  (10 min, on change; the core Nord Pool service only when due,
  `price.price_read_due`), builds snapshots, notifies entities. A state
  change refreshes at most every `REFRESH_MIN_SECONDS` (2 s, pure
  `refresh_gate.py`, a late change gets one refresh when the wait is over);
  while an EV charger in Control charges or wants to, every change refreshes
  at once (`_follow_every_change`). Buy / sell prices are worked out once per
  price read (`price.PriceCache`, `_prices_version`). Split in three
  (v0.61.0): `device.py` (`Device`, `CarChoice`: one device's reader,
  settings, plans and a charger's charging state; the platforms import
  `Device` from here), `ev_control.py` (`EvControlMixin`: EV chargers,
  cars, the main fuse, Control's charger steps) and `heat_pump_control.py`
  (`HeatPumpControlMixin`: Eco hours, Eco and on / off Control,
  `CONTROL_STARTUP_GRACE_SECONDS`). `PowerPilotHub` keeps setup, prices,
  refresh, history, day log, statistics correction and notices. Each part
  of a refresh runs in `hub._guard(area, what)` (v0.92.0): a failure never
  stops the others and is logged once, then once an hour (`problems.py`);
  `_problem` / `_solved` for failures caught elsewhere. A test
  that fakes the clock patches `time` in all four modules
- `house.py` — grid / solar / battery reader and flow math (pure helpers)
- `price.py` — buy and sell prices from their parts
  (`PriceSettings`: buy = spot × (1 + VAT) + markup + grid fee (high / low
  load) + energy tax, all with VAT; sell = spot + grid benefit (high / low
  load) + sell addition; `PeakWindow` months / weekdays / hours / Swedish
  holidays, Ellevio's by default; `price_settings` reads the entry and
  turns the old addition into the markup until Prices is saved), levels,
  chart snapshot, `keep_known_prices` (an empty read keeps today's known prices);
  `price_source.py` (from EV Smart Charger, tests in
  `tests/test_price_source.py`) reads the sensor: hourly prices and, where
  the sensor has them, quarter-hour prices (v0.65.0, `quarter_prices`,
  `async_read_price_points`; `PriceCache.buy_quarters` / `sell_quarters`,
  `price.quarter_series` → the price sensor's compact `quarters` and
  `quarter_price`; tests in `tests/test_quarter_prices.py`). The hub
  re-reads every 30 s (up to 10 min), on Home Assistant started and on the
  Nord Pool service registered while it has no prices at start
- `problems.py` — pure (v0.92.0): `ProblemLog`, one entry per failing
  area (`failed` → `"first"` log in full / `"repeat"` once per
  `REPEAT_SECONDS` / None; `ok`; `active` for the health card)
- `health.py` — pure (v0.92.0): the Settings tab's health card.
  `check(HealthInput)` → findings (`entity_missing`, `entity_unavailable`,
  `no_price_sensor`, `prices_missing`, `tomorrow_missing`,
  `weather_no_forecast`, `notify_missing`, `meter_stalled`, `failing`;
  `STARTUP_GRACE_MINUTES`), `MeterWatch` (a metered part whose meters stand
  still while its power adds up to `STALL_KWH`). `hub.health`,
  `hub._watch_meters`, websocket `powerpilot/health` (`day_view.py`), the
  panel's `_healthCard` (`panel/outcome.js`)
- `day_outcome.py` — pure (v0.92.0): plan against outcome for the whole
  house per day. `DeviceHours` (each EV charger's / heat pump's hour: kWh
  from its power, the plan when the hour began (`plan_kwh` / `plan_eco`),
  Eco held in Control; `hub._device_readings`), kept in the day log under
  `devices` (`clean_devices`, `merge_devices`, `without_plan`);
  `summarize` (battery saving, solar / house against the hour-start basis,
  devices, `reasons` by money). `hub.day_outcome`, websocket
  `powerpilot/outcome`, the Overview's `_outcomeCard` under Energy
  statistics (the same day)
- `debug_log.py` — pure debug log to a file (like EV Smart
  Charger): `<config>/powerpilot_logs/<date>.log` (v0.86.0, `move_logs`
  moves the old `custom_components/powerpilot/logs` files), 14 days, written
  from a `QueueListener` thread, HA's log keeps its level;
  `switch.powerpilot_debug_log` turns it on (restored before the first
  price read)
- `load_profile.py` — pure house-use estimate per clock hour (24 values
  plus a shared average), kept in the history file over restarts (v0.86.0; was the plan sensor). It also keeps the outdoor temperature each hour was learnt at and
  one heating slope (kW per °C colder, fitted on each hour's surprise,
  fading, only once enough varied hours are seen); `estimate(hour, temp)`
- `weather.py` — pure: outdoor temperature per hour ahead from a weather
  entity's forecast (hourly / 3-hourly, else daily high-low middle), the
  temperature now where it does not reach. The hub reads the
  `forecast` attribute or `weather.get_forecasts` (newer HA), every 30 min
- `solar_surplus.py` — pure: surplus per hour (solar forecast
  minus house use), effective price for a load (the surplus part at the
  spot price), `SolarDay` (solar used at home / sold today and their
  worth), `HourlyLoad` (house use learnt without a battery planner),
  `PowerWhileRunning`, `split_export` (export is solar only
  up to what the solar has left after the house, the rest the battery's)
  and `BatteryDay` (the battery used at home / sold today).
  The forecast spread is `battery_plan.solar_by_hour`
- `history.py` — pure: what is learnt and counted, kept over a
  restart in HA storage (`powerpilot.history`, see `data_files.py`; since
  v0.86.0 also the battery planner's learning, key `planner`, and the solar
  meters, `solar_meters`): the hub's
  `HourlyLoad` (with the hour in progress), the day counters (solar /
  battery / grid, same day only), each heat pump's `PowerWhileRunning` and
  each charger's `TargetLatch`. The hub asks for a save at most once a
  minute (a delayed save restarts its timer on every call) and saves on
  unload
- `data_files.py` — pure (v0.86.0): PowerPilot's storage files have fixed
  names (`store_key`: `powerpilot.history` / `powerpilot.days`; was
  `legacy_key` with the entry id), `pick_legacy` (this entry's old file,
  else the newest an earlier entry left), `VERSIONS` / `MIGRATIONS` /
  `migrate` (a newer file raises `NewerFile`), `backup_name`.
  `data_store.py` — HA glue: `PowerPilotStore` (migrates, copies a newer or
  unreadable file to `.bak` before writing over it), `new_store`,
  `async_open` (adopts and removes the old file). Nothing is deleted on
  removing the integration; a new entry adopts the files. A test or code
  that reads the storage uses `store_key`
- `day_history.py` — pure: history per day. `HourMeter`
  measures the hour in progress (bought / sold kWh and money, solar, house,
  battery, level), `DayLog` keeps every finished hour per local day for 365
  days (HA storage `powerpilot.<entry>.days`, saved after each hour and on
  unload), with the battery planner's planned / actual / saving for the
  hour. `stats_hours` builds hours from Home Assistant's hourly statistic
  means (price and house sensors, grid / solar / battery meters; bought and
  sold estimated), `build_day` merges them (the log's hour wins from half an
  hour covered). `day_view.py` — websocket command `powerpilot/day`
  (`date`), reads the recorder's statistics (`statistics_during_period`,
  hourly mean, powers in W; nothing without the recorder)
- `grid_energy.py` — pure: bought and sold from the grid's
  optional import / export energy meters (`grid_import_energy` /
  `grid_export_energy`, kWh, total_increasing). `MeterDelta` turns
  readings into increases (reset, noise and jumps handled; last reading
  kept in the history store, same day only), `energy_changes` gives kWh per
  hour from the recorder's hourly sums for past days and
  `energy_dashboard_grid` reads the Energy dashboard's grid meters (a
  suggestion in the grid step). v0.83.0: `MeterDelta` keeps the entity it
  read (a reading of another entity is a new start, never energy) and
  `DayEnergy` adds up a meter's increases since midnight (a device's
  Energy today sensor). Without meters the grid power is
  integrated as before
- `notices.py` — pure (not `notify.py`: that is a notify platform
  name): `Notifier.check(HouseView)` → notices (charging started / stopped,
  target reached, target at risk, plug in, hard trip (only when a
  controlled charger was stopped; else `fuse_overload`, phase and amps from
  `hub.fuse_trip`, v0.75.0), prices missing,
  charger not responding to its buttons; the home battery: plan decision changed, not following the plan,
  its own state, `BatteryView`), each once, nothing for the state found at
  start; `EVENTS_OFF_BY_DEFAULT` start off; EN / SV texts. The hub sends
  them to the `notify.mobile_app_*` services picked under Configure →
  Notifications (`CONF_NOTIFY_SERVICES`), each kind behind
  `switch.powerpilot_notify_<event>`. The battery notices follow the hour's decision (v0.67.0; the quarters
  it moves in, `planner.quarter_windows`, are named; resting in the
  others is no mismatch). `RecentNotices` keeps
  the latest 30 notices of the kinds that are on (in the history store),
  the hub also writes them to the logbook and `day_view.py` serves them as
  `powerpilot/notices` for the Settings tab
- `energy_flow.py` — pure: where the energy went for the
  Overview's energy statistics (Sankey). `split` (the house takes solar,
  then the battery, then the grid; the battery charges from solar's
  leftover, then the grid; sold is solar's leftover, then the battery's),
  `FlowMeter` (sums each part per 5-minute bucket and splits each bucket;
  owned by `HourMeter`, kept in the day log as `flow_<source>_<target>`),
  `hour_flows` / `day_flows` (an hour without its own split is split on
  its hourly amounts). Today: `sensor.powerpilot_house` `flows_today`; a
  past day: the day view's `flows`
- `history_wipe.py` — pure (v0.68.0): delete PowerPilot's own
  history, all or before a local day (`clean_request`, `wipe_day_log`:
  the logged hours (`measured`) or only their plan keys (`plan`),
  `wipe_days`, `wipe_timed`). Categories `plan`, `measured`,
  `battery_cost`, `load_profile`, `notices`; never settings, devices or
  HA's statistics (past days rebuild from them, outcome without plan).
  `BatteryPlanner.wipe`, `hub.delete_history`, websocket
  `powerpilot/delete_history` (`require_admin`, in `day_view.py`); the
  page's `_wipeCard` asks for the typed word and holds redraws while open
- `inverter_learning.py` — pure (v0.69.0): learning from the inverter's
  own AI. `InverterLearning`: the user's profiles (free name + compared
  strategy, `PROFILE_STRATEGIES`, at most 8, default "Profit Max"), the
  active one and each profile's lessons (60 days), kept in the history
  store (`inverter`). `lesson(HourFacts, spec, stored_value)`: the
  hour-start decision replayed from the real start level on the real hour
  (`replay_hour`) against what the AI did (`ai_stored`, `ai_direction`),
  `gain` in money (AI better = +). `patterns_of`, `suggest` (min spread,
  max cycles, wear cost, strategy; `SUGGEST_*`), `summarize` (plan sensor
  attribute `inverter_learning`; `needs_data` until `MIN_HOURS` /
  `MIN_DAYS` on today's settings). `BatteryPlanner.learns` / `plan_spec` /
  `_learn` (at hour close), `hub.inverter_profiles`, select
  `select.powerpilot_inverter_profile` (options = names), websocket in
  `day_view.py`; the page's `_inverterCard` (form state in
  `this._profileEdit`, holds redraws while open) and `_learningCard`
  (Apply → `number.set_value` / strategy select / profile strategy)
- `quarter_outcome.py` — pure (v0.71.0): what the battery did per
  quarter. `QuarterMeter` (on `battery_plan._HourAverage.quarters`) sums
  charge / discharge (each on its own), import / export / solar per quarter
  from the power and the meters; `quarter_actions`, `also_moved`,
  `quarter_saving` / `quarter_charge` (the hour's saving and the battery
  cost's charging per quarter price, only when every quarter is measured,
  `full`), `learning_parts` (→ `inverter_learning.quarter_costs`),
  `history_fields` (history / day log keys `actual_q`, `charged_kwh`,
  `discharged_kwh`, `also`, plan history `soc_q`). The page: per quarter
  outcome in the 15 min view, split strip + "Also charged" readout
  (`_alsoText`) in the 60 min view, level line per quarter
- `solar_learning.py` — pure (v0.85.0): the solar forecast learnt from
  what the panels gave. `SolarLearning`: `note_forecast` (the last value
  before 06:00, else the first later), `learn_day` (the day log's solar per
  clock hour against it), `factor` (real / forecast per kind of day
  dull / mixed / clear, age-weighted, 0.5-1.5, from `MIN_DAYS` 7), `shape`
  (per clock hour against the sine), `spread_day` (the corrected day over
  the hours; today from 10:00 also by the day so far), `summary` (house
  sensor `solar_learning`). Kept in the history store (`solar_learning`,
  with `enabled`)
- `data_transfer.py` — pure (v0.87.0): export / import of settings and
  learning. `build_export` (setup without `name`, setting entities by
  unique-id suffix, history / day log with versions), `check_file`
  (`TransferError` codes), `learning_data` (migrated), `merge_config` (an
  entity / notify service from the file only where it exists here, else
  this house's pick; devices by slug; returns what to pick again),
  `entity_steps` (mode capped at Shadow, `_quick_plan` left out),
  `service_call`. `data_transfer_view.py` — HTTP views
  `/api/powerpilot/export` / `/api/powerpilot/import` (admins; `check=1`,
  `parts=`), `async_import` (unload, `.before_import.bak`, write files,
  update options, set up, set entities), websocket `powerpilot/report`.
  The page's `_xferCard` (state `this._xfer`) and `_reportForm` (state
  `this._report`, in `_monthCard`), downloads via `_download`
- `period_report.py` — pure (v0.87.0): the report on demand.
  `period_bounds` (this / last month, custom up to `MAX_DAYS`),
  `period_summary` (on `month_report.summarize_days`; grid, solar, battery
  from the day log's hours), `report_csv` (`;` + decimal comma in Swedish,
  BOM), `report_html` (print / PDF); `hub.period_report`
- `report_control.py` — `ReportMixin` of the hub (v0.85.0): solar learning
  (`solar_forecast_by_hour`, the only solar forecast the hub and the
  battery plan use, `BatteryPlanner.solar_source`; `_update_solar_learning`,
  `async_backfill_solar_learning` from the recorder's history), EV charger
  sessions (`_update_ev_sessions`, `_end_session`, only chargers with a
  status sensor, booked only in Control), Eco's estimate per hour
  (`_note_eco_hours`, `_book_eco_hour`), `month_report`, `month_saving` and
  the 1st-of-month notice (`_send_month_notice`)
- `solar_meters.py` — pure (v0.86.0): `SolarMeter`, a solar device's
  produced today / in all from the daily sensor (`solar_energy_today`) and
  / or the lifetime total (`device_energy`), the missing one worked out
  (today = the total's increase since midnight, `DayEnergy`; total =
  the daily sensor's increases reading to reading, seeded once from its
  statistics sum, `hub._async_seed_solar_totals`). `Device.solar_meter`,
  status attributes `produced_today_kwh` / `produced_total_kwh`, the
  panel's `_solarStrip`; kept in the history store (`solar_meters`)
- `ev_saving.py` — pure (v0.85.0): a charging session against charging at
  once from the plug-in at full power (`EvSession`, `at_once`,
  `session_saving`; solar surplus = export + the car's draw, at most the
  solar, costs the sell price on both sides)
- `month_report.py` — pure (v0.85.0): `SavingsLedger` (per day and device:
  `saving`, `shadow`, `kwh`; `reported` month), `month_summary` (battery
  from the day log's `saving_actual`, devices from the ledger, solar worth
  from `flow_worth`, never in the total), `months_offered`, `notice_due`.
  `sensor.powerpilot_month_saving`, websocket `powerpilot/month`
  (`day_view.py`; each day with `seen`, `battery`, `devices`, v0.89.0),
  the Overview's `_monthCard` (v0.89.0: Month / Year with arrows,
  `_monthCalendar` a day grid Monday to Sunday with the day's amount,
  green / red, tap or mouse reads the day; `_yearCard` the months'
  totals), the Simple view's
  `_simpleMonthCard`, notice `monthly_report`
- `battery_energy.py` — pure: kWh in the home battery from its
  level and size (`stored_kwh`, `usable_kwh`, `with_energy`)
- `planner.py` — pure battery planner (dynamic programming over the stored
  energy), solar spread, saving, outcome classification; an
  hour is judged against its decision from when it began (`hour_start_plan`);
  the strategy (`self_use` / `balanced` / `profit`): the
  selling strategies may export battery energy at the sell price less
  `wear_cost`, Balanced Energy only above `reserve_soc`. Quarter prices
  (v0.65.0, `PlanHour.quarters`): one decision per hour, its energy split
  over the quarters (`split_quarters`: cheapest kWh in, most valuable out,
  a quarter of the power each), each quarter costed at its own prices
  (`hour_flows`, `idle_cost`, `plan_cost`), `PlannedHour.quarter_kwh`,
  `remaining_quarters` for the hour now, `quarter_action` for the decision
  now (the plan sensor's state). v0.91.0: `battery_to_house` (the battery's kWh to
  the house in a planned hour; plan hours `battery_house_kwh`, history
  `plan_house_kwh` / `plan_sold_kwh`); the page names an hour that does both
  "Covers the house + sells" with a split bar (`_coversAndSells`, `_bothBar`)
- `hour_lock.py` — pure: the hour's locked battery decision. The
  hour now is planned only for the minutes left (`planner.remaining_hour`,
  `plan_battery(first_fraction=)`); its first decision stands for the rest
  of the hour unless the battery is full / empty, a setting or the hour's
  price changed, or the new decision saves `LOCK_MIN_GAIN` (1 kr) more than
  a plan held to it (`plan_battery(first_action=)`).
  `BatteryPlanner._locked` applies it, so the notices follow it. A locked discharge is compared with `cover_first_hour` (the
  battery delivers exactly the house's need in the minutes left, then the
  rest planned from that level), not a whole level step. v0.67.0: full / empty
  break the lock only in the locked direction at the real level
  (`LIMIT_MARGIN`); a locked charge with no level step left in the minutes
  left stands (`fits_no_step`, `as_locked`)
- `live.py` — pure: `live_values` (house powers, battery level,
  each device's power), `LIVE_SECONDS` (1). `live_view.py` — websocket
  subscription `powerpilot/live`: on every change of `hub.live_entities()`,
  at most once a second, sends `hub.live_values()` (meters read again,
  nothing planned or written; `live_power_w` on the readers)
- `battery_plan.py` — `BatteryPlanner`: feeds the planner from Home
  Assistant (level, total prices, house-use estimate, solar forecast,
  planned EV charging), plans every 5 min / new hour / new prices / new
  charge plan, records each hour's outcome. The house use it learns leaves
  out the power of chargers with a charge plan. Shadow mode only: it never
  commands the battery
- `ev_plan.py` — pure: `add_charging` (chargers' planned kWh per hour
  added up). The battery plan counts each charger's own charge plan
  (Shadow / Control, `hub._ev_charging`). `PlanHour.ev_kwh` takes solar surplus first; the battery covers it
  only with `BatterySpec.covers_ev` (`switch.powerpilot_battery_covers_ev`)
- `ev_charge.py` — pure: PowerPilot's own EV charging, brought in
  from EV Smart Charger. `EvSettings` (mode, target level, ready by, solar
  charging), `EvCharger` (phases, min / max A, car battery size),
  `plan_ev` (missing energy on the cheapest hours before the deadline,
  surplus hours at their effective price, else live solar surplus) and
  `apply_ceiling` (the main fuse). v0.72.0: Boost is called Force charging
  (keys `boost` / `boost_amps` / `boost_target` kept); the old Force, Force
  off at unplug and the Boost schedule are removed (`_OLD_EV_KEYS`). `charge_planner.py` and `fuse_math.py`
  are EV Smart Charger's (v2.56.0) planner and fuse logic, verbatim. The
  hub reads the fuse (phase current sensors, else the grid power split
  evenly), shares the room between chargers by priority
  (`charger_priority.py`) and, in Control
  only, sets the current (`number` / `input_number`) and on / off
  (`switch` / `input_boolean`)
- The one-tap charge plan — v0.77.0 (a button), v0.79.0 a switch per EV
  charger "Charge plan for tomorrow" (`switch.powerpilot_<slug>_quick_plan`,
  `switch.QuickPlanSwitch`, for a dashboard; the old button's registry entry
  is removed in `__init__._remove_old_ev_entities`): on →
  `hub.quick_charge_plan` → `ev_charge.QuickPlan.start` sets tomorrow's (today before 04:00,
  `quick_plan_deadline`) car ready, ready time `quick_time` (select, 10:00)
  and target `quick_target` (number, 80 %); `Device.update_ev` gives the
  day back after the ready time (`QuickPlan.update`, only values still as
  set; off → `QuickPlan.finish` at once), kept in the history store
  (`quick`). Tests `tests/test_quick_plan.py`
- `charger_priority.py` — pure: which charger gives way first
  when the fuse runs short. `rank_chargers` (Force charging and High, then
  Auto by time left to the ready time, then Normal; Read chargers
  excluded), `CarSettings` (a car's priority), `offered_room`,
  `gave_way`. The hub gives the room in that order and leaves Read
  chargers' current in the house load
- `phases.py` — pure: per-phase values from a sensor's L1 / L2 /
  L3 attributes (`phase_attributes`, EV Smart Charger's names), current
  from power per phase. Read for the charger's power and current, the main
  fuse's phase current and the home battery's power
- `entity_names.py` — pure: Swedish entity names
  (`localize_entities`, called by each platform before adding)
- `cars.py` — pure: cars as devices (type `car`: level, charge
  limit, battery size, location, connection), the guest (`GUEST_CAR`,
  always there), the car chosen per charger (`resolve_active`) and
  automatic selection (`CarAutoSelect`, `pick_charger`)
- `solar_charge.py` — pure: EV Smart Charger's Solar Surplus.
  `spare_power` (sold + the car's draw + the battery's charging, unless
  "home battery first up to" holds it), `SolarCharge` (6.5 / 5.5 A per
  phase plus the start offset, dead band, 60 s start / raise one level at a
  time, 30 s lower / stop, 120 s dead band start and restart block). The
  hub feeds `plan_ev(solar_a=...)` and resets it when something else decides
- `charger.py` — pure: EV Smart Charger's charger status words
  (no car, complete, session open / closed), model levels (generic / Tuya)
  and Control's steps (`control_steps`: switch or start / stop buttons,
  number or select current, Tuya stop-set-start, 30 s raise limit, no
  rejected presses). Buttons only (v0.63.0): a press is confirmed by the
  readings (`_reads`: open session or > 200 W), the pressed state counts
  until then for `BUTTON_CONFIRM_S` (180 s), at most `BUTTON_MAX_PRESSES`
  (3) in a row, then `failed` (notice `charger_no_response`) until the
  status changes; a rejection saying the charger is already there
  (`rejection_state`) stops further presses (`press_rejected`); a press
  still pending (`press_pending`, OCPP "Command ... is still pending",
  v0.84.0) is no rejection: logged at info, the readings decide. The hub
  runs the steps in a task
- `heat_pump.py` — generic heat pump reader (`HeatPumpReader`, pure helpers)
- `heat_pump_eco.py` — pure: Eco on the `eco_max_hours` most
  expensive hours of each local calendar day (`plan_eco`: any
  battery, the day's past hours count so the picks stay put; `cover_share`
  stays only for the battery plan's `covered`). `EcoControl` switches the Eco control entity
  (`heat_pump_eco_control`: switch / input_boolean / select / input_select
  / climate preset, `eco_command`) in Control only: sets Eco when wanted
  and not in Eco, counts it as set only once the entity shows Eco
  (else sent again every 2 min, 3 retries, then `failed` and the
  `heat_pump_eco` notice), gives back only what it set (to the earlier
  state, kept in the history store), leaves Eco turned off by hand after
  it was seen alone for the period, 10 min between Eco periods. The claim on a sent Eco (`claimed`, stored as `owned`) lasts until
  the entity is seen out of Eco: the give back is confirmed and retried
  like Eco on (`releasing`, then `release_failed` and a notice), a late Eco
  after the period is still given back (`LATE_SECONDS`) and after a restart
  the entity's real state decides (Eco outside the hours given back, a
  missing Eco in them sent again). Control corrects Eco whoever set it: Eco outside the Eco hours
  is taken away also when PowerPilot did not set it, Eco already on in an
  Eco hour is taken over (`corrects_foreign`; off for `PowerControl`); only
  Eco turned off by hand during an Eco hour is left alone. The hub waits
  `CONTROL_STARTUP_GRACE_SECONDS` (30) after setup before heat pump
  Control acts. The hub runs it after the battery plan (`_update_eco`).
  `eco_load_cut` / `add_cuts`: Eco hours take `eco_during_kwh` (0.2) off
  the house use in the battery plan, and the hours after each Eco period
  get more (v0.71.0: `eco_rebound_kwh`, 0.5 in all, spread over
  `eco_rebound_hours`, a cut below zero; was less the hour after, `eco_after_kwh`); the hub feeds the round before's Eco hours of heat
  pumps in Control (`hub.eco_load_cuts`, `BatteryPlanner.update(eco_cut=)`),
  `covered` is judged on the use before the cut
- Fewer Eco hours when it is cold (v0.85.0): `heat_pump_eco.cold_eco_hours`
  (full from 0 °C, none at `eco_min_outdoor_c`, a straight line between, by
  the day's mean forecast temperature, `weather.day_means`,
  `hub.day_mean_temps`), `plan_eco(day_counts=)`; settings
  `eco_cold_limit` (switch, off) and `eco_min_outdoor` (number); the page's
  `_ecoColdSettings`
- `heat_pump_power.py` — pure: what heat pump Control controls
  (`control_type`: `eco` default / `onoff` / `both`, `controls_eco`,
  `controls_onoff`; with `both` no Eco in the hours the schedule turns
  it off, `off_hours` → `plan_eco(off_hours=)`, v0.66.0) and on / off by
  the schedule: `wants_off` (the
  schedule says off and the hour has a price), `power_command` (switch /
  input_boolean, climate HVAC mode off and back), `PowerControl`
  (`EcoControl` with off in the place of Eco: confirm, retries, hand
  changes left alone, given back only when PowerPilot turned it off, kept
  in the history store under `power`). The hub runs it after Eco
  (`_control_power`); a failure sends the `heat_pump_power` notice
- `battery_cycles.py` — pure: home battery cycles per day
  (energy taken out over the battery size; the day log's 5-minute split
  `flow_battery_load` + `flow_battery_grid`, else the hour's net
  `battery_kwh`), `cycle_days` (last 30 days), `average_cycles`. The hub's
  `battery_cycles`, `sensor.powerpilot_<slug>_cycles_today`
- `energy_meters.py` — pure: energy meters win over power
  sensors (`MeterSet` per part, `power_parts`, `choose`: the meter's kWh
  where it gave something, else the power's, with the battery's net and
  the house use worked out from the parts). The hub reads the solar
  devices' and the battery's charged / discharged meters every refresh
  (`hub._energy_delta`, `energy_meter_entities`) and feeds the hour meter,
  the 5-minute split, the battery plan and `HourlyLoad`
- `device_colors.py` — pure: each heat pump's and EV charger's
  colour on the page (`PALETTE`, `free_color`, `assign_colors`)
- `devices.py` — pure device list helpers: slugs, the migration of
  the single heat pump of v0.1.0-v0.7.0 to the device `heat_pump` and of
  solar / battery of v0.2.0-v0.12.0 to the devices `solar` / `battery`
  (until the list is saved, `CONF_HOUSE_DEVICES_MOVED`), validation,
  statuses, `effective_config` (the devices back to the flat solar /
  battery keys the house reader and planner read; solar powers and
  forecasts as lists, summed). `device_reader.py` — `DeviceReader` for EV
  chargers, solar, the home battery and other devices
- `heat_pump_schedule.py` — pure heat pump schedule:
  `ScheduleSettings` (mode, Auto / Manual, run hours, outdoor limit, start /
  stop per weekday), Auto = the day's cheapest hours, Manual = windows per
  weekday (past midnight when stop ≤ start), outdoor limit from the
  temperature now. Shown in Shadow and Control (never sent); the Eco
  settings (`eco_expensive`, `eco_max_hours`) live here too
- `device_settings.py` — base for a device's own setting entities (kept over
  restarts, `hub.set_device_setting`); `switch.py` — a heat pump's outdoor
  limit and weekday switches
- `config_flow.py` — name → grid meter (and optional outdoor temperature
  sensor and weather entity) → price → devices (a list: add /
  change / remove; name → type → that type's entities, like the cars in EV
  Smart Charger; types heat pump, EV charger, solar, home battery (one, with
  its size and powers), other). The options flow opens with a menu: Devices
  (the list only) or All settings (grid → price); both store in
  `entry.options` (merged over `entry.data`), keeping what they did not touch.
  The price step only picks the sensor; Configure → Prices
  (`prices` → `prices_sell`) holds the buy and sell parts and the high-load
  window.
  Required fields: a field a device can not do without is
  `vol.Required` (`REQUIRED_KEYS`, Home Assistant shows an asterisk); where
  one of two fields is needed both labels end in " *" and their
  descriptions say so
- `number.py` — planner settings (min battery level, max cycles per day,
  min price spread), restored over restarts; a change plans again at once
- `select.py` — `select.powerpilot_house_style` (the house picture on the
  Overview: neon (default) / iso since v0.84.0, the gabled house and the
  villa removed, a saved pick of them restores as neon; only the page reads
  it),
  `select.powerpilot_price_resolution` (v0.65.0: the price chart's hour /
  quarter, only the page reads it), `number.powerpilot_price_chart_green_line` (v0.90.0,
  `number.PriceLineNumber`, 0 = no line), `number.powerpilot_price_chart_ceiling` (v0.88.0,
  `number.PriceCeilingNumber`, on the main device, only the page reads it), battery mode
  (Read / Shadow), restored over restarts; the
  planner only plans in Shadow but keeps learning house use in Read. The
  battery mode, planner numbers and plan sensor keep their entity ids and
  sit on the battery device (`hub.battery_device_info`)
- `savings.py` — pure plan against outcome per day (planned saving per hour,
  actual saving from the meters, last 30 days). `battery_cost.py` — pure:
  the running average cost per kWh of the energy in the battery,
  across days (`cost_after`: a charge mixes in, discharging keeps it;
  `hour_value`), which values each hour's battery energy in the day
  (`stored_value`, `cost_basis`); kept in the history file (`planner`, v0.86.0) and shown in the plan sensor as
  `battery_cost_per_kwh`
- `sensor.py` — house (with the `devices` list), price, battery plan, and
  per device (its own HA device) `sensor.powerpilot_<slug>_status` /
  `_power` / `_energy_today` (not for the battery or EV chargers, v0.62.0;
  `_cycles_today` for the home battery only; an EV charger's status is
  `devices.charger_status`: charging / connected / no_car / complete /
  offline from its status words, else idle, translation key
  `ev_charger_status`, v0.62.1;
  the schedule sensor says `eco` / `normal` with Eco only, `schedule_state`). `__init__.py` removes the HA device of a
  device removed in Configure
- `frontend/powerpilot-panel.js` — the sidebar panel (plain web component,
  no build step). v0.92.0: split in modules: the entry file keeps the
  class's core (setup, `_render`, `_wire`, live values, view) and loads
  `frontend/panel/*.js` with its own `?v=&h=` query (top-level `await
  import`; a part imports another only with `${Q}`): `core.js` (constants,
  pure helpers, house layouts), `text.js` (`TEXT`), `style.js` (`STYLE`)
  and the methods by area as classes whose methods are copied onto
  `PowerPilotPanel.prototype` (`house.js`, `prices.js` (with the shared
  chart drawer), `settings.js`, `devices.js`, `month.js`, `device-tab.js`,
  `outcome.js`). A new part goes in `PARTS` and `tests/panel_source.py`
  (`PANEL_FILES`); `__init__._panel_hash` covers every file. Tests read the
  page with `panel_text()`. The house view is a drawn SVG house with
  animated flows (only the devices that exist) and the Overview's
  Energy statistics card has the day's cost tiles on top (v0.73.0,
  `_costTiles`, was the card "Bought and sold": `grid_today`, `GridDay` in
  `solar_surplus.py`; one day picker). House
  styles are `HOUSE_LAYOUTS` (where each part sits and where its
  flow runs) plus a drawing method each (v0.84.0: only `iso` and `neon`, `HOUSE_STYLE_KEYS`; `_houseStyle` turns anything else, such as a removed gabled / villa, into `neon`; the flat styles' art, labels and `sc-*` styles are gone). The price now is coloured by the price sensor's `level` / `quarter_level` (v0.84.0, `price.day_level`: against the calendar day 00-24, `_priceTone`), not the hours' cheapest-third-ahead `level`. v0.72.0: the 3D house (`iso`; `HOUSE_LAYOUTS.iso` from `isoPt` / `isoPath`, `_isoCard`, `_isoArt`, `_isoCar`, label boxes `_isoChip` / `_isoChargerChip`; v0.73.0: heading = buy price and the sell price under it, no level word); v0.81.0: `_solarStrip` under the picture in every style: produced today (house `solar_today` self use + export) with a bar against today's forecast, tomorrow's forecast, total produced (every solar device's `energy_kwh`), was the heading's `_isoSolar` (v0.76.0) and a card per EV charger under the house (`_chargerCard`, `_chargerInfo`, `_nextCharge`; Force charging = the charger's `boost` switch and numbers; v0.73.0 mode badge `_chargeBadge`). Reads `sensor.powerpilot_house`, `sensor.powerpilot_price`,
  `sensor.powerpilot_battery_plan` and the device sensors; tabs Overview
  (house, price chart, devices), one per device (or one Devices tab with a
  dropdown above three devices; a heat pump's tab has its schedule and its
  settings, the battery's tab its mode, planner settings and plan against
  outcome, the solar tab its forecast and self-use) and Settings
  (only what spans devices: battery strategy, house picture, battery covers
  EV, notifications, recent notices, debug log); calls no service
  except `number.set_value` / `select.select_option` / `switch.turn_on` /
  `switch.turn_off` on PowerPilot's own settings
  (like the EV Smart Charger dashboard). Texts EN / SV. The page uses EV Smart Charger's design (`STYLE`: its tokens on `.shell`, `.shell.dark` from `hass.themes.darkMode`; HA colour variables mapped to them) and `_heroCard` (level ring) for chargers, cars and the battery. The price chart follows the EV Smart
  Charger price chart design (readout, dashed max / mid / min lines with the
  price on the right, tap to read, drag a finger to read (v0.65.3, touch pointers on `.np-chart` in `_wire`; v0.90.1: no redraw while a finger drags, `_drag` / `DRAG_HOLD_MS` in `_held`, and a heat pump's Eco line always in the readout, a grey dot without Eco), purple glow). One chart drawer for all
  of them: `_priceScale` (v0.88.0: a fixed axis 0 to the ceiling
  `number.powerpilot_price_chart_ceiling`, default 3, raised in whole steps
  by a higher price in `scaleCols` (Today and Tomorrow share it), orange
  top line when raised, room below 0 only for negative prices; pure
  `chartScale`; v0.90.0: the green line at
  `number.powerpilot_price_chart_green_line`, `_greenLine`, over the bars,
  a line above the ceiling lifts the top), `_selected` (the
  tapped column), `_priceBars` (the columns; the caller draws a column's
  inside; v0.88.0: `inner(..., style)`, the bar's `_barStyle`) and
  `_priceChart` (readout, chart, legend), used by `_priceCard`
  (Overview), `_priceDayCard` (a past day) and `_planChart` (heat pump and
  charge plan, the dashboard cards). The Overview's 15 min view (v0.65.0,
  `_quarterMode`, `_quarterFrame`: each quarter with its hour's column in
  `hour` and its `level` (cheapest third ahead), `_quarterLine`: the
  stepped line, neutral, cheap / plan colours per quarter (v0.66.0), `np-qstrip`: the plan per
  quarter, `_resolutionToggle`); the level line and the device rows stay
  per hour.
  Redraws: every PowerPilot setting entity (`_settingIds`) and
  the layout draw at once; live values (`_liveIds`, only what the open tab
  shows) at most every `LIVE_MS` (5 s). Add a new setting entity's id to
  `_settingIds`, or a tap on it shows late. The page
  subscribes to `powerpilot/live` and the house view is a live card (`data-live-card`): each live message builds them again
  and swaps only the changed `data-part`s (`_patchLive`), a flow by its
  `data-sig`; a part that comes or goes draws the whole page.
- Neon glass (v0.82.0, `neon`, the default house style): `HOUSE_LAYOUTS.neon`
  (`iso: true, neon: true`, the 3D house's places and labels, flows along
  the floor to `NEON_HUB` inside the house), `_neonArt` (glass house, lit
  floor, battery tower with its level as a gauge (`levelGauge`, v0.83.0; the battery label a level bar, `levelColor` red at 15 % or less), `_neonCar`), `_neonFlow` (glow,
  core, running dash, glowing dots; `nx-*` classes, nothing moves with
  reduced motion); `_isoCard` adds `neon-card` (always dark tokens) and
  `_isoChip` an `iso-accent` line shown only there
- `frontend/powerpilot-cards.js` — dashboard cards:
  `powerpilot-heat-pump-card` (`_scheduleCard`), `powerpilot-charge-plan-card`
  (`_evPlanCard`), `powerpilot-energy-card` (`_flowCard(t, nav)`),
  `powerpilot-price-card` (v0.65.1, `_priceCard`; `show_plan`, its own
  60 / 15 min via `_resolution`, no service), `powerpilot-house-card`
  (v0.78.0, `_houseCard`; live: `_wantsLive` true, `_patchLive` like the
  page; `style` over the page's `_houseStyle()`; a device tap opens the
  page at its tab), each a
  subclass of the panel class (the panel module exports `PowerPilotPanel`,
  `STYLE`, `TEXT` and is imported with the panel's own `?v=&h=` query) that
  draws one card and wires it with `_wire`; `_range === "today"` cuts
  `_planChart` to today. v0.65.2: the cards follow the Home Assistant
  theme (`.shell.embed.ha`, the theme's variables read on `:host` as
  `--ppx-*`) unless `appearance: powerpilot`; the panel keeps its design. Visual editors (`…-card-editor`), `window.customCards`.
  Display only. `__init__._async_register_cards` loads the module on every
  frontend page with `frontend.add_extra_js_url` (`cards_url`), once per start
- `lts_backfill.py` — pure: hours missing or short in the day log
  (Home Assistant down) corrected from the energy meters' hourly sums in
  the long-term statistics (`hours_to_check`: last 24 h, finished 10 min
  ago, not `lts` yet; only when every configured meter part
  has its hourly sum, `missing_parts`, else retried and logged; battery
  meters without statistics from the level, `with_soc_battery`; battery
  sums that contradict the level replaced by it, `soc_checked`, v0.65.0;
  `apply_lts`: metered parts get the exact totals, money
  / battery / house follow; `fit_flows`: the 5-minute split scaled to the
  totals by iterative proportional fitting, else split on the amounts). The
  hub runs it at minute 12 of each hour (`async_backfill`,
  `lts_meter_entities`) and corrects the battery plan's outcome
  (`BatteryPlanner.correct_hour`, `savings.correct_actual`)
- `tools/battery_compare.py` (not in the integration, v0.64.0) — reads
  the day log file and writes a report (HTML / JSON / Markdown) comparing
  the battery as it was, PowerPilot's hour-start decisions replayed and
  the hindsight plan (`plan_battery` over the period); tests in
  `tests/test_battery_compare.py`. v0.65.0: hours contradicting the level
  left out (`without_contradictions`), `--from` with a clock time,
  `--wear-cost`. The day log keeps each decision's basis
  (`planned_kwh`, `plan_soc_start`, `plan_load_kwh`, `plan_solar_kwh`,
  from `planner.hour_start_plan(basis=)`)
- `brand/` — the integration's icon (`icon.png` 256 px, `icon@2x.png`
  512 px, `icon.svg` source), read by Home Assistant versions that
  take brand images from a custom integration's folder

## Tests

CI (GitHub Actions) runs `pytest` with
`pytest-homeassistant-custom-component==0.12.49` (Home Assistant 2023.1.7).
Locally (about a minute): `uv venv -p 3.10 .venv && VIRTUAL_ENV=.venv uv pip
install -r requirements_test.txt "setuptools<70"`, then `.venv/bin/python -m
pytest -q`.

Tests live per module or topic (`tests/test_<module>.py`), not per version.
`tests/conftest.py` sets `hub.REFRESH_MIN_SECONDS` to 0 so a test sees each
state change at once; `tests/test_refresh_gate.py` tests the gate itself.

## Releases

Bump `const.VERSION` and `manifest.json`, add an entry at the top of
`CHANGELOG.md` (moved out of this file in v0.55.0), add the English release
notes as `.github/release-notes/vX.Y.Z.md` (first line `# PowerPilot vX.Y.Z:
title`), open a PR, merge when CI is green. After the merge the Release
workflow (`.github/workflows/release.yml`) creates the tag `vX.Y.Z` on the
merge commit and the GitHub release, and marks it as latest. It also fills in
any older version that lacks a tag; existing tags are left alone. Without a
notes file it uses the version's CHANGELOG.md section. The notes live only
in `.github/release-notes` (no copy in the project's shared files).
