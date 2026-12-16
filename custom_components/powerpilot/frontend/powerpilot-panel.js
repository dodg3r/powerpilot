/*
 * PowerPilot sidebar panel (v0.3.0, settings since v0.6.0, tabs since v0.7.0,
 * devices since v0.8.0).
 *
 * Tabs (layout rule since v0.11.0):
 * - Overview: only what the automation does for the whole house (energy
 *   flows, price chart with the battery plan, when each device is planned
 *   to run). No settings. Solar and the battery are nodes of the house view
 *   only when they exist (v0.13.0).
 * - One tab per device (a single Devices tab with a dropdown above
 *   MAX_DEVICE_TABS): everything about that device, its readings, its
 *   planned run and all its own settings (heat pump: mode, Auto / Manual,
 *   schedule, outdoor limit; home battery since v0.13.0: mode, planner
 *   settings, plan against outcome; solar: forecast, self-use, export).
 * - Settings: only what spans devices (battery covers EV charging, debug
 *   log).
 * - EV chargers (v0.16.0): mode Read / Shadow / Control, target level,
 *   ready by, solar charging and the charge plan on the charger's tab; the
 *   main fuse (current per phase, room for the chargers) on the Overview.
 *   The panel only changes PowerPilot's own settings; Control is carried
 *   out by the integration, never by the panel.
 * - Cars (v0.17.0): a car is a device of its own (level, charge limit,
 *   home / plugged in); each charger's tab picks its car (or the guest).
 * - Renders are held while a pointer is down (v0.16.0), so a tap is never
 *   lost to a re-render between press and release. The devices come from the house sensor's `devices`
 * attribute; each has sensor.powerpilot_<slug>_status / _energy_today.
 *
 * Draws the house with its energy flows, the electricity price and the
 * battery planner's decisions (shadow mode) from PowerPilot's own sensors.
 * The only services it calls are number.set_value, select.select_option and
 * switch.turn_on / turn_off on PowerPilot's own settings (number.powerpilot_*,
 * select.powerpilot_*, since v0.9.0 a heat pump's switch.powerpilot_* and since
 * v0.10.0 switch.powerpilot_battery_covers_ev, since v0.12.0
 * switch.powerpilot_debug_log),
 * like the EV Smart Charger dashboard; it never calls a service on a device. The price chart follows the design of
 * the EV Smart Charger price chart.
 */
const HOUSE = "sensor.powerpilot_house";
const PRICE = "sensor.powerpilot_price";
const DEVICE_KEY = "powerpilot-device";
const MAX_DEVICE_TABS = 3;
const DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
// A heat pump's own settings (v0.9.0): [domain, entity key].
const HP_SETTINGS = [
  ["select", "mode"], ["select", "schedule_mode"], ["select", "control_type"], ["number", "run_hours"],
  ["switch", "outdoor_limit"], ["number", "max_outdoor_temp"],
  ["switch", "eco_expensive"], ["number", "eco_max_hours"],
  ["number", "eco_during_kwh"], ["number", "eco_rebound_kwh"], ["number", "eco_rebound_hours"],
  ["switch", "eco_cold_limit"], ["number", "eco_min_outdoor"],
  ...DAYS.flatMap((d) => [["switch", d], ["select", `${d}_start`], ["select", `${d}_stop`]]),
];
// An EV charger's own settings (v0.16.0 / v0.17.0): [domain, entity key].
const EV_SETTINGS = [
  ["select", "mode"], ["select", "profile"], ["select", "car"],
  ["number", "night_amps"], ["number", "solar_skip_kwh"], ["number", "boost_amps"], ["number", "boost_target"],
  ["number", "solar_start_offset"], ["number", "battery_first"], ["sensor", "charged_today"],
  ["switch", "keep_weekly"], ["switch", "boost"], ["switch", "stop"],
  ["number", "solar_max_amps"], ["number", "solar_drop_delay"], ["number", "spike_delay"],
  ["number", "import_threshold"],
  ...DAYS.flatMap((d) => [["switch", `${d}_ready`], ["select", `${d}_ready_time`], ["number", `${d}_target`]]),
];
// A car's own settings (v0.28.0): its priority at the main fuse.
const CAR_SETTINGS = [["select", "priority"]];
// The car profile without sensors (v0.17.0), as the integration names it.
const GUEST_CAR = "Guest";
const FUSE = "sensor.powerpilot_main_fuse";
// Live values (power, plan, prices) draw the page again at most this often
// (ms, v0.56.0); a changed setting draws it at once.
const LIVE_MS = 5000;
// The house view's powers (v0.57.0) come from `powerpilot/live` on every
// change of a meter, at most once a second, and change only the numbers and
// flows in place. A live message older than this gives way to the sensor.
const LIVE_STALE_MS = 15000;
// Longest a render is held for a pressed pointer (ms).
const HOLD_MS = 3000;
// Longest a render is held while a finger drags along a price chart (ms,
// v0.90.1): a redraw would replace the chart under the finger and the drag
// would stop until the finger was lifted and put down again.
const DRAG_HOLD_MS = 60000;
// v0.91.0: the least kWh to the house and to the grid for an hour to be
// named "Covers the house + sells".
const BOTH_MIN_KWH = 0.1;
// Longest a render is held while a dropdown (select) is open (ms, v0.19.1).
const SELECT_HOLD_MS = 30000;
// History per day (v0.24.0): how far back the arrows go (the day log keeps
// 365 days) and when a fetched day is asked for again.
const DAYS_BACK = 364;
const DAY_REFRESH_MS = 10 * 60 * 1000;
const PLAN = "sensor.powerpilot_battery_plan";
const MODE = "select.powerpilot_battery_mode";
// The battery strategy (v0.43.0): Self-use First / Balanced Energy / Profit Max.
const STRATEGY = "select.powerpilot_battery_strategy";
// The main mode (v0.44.0): PowerPilot AI / Manual, chosen on the Overview.
// The inverter profile in use (v0.69.0): the user's own name for the mode
// the inverter's AI runs, and the PowerPilot strategy it is compared with.
const PROFILE = "select.powerpilot_inverter_profile";
const PROFILE_STRATEGIES = ["self_use", "balanced", "profit"];
// The settings a suggestion from the inverter's AI changes (v0.69.0).
const LEARN_SETTINGS = {
  min_spread: "number.powerpilot_min_price_spread",
  max_cycles: "number.powerpilot_max_battery_cycles",
  wear_cost: "number.powerpilot_battery_wear_cost",
};
const TAB_KEY = "powerpilot-tab";
// Which cards show their explanations (v0.45.0), per browser.
const EXPLAIN_KEY = "powerpilot-explain";
// The mode a device had before automation was turned off on the Overview.
const AUTO_MODE_KEY = "powerpilot-auto-mode-";
const COVERS_EV = "switch.powerpilot_battery_covers_ev";
const DEBUG_LOG = "switch.powerpilot_debug_log";
// What "Delete history" can delete (v0.68.0, history_wipe.CATEGORIES).
const WIPE_CATEGORIES = ["plan", "measured", "battery_cost", "load_profile", "notices"];
// Notifications to the mobile app (v0.22.0): one switch per kind.
const NOTIFY_PREFIX = "switch.powerpilot_notify_";
const NOTICES_REFRESH_MS = 30000;
const NOTIFY_EVENTS = ["charging", "target_reached", "target_risk", "plug_in", "hard_trip", "prices_missing", "battery_plan", "battery_mismatch", "battery_state", "heat_pump_eco", "heat_pump_power", "charger_no_response", "fuse_overload", "monthly_report"];
// Planner settings (PowerPilot's own number entities).
const SETTINGS = [
  { id: "number.powerpilot_min_battery_level", key: "minLevel", digits: 0 },
  { id: "number.powerpilot_max_battery_cycles", key: "maxCycles", digits: 1 },
  { id: "number.powerpilot_min_price_spread", key: "minSpread", digits: 2 },
  // Strategy settings (v0.43.0): shown only where the strategy uses them.
  { id: "number.powerpilot_battery_reserve_level", key: "reserve", digits: 0, strategies: ["balanced"] },
  { id: "number.powerpilot_battery_wear_cost", key: "wearCost", digits: 2, strategies: ["balanced", "profit"] },
];
const IDLE_W = 30;
// The grid node says buying / selling only from this much (v0.15.1).
const GRID_IDLE_W = 50;

const TEXT = {
  en: {
    title: "PowerPilot",
    readOnly: "Read only",
    settings: "Planner settings",
    settingsNote: "The plan uses changes at once. 0 cycles = no limit, 0 spread = off.",
    setting: {
      minLevel: "Min battery level",
      maxCycles: "Max cycles per day",
      minSpread: "Min price spread",
      reserve: "Reserve for own use",
      wearCost: "Wear cost per sold kWh",
      ceiling: "Ceiling",
      greenLine: "Green line at",
    },
    strategyTitle: "Strategy",
    strategies: { self_use: "Self-use First", balanced: "Balanced Energy", profit: "Profit Max", inverter: "Inverter's own AI" },
    strategyNotes: {
      inverter: "Inverter's own AI: the battery is run by its manufacturer (for example Sigenergy's AI), as without PowerPilot. PowerPilot only reads the battery: no plan notices and nothing is sent to it. In the background it plans the battery with your inverter profile's strategy, shows that plan in the price chart as PowerPilot's suggestion next to what the battery really did, and learns, hour by hour, what the inverter's AI does better or worse. Everything else (EV charging, heat pumps) is planned as before.",
      self_use: "Self-use First: the battery only covers the house's own use on expensive hours and charges on cheap hours or from the sun. It never sells to the grid; only solar that does not fit is sold.",
      balanced: "Balanced Energy: the house comes first, but the battery may also sell to the grid when the sell price, less wear, clearly beats keeping the energy for later. It never sells below the reserve for own use.",
      profit: "Profit Max: the plan goes for the most money. The battery charges on cheap hours and discharges on the most profitable hours, to the house and to the grid, down to its lowest level.",
    },
    strategyRead: "The strategy only changes the plan. PowerPilot never controls the battery.",
    // The inverter's own AI (v0.69.0): profiles and what was learnt.
    inv: {
      title: "The inverter's AI runs the battery",
      intro: "PowerPilot only reads the battery here: no plan notices and nothing is sent to it. The price chart shows PowerPilot's suggestion with the profile's strategy. Pick the profile for the mode the inverter runs now; PowerPilot learns separately for each profile.",
      profile: "Inverter profile",
      comparedWith: "Compared with PowerPilot's {strategy}.",
      edit: "Change profile",
      add: "New profile",
      addTitle: "New profile",
      editTitle: "Change profile",
      name: "Name",
      namePlaceholder: "for example Self-consumption",
      nameNote: "Use the mode's name in the inverter's app; inverters name their modes differently.",
      compareWith: "Compare with",
      save: "Save",
      cancel: "Cancel",
      remove: "Remove",
      removeSure: "Remove for good",
      removeNote: "Removing a profile also removes what was learnt with it.",
      note: "When you change the mode in the inverter's app, pick its profile here (or with select.powerpilot_inverter_profile in an automation).",
      errors: { name: "Give the profile a name.", name_taken: "A profile with that name already exists.", too_many: "At most 8 profiles.", last: "The last profile can not be removed.", failed: "Could not save the profile." },
      learnTitle: "Learnt from the inverter's AI",
      fromProfile: "Learnt while the inverter's AI ran the profile {name}.",
      noLessons: "Shows up after the first full hours with the inverter's AI.",
      todayBetter: "Today the inverter's AI did {amount} better than PowerPilot's plan ({hours} hours).",
      todayWorse: "Today the inverter's AI did {amount} worse than PowerPilot's plan ({hours} hours).",
      todaySame: "Today the inverter's AI and PowerPilot's plan came out the same ({hours} hours).",
      totalBetter: "In all, the inverter's AI did {amount} better ({days} days, {hours} hours).",
      totalWorse: "In all, the inverter's AI did {amount} worse ({days} days, {hours} hours).",
      totalSame: "In all, the inverter's AI and PowerPilot came out the same ({days} days, {hours} hours).",
      same: "Same decision as PowerPilot in {share} % of the hours.",
      patterns: {
        sold: "The AI sold, PowerPilot would not",
        skipped_sell: "PowerPilot would sell, the AI did not",
        charged: "The AI charged, PowerPilot would not",
        skipped_charge: "PowerPilot would charge, the AI did not",
        discharged: "The AI covered the house, PowerPilot would hold",
        held: "The AI held, PowerPilot would cover the house",
      },
      patternHours: "{hours} hours, mostly at {clock}",
      quarterHours: "{n} with quarter prices",
      needData: "Suggestions need more hours on today's settings: {hours} of {need} hours, {days} of {needDays} days.",
      noSuggestions: "No setting to suggest: no clear pattern where the inverter's AI does better.",
      suggestTitle: "Suggested settings",
      suggest: { min_spread: "Min price spread", max_cycles: "Max cycles per day", wear_cost: "Wear cost per sold kWh", strategy: "Strategy" },
      why: {
        sold: "The AI's selling gave {amount} more in {hours} hours.",
        skipped_sell: "Not selling gave the AI {amount} more in {hours} hours.",
        charged: "The AI's extra charging gave {amount} more in {hours} hours.",
        skipped_charge: "Skipping those charges gave the AI {amount} more in {hours} hours.",
      },
      apply: "Apply",
      learnNote: "Per hour: what the inverter's AI did against PowerPilot's decision from the start of the hour, replayed from the same battery level on the same house use, solar and prices. Energy left in the battery counts at the day's median price. Nothing changes by itself: a suggestion changes a PowerPilot setting only when you apply it.",
      historyTitle: "What the battery earned",
      historyNote: "What the inverter's AI saved per day against no battery, measured.",
    },
    aiTitle: "PowerPilot AI",
    aiNote: "How PowerPilot AI plans the home battery. It applies to the whole system, since the inverter usually runs both the solar panels and the battery.",
    strategyNow: "Strategy",
    strategyChange: "Change under Settings",
    batterySold: "Battery sells {kwh} kWh",
    batteryBoth: "To the house {house} kWh · sold {sold} kWh",
    house: "House",
    solar: "Solar",
    grid: "Grid",
    battery: "Battery",
    heatPump: "Heat pump",
    deviceTypes: { heat_pump: "Heat pump", ev_charger: "EV charger", car: "Car", solar: "Solar panels", battery: "Home battery", other: "Device" },
    level: "Level",
    usableEnergy: "Usable above lowest level",
    forecastToday: "Forecast today",
    forecastTomorrow: "Forecast tomorrow",
    selfUse: "Used at home now",
    planNow: "Plan now",
    auto: {
      title: "Automation",
      summary: "{n} on automation · drawing {power} now",
      none: "No device here can run on automation. Heat pumps, the home battery and EV chargers can (Configure → Devices).",
      control: "Auto (control)",
      shadow: "Auto (shadow)",
      readOnly: "Read only",
      onSolar: "{h} h on solar",
      allOff: "Nothing is on automation now. Turn a device on with its switch.",
      toggle: "Automation for {name}",
      toggleNote: "The switch turns a device's automation on (Shadow, or Control for a device that had it) or off (Read). The rest of the settings are on the device's tab.",
    },
    solarValue: {
      title: "What the solar is worth",
      usedToday: "Used at home today",
      priceNow: "Now: use {buy} · sell {sell}",
      surplus: "Surplus left today",
      surplusWorth: "{kwh} kWh: worth {sold} sold, {used} used at home",
      note: "Solar used at home saves the buy price (spot with VAT, markup, grid fee and tax); the surplus earns the sell price (spot + grid benefit) if it is sold. Heat pumps on Auto are moved onto the surplus when that is cheaper. The price parts are set under Configure → Prices.",
    },
    batteryValue: {
      title: "What the battery is worth",
      homeNow: "Used at home now",
      homeToday: "Used at home today",
      note: "Battery power used at home saves the buy price (spot with VAT, markup, grid fee and tax). What is sold is shown for the whole house on the Overview.",
    },
    cycles: {
      title: "Battery cycles",
      today: "Today",
      average: "Average · {n} days",
      limit: "Plan limit per day",
      noLimit: "No limit",
      out: "{kwh} kWh out",
      empty: "No cycles measured yet. They are counted from today on.",
      noSize: "Set the battery size under Configure → Devices to count cycles.",
      legend: "Cycles per day",
      legendLimit: "The plan's limit",
      note: "One cycle is one battery size of energy taken out of the battery: a 10 kWh battery that delivers 5 kWh in a day has done 0.5 cycles. Counted from the battery's power every 5 minutes, so charging and discharging in the same hour both count. The battery plan's own limit is \"Max cycles per day\" under Planner settings below.",
    },
    flow: {
      title: "Energy statistics",
      estimated: "Estimated split",
      data5min: "5-minute data",
      dataHour: "hourly data",
      dataMixed: "5-minute and hourly data",
      solar: "Solar",
      battery: "Battery",
      grid: "Grid",
      load: "Load",
      from: { solar: "Solar produced", battery: "Battery discharged", grid: "Bought from the grid" },
      to: { battery: "Battery charged", load: "Used by the house", grid: "Sold to the grid" },
      noData: "No energy data for this day yet.",
      note: "Where the day's energy came from (left) and where it went (right). The meters only say how much the solar panels made, the battery charged and discharged and the house bought and sold, so PowerPilot splits every 5 minutes: the house takes solar first, then the battery, then the grid; the battery charges from solar's leftover, then from the grid; what is sold is solar's leftover first, then the battery's. Hours from before this version or from Home Assistant's statistics are split per hour. Tap a box to see where its energy went; tap it again to go back.",
    },
    day: {
      today: "Today",
      yesterday: "Yesterday",
      tomorrow: "Tomorrow",
      prev: "Previous day",
      next: "Next day",
      backToday: "Back to today",
      loading: "Loading…",
      empty: "Nothing saved for this day.",
      failed: "Could not load the day.",
      bought: "Bought",
      sold: "Sold",
      net: "Net cost",
      paid: "Average price paid",
      saved: "Battery saved",
      solar: "Solar",
      house: "House used",
      noteLog: "From PowerPilot's day log.",
      noteStats: "Estimated from Home Assistant's hourly statistics.",
      noteMixed: "From PowerPilot's day log; other hours estimated from Home Assistant's hourly statistics.",
    },
    cost: {
      cost: "Cost",
      costSub: "bought {bought} · sold {sold}",
      paid: "Average price paid",
      saved: "Battery saved",
    },
    systemTitle: "Whole system",
    notify: {
      title: "Phone notifications",
      none: "No phones picked. Pick them under Configure → Notifications (the Home Assistant mobile app).",
      note: "Sent to the phones picked under Configure → Notifications. A switch only turns off the phones: every notification is still shown under Recent notifications.",
      events: {
        charging: "Charging started / stopped",
        target_reached: "Car ready",
        target_risk: "Target at risk",
        plug_in: "Plug in the car (from 20:00)",
        hard_trip: "Main fuse stopped the chargers",
        prices_missing: "Tomorrow's prices missing (from 15:00)",
        battery_plan: "Battery plan changes (Shadow)",
        battery_mismatch: "Battery not following the plan (10 min)",
        battery_state: "Battery starts charging, discharging or resting",
        heat_pump_eco: "Heat pump Eco could not be set",
        heat_pump_power: "Heat pump could not be turned off",
        charger_no_response: "Charger did not respond to start / stop",
        fuse_overload: "Main fuse phase above the limit, no charger to lower",
        monthly_report: "Monthly report on the 1st",
      },
      recentTitle: "Recent notifications",
      recentNone: "No notifications yet.",
      recentNote: "The latest 30 notifications, newest first, also the kinds turned off for the phones. They are also in Home Assistant's logbook.",
      unsent: "Not sent: no phones picked.",
      phoneOff: "Not sent to the phones: turned off for this kind.",
    },
    houseStyleTitle: "House picture",
    ceilingTitle: "Price chart",
    ceilingNote: "Every price chart (the Overview, the device tabs and the dashboard cards) is drawn from 0 to this price, so a bar's height means the same every day. A day with a higher price raises the scale in whole steps; the top line then turns orange with an arrow. Today and Tomorrow share one scale.",
    scaleRaised: "Scale raised to {v}: a price is above the ceiling",
    greenLineNote: "Green line: a clear green line across every price chart at this price, so everyone at home sees at a glance whether the price is under it. 0 = no line.",
    greenLineOff: "Off",
    houseStyles: { neon: "Neon glass", iso: "3D house" },
    houseStyleNote: "The house drawn on the Overview. Neon glass: a glass house on a lit floor with flows of light; 3D house: the same house in daylight colours.",
    devices: "Devices",
    devicesEmpty: "No devices. Add solar panels, a home battery, heat pumps, EV chargers and more under Configure → Devices.",
    energyToday: "Energy today",
    hp: {
      title: "Schedule",
      mode: "Mode",
      modeNote: "Read: PowerPilot only shows the heat pump. Shadow: PowerPilot also shows when the heat pump would run and its Eco hours. Control: PowerPilot also controls the heat pump as picked under Control: Eco on its Eco hours and / or off outside its run hours. Nothing else is sent to the heat pump.",
      controlType: "Control",
      controlTypes: { eco: "Eco only", onoff: "On / off only", both: "Both" },
      controlTypeNote: "Used in Control. Eco only never turns the heat pump off (for a heat pump that must keep running in winter). On / off turns it off outside its run hours and on again when a run hour comes.",
      powerEntity: "Turns {entity} on / off",
      powerEntityMissing: "Pick the on / off entity under Configure → Devices → this heat pump → On / off control, so that Control can turn it on and off.",
      powerOff: "Off outside the run hours",
      powerSet: "turned off by PowerPilot",
      powerPending: "sent, waiting for the heat pump",
      powerFailed: "the heat pump did not turn off",
      powerByHand: "turned on by hand, left alone",
      powerTurnsOff: "turns it off",
      powerWould: "would turn it off",
      powerNoEntity: "no on / off entity picked, so nothing is turned off",
      schedule: "Schedule",
      schedules: { auto: "Auto", manual: "Manual" },
      autoNote: "Auto: the heat pump is planned to run during the day's cheapest hours. An hour with forecast solar surplus counts at the price the solar power would sell for.",
      manualNote: "Manual: a start and stop time per weekday. A stop time before the start time runs past midnight.",
      runHours: "Run hours per day",
      outdoorLimit: "Only below an outdoor temperature",
      maxOutdoor: "Outdoor temperature below",
      days: { monday: "Mon", tuesday: "Tue", wednesday: "Wed", thursday: "Thu", friday: "Fri", saturday: "Sat", sunday: "Sun" },
      start: "Start",
      stop: "Stop",
      wouldRun: "Would run now",
      wouldRest: "Would not run now",
      willRun: "Will run now",
      willRest: "Will not run now",
      plannedUntil: "Planned until {until}",
      settingsTitle: "Settings",
      next: "next {time}",
      notPlanned: "not planned",
      readNote: "Read mode: no schedule. Pick Shadow below to see one.",
      reasons: { auto: "cheapest hours", manual: "manual schedule", outdoor_limit: "too warm outside", no_prices: "no prices yet" },
      legendRun: "Would run",
      legendWillRun: "Will run",
      legendBlocked: "Stopped by the outdoor limit",
      legendSolar: "On solar surplus",
      solarHours: "On solar",
      ecoTitle: "Eco on expensive hours",
      ecoNote: "The heat pump goes to Eco on the day's most expensive hours, so less power is bought at the highest prices. With 6 Eco hours per day, the 6 most expensive hours of each day get Eco, whatever the home battery does.",
      ecoMax: "At most Eco hours per day",
      ecoDuring: "Less use during Eco (kWh per hour)",
      ecoRebound: "Extra use after Eco (kWh in all)",
      ecoReboundHours: "Spread over (hours after Eco)",
      ecoCold: "Fewer Eco hours when it is cold",
      ecoMinOutdoor: "No Eco at or below (day mean)",
      ecoColdNote: "Uses the weather forecast's mean temperature for the day: all your Eco hours from 0 °C and up, none at the limit and colder, in between on a straight line. Needs an outdoor temperature sensor or a weather entity (Configure → All settings).",
      ecoColdToday: "Today: {n} of {max} Eco hours (mean {temp} °C)",
      ecoColdTomorrow: "Tomorrow: {n} of {max} (mean {temp} °C)",
      ecoLoadNote: "Eco is a saving mode, not off: the heat pump runs in shorter intervals and lowers its setpoint. The battery plan counts on a little less house use during Eco and more after it, when the heat pump runs flat out to catch up, spread over the hours you pick.",
      ecoLoadControlOnly: "Counted in Control, where Eco is really set.",
      ecoRunning: "runs in shorter intervals, as it should in Eco",
      ecoEntityMissing: "Pick the Eco entity under Configure → Devices → this heat pump → Eco control, so that Control can switch it.",
      ecoEntity: "Switches {entity}",
      ecoNow: "Eco now",
      ecoSet: "set by PowerPilot",
      ecoPending: "sent, waiting for the heat pump",
      ecoFailed: "the heat pump did not go to Eco",
      ecoByHand: "turned off by hand, left alone",
      ecoOutside: "In Eco outside the Eco hours",
      ecoReleasing: "PowerPilot is taking it out of Eco",
      ecoOutsideWould: "PowerPilot would take it out of Eco in Control",
      ecoWould: "would set Eco",
      ecoSets: "sets Eco",
      ecoNoEntity: "no Eco entity picked, so nothing is set",
      ecoHours: "Eco {hours}",
      legendEco: "Eco on expensive hours",
      noScheduleNote: "Eco only: the heat pump runs every hour, so it needs no run hours. They are used only when Control also turns it on and off.",
      ecoHoursToday: "Eco hours ahead",
      ecoReasons: {
        dearest: "one of the day's most expensive hours",
        not_now: "Eco planned later",
        none_left: "no more Eco hours",
        no_prices: "no prices yet",
        off: "off",
      },
    },
    chargerStatus: "Charger status",
    deviceState: {
      heat_pump: { off: "Pump stopped", on: "Pump running", eco: "Pump running · Eco on", eco_off: "Pump stopped · Eco on", unknown: "Unknown" },
      ev_charger: { charging: "Charging", connected: "Car connected", no_car: "No car", complete: "Fully charged", offline: "No contact", idle: "Not charging", unknown: "Unknown" },
      car: { connected: "Home, plugged in", home: "Home", away: "Away", unknown: "Unknown" },
      solar: { producing: "Producing", idle: "Idle", unknown: "Unknown" },
      battery: { charging: "Charging", discharging: "Discharging", idle: "Resting", unknown: "Unknown" },
      other: { on: "On", off: "Off", unknown: "Unknown" },
    },
    // The heat pump's run state and Eco apart (v0.52.0): a pump that stops
    // is not Eco turning off.
    hpState: {
      pump: "Pump", running: "Running", stopped: "Stopped",
      eco: "Eco", on: "On", off: "Off", ecoOn: "Eco on", ecoOff: "Eco off",
      pumpRunning: "Pump running", pumpStopped: "Pump stopped",
    },
    import: "Buying",
    export: "Selling",
    charging: "Charging",
    discharging: "Discharging",
    idle: "Idle",
    // Solar under the house picture (v0.81.0).
    // Solar learning on the solar tab (v0.85.0).
    solarLearn: {
      title: "Forecast against outcome",
      forecast: "Forecast",
      actual: "Produced",
      learning: "Learning: {n} more day(s) before the forecast is corrected.",
      off: "Correction is off: the plan uses the forecast as it stands. The days are still learnt.",
      high: "The forecast is usually {pct} % too high.",
      low: "The forecast is usually {pct} % too low.",
      right: "The forecast is usually about right.",
      today: "Today",
      tomorrow: "Tomorrow",
      raw: "forecast {kwh}",
      switch: "Correct the solar forecast",
      note: "Each day PowerPilot compares the forecast the night's plan used with what the panels produced, and learns how much the forecast misses on dull, mixed and clear days and how the sun spreads over the hours (shade, roof direction). The battery plan, the solar surplus and the heat pumps use the corrected forecast; from 10:00 today's rest also follows how the day has gone. Starts after 7 days.",
    },
    // The monthly report on the Overview (v0.85.0).
    month: {
      title: "Monthly report",
      saved: "saved",
      battery: "Home battery",
      estimate: "estimate",
      shadow: "would have saved {kr} (Shadow)",
      solar: "Solar was worth",
      notSaving: "not PowerPilot's",
      kwh: "{kwh} kWh charged",
      since: "Counted from {date}.",
      empty: "Nothing counted yet this month.",
      loading: "Loading…",
      report: "Download report",
      reportTitle: "Report",
      periods: { this_month: "This month", last_month: "Last month", custom: "Pick dates" },
      from: "From",
      to: "To",
      formats: { csv: "CSV (Excel)", html: "Print / PDF" },
      reportGo: "Download",
      reportBusy: "Making the report…",
      reportFailed: "The report failed: {error}",
      reportNote: "Saved per device, bought and sold, solar and the battery, in all and per day.",
      close: "Close",
      simple: "PowerPilot has saved {kr} in {month}",
      viewMonth: "Month",
      viewYear: "Year",
      previous: "Previous",
      next: "Next",
      savedYear: "saved this year",
      today: "Today, still counting",
      yearNote: "Each month's total; tap a month to open its calendar. The year shows the months PowerPilot keeps (the last 12).",
      legendSaved: "saved",
      legendLost: "cost more than without PowerPilot",
      daySaved: "saved",
      dayLost: "cost more",
      dayNothing: "nothing counted",
      barsNote: "Each day shows what PowerPilot saved that day; tap a day to see its parts. The stronger the colour, the larger the amount. The home battery is counted hour by hour: an hour it charges costs, an hour it is used saves. A day it mostly fills up for the next day can therefore turn red, and the saving shows on the day the energy is used.",
      note: "Home battery: the measured saving per hour (the hour with the battery against the same hour without). EV chargers in Control: each session against charging at once from the plug-in at full power; on both sides solar surplus costs what it would have sold for, the rest the buy price. Heat pumps: Eco's estimate (less use during Eco, the extra use after it, each at its hour's price). Shadow is what it would have saved and is not in the total. Solar's worth (used at home at the buy price, sold at the sell price) is shown on its own.",
    },
    // The weather in the battery plan (v0.85.0, battery tab).
    weather: {
      title: "Weather in the plan",
      ahead: "The next {h} hours: {kwh} kWh for the house, mean {temp} °C",
      slope: "The house uses {kw} kW more per degree colder (learnt)",
      noSlope: "The temperature effect is learnt once enough hours with different temperatures are seen.",
      line: "Outdoor temperature",
    },
    solarStrip: {
      madeToday: "Produced today",
      forecastToday: "Forecast today",
      ofForecast: "of {kwh} kWh forecast",
      forecastTomorrow: "Forecast tomorrow",
      total: "Total produced",
    },
    // The 3D house and the charger card on the Overview (v0.72.0).
    iso: {
      title: "The house now",
      outdoor: "Outside",
      waiting: "Waiting",
      in: "charging",
      out: "discharging",
      car: "car {soc} %",
      today: "Today {kwh} kWh",
      next: "Next: {when}",
      now: "now",
      chargedToday: "Charged today",
      nextCharge: "Next charge",
      noPlan: "None planned",
      target: "target {target} %",
      by: "by {time}",
      forceSub: "Charges now to the target, whatever the price",
      start: "Start",
      stop: "Stop",
      current: "Current",
      targetLabel: "Target",
      needsControl: "Charges only when the charger's mode is Control.",
      sell: "Sell price",
      badge: {
        force: "Force charging",
        plan: "Charge plan {when}",
        byPlan: "Charging by plan",
        solar: "Solar",
        stopped: "Stopped",
        read: "Automation off",
        prices: "Waiting for prices",
        off: "Charging: Off",
      },
    },
    price: "Electricity price",
    now: "Now",
    details: "Details",
    hideDetails: "Hide details",
    explain: "Explanation",
    explainHide: "Hide explanation",
    min: "Lowest",
    avg: "Average",
    max: "Highest",
    noPrices: "No price sensor picked. Pick one under Configure.",
    waitSensor: "Waiting for the price sensor {sensor}…",
    waitPrices: "Waiting for prices from {sensor}… If this message stays, the sensor may not have a price list that PowerPilot can read.",
    unsupportedTitle: "No hourly prices from {sensor}",
    unsupportedText: "The sensor exists but has no list of hourly prices that PowerPilot can read: it has no today / tomorrow (or raw_today / raw_tomorrow) attributes, and the Nord Pool integration on this Home Assistant gives no prices for it. This usually happens when the core Nord Pool sensor is synced from another Home Assistant (for example with Remote Home Assistant): the state comes along, but the prices are only available through the Nord Pool service on the instance where the integration is installed.",
    unsupportedFix: "To fix it, install the Nord Pool integration on this Home Assistant and pick its sensor under Configure, or pick a sensor with today / tomorrow attributes (such as Nord Pool from HACS, which also works when synced). PowerPilot keeps trying in the meantime.",
    debugTitle: "Troubleshooting",
    debugLog: "Debug log to file",
    debugNote: "Writes everything PowerPilot logs to powerpilot_logs/ in the config folder, one file per day. The last 14 days are kept.",
    // Export / import (v0.87.0, Settings, administrators only).
    xfer: {
      title: "Export / import",
      intro: "Download PowerPilot's settings, and if you like what it has learnt, as a file. Import it here or in another Home Assistant, to move or to set up another house.",
      settingsOnly: "Settings only",
      withLearning: "Settings and learning",
      learningNote: "Learning: house use per hour, solar forecast learning, battery cost, plan history, savings and the day log (a year of hours).",
      download: "Download",
      downloading: "Making the file…",
      choose: "Import a file…",
      reading: "Reading the file…",
      fileInfo: "PowerPilot {version} · made {date} · {devices} devices · {days} days of history",
      partSettings: "Settings",
      partSettingsNote: "Configure (grid, prices, devices, notifications) and PowerPilot's own settings. An entity that does not exist here keeps this house's pick. A device mode comes in at most as Shadow.",
      partLearning: "Learning",
      partLearningNote: "Replaces what PowerPilot has learnt here. A copy of the current files is kept in .storage (.before_import.bak).",
      noLearning: "The file has no learning.",
      missing: "To pick again under Configure → Devices:",
      warning: "PowerPilot restarts once to read the file.",
      go: "Import",
      confirm: "Yes, import",
      busy: "Importing…",
      cancel: "Cancel",
      done: "Imported. {n} settings set.",
      doneMissing: "Pick the entities listed above under Configure → Devices.",
      failed: "Failed: {error}",
      errors: {
        not_powerpilot: "This is not a PowerPilot export file.",
        newer_file: "The file is from a newer PowerPilot. Update PowerPilot first.",
        broken: "The file is broken.",
        too_large: "The file is too large.",
        admin: "Only administrators can do this.",
      },
    },
    wipe: {
      title: "Delete history",
      intro: "Deletes PowerPilot's own plans and what was worked out from them, for a fresh start. Settings, devices and Home Assistant's statistics are kept.",
      open: "Delete history…",
      cats: {
        plan: "Plan against outcome and savings",
        measured: "Measured hours and battery cycles",
        battery_cost: "Battery cost per kWh",
        load_profile: "House use per hour (learnt profile)",
        notices: "Recent notices",
      },
      catNotes: {
        plan: "The plan per hour, the saving per day and what was learnt from the inverter's AI. The measured outcome stays.",
        measured: "Past days are shown again from Home Assistant's statistics, without a plan.",
        battery_cost: "Starts again with the next charge. Not by date.",
        load_profile: "Learnt again from now on. Not by date.",
        notices: "The list on this tab. Nothing is sent.",
      },
      before: "Only before",
      beforeNote: "Empty deletes everything. With a date, that day and later are kept.",
      warning: "This can not be undone.",
      confirm: "Type {word} to confirm",
      word: "delete",
      cancel: "Cancel",
      go: "Delete",
      busy: "Deleting…",
      done: "History deleted.",
      failed: "Deleting failed: {error}",
      note: "Use it when old days carry mistakes from earlier versions. Hours that Home Assistant's energy statistics cover come back as outcome only; how the plan looked on those days can not be recreated.",
    },
    noGrid: "Pick a grid meter under Configure to see the house.",
    planHint: "Enter the battery's size, both powers and its level (Configure → Devices) and pick a price sensor to see the battery plan here.",
    tapHint: "Tap a bar",
    resolution: { hour: "60 min", quarter: "15 min" },
    noQuarters: "The price sensor only gives hourly prices",
    quarterStrip: "Strip: the plan per quarter",
    batteryNow: "Battery now",
    suggestion: "PowerPilot's suggestion",
    suggestionNote: "What PowerPilot would do with the inverter profile's strategy. The inverter's own AI runs the battery; nothing is sent to it.",
    shadow: "Shadow mode",
    shadowNote: "Shadow mode: the plan is only shown; the battery is not controlled.",
    planShort: "Plan",
    outcome: "Outcome",
    // The battery also moved the other way inside the hour (v0.71.0).
    alsoMoved: {
      charge: "Also charged {kwh} kWh {when}",
      solar: "Also charged from solar {kwh} kWh {when}",
      discharge: "Also discharged {kwh} kWh {when}",
    },
    stripLegend: "Bar: the plan when the hour began · strip above: what the battery did",
    laneEco: "{name}: Eco",
    laneEv: "{name}: charging",
    laneEvHour: "{name}: charging {kwh} kWh",
    missLegend: "Red edge: did not follow the plan",
    followed: "Followed the plan",
    lastedLonger: "The battery lasted longer than the plan expected",
    missed: "Did not follow the plan",
    cheap: "Cheap hour",
    socLine: "Battery level",
    tempHour: "Outdoor",
    outdoorNow: "Outdoor now",
    tempEffect: "Extra use per °C colder",
    socPlanned: "Battery after the hour: {soc} %",
    socMeasured: "Battery at the end of the hour: {soc} %",
    saving: "Estimated saving",
    load: "House use (estimate)",
    solarForecast: "Solar in the plan",
    loadHour: "House",
    ecoCut: "Eco −{kwh}",
    ecoExtra: "Eco +{kwh}",
    evHour: "Car",
    evCharging: "Car charging (charge plan)",
    priceUnknown: "Price not known yet",
    sellHour: "Sell {price}",
    coversEv: "Battery covers EV charging",
    coversEvNote: "Off: the battery does not discharge into the car during the charge plan's hours.",
    solarHour: "Solar",
    action: {
      charge: "Charge from the grid",
      solar: "Charge from solar",
      discharge: "Cover the house",
      sell: "Sell to the grid",
      both: "Covers the house + sells",
      idle: "Rest",
    },
    reason: {
      cheap_hour: "cheap hour",
      solar_surplus: "solar surplus",
      expensive_hour: "expensive hour",
      hold: "saving for dearer hours",
      battery_low: "battery at its lowest level",
      battery_full: "battery full",
      cycle_limit: "cycles for the day used",
      sell_hour: "selling pays more than keeping it",
      manual: "manual, no plan",
      inverter_ai: "run by the inverter's own AI",
      no_soc: "the battery level is missing",
      no_prices: "no prices yet",
      read_mode: "read mode, no plan",
    },
    tabs: { overview: "Overview", settings: "Settings", devices: "Devices" },
    // Simple / Advanced view (v0.66.0).
    view: {
      title: "View",
      simple: "Simple",
      advanced: "Advanced",
      note: "Simple shows the house, the price and one line per device, with each device's on / off switch. Advanced adds the details, the explanations, every device's own tab and all settings. The choice is kept per Home Assistant user.",
      lock: "Simple view for users who are not administrators",
      lockNote: "On: users who are not administrators always see the Simple view, without the on / off switches and the Settings tab.",
    },
    plain: {
      hpNormal: "Running normally",
      hpEcoNow: "Eco now, until {time}",
      hpEcoLater: "Running normally · Eco {hours}",
      hpOff: "Off now · starts {time}",
      hpOffNow: "Off now",
      evCharging: "Charging now",
      evAt: "Charging {when}",
      evNoCar: "not connected",
      evWaiting: "waiting",
      solarToday: "{kwh} kWh forecast today",
    },
    modeTitle: "Battery mode",
    modeNote: "Read: PowerPilot only shows the battery. Shadow: PowerPilot also makes a plan and shows it. Nothing is ever sent to the battery.",
    modes: { read: "Read", shadow: "Shadow", control: "Control" },
    controlsEv: "Controls EV charging",
    controlsDevices: "Controls devices",
    controlsHp: "Controls the heat pump",
    ecoHour: "Heat pump Eco",
    ecoMark: "Heat pump Eco",
    ev: {
      priority: {
        title: "Priority",
        label: "Priority at the main fuse",
        note: "When the current under the main fuse runs short, the charger with the lowest priority is lowered first (to its lowest current, then paused). Auto puts the car with the least time left before its ready time first. Force charging always counts as High.",
        options: { high: "High", normal: "Normal", auto: "Auto" },
        rank: "{n} of {total}",
        why: { high: "high", boost: "Force charging", deadline: "ready in {h}", normal: "normal", excluded: "automation off" },
        gaveWay: "Lowered so a car with higher priority can charge.",
        excluded: "Automation off: not part of load balancing.",
      },
      title: "Charge plan",
      readNote: "Read mode: no charge plan. Pick Shadow to see what PowerPilot would do, or Control to let it charge the car.",
      modeNotes: {
        read: "Read: PowerPilot only shows the charger.",
        shadow: "Shadow: PowerPilot plans the charging and shows what it would set. Nothing is sent to the charger.",
        control: "Control: PowerPilot sets the charger's current and turns it on and off, within the main fuse.",
      },
      target: "Target",
      readyBy: "Ready by",
      readyByShort: "Ready by",
      controls: "Controls",
      stop: "Stop charging",
      boost: "Force charging",
      boostAmps: "Force charging current",
      boostTarget: "Force charging target",
      controlsNote: "Stop charging overrides everything. Force charging charges now at its own current, whatever the price, until the car reaches its target, then turns itself off. It also turns off when the car is unplugged. Stop and Force charging are never on at the same time.",
      solarMax: "Solar max current",
      solarMaxNote: "Solar charging never goes above this current.",
      solarDrop: "Solar drop delay",
      solarDropNote: "How long the surplus must stay too low before solar charging lowers or stops.",
      spikeDelay: "Fast response to sudden load",
      spikeDelayNote: "When the house suddenly buys power (oven, washing machine) while the sun holds, the current drops in one step after this many seconds. 0 = off.",
      importThreshold: "Grid import threshold",
      importThresholdNote: "Buying more than this counts as a sudden load.",
      handsOff: "Manual: a charge started by hand is left alone; only the main fuse can lower or stop it.",
      week: "Weekly planner",
      weekSub: "EV target and ready time per day · Car ready toggle",
      weekEv: "EV target",
      readyBy: "Ready by",
      allDays: "All days",
      today: "Today",
      dayInitials: ["M", "T", "W", "T", "F", "S", "S"],
      carReady: "Car ready",
      readyTime: "Ready time",
      weekNote: "Car ready on: the charge plan charges during the cheapest hours before the ready time, day or night, up to the EV target. Off: no planned charging; the car charges on solar surplus only.",
      plan: "Charge plan",
      profile: "Charging profile",
      profiles: { manual: "Manual", solar_surplus: "Solar surplus" },
      nightAmps: "Charge plan current",
      keepWeekly: "Keep weekly charging",
      keepWeeklyNote: "Off: a car-ready day turns itself off once its ready time has passed (one-off days).",
      solarSkip: "Skip the night before a sunny day",
      solarSkipNote: "With at least this much solar forecast for the next day, the night before is only a reserve (0 = off).",
      settingsNote: "The missing energy is placed on the cheapest hours before the ready time; an hour with forecast solar surplus counts at the price the solar power would sell for. With the Solar surplus profile, the car also takes live surplus outside those hours.",
      states: { charge: "Charging", solar: "Charging on solar", idle: "Not charging", paused: "Paused by the main fuse" },
      banner: { charging: "Car charging", boost: "Force charging", stop: "Charging stopped", plan: "Charge plan running", paused: "Paused by the main fuse" },
      ringCar: "Car", ringBattery: "Home battery", ringTarget: "target {v}", ringLimit: "limit {v}",
      reasons: {
        planned: "planned hour", solar_surplus: "solar surplus", target_reached: "target reached",
        waiting: "planned later", waiting_for_prices: "waiting for prices to the ready time",
        no_car_level: "no car level", no_capacity: "no battery size set",
        no_prices: "no prices yet", fuse_limit: "main fuse", guest: "guest car, cheapest hours",
        no_ready_day: "no car-ready day, solar only", no_car: "no car plugged in",
        stopped: "Stop charging is on", boost: "Force charging", boost_done: "Force charging target reached",
      },
      readyDay: "Ready day",
      reserve: "Night before a sunny day: reserve only",
      charger: "Charger",
      noCar: "No car plugged in",
      plugInPlan: "Charges from {at} once the car is plugged in",
      control: { switch: "switch", buttons: "start / stop buttons" },
      legendCheap: "Cheapest hours",
      wouldSet: "Would be: charger {a}",
      sets: "Charger {a}",
      off: "off",
      carLevel: "Car level",
      needed: "Energy needed",
      planned: "Planned",
      wants: "Wants",
      fuseAllows: "Main fuse allows",
      fuseWould: "Load balancing would allow",
      trip: "stop",
      chargedToday: "Charged today",
      solarStart: "Solar start threshold",
      solarStartNote: "Shifts the surplus needed to start (6.5 A per phase) and to keep charging (5.5 A). Negative: starts earlier, and some power is bought.",
      batteryFirst: "Home battery first up to",
      batteryFirstNote: "Below this level the home battery keeps its solar charging and the car gets only what would be sold (0 = car first, 100 = battery always first).",
      solarLine: "Solar surplus {w}, needs {need} to start",
      batteryHolds: "home battery first ({soc})",
      pending: {
        start: "starts in {s}", increase: "raises in {s}", decrease: "lowers in {s}",
        stop: "stops in {s}", deadband_start: "starts at the lowest current in {s}",
        start_block: "start blocked for {s}",
        settle: "waits for the charger {s}", charger_paused: "paused by the charger",
        spike: "sudden load, lowers in {s}",
      },
      legendCharge: "Planned charging",
      readSolar: "Planned charging on solar",
      chartEnds: "Ready time, {at}",
      readyMark: "Ready {at}",
      car: "Car",
      guest: "Guest",
      carNote: "Guest = a car without sensors, charged during the cheapest hours before the ready time. A car that comes home and is plugged in is picked automatically.",
      carLevel2: "Level",
      carLimit: "Charge limit",
      carBattery: "Battery",
      carOn: "Car on",
      carNone: "not on a charger",
      onCharger: "on {names}",
    },
    fuse: {
      title: "Main fuse",
      house: "House",
      chargers: "EV chargers",
      room: "Room for automation",
      order: "Priority when current runs short",
      orderNote: "The last one is lowered first, to its lowest current, then paused. The house is never lowered, the home battery gives up its grid charging first, and heat pumps are not touched.",
      excluded: "automation off, not balanced",
      status: "Status",
      overloaded: "Over the fuse",
      hardTrip: "A phase is above the hard limit.",
      mode: "Load balancing",
      modes: { adjust: "shows and limits", display: "only shows", none: "off" },
      battery: "The home battery balances itself; its grid charging is credited back.",
      noData: "No current readings yet (phase current sensors or the grid meter).",
    },
    readBadge: "Read mode",
    history: "Plan against outcome",
    historyNote: "Per day: what the plan expected the battery to save and what it actually saved, from the meters. Both are compared with the plan each hour began with. Energy the battery holds more (or less) at the end of the day counts at what that energy cost to charge (a running average, also across days), so charging tonight for tomorrow's expensive hours does not make the day look dear, and tomorrow uses it at what it cost tonight. A day below the line cost more than it saved. Outcome against plan compares the totals.",
    hist: {
      saved: "Saved",
      cost: "Cost",
      days: "{n} days",
      versus: "Outcome against plan",
      share: "Of the plan",
      better: "Better by",
      worse: "Worse by",
      same: "As planned",
      below: "Below the line: cost more than it saved",
      inProgress: "in progress",
    },
    historyEmpty: "Shows up after the first full hours.",
    planned: "Plan",
    actualSaving: "Outcome",
    total: "Total",
    off: "Off",
    on: "Running",
    eco: "Eco",
    unknown: "Unknown",
    indoor: "Indoor",
    power: "Power",
    outdoor: "Outdoor",
    situation: {
      no_grid: "No grid meter selected.",
      solar_export: "The sun covers the house and the rest is sold.",
      solar_battery: "The sun charges the battery.",
      solar_covers: "The sun covers the house.",
      battery_covers: "The battery covers the house.",
      grid_battery: "The battery charges from the grid.",
      grid: "The house buys from the grid.",
      solar_battery_help: "The house runs on the sun and the battery.",
      solar_grid: "The house runs on the sun and bought power.",
      battery_export: "The battery covers the house and the rest is sold.",
      battery_grid: "The house runs on the battery and bought power.",
      battery_solar: "The house runs on the battery and the sun.",
      grid_solar: "The house runs on bought power and the sun.",
      grid_battery_help: "The house runs on bought power and the battery.",
    },
  },
  sv: {
    title: "PowerPilot",
    readOnly: "Läser bara",
    settings: "Inställningar för planen",
    settingsNote: "Planen använder ändringar direkt. 0 cykler = ingen gräns, 0 i prisskillnad = av.",
    setting: {
      minLevel: "Lägsta batterinivå",
      maxCycles: "Max cykler per dygn",
      minSpread: "Minsta prisskillnad",
      reserve: "Reserv för egen användning",
      wearCost: "Slitagekostnad per såld kWh",
      ceiling: "Tak",
      greenLine: "Grön linje vid",
    },
    strategyTitle: "Strategi",
    strategies: { self_use: "Self-use First", balanced: "Balanced Energy", profit: "Profit Max", inverter: "Växelriktarens AI" },
    strategyNotes: {
      inverter: "Växelriktarens AI: batteriet styrs av tillverkaren (till exempel Sigenergys AI), som utan PowerPilot. PowerPilot läser bara batteriet: inga plannotiser och inget skickas till det. I bakgrunden planerar den batteriet med din växelriktarprofils strategi, visar den planen i prisgrafen som PowerPilots förslag bredvid vad batteriet faktiskt gjorde, och lär sig, timme för timme, vad växelriktarens AI gör bättre eller sämre. Allt annat (elbilsladdning, värmepumpar) planeras som förut.",
      self_use: "Self-use First: batteriet täcker bara husets egen förbrukning på dyra timmar och laddas på billiga timmar eller av solen. Det säljer aldrig till nätet, bara sol som inte får plats säljs.",
      balanced: "Balanced Energy: huset går först, men batteriet får också sälja till nätet när säljpriset minus slitage klart slår att spara energin till senare. Det säljer aldrig under reserven för egen användning.",
      profit: "Profit Max: planen går efter mest pengar. Batteriet laddas på billiga timmar och laddar ur på de mest lönsamma timmarna, till huset och till nätet, ner till lägsta nivån.",
    },
    strategyRead: "Strategin ändrar bara planen. PowerPilot styr aldrig batteriet.",
    // Växelriktarens AI (v0.69.0): profiler och vad som lärts.
    inv: {
      title: "Växelriktarens AI styr batteriet",
      intro: "PowerPilot läser bara batteriet här: inga plannotiser och inget skickas till det. Prisgrafen visar PowerPilots förslag med profilens strategi. Välj profilen för läget växelriktaren kör nu; PowerPilot lär sig för varje profil för sig.",
      profile: "Växelriktarprofil",
      comparedWith: "Jämförs med PowerPilots {strategy}.",
      edit: "Ändra profil",
      add: "Ny profil",
      addTitle: "Ny profil",
      editTitle: "Ändra profil",
      name: "Namn",
      namePlaceholder: "till exempel Egen förbrukning",
      nameNote: "Använd lägets namn i växelriktarens app; olika växelriktare kallar lägena olika.",
      compareWith: "Jämför med",
      save: "Spara",
      cancel: "Avbryt",
      remove: "Ta bort",
      removeSure: "Ta bort för gott",
      removeNote: "Tar du bort en profil försvinner också det som lärts med den.",
      note: "När du byter läge i växelriktarens app, välj dess profil här (eller med select.powerpilot_inverter_profile i en automation).",
      errors: { name: "Ge profilen ett namn.", name_taken: "Det finns redan en profil med det namnet.", too_many: "Högst 8 profiler.", last: "Den sista profilen kan inte tas bort.", failed: "Profilen kunde inte sparas." },
      learnTitle: "Lärt av växelriktarens AI",
      fromProfile: "Lärt medan växelriktarens AI körde profilen {name}.",
      noLessons: "Visas efter de första hela timmarna med växelriktarens AI.",
      todayBetter: "I dag gjorde växelriktarens AI {amount} bättre än PowerPilots plan ({hours} timmar).",
      todayWorse: "I dag gjorde växelriktarens AI {amount} sämre än PowerPilots plan ({hours} timmar).",
      todaySame: "I dag gav växelriktarens AI och PowerPilots plan lika ({hours} timmar).",
      totalBetter: "Totalt gjorde växelriktarens AI {amount} bättre ({days} dagar, {hours} timmar).",
      totalWorse: "Totalt gjorde växelriktarens AI {amount} sämre ({days} dagar, {hours} timmar).",
      totalSame: "Totalt gav växelriktarens AI och PowerPilot lika ({days} dagar, {hours} timmar).",
      same: "Samma beslut som PowerPilot {share} % av timmarna.",
      patterns: {
        sold: "AI:n sålde, PowerPilot skulle inte",
        skipped_sell: "PowerPilot skulle sälja, AI:n gjorde det inte",
        charged: "AI:n laddade, PowerPilot skulle inte",
        skipped_charge: "PowerPilot skulle ladda, AI:n gjorde det inte",
        discharged: "AI:n täckte huset, PowerPilot skulle spara",
        held: "AI:n sparade, PowerPilot skulle täcka huset",
      },
      patternHours: "{hours} timmar, mest kl {clock}",
      quarterHours: "{n} med kvartspriser",
      needData: "Förslag behöver fler timmar på nuvarande inställningar: {hours} av {need} timmar, {days} av {needDays} dagar.",
      noSuggestions: "Ingen inställning att föreslå: inget tydligt mönster där växelriktarens AI gör bättre.",
      suggestTitle: "Föreslagna inställningar",
      suggest: { min_spread: "Minsta prisskillnad", max_cycles: "Max cykler per dygn", wear_cost: "Slitage per såld kWh", strategy: "Strategi" },
      why: {
        sold: "AI:ns försäljning gav {amount} mer på {hours} timmar.",
        skipped_sell: "Att inte sälja gav AI:n {amount} mer på {hours} timmar.",
        charged: "AI:ns extra laddning gav {amount} mer på {hours} timmar.",
        skipped_charge: "Att hoppa över de laddningarna gav AI:n {amount} mer på {hours} timmar.",
      },
      apply: "Använd",
      learnNote: "Per timme: vad växelriktarens AI gjorde mot PowerPilots beslut från timmens början, spelat om från samma batterinivå på samma förbrukning, sol och priser. Energi kvar i batteriet räknas till dagens medianpris. Inget ändras av sig självt: ett förslag ändrar en PowerPilot-inställning först när du använder det.",
      historyTitle: "Vad batteriet gav",
      historyNote: "Vad växelriktarens AI sparade per dag mot inget batteri, mätt.",
    },
    aiTitle: "PowerPilot AI",
    aiNote: "Hur PowerPilot AI planerar hemmabatteriet. Det gäller hela systemet, eftersom växelriktaren oftast sköter både solpanelerna och batteriet.",
    strategyNow: "Strategi",
    strategyChange: "Ändra under Inställningar",
    batterySold: "Batteriet säljer {kwh} kWh",
    batteryBoth: "Till huset {house} kWh · säljs {sold} kWh",
    house: "Hus",
    solar: "Sol",
    grid: "Nät",
    battery: "Batteri",
    heatPump: "Värmepump",
    deviceTypes: { heat_pump: "Värmepump", ev_charger: "Elbilsladdare", car: "Bil", solar: "Solceller", battery: "Hemmabatteri", other: "Enhet" },
    level: "Nivå",
    usableEnergy: "Användbart över lägsta nivå",
    forecastToday: "Prognos i dag",
    forecastTomorrow: "Prognos i morgon",
    selfUse: "Används hemma nu",
    planNow: "Planen nu",
    auto: {
      title: "Automatik",
      summary: "{n} på automatik · drar {power} nu",
      none: "Ingen enhet här kan gå på automatik. Det kan värmepumpar, hemmabatteriet och elbilsladdare (Konfigurera → Enheter).",
      control: "Auto (styr)",
      shadow: "Auto (skugga)",
      readOnly: "Läser bara",
      onSolar: "{h} h på sol",
      allOff: "Inget går på automatik nu. Slå på en enhet med dess reglage.",
      toggle: "Automatik för {name}",
      toggleNote: "Reglaget slår på en enhets automatik (Skugga, eller Styra för en enhet som hade det) eller av (Läsa). Övriga inställningar finns på enhetens flik.",
    },
    solarValue: {
      title: "Vad solen är värd",
      usedToday: "Använt hemma i dag",
      priceNow: "Nu: använda {buy} · sälja {sell}",
      surplus: "Överskott under resten av dagen",
      surplusWorth: "{kwh} kWh: värt {sold} sålt, {used} använt hemma",
      note: "Solel som används hemma sparar köppriset (spotpris med moms, påslag, nätavgift och skatt); överskottet ger säljpriset (spotpris + nätnytta) om det säljs. Värmepumpar på Auto flyttas till överskottet när det blir billigare. Prisdelarna ställs in under Konfigurera → Priser.",
    },
    batteryValue: {
      title: "Vad batteriet är värt",
      homeNow: "Används hemma nu",
      homeToday: "Använt hemma i dag",
      note: "Batterienergi som används hemma sparar köppriset (spotpris med moms, påslag, nätavgift och skatt). Det som säljs visas för hela huset på fliken Översikt.",
    },
    cycles: {
      title: "Battericykler",
      today: "I dag",
      average: "Snitt · {n} dagar",
      limit: "Planens gräns per dygn",
      noLimit: "Ingen gräns",
      out: "{kwh} kWh ur",
      empty: "Inga cykler uppmätta än. De räknas från i dag.",
      noSize: "Ställ in batteriets storlek under Konfigurera → Enheter för att räkna cykler.",
      legend: "Cykler per dag",
      legendLimit: "Planens gräns",
      note: "En cykel är en batteristorlek energi som tagits ur batteriet: ett batteri på 10 kWh som levererar 5 kWh under en dag har gjort 0,5 cykler. Räknas från batteriets effekt var 5:e minut, så laddning och urladdning inom samma timme räknas båda. Batteriplanens egen gräns är \"Max cykler per dygn\" under Inställningar för planen nedan.",
    },
    flow: {
      title: "Energistatistik",
      estimated: "Uppskattad fördelning",
      data5min: "5-minutersdata",
      dataHour: "timdata",
      dataMixed: "5-minuters- och timdata",
      solar: "Sol",
      battery: "Batteri",
      grid: "Nät",
      load: "Huset",
      from: { solar: "Solen producerade", battery: "Batteriet laddade ur", grid: "Köpt från nätet" },
      to: { battery: "Batteriet laddade", load: "Använt i huset", grid: "Sålt till nätet" },
      noData: "Ingen energidata för den här dagen än.",
      note: "Varifrån dagens energi kom (vänster) och vart den tog vägen (höger). Mätarna säger bara hur mycket solpanelerna gav, hur mycket hemmabatteriet laddade och laddade ur och hur mycket huset köpte och sålde, så PowerPilot fördelar var 5:e minut: huset tar solen först, sedan batteriet, sedan nätet; batteriet laddas av det solen har över, sedan från nätet; det som säljs är först solens överskott, sedan batteriets. Timmar från före den här versionen eller från Home Assistants statistik fördelas per timme. Tryck på en ruta för att se vart dess energi tog vägen; tryck igen för att gå tillbaka.",
    },
    day: {
      today: "I dag",
      yesterday: "I går",
      tomorrow: "I morgon",
      prev: "Föregående dag",
      next: "Nästa dag",
      backToday: "Tillbaka till i dag",
      loading: "Hämtar…",
      empty: "Inget sparat för den här dagen.",
      failed: "Kunde inte hämta dagen.",
      bought: "Köpt",
      sold: "Sålt",
      net: "Nettokostnad",
      paid: "Snittpris för köpt el",
      saved: "Batteriet sparade",
      solar: "Sol",
      house: "Huset använde",
      noteLog: "Från PowerPilots dagslogg.",
      noteStats: "Uppskattat ur Home Assistants timstatistik.",
      noteMixed: "Från PowerPilots dagslogg; övriga timmar uppskattade ur Home Assistants timstatistik.",
    },
    cost: {
      cost: "Kostnad",
      costSub: "köpt {bought} · sålt {sold}",
      paid: "Snittpris köpt el",
      saved: "Batteriet sparade",
    },
    systemTitle: "Hela systemet",
    notify: {
      title: "Mobilnotiser",
      none: "Inga telefoner valda. Välj dem under Konfigurera → Notiser (Home Assistants mobilapp).",
      note: "Skickas till telefonerna som valts under Konfigurera → Notiser. En brytare stänger bara av mobilen: alla notiser visas ändå under Senaste notiserna.",
      events: {
        charging: "Laddning startad / stoppad",
        target_reached: "Bilen är klar",
        target_risk: "Målet kanske inte nås i tid",
        plug_in: "Koppla in bilen (från 20:00)",
        hard_trip: "Huvudsäkringen stoppade laddarna",
        prices_missing: "Morgondagens priser saknas (från 15:00)",
        battery_plan: "Batteriplanen ändras (Skugga)",
        battery_mismatch: "Batteriet följer inte planen (10 min)",
        battery_state: "Batteriet börjar ladda, ladda ur eller vila",
        heat_pump_eco: "Värmepumpens Eco gick inte att sätta",
        heat_pump_power: "Värmepumpen gick inte att stänga av",
        charger_no_response: "Laddaren svarade inte på start / stopp",
        fuse_overload: "Fas över gränsen vid huvudsäkringen, ingen laddare att sänka",
        monthly_report: "Månadsrapport den 1:a",
      },
      recentTitle: "Senaste notiserna",
      recentNone: "Inga notiser än.",
      recentNote: "De 30 senaste notiserna, nyast först, även de slag som är avstängda för mobilen. De finns också i Home Assistants logbok.",
      unsent: "Inte skickad: inga telefoner valda.",
      phoneOff: "Inte skickad till mobilen: avstängd för det här slaget.",
    },
    houseStyleTitle: "Husbild",
    ceilingTitle: "Prisgraf",
    ceilingNote: "Alla prisgrafer (Översikt, enheternas flikar och dashboard-korten) ritas från 0 till detta pris, så att en stapels höjd betyder samma sak varje dag. En dag med högre pris höjer skalan i hela steg; topplinjen blir då orange med en pil. I dag och I morgon har samma skala.",
    scaleRaised: "Skalan höjd till {v}: ett pris ligger över taket",
    greenLineNote: "Grön linje: ett tydligt grönt streck i alla prisgrafer vid detta pris, så att alla hemma direkt ser om priset ligger under. 0 = inget streck.",
    greenLineOff: "Av",
    houseStyles: { neon: "Neonglas", iso: "3D-hus" },
    houseStyleNote: "Huset som ritas på fliken Översikt. Neonglas: ett glashus på ett upplyst golv med flöden av ljus; 3D-hus: samma hus i dagsljusfärger.",
    devices: "Enheter",
    devicesEmpty: "Inga enheter. Lägg till solceller, hemmabatteri, värmepumpar, elbilsladdare med mera under Konfigurera → Enheter.",
    energyToday: "Energi i dag",
    hp: {
      title: "Schema",
      mode: "Läge",
      modeNote: "Läsa: PowerPilot visar bara värmepumpen. Skugga: PowerPilot visar också när värmepumpen skulle gå och dess Eco-timmar. Styra: PowerPilot styr också värmepumpen så som valts under Styrning: Eco under Eco-timmarna och/eller av utanför drifttimmarna. Inget annat skickas till värmepumpen.",
      controlType: "Styrning",
      controlTypes: { eco: "Bara Eco", onoff: "Bara på/av", both: "Båda" },
      controlTypeNote: "Används i Styra. Bara Eco stänger aldrig av värmepumpen (för en värmepump som måste gå på vintern). På/av stänger av den utanför drifttimmarna och slår på den igen när en drifttimme kommer.",
      powerEntity: "Slår på/av {entity}",
      powerEntityMissing: "Välj på/av-entiteten under Konfigurera → Enheter → den här värmepumpen → På/av-styrning, så att Styra kan slå av och på den.",
      powerOff: "Av utanför drifttimmarna",
      powerSet: "avstängd av PowerPilot",
      powerPending: "skickat, väntar på värmepumpen",
      powerFailed: "värmepumpen stängdes inte av",
      powerByHand: "påslagen för hand, lämnas i fred",
      powerTurnsOff: "stänger av den",
      powerWould: "skulle stänga av den",
      powerNoEntity: "ingen på/av-entitet vald, så inget stängs av",
      schedule: "Schema",
      schedules: { auto: "Auto", manual: "Manuellt" },
      autoNote: "Auto: värmepumpen planeras gå under dygnets billigaste timmar. En timme med prognostiserat solöverskott räknas till det pris solelen skulle säljas för.",
      manualNote: "Manuellt: start- och stopptid per veckodag. En stopptid före starttiden går över midnatt.",
      runHours: "Drifttimmar per dygn",
      outdoorLimit: "Bara under en viss utetemperatur",
      maxOutdoor: "Utetemperatur under",
      days: { monday: "Mån", tuesday: "Tis", wednesday: "Ons", thursday: "Tor", friday: "Fre", saturday: "Lör", sunday: "Sön" },
      start: "Start",
      stop: "Stopp",
      wouldRun: "Skulle gå nu",
      wouldRest: "Skulle inte gå nu",
      willRun: "Ska gå nu",
      willRest: "Ska inte gå nu",
      plannedUntil: "Planerat till {until}",
      settingsTitle: "Inställningar",
      next: "nästa {time}",
      notPlanned: "inget planerat",
      readNote: "Läsläge: inget schema. Välj Skugga nedan för att se ett.",
      reasons: { auto: "billigaste timmarna", manual: "manuellt schema", outdoor_limit: "för varmt ute", no_prices: "inga priser än" },
      legendRun: "Skulle gå",
      legendWillRun: "Ska gå",
      legendBlocked: "Stoppad av utetemperaturgränsen",
      legendSolar: "På solöverskott",
      solarHours: "På sol",
      ecoTitle: "Eco vid dyra timmar",
      ecoNote: "Värmepumpen går på Eco under dygnets dyraste timmar, så att mindre el köps till de högsta priserna. Med 6 Eco-timmar per dygn får dygnets 6 dyraste timmar Eco, oavsett vad hemmabatteriet gör.",
      ecoMax: "Högst Eco-timmar per dygn",
      ecoDuring: "Mindre förbrukning under Eco (kWh per timme)",
      ecoRebound: "Extra förbrukning efter Eco (kWh totalt)",
      ecoReboundHours: "Sprids över (timmar efter Eco)",
      ecoCold: "Färre Eco-timmar när det är kallt",
      ecoMinOutdoor: "Ingen Eco vid eller under (dygnssnitt)",
      ecoColdNote: "Använder väderprognosens medeltemperatur för dygnet: alla dina Eco-timmar från 0 °C och uppåt, inga vid gränsen och kallare, däremellan på en rak linje. Kräver en utetemperaturgivare eller en väderentitet (Konfigurera → Alla inställningar).",
      ecoColdToday: "I dag: {n} av {max} Eco-timmar (snitt {temp} °C)",
      ecoColdTomorrow: "I morgon: {n} av {max} (snitt {temp} °C)",
      ecoLoadNote: "Eco är ett sparläge, inte av: värmepumpen går i kortare intervaller och sänker börvärdet. Batteriplanen räknar med lite lägre förbrukning under Eco och högre efteråt, när värmepumpen går för fullt för att hämta igen, spritt över de timmar du väljer.",
      ecoLoadControlOnly: "Räknas i Styra, där Eco verkligen sätts.",
      ecoRunning: "går i kortare intervaller, som den ska i Eco",
      ecoEntityMissing: "Välj Eco-entiteten under Konfigurera → Enheter → den här värmepumpen → Eco-styrning, så att Styra kan ställa om den.",
      ecoEntity: "Ställer om {entity}",
      ecoNow: "Eco nu",
      ecoSet: "satt av PowerPilot",
      ecoPending: "skickat, väntar på värmepumpen",
      ecoFailed: "värmepumpen gick inte till Eco",
      ecoByHand: "avstängt för hand, lämnas ifred",
      ecoOutside: "I Eco utanför Eco-timmarna",
      ecoReleasing: "PowerPilot tar den ur Eco",
      ecoOutsideWould: "PowerPilot skulle ta den ur Eco i Styra",
      ecoWould: "skulle sätta Eco",
      ecoSets: "sätter Eco",
      ecoNoEntity: "ingen Eco-entitet vald, så inget ställs om",
      ecoHours: "Eco {hours}",
      legendEco: "Eco vid dyra timmar",
      noScheduleNote: "Bara Eco: värmepumpen går alla timmar och behöver inga drifttimmar. De används bara när Styra också slår av och på den.",
      ecoHoursToday: "Eco-timmar framåt",
      ecoReasons: {
        dearest: "en av dygnets dyraste timmar",
        not_now: "Eco planerat senare",
        none_left: "inga fler Eco-timmar",
        no_prices: "inga priser än",
        off: "av",
      },
    },
    chargerStatus: "Laddarens status",
    deviceState: {
      heat_pump: { off: "Pump står still", on: "Pump går", eco: "Pump går · Eco på", eco_off: "Pump står still · Eco på", unknown: "Okänt" },
      ev_charger: { charging: "Laddar", connected: "Bil ansluten", no_car: "Ingen bil", complete: "Fulladdad", offline: "Ingen kontakt", idle: "Laddar inte", unknown: "Okänt" },
      car: { connected: "Hemma, inkopplad", home: "Hemma", away: "Borta", unknown: "Okänt" },
      solar: { producing: "Producerar", idle: "Vilar", unknown: "Okänt" },
      battery: { charging: "Laddar", discharging: "Laddar ur", idle: "Vilar", unknown: "Okänt" },
      other: { on: "På", off: "Av", unknown: "Okänt" },
    },
    hpState: {
      pump: "Pump", running: "Går", stopped: "Står still",
      eco: "Eco", on: "På", off: "Av", ecoOn: "Eco på", ecoOff: "Eco av",
      pumpRunning: "Pump går", pumpStopped: "Pump står still",
    },
    import: "Köper",
    export: "Säljer",
    charging: "Laddar",
    discharging: "Laddar ur",
    idle: "Vilar",
    solarLearn: {
      title: "Prognos mot utfall",
      forecast: "Prognos",
      actual: "Producerat",
      learning: "Lär sig: {n} dag(ar) kvar innan prognosen rättas.",
      off: "Rättningen är av: planen använder prognosen som den är. Dagarna lärs ändå.",
      high: "Prognosen brukar ligga {pct} % för högt.",
      low: "Prognosen brukar ligga {pct} % för lågt.",
      right: "Prognosen brukar stämma ganska bra.",
      today: "I dag",
      tomorrow: "I morgon",
      raw: "prognos {kwh}",
      switch: "Rätta solprognosen",
      note: "Varje dag jämför PowerPilot prognosen som nattens plan använde med vad panelerna producerade, och lär sig hur mycket prognosen missar på grå, halvklara och klara dagar och hur solen fördelar sig över timmarna (skugga, takets riktning). Batteriplanen, solöverskottet och värmepumparna använder den rättade prognosen; från kl 10 följer resten av dagen också hur dagen har gått. Börjar efter 7 dagar.",
    },
    month: {
      title: "Månadsrapport",
      saved: "sparat",
      battery: "Hembatteri",
      estimate: "uppskattat",
      shadow: "hade sparat {kr} (Skugga)",
      solar: "Solelen var värd",
      notSaving: "räknas inte som PowerPilots",
      kwh: "{kwh} kWh laddat",
      since: "Räknas från {date}.",
      empty: "Inget räknat än den här månaden.",
      loading: "Hämtar…",
      report: "Ta ut rapport",
      reportTitle: "Rapport",
      periods: { this_month: "Den här månaden", last_month: "Förra månaden", custom: "Välj datum" },
      from: "Från",
      to: "Till",
      formats: { csv: "CSV (Excel)", html: "Skriv ut / PDF" },
      reportGo: "Ladda ner",
      reportBusy: "Gör rapporten…",
      reportFailed: "Rapporten misslyckades: {error}",
      reportNote: "Sparat per enhet, köpt och sålt, sol och batteriet, totalt och per dag.",
      close: "Stäng",
      simple: "PowerPilot har sparat {kr} i {month}",
      viewMonth: "Månad",
      viewYear: "År",
      previous: "Föregående",
      next: "Nästa",
      savedYear: "sparat i år",
      today: "I dag, räknas fortfarande",
      yearNote: "Varje månads summa; tryck på en månad för att öppna dess kalender. Året visar de månader PowerPilot sparar (de senaste 12).",
      legendSaved: "sparat",
      legendLost: "kostade mer än utan PowerPilot",
      daySaved: "sparat",
      dayLost: "kostade mer",
      dayNothing: "inget räknat",
      barsNote: "Varje dag visar vad PowerPilot sparade den dagen; tryck på en dag för att se vad den består av. Ju starkare färg, desto större belopp. Hembatteriet räknas timme för timme: en timme det laddar kostar, en timme det används sparar. En dag det mest laddar upp inför nästa dag kan därför bli röd, och besparingen syns den dag energin används.",
      note: "Hembatteri: den uppmätta besparingen per timme (timmen med batteriet mot samma timme utan). Elbilsladdare i Styra: varje laddning mot att ladda direkt vid inkoppling med full ström; på båda sidor kostar solöverskott det den hade sålts för, resten köppriset. Värmepumpar: Ecos uppskattning (mindre förbrukning under Eco, den extra förbrukningen efter, var och en till sin timmes pris). Skugga är vad den hade sparat och ingår inte i summan. Solelens värde (använd hemma till köppris, såld till säljpris) visas för sig.",
    },
    weather: {
      title: "Vädret i planen",
      ahead: "De närmaste {h} timmarna: {kwh} kWh för huset, snitt {temp} °C",
      slope: "Huset drar {kw} kW mer per grad kallare (inlärt)",
      noSlope: "Temperaturens effekt lärs in när tillräckligt många timmar med olika temperatur har setts.",
      line: "Utetemperatur",
    },
    solarStrip: {
      madeToday: "Producerat i dag",
      forecastToday: "Prognos i dag",
      ofForecast: "av {kwh} kWh prognos",
      forecastTomorrow: "Prognos i morgon",
      total: "Totalt producerat",
    },
    iso: {
      title: "Huset nu",
      outdoor: "Ute",
      waiting: "Väntar",
      in: "laddar",
      out: "laddar ur",
      car: "bil {soc} %",
      today: "Idag {kwh} kWh",
      next: "Nästa: {when}",
      now: "nu",
      chargedToday: "Laddat idag",
      nextCharge: "Nästa laddning",
      noPlan: "Ingen planerad",
      target: "mål {target} %",
      by: "kl {time}",
      forceSub: "Laddar nu till målet, oavsett pris",
      start: "Starta",
      stop: "Stoppa",
      current: "Ström",
      targetLabel: "Mål",
      needsControl: "Laddar bara när laddboxens läge är Styr.",
      sell: "Säljpris",
      badge: {
        force: "Tvinga laddning",
        plan: "Laddplan {when}",
        byPlan: "Laddar enligt plan",
        solar: "Sol",
        stopped: "Stoppad",
        read: "Automatik av",
        prices: "Väntar på priser",
        off: "Laddning: Av",
      },
    },
    price: "Elpris",
    now: "Nu",
    details: "Detaljer",
    hideDetails: "Dölj detaljer",
    explain: "Förklaring",
    explainHide: "Dölj förklaring",
    min: "Lägst",
    avg: "Snitt",
    max: "Högst",
    noPrices: "Ingen prissensor vald. Välj en under Konfigurera.",
    waitSensor: "Väntar på prissensorn {sensor}…",
    waitPrices: "Väntar på priser från {sensor}… Om meddelandet står kvar saknar sensorn kanske en prislista som PowerPilot kan läsa.",
    unsupportedTitle: "Inga timpriser från {sensor}",
    unsupportedText: "Sensorn finns men har ingen lista med timpriser som PowerPilot kan läsa: den saknar attributen today / tomorrow (eller raw_today / raw_tomorrow), och Nord Pool-integrationen i den här Home Assistant ger inga priser för den. Det beror oftast på att Nord Pool-sensorn från den inbyggda integrationen synkas från en annan Home Assistant (till exempel med Remote Home Assistant): tillståndet följer med, men priserna finns bara via Nord Pool-tjänsten i den instans där integrationen är installerad.",
    unsupportedFix: "Åtgärd: installera Nord Pool-integrationen i den här Home Assistant och välj dess sensor under Konfigurera, eller välj en sensor med attributen today / tomorrow (till exempel Nord Pool från HACS, som även fungerar när den synkas). PowerPilot fortsätter att försöka under tiden.",
    debugTitle: "Felsökning",
    debugLog: "Felsökningslogg till fil",
    debugNote: "Skriver allt som PowerPilot loggar till powerpilot_logs/ i config-mappen, en fil per dag. De senaste 14 dagarna sparas.",
    xfer: {
      title: "Exportera / importera",
      intro: "Ladda ner PowerPilots inställningar, och om du vill det den har lärt sig, som en fil. Importera den här eller i en annan Home Assistant, för att flytta eller sätta upp ett annat hus.",
      settingsOnly: "Bara inställningar",
      withLearning: "Inställningar och inlärning",
      learningNote: "Inlärning: husets förbrukning per timme, sollärningen, batterikostnaden, planhistoriken, besparingar och dagloggen (ett år av timmar).",
      download: "Ladda ner",
      downloading: "Gör filen…",
      choose: "Importera en fil…",
      reading: "Läser filen…",
      fileInfo: "PowerPilot {version} · gjord {date} · {devices} enheter · {days} dagars historik",
      partSettings: "Inställningar",
      partSettingsNote: "Konfigurera (elnät, priser, enheter, aviseringar) och PowerPilots egna inställningar. En entitet som inte finns här behåller det här husets val. Ett enhetsläge kommer in som högst Skugga.",
      partLearning: "Inlärning",
      partLearningNote: "Ersätter det PowerPilot har lärt sig här. En kopia av nuvarande filer sparas i .storage (.before_import.bak).",
      noLearning: "Filen har ingen inlärning.",
      missing: "Välj igen under Konfigurera → Enheter:",
      warning: "PowerPilot startar om en gång för att läsa filen.",
      go: "Importera",
      confirm: "Ja, importera",
      busy: "Importerar…",
      cancel: "Avbryt",
      done: "Importerat. {n} inställningar satta.",
      doneMissing: "Välj entiteterna i listan ovan under Konfigurera → Enheter.",
      failed: "Misslyckades: {error}",
      errors: {
        not_powerpilot: "Det här är ingen exportfil från PowerPilot.",
        newer_file: "Filen kommer från en nyare PowerPilot. Uppdatera PowerPilot först.",
        broken: "Filen är trasig.",
        too_large: "Filen är för stor.",
        admin: "Bara administratörer kan göra det här.",
      },
    },
    wipe: {
      title: "Radera historik",
      intro: "Raderar PowerPilots egna planer och det som räknats fram ur dem, för att börja om. Inställningar, enheter och Home Assistants statistik behålls.",
      open: "Radera historik…",
      cats: {
        plan: "Plan mot utfall och besparing",
        measured: "Mätta timmar och batteriets cykler",
        battery_cost: "Batteriets kostnad per kWh",
        load_profile: "Förbrukning per timme (inlärd profil)",
        notices: "Senaste notiser",
      },
      catNotes: {
        plan: "Planen per timme, besparingen per dag och det som lärts av växelriktarens AI. Det mätta utfallet finns kvar.",
        measured: "Tidigare dagar visas igen från Home Assistants statistik, utan plan.",
        battery_cost: "Börjar om vid nästa laddning. Inte per datum.",
        load_profile: "Lärs in igen från och med nu. Inte per datum.",
        notices: "Listan på den här fliken. Inget skickas.",
      },
      before: "Bara före",
      beforeNote: "Tomt raderar allt. Med ett datum behålls den dagen och senare.",
      warning: "Det här går inte att ångra.",
      confirm: "Skriv {word} för att bekräfta",
      word: "radera",
      cancel: "Avbryt",
      go: "Radera",
      busy: "Raderar…",
      done: "Historiken är raderad.",
      failed: "Raderingen misslyckades: {error}",
      note: "Använd den när gamla dagar bär på fel från tidigare versioner. Timmar som Home Assistants energistatistik täcker kommer tillbaka som bara utfall; hur planen såg ut de dagarna går inte att återskapa.",
    },
    noGrid: "Välj en nätmätare under Konfigurera för att se huset.",
    planHint: "Ange batteriets storlek, båda effekterna och nivån (Konfigurera → Enheter) och välj en prissensor för att se batteriplanen här.",
    tapHint: "Tryck på en stapel",
    resolution: { hour: "60 min", quarter: "15 min" },
    noQuarters: "Prissensorn ger bara timpriser",
    quarterStrip: "Remsan: planen per kvart",
    batteryNow: "Batteriet nu",
    suggestion: "PowerPilots förslag",
    suggestionNote: "Vad PowerPilot hade gjort med växelriktarprofilens strategi. Växelriktarens AI styr batteriet; inget skickas till det.",
    shadow: "Skuggläge",
    shadowNote: "Skuggläge: planen visas bara; batteriet styrs inte.",
    planShort: "Plan",
    outcome: "Utfall",
    alsoMoved: {
      charge: "Laddade även {kwh} kWh {when}",
      solar: "Laddade även från sol {kwh} kWh {when}",
      discharge: "Laddade även ur {kwh} kWh {when}",
    },
    stripLegend: "Stapel: planen när timmen började · remsan ovanför: det batteriet gjorde",
    laneEco: "{name}: Eco",
    laneEv: "{name}: laddar",
    laneEvHour: "{name}: laddar {kwh} kWh",
    missLegend: "Röd kant: följde inte planen",
    followed: "Följde planen",
    lastedLonger: "Batteriet räckte längre än planen trodde",
    missed: "Följde inte planen",
    cheap: "Billig timme",
    socLine: "Batterinivå",
    tempHour: "Ute",
    outdoorNow: "Ute nu",
    tempEffect: "Extra förbrukning per °C kallare",
    socPlanned: "Batteriet efter timmen: {soc} %",
    socMeasured: "Batteriet vid timmens slut: {soc} %",
    saving: "Beräknad besparing",
    load: "Husets förbrukning (uppskattad)",
    solarForecast: "Sol i planen",
    loadHour: "Huset",
    ecoCut: "Eco −{kwh}",
    ecoExtra: "Eco +{kwh}",
    evHour: "Bilen",
    evCharging: "Bilen laddar (laddplan)",
    priceUnknown: "Pris inte känt än",
    sellHour: "Sälj {price}",
    coversEv: "Batteriet täcker billaddning",
    coversEvNote: "Av: batteriet laddar inte ur till bilen under laddplanens timmar.",
    solarHour: "Sol",
    action: {
      charge: "Laddar från nätet",
      solar: "Laddar med sol",
      discharge: "Täcker huset",
      sell: "Säljer till nätet",
      both: "Täcker huset + säljer",
      idle: "Vilar",
    },
    reason: {
      cheap_hour: "billig timme",
      solar_surplus: "solöverskott",
      expensive_hour: "dyr timme",
      hold: "sparar till dyrare timmar",
      battery_low: "batteriet på lägsta nivå",
      battery_full: "batteriet fullt",
      cycle_limit: "dagens cykler är förbrukade",
      sell_hour: "det lönar sig mer att sälja än att spara",
      manual: "manuellt, ingen plan",
      inverter_ai: "styrs av växelriktarens AI",
      no_soc: "batterinivån saknas",
      no_prices: "inga priser än",
      read_mode: "läsläge, ingen plan",
    },
    tabs: { overview: "Översikt", settings: "Inställningar", devices: "Enheter" },
    // Enkelt / Avancerat läge (v0.66.0).
    view: {
      title: "Visning",
      simple: "Enkel",
      advanced: "Avancerad",
      note: "Enkel visar huset, priset och en rad per enhet, med enhetens på / av-knapp. Avancerad lägger till detaljerna, förklaringarna, varje enhets egen flik och alla inställningar. Valet sparas per Home Assistant-användare.",
      lock: "Enkelt läge för användare utan admin",
      lockNote: "På: användare som inte är administratörer ser alltid Enkelt läge, utan på / av-knapparna och fliken Inställningar.",
    },
    plain: {
      hpNormal: "Kör normalt",
      hpEcoNow: "Eco nu, till {time}",
      hpEcoLater: "Kör normalt · Eco {hours}",
      hpOff: "Avstängd nu · startar {time}",
      hpOffNow: "Avstängd nu",
      evCharging: "Laddar nu",
      evAt: "Laddar {when}",
      evNoCar: "ej ansluten",
      evWaiting: "väntar",
      solarToday: "Prognos i dag {kwh} kWh",
    },
    modeTitle: "Batteriets läge",
    modeNote: "Läsa: PowerPilot visar bara batteriet. Skugga: PowerPilot gör också en plan och visar den. Inget skickas någonsin till batteriet.",
    modes: { read: "Läsa", shadow: "Skugga", control: "Styra" },
    controlsEv: "Styr elbilsladdning",
    controlsDevices: "Styr enheter",
    controlsHp: "Styr värmepumpen",
    ecoHour: "Värmepump Eco",
    ecoMark: "Värmepump Eco",
    ev: {
      priority: {
        title: "Prioritet",
        label: "Prioritet vid huvudsäkringen",
        note: "När strömmen under huvudsäkringen inte räcker sänks laddaren med lägst prioritet först (till sin lägsta ström, och sedan pausas den). Auto sätter bilen med kortast tid kvar till sin klartid först. Tvinga laddning räknas alltid som Hög.",
        options: { high: "Hög", normal: "Normal", auto: "Auto" },
        rank: "{n} av {total}",
        why: { high: "hög", boost: "Tvinga laddning", deadline: "klar om {h}", normal: "normal", excluded: "automatik av" },
        gaveWay: "Sänkt så att en bil med högre prioritet kan ladda.",
        excluded: "Automatik av: ingår inte i lastbalanseringen.",
      },
      title: "Laddplan",
      readNote: "Läsläge: ingen laddplan. Välj Skugga för att se vad PowerPilot skulle göra, eller Styra för att låta PowerPilot ladda bilen.",
      modeNotes: {
        read: "Läsa: PowerPilot visar bara laddaren.",
        shadow: "Skugga: PowerPilot planerar laddningen och visar vad som skulle ställas in. Inget skickas till laddaren.",
        control: "Styra: PowerPilot ställer in laddarens ström och slår på och av den, inom huvudsäkringens gräns.",
      },
      target: "Mål",
      readyBy: "Klar till",
      readyByShort: "Klar till",
      controls: "Styrning",
      stop: "Stoppa laddning",
      boost: "Tvinga laddning",
      boostAmps: "Ström för tvingad laddning",
      boostTarget: "Mål för tvingad laddning",
      controlsNote: "Stoppa laddning går före allt annat. Tvinga laddning laddar nu med sin egen ström, oavsett pris, tills bilen når målet och stänger sedan av sig själv. Den stängs också av när bilen kopplas ur. Stoppa och Tvinga laddning kan aldrig vara på samtidigt.",
      solarMax: "Maxström för sol",
      solarMaxNote: "Solladdningen går aldrig över den här strömmen.",
      solarDrop: "Fördröjning vid minskad sol",
      solarDropNote: "Hur länge överskottet måste vara för lågt innan solladdningen sänker eller stoppar.",
      spikeDelay: "Snabb reaktion på plötslig last",
      spikeDelayNote: "När huset plötsligt köper el (ugn, tvättmaskin) medan solen håller i sig sänks strömmen i ett steg efter så här många sekunder. 0 = av.",
      importThreshold: "Gräns för nätköp",
      importThresholdNote: "Köp över den här gränsen räknas som en plötslig last.",
      handsOff: "Manuell: en laddning som startats för hand lämnas ifred, bara huvudsäkringen kan sänka eller stoppa den.",
      week: "Veckoplanerare",
      weekSub: "Mål och klartid för bilen per dag · Bil klar",
      weekEv: "Bilens mål",
      readyBy: "Klar till",
      allDays: "Alla dagar",
      today: "I dag",
      dayInitials: ["M", "T", "O", "T", "F", "L", "S"],
      carReady: "Bil klar",
      readyTime: "Klartid",
      weekNote: "Bil klar på: laddplanen laddar under de billigaste timmarna före klartiden, dag som natt, upp till bilens mål. Av: ingen planerad laddning; bilen laddas bara med solöverskott.",
      plan: "Laddplan",
      profile: "Laddprofil",
      profiles: { manual: "Manuell", solar_surplus: "Solöverskott" },
      nightAmps: "Laddplanens ström",
      keepWeekly: "Behåll veckoladdning",
      keepWeeklyNote: "Av: en dag med Bil klar stängs av automatiskt när klartiden har passerat (engångsdagar).",
      solarSkip: "Hoppa över natten före en solig dag",
      solarSkipNote: "Med minst så här stor solprognos för nästa dag blir natten före bara en reserv (0 = av).",
      settingsNote: "Energin som saknas läggs på de billigaste timmarna före klartiden; en timme med prognostiserat solöverskott räknas till det pris solelen skulle säljas för. Med profilen Solöverskott tar bilen även direkt överskott utanför de timmarna.",
      states: { charge: "Laddar", solar: "Laddar med sol", idle: "Laddar inte", paused: "Pausad av huvudsäkringen" },
      banner: { charging: "Bilen laddar", boost: "Tvingad laddning", stop: "Laddningen stoppad", plan: "Laddplanen laddar", paused: "Pausad av huvudsäkringen" },
      ringCar: "Bil", ringBattery: "Hemmabatteri", ringTarget: "mål {v}", ringLimit: "laddgräns {v}",
      reasons: {
        planned: "planerad timme", solar_surplus: "solöverskott", target_reached: "målet nått",
        waiting: "planerad senare", waiting_for_prices: "väntar på priser fram till klartiden",
        no_car_level: "ingen bilnivå", no_capacity: "ingen batteristorlek angiven",
        no_prices: "inga priser än", fuse_limit: "huvudsäkringen", guest: "gästbil, billigaste timmarna",
        no_ready_day: "ingen dag med bil klar, bara sol", no_car: "ingen bil inkopplad",
        stopped: "Stoppa laddning är på", boost: "Tvinga laddning", boost_done: "Målet för tvingad laddning nått",
      },
      readyDay: "Klardag",
      reserve: "Natten före en solig dag: bara reserv",
      charger: "Laddare",
      noCar: "Ingen bil inkopplad",
      plugInPlan: "Laddar från {at} när bilen kopplas in",
      control: { switch: "brytare", buttons: "start-/stoppknappar" },
      legendCheap: "Billigaste timmarna",
      wouldSet: "Skulle bli: laddare {a}",
      sets: "Laddare {a}",
      off: "av",
      carLevel: "Bilens nivå",
      needed: "Energi som behövs",
      planned: "Planerat",
      wants: "Vill ha",
      fuseAllows: "Säkringen tillåter",
      fuseWould: "Lastbalanseringen skulle tillåta",
      chargedToday: "Laddat i dag",
      solarStart: "Startgräns för sol",
      solarStartNote: "Justerar överskottet som behövs för att starta (6,5 A per fas) och för att fortsätta ladda (5,5 A). Negativt värde: startar tidigare, och en del el köps från nätet.",
      batteryFirst: "Hemmabatteriet först upp till",
      batteryFirstNote: "Under den här nivån behåller hemmabatteriet sin solladdning och bilen får bara det som annars skulle säljas (0 = bilen först, 100 = batteriet alltid först).",
      solarLine: "Solöverskott {w}, behöver {need} för att starta",
      batteryHolds: "hemmabatteriet först ({soc})",
      pending: {
        start: "startar om {s}", increase: "höjer om {s}", decrease: "sänker om {s}",
        stop: "stoppar om {s}", deadband_start: "startar på lägsta ström om {s}",
        start_block: "start spärrad i {s}",
        settle: "väntar in laddaren {s}", charger_paused: "pausad av laddaren",
        spike: "plötslig last, sänker om {s}",
      },
      trip: "stopp",
      legendCharge: "Planerad laddning",
      readSolar: "Planerad laddning med sol",
      chartEnds: "Klartid, {at}",
      readyMark: "Klar {at}",
      car: "Bil",
      guest: "Gäst",
      carNote: "Gäst = en bil utan sensorer som laddas under de billigaste timmarna före klartiden. En bil som kommer hem och kopplas in väljs automatiskt.",
      carLevel2: "Nivå",
      carLimit: "Laddgräns",
      carBattery: "Batteri",
      carOn: "Bil på",
      carNone: "inte på någon laddare",
      onCharger: "på {names}",
    },
    fuse: {
      title: "Huvudsäkring",
      house: "Huset",
      chargers: "Elbilsladdare",
      room: "Utrymme för automatik",
      order: "Prioritet när strömmen inte räcker",
      orderNote: "Den sista sänks först, till sin lägsta ström, och pausas sedan. Huset sänks aldrig, hemmabatteriet släpper sin nätladdning först och värmepumpar rörs inte.",
      excluded: "automatik av, balanseras inte",
      status: "Status",
      overloaded: "Över säkringen",
      hardTrip: "En fas ligger över den hårda gränsen.",
      mode: "Lastbalansering",
      modes: { adjust: "visar och begränsar", display: "bara visar", none: "av" },
      battery: "Hemmabatteriet balanserar själv; dess laddning från nätet räknas tillbaka.",
      noData: "Inga strömvärden än (fasströmsensorer eller nätmätaren).",
    },
    readBadge: "Läsläge",
    history: "Plan mot utfall",
    historyNote: "Per dygn: vad planen räknade med att batteriet skulle spara och vad det faktiskt sparade, enligt mätarna. Båda jämförs med planen som gällde när varje timme började. Energi som finns mer (eller mindre) i batteriet när dygnet slutar räknas till vad den energin kostade att ladda (ett löpande snitt, även över dygn), så laddning i kväll inför morgondagens dyra timmar gör inte dygnet dyrt, och i morgon används den till vad den kostade i kväll. Ett dygn under linjen kostade mer än det sparade. Utfall mot plan jämför totalerna.",
    hist: {
      saved: "Sparat",
      cost: "Kostade",
      days: "{n} dygn",
      versus: "Utfall mot plan",
      share: "Av planen",
      better: "Bättre med",
      worse: "Sämre med",
      same: "Som planen",
      below: "Under linjen: kostade mer än det sparade",
      inProgress: "pågår",
    },
    historyEmpty: "Visas efter de första hela timmarna.",
    planned: "Plan",
    actualSaving: "Utfall",
    total: "Totalt",
    off: "Av",
    on: "Går",
    eco: "Eco",
    unknown: "Okänt",
    indoor: "Inne",
    power: "Effekt",
    outdoor: "Ute",
    situation: {
      no_grid: "Ingen nätmätare vald.",
      solar_export: "Solen täcker huset och resten säljs.",
      solar_battery: "Solen laddar batteriet.",
      solar_covers: "Solen täcker huset.",
      battery_covers: "Batteriet täcker huset.",
      grid_battery: "Batteriet laddas från nätet.",
      grid: "Huset köper från nätet.",
      solar_battery_help: "Huset drivs av solen och batteriet.",
      solar_grid: "Huset drivs av solen och köpt el.",
      battery_export: "Batteriet täcker huset och resten säljs.",
      battery_grid: "Huset drivs av batteriet och köpt el.",
      battery_solar: "Huset drivs av batteriet och solen.",
      grid_solar: "Huset drivs av köpt el och solen.",
      grid_battery_help: "Huset drivs av köpt el och batteriet.",
    },
  },
};

const COLORS = {
  solar: "#f5a623",
  gridIn: "#e5534b",
  gridOut: "#3fb950",
  battery: "#a371f7",
  idle: "var(--disabled-text-color, #9e9e9e)",
};

const DEVICE_COLORS = { heat_pump: "#ff7b54", ev_charger: "#58a6ff", car: "#a371f7", solar: "#f5a623", battery: "#3fb950", other: "#8b949e" };
// Each heat pump's and EV charger's own colour (v0.50.0), the same table as
// ``device_colors.PALETTE``: a dot by its name and its row under the price
// chart's bars. Leaves out the colours the bars use (purple, yellow, green,
// turquoise, red) and the blue battery level line.
const DEVICE_PALETTE = { orange: "#ff8c42", pink: "#f472b6", blue: "#5b8def", sand: "#c8a46e", lime: "#a3d13f", grey: "#b0b8c4" };
const COLOR_TYPES = ["heat_pump", "ev_charger"];
// The outcome row above the bars and each device row below them, in px
// (kept in step with .np-top and .np-lanes i).
const NP_TOP_PX = 10;
const NP_LANE_PX = 5;
const DEVICE_ICONS = { heat_pump: "mdi:heat-pump", ev_charger: "mdi:ev-station", car: "mdi:car", solar: "mdi:solar-power-variant",
  battery: "mdi:home-battery", other: "mdi:power-plug" };
// Solar and the battery are drawn as their own nodes in the house view; a
// car draws no power of its own (its charger does), so it is not drawn.
const HOUSE_NODE_TYPES = ["solar", "battery", "car"];

// House styles (v0.21.0): where each part sits in the house view and where
// its flow runs to the house's hub. Paths run from the part to the hub.
// Since v0.84.0 only the 3D house (iso) and Neon glass (neon, default).
const HOUSE_STYLE = "select.powerpilot_house_style";
// The price chart's resolution (v0.65.0): hour or quarter (15 min).
const RESOLUTION = "select.powerpilot_price_resolution";
// PowerPilot's own selects the page may set (besides each device's).
const SELECTS_OWN = [HOUSE_STYLE, RESOLUTION, STRATEGY, PROFILE];
// The price charts' ceiling (v0.88.0): every price chart is drawn from 0 to
// this price (the price sensor's unit), so a bar's height means the same
// every day. Only the page reads it.
const CEILING = "number.powerpilot_price_chart_ceiling";
const DEFAULT_CEILING = 3;
// A green line across every price chart at this price (v0.90.0; 0 = none),
// so the family sees at a glance whether the price is under it.
const GREEN_LINE = "number.powerpilot_price_chart_green_line";

// The price axis (v0.88.0, pure): 0 to the ceiling; a higher price raises
// the top in whole steps (1 kr for a ceiling of 1-9.5 kr, 10 for 10-95, 0.1
// below 1); a negative price adds room below 0 in half steps, only then.
// ``lines``: the axis lines (whole steps, the top always one of them).
function chartScale(values, ceiling) {
  const round = (v) => Math.round(v * 1e6) / 1e6 + 0;  // + 0: no -0
  const cap = Number.isFinite(ceiling) && ceiling > 0 ? ceiling : DEFAULT_CEILING;
  const hi = values.length ? Math.max(...values) : 0;
  const lo = values.length ? Math.min(...values) : 0;
  const unit = 10 ** Math.floor(Math.log10(cap));
  const raised = hi > cap + 1e-9;
  const top = raised ? round(Math.ceil(round(hi / unit)) * unit) : cap;
  const floor = lo < 0 ? round(-Math.ceil(round(-lo / (unit / 2))) * (unit / 2)) : 0;
  const span = top - floor;
  const step = [0.5, 1, 2, 5, 10, 20, 50, 100].map((f) => f * unit).find((x) => span / x <= 5) || span;
  const lines = [];
  for (let k = Math.ceil(round(floor / step)); round(k * step) < top; k += 1) {
    const v = round(k * step);
    // No line crowding the top one.
    if (top - v >= step * 0.6) lines.push(v);
  }
  lines.push(top);
  const pct = (v) => Math.max(0, Math.min(100, ((v - floor) / span) * 100));
  return { top, floor, raised, lines, pct, zero: pct(0), ceiling: cap };
}
// Simple / Advanced view (v0.66.0): kept per Home Assistant user in the
// frontend's user data (frontend/set_user_data), with a copy per user in
// the browser so the first draw is right. Without a choice, administrators
// see Advanced and other users Simple. The lock (PowerPilot's own switch)
// keeps users who are not administrators on Simple.
const VIEW_LOCK = "switch.powerpilot_simple_view_lock";
// v0.85.0: correct the solar forecast by what was learnt, and the monthly
// report (what PowerPilot saved this month; any month over the websocket).
const SOLAR_LEARNING = "switch.powerpilot_solar_learning";
const MONTH = "sensor.powerpilot_month_saving";
const VIEW_DATA_KEY = "powerpilot_view";
const VIEW_KEY = "powerpilot-view-";
const VIEW_EVENT = "powerpilot-view";
const VIEWS = ["simple", "advanced"];
// Shared by the page and the dashboard cards in one browser window.
const VIEW_STATE = { user: undefined, value: null, loading: null };
// The house styles (filled in below); the gabled house and the villa were
// removed in v0.84.0, a saved pick of them draws Neon glass.
const HOUSE_LAYOUTS = {};
const HOUSE_STYLE_KEYS = ["neon", "iso"];

// The 3D house (v0.72.0): an isometric picture drawn from points in 3D
// (x to the right and back, y to the left and front, z up; 17 px a unit),
// with a label at each part instead of text under it. Paths run from the
// part to the house, like the other styles.
const ISO = { S: 17, OX: 160, OY: 128, W: 338, H: 364, TOP: 40 };
function isoPt(x, y, z) {
  const c = Math.cos(Math.PI / 6);
  return [ISO.OX + (x - y) * c * ISO.S, ISO.OY + (x + y) * 0.5 * ISO.S - z * ISO.S];
}
function isoPath(...pts) {
  return `M ${pts.map((q) => isoPt(...q).map((v) => v.toFixed(1)).join(" ")).join(" L ")}`;
}
// The home battery's level colour (v0.83.0): its own purple, red when it
// is nearly empty.
const LEVEL_LOW = 15;
function levelColor(soc) {
  return soc !== null && soc !== undefined && soc <= LEVEL_LOW ? "#ff6b5b" : COLORS.battery;
}
// The home battery's level as a gauge on one face of its box in the 3D
// houses (v0.83.0): a window from z0 to z1 on the wall from (xa, ya) to
// (xb, yb), filled to the level, a bright line at the top, quarter marks,
// and while it charges (dir 1) or discharges (dir -1) light running up or
// down inside the fill. `o`: track, frame, glow (a filter id), id (unique
// clip path id), still.
function levelGauge(xa, ya, xb, yb, z0, z1, soc, dir, o) {
  const P = isoPt;
  const pts = (a) => a.map((q) => P(...q).map((v) => v.toFixed(1)).join(",")).join(" ");
  const face = (za, zb) => pts([[xa, ya, za], [xb, yb, za], [xb, yb, zb], [xa, ya, zb]]);
  const color = levelColor(soc);
  const glow = o.glow ? ` filter="url(#${o.glow})"` : "";
  let g = `<polygon points="${face(z0, z1)}" fill="${o.track}" stroke="${o.frame}" stroke-width=".8"/>`;
  for (const q of [0.25, 0.5, 0.75]) {
    const z = z0 + (z1 - z0) * q;
    const [p, r] = [P(xa, ya, z), P(xa + (xb - xa) * 0.3, ya + (yb - ya) * 0.3, z)];
    g += `<line x1="${p[0].toFixed(1)}" y1="${p[1].toFixed(1)}" x2="${r[0].toFixed(1)}" y2="${r[1].toFixed(1)}" stroke="${o.frame}" stroke-width=".7"/>`;
  }
  if (soc === null || soc === undefined) return g;
  const zf = z0 + (z1 - z0) * Math.max(0, Math.min(100, soc)) / 100;
  if (zf - z0 < 0.01) return g;
  g += `<clipPath id="${o.id}"><polygon points="${face(z0, zf)}"/></clipPath>`;
  g += `<polygon points="${face(z0, zf)}" fill="${color}" fill-opacity=".9"${glow}/>`;
  if (dir !== 0 && !o.still) {
    // Light running through the fill: up while it charges, down while it
    // discharges; z is straight up on the screen.
    const h = (P(xa, ya, z0)[1] - P(xa, ya, zf)[1]).toFixed(1);
    const band = Math.min(0.1, (zf - z0) / 2);
    const start = dir > 0 ? [z0 - band, z0] : [zf, zf + band];
    for (let k = 0; k < 2; k += 1) {
      g += `<g clip-path="url(#${o.id})"><polygon points="${face(...start)}" fill="#fff" fill-opacity=".35">
        <animateTransform attributeName="transform" type="translate" from="0 0" to="${dir > 0 ? `0 -${h}` : `0 ${h}`}" dur="1.8s" begin="${(k * 0.9).toFixed(1)}s" repeatCount="indefinite"/></polygon></g>`;
    }
  }
  const [p, r] = [P(xa, ya, zf), P(xb, yb, zf)];
  g += `<line x1="${p[0].toFixed(1)}" y1="${p[1].toFixed(1)}" x2="${r[0].toFixed(1)}" y2="${r[1].toFixed(1)}" stroke="#fff" stroke-opacity=".9" stroke-width="1.1"${glow}/>`;
  return g;
}
const ISO_PYLON = [-0.2, 4.6];
HOUSE_LAYOUTS.iso = {
  iso: true,
  width: ISO.W,
  paths: {
    grid: isoPath([ISO_PYLON[0], ISO_PYLON[1], 4.9], [1.4, 4.9, 3.6], [2.2, 5.0, 2.5]),
    solar: isoPath([4.5, 4.0, 4.0], [4.5, 4.4, 2.6], [4.5, 5.1, 1.5]),
    battery: isoPath([7.75, 2.42, 1.3], [7.75, 2.9, 1.3], [7.0, 2.9, 1.3]),
    pump: isoPath([7.9, 3.85, 1.05], [7.9, 3.85, 1.6], [7.0, 3.85, 1.6]),
    ev: isoPath([1.8, 6.5, 0.95], [2.2, 5.8, 0.9], [2.6, 5.05, 0.85]),
  },
  // Each label's centre; the charger's label is a box from its top left.
  labels: {
    grid: [78, 130], solar: [250, 70], battery: [292, 124], pump: [290, 236],
    house: [206, 300], ev: [8, 282],
  },
};
// Neon glass (v0.82.0, default): the 3D house's places drawn as a glass
// house on a lit floor; the flows run along the floor to a core inside
// the house (NEON_HUB), so they show through the glass.
const NEON_HUB = [4.5, 3.0, 0];
HOUSE_LAYOUTS.neon = {
  iso: true,
  neon: true,
  width: ISO.W,
  paths: {
    grid: isoPath([ISO_PYLON[0], ISO_PYLON[1], 4.9], [ISO_PYLON[0], ISO_PYLON[1], 0], [1.2, ISO_PYLON[1], 0], [1.2, 3.0, 0], NEON_HUB),
    solar: isoPath([4.5, 4.1, 3.85], [4.5, 4.1, 0], NEON_HUB),
    battery: isoPath([7.75, 2.4, 0], [7.75, 2.7, 0], [4.5, 2.7, 0], NEON_HUB),
    pump: isoPath([7.35, 3.85, 0], [5.2, 3.85, 0], [5.2, 3.0, 0], NEON_HUB),
    ev: isoPath([1.5, 7.95, 0.7], [1.3, 6.2, 0], [2.6, 5.05, 0.8], [2.6, 5.0, 0], [2.6, 3.0, 0], NEON_HUB),
  },
  labels: HOUSE_LAYOUTS.iso.labels,
};
// The charger's status on the Overview (v0.72.0): its colour.
const CHARGER_TONES = { charging: "#00d35a", waiting: "#ffb547", complete: "#58a6ff" };

class PowerPilotPanel extends HTMLElement {
  constructor() {
    super();
    this._details = false;
    this._tab = "overview";
    try {
      const saved = window.localStorage.getItem(TAB_KEY);
      if (saved) this._tab = saved;
      this._device = window.localStorage.getItem(DEVICE_KEY) || "";
    } catch (err) {
      // No storage (private window): start on the overview.
    }
    this._device = this._device || "";
    // Explanations sit behind an (i) per card (v0.45.0); the open ones are
    // remembered per browser.
    this._explain = new Set();
    try {
      const open = JSON.parse(window.localStorage.getItem(EXPLAIN_KEY) || "[]");
      if (Array.isArray(open)) open.forEach((k) => typeof k === "string" && this._explain.add(k));
    } catch (err) {
      // No storage or a bad value: every explanation starts closed.
    }
    // The day the price chart and Bought and sold show (v0.24.0): null is
    // today (live), else "YYYY-MM-DD"; past days are fetched once and kept.
    this._day = null;
    // The live price chart on tomorrow's page (v0.54.0), only while
    // tomorrow's prices are out; the other cards stay on today.
    this._priceTomorrow = false;
    this._tomorrowOk = false;
    this._days = {};
    this._key = "";
    // The view changed (here, on another card or once loaded): draw again.
    this._onView = () => {
      this._key = "";
      if (this._hass) this._render();
    };
    this.attachShadow({ mode: "open" });
    // A state change between press and release would replace the pressed
    // button and the click would be lost (tabs needing two taps): hold
    // renders while a pointer is down, catch up on release.
    this._pointer = 0;
    this._drag = 0;
    this._pending = false;
    this.shadowRoot.addEventListener("pointerdown", () => { this._pointer = Date.now(); }, true);
    this._catchUp = () => {
      if (!this._pending) return;
      this._pending = false;
      // After the click that follows the release.
      setTimeout(() => { if (this._hass) this.hass = this._hass; }, 0);
    };
    this._release = () => {
      if (!this._pointer && !this._drag) return;
      this._pointer = 0;
      this._drag = 0;
      this._catchUp();
    };
    // v0.19.1: an open dropdown closed by itself, because a state change
    // re-rendered the page and replaced the select while its list was open.
    // Renders now also wait while a select has focus (at most 30 s) and
    // catch up once a choice is made or the select loses focus.
    this._select = 0;
    const isSelect = (ev) => ev.target && ev.target.tagName === "SELECT";
    this.shadowRoot.addEventListener("focusin", (ev) => {
      if (isSelect(ev)) this._select = Date.now();
    }, true);
    const leave = (ev) => {
      if (!isSelect(ev) || !this._select) return;
      this._select = 0;
      this._catchUp();
    };
    this.shadowRoot.addEventListener("focusout", leave, true);
    this.shadowRoot.addEventListener("change", leave, true);
  }

  connectedCallback() {
    window.addEventListener(VIEW_EVENT, this._onView);
    window.addEventListener("pointerup", this._release, true);
    window.addEventListener("pointercancel", this._release, true);
    if (this._hass) this._subscribeLive();
  }

  disconnectedCallback() {
    if (this._liveTimer) clearTimeout(this._liveTimer);
    this._liveTimer = null;
    this._unsubscribeLive();
    window.removeEventListener(VIEW_EVENT, this._onView);
    window.removeEventListener("pointerup", this._release, true);
    window.removeEventListener("pointercancel", this._release, true);
    if (this._readoutSize) this._readoutSize.disconnect();
    this._readoutSize = null;
  }

  // What the page shows that is a setting (v0.56.0): every PowerPilot
  // setting entity, whatever the tab, so a tap shows at once.
  _settingIds(hass, devices) {
    const lists = { heat_pump: HP_SETTINGS, ev_charger: EV_SETTINGS, car: CAR_SETTINGS };
    return [
      MODE, STRATEGY, PROFILE, HOUSE_STYLE, RESOLUTION, CEILING, GREEN_LINE, COVERS_EV, DEBUG_LOG, VIEW_LOCK, SOLAR_LEARNING,
      ...NOTIFY_EVENTS.map((e) => `${NOTIFY_PREFIX}${e}`),
      ...SETTINGS.map((x) => x.id),
      ...devices.flatMap((d) => (lists[d.type] || [])
        .filter(([dom]) => dom !== "sensor")
        .map(([dom, key]) => this._hpId(d, dom, key))),
    ];
  }

  // A device's own live sensors.
  _deviceLiveIds(d) {
    return [
      this._statusId(d), ...(d.type === "ev_charger" ? [] : [this._energyId(d)]),
      ...(d.type === "battery" ? [this._cyclesId(d)] : []),
      ...(d.type === "heat_pump" ? [this._scheduleId(d)] : []),
      ...(d.type === "ev_charger" ? [this._chargePlanId(d), this._hpId(d, "sensor", "charged_today")] : []),
    ];
  }

  // The live values the open tab shows (v0.56.0): a device's tab follows
  // only its own sensors (and the cars, for a charger), Settings only the
  // house and the plan.
  _liveIds(hass, devices) {
    if (this._tab === "settings") return [HOUSE, PLAN];
    const device = this._tabDevice(devices);
    const base = [HOUSE, PRICE, PLAN, FUSE, MONTH];
    if (device) {
      const cars = device.type === "ev_charger" ? devices.filter((d) => d.type === "car") : [];
      return [...base, ...this._deviceLiveIds(device), ...cars.map((c) => this._statusId(c))];
    }
    return [...base, ...devices.flatMap((d) => this._deviceLiveIds(d))];
  }

  _stateKey(hass, ids) {
    return ids.map((id) => {
      const s = hass.states[id];
      return s ? `${s.state}|${s.last_updated}` : "-";
    }).join("#");
  }

  // The page follows the meters live (v0.57.0); the dashboard cards show
  // no live powers and do not subscribe.
  _wantsLive() { return true; }

  _subscribeLive() {
    if (!this._wantsLive() || this._liveSub || this._liveFailed || !this.isConnected) return;
    const conn = this._hass && this._hass.connection;
    if (!conn || typeof conn.subscribeMessage !== "function") return;
    this._liveSub = conn.subscribeMessage((msg) => {
      this._live = { ...msg, at: Date.now() };
      this._patchLive();
    }, { type: "powerpilot/live" }).catch(() => {
      // An older PowerPilot without live values: the sensors as before.
      this._liveSub = null;
      this._liveFailed = true;
      return null;
    });
  }

  _unsubscribeLive() {
    const sub = this._liveSub;
    this._liveSub = null;
    this._live = null;
    if (sub) sub.then((unsub) => { if (unsub) unsub(); }).catch(() => {});
  }

  // The live values when fresh, else null (the sensors then).
  _liveNow() {
    const live = this._live;
    return live && Date.now() - live.at < LIVE_STALE_MS ? live : null;
  }

  // The house sensor's attributes with the live powers over them.
  _liveHouse(house) {
    const a = house.attributes;
    const live = this._liveNow();
    if (!live) return { a, houseW: Number(house.state) };
    const pick = (key) => (live[key] === null || live[key] === undefined ? a[key] : live[key]);
    return {
      a: {
        ...a, grid_w: pick("grid_w"), solar_w: pick("solar_w"), battery_w: pick("battery_w"),
        battery_soc: pick("battery_soc"), export_w: pick("export_w"),
      },
      houseW: Number(live.house_w === null || live.house_w === undefined ? house.state : live.house_w),
    };
  }

  // A device with its live power.
  _liveDevice(d) {
    const live = this._liveNow();
    const p = live && live.devices ? live.devices[d.slug] : undefined;
    return p === null || p === undefined ? d : { ...d, power_w: p };
  }

  // Live values in place (v0.57.0): the cards marked data-live-card are
  // built again and only their parts (data-part) that changed are swapped,
  // so the flow dots keep running and nothing else is drawn. A part that
  // comes or goes (the sun rises, a device appears) draws the whole page.
  _patchLive() {
    if (!this._hass || !this.shadowRoot) return;
    const cards = this.shadowRoot.querySelectorAll("[data-live-card]");
    if (!cards.length) return;
    if (this._held()) return;
    const t = this._t();
    const devices = this._devices();
    for (const card of cards) {
      const html = this._liveCardHtml(card.dataset.liveCard, t, devices);
      const tpl = document.createElement("template");
      tpl.innerHTML = html || "";
      const fresh = tpl.content.querySelector(`[data-live-card="${card.dataset.liveCard}"]`);
      if (!fresh || !this._patchParts(card, fresh)) {
        this._key = "";
        this._render();
        return;
      }
    }
  }

  _liveCardHtml(name, t, devices) {
    if (name === "house") return this._houseCard(t, this._hass.states[HOUSE], devices);
    return "";
  }

  // Swap the parts of `card` that differ in `fresh`; false when the parts
  // are not the same set. A part's data-sig, when it has one, stands for
  // it (a flow: its path, colour, direction and speed).
  _patchParts(card, fresh) {
    const olds = new Map([...card.querySelectorAll("[data-part]")].map((n) => [n.dataset.part, n]));
    const news = [...fresh.querySelectorAll("[data-part]")];
    if (olds.size !== news.length || news.some((n) => !olds.has(n.dataset.part))) return false;
    const sig = (n) => n.getAttribute("data-sig") || n.outerHTML;
    const scene = card.querySelector("svg.scene");
    const clock = scene && typeof scene.getCurrentTime === "function" ? scene.getCurrentTime() : 0;
    for (const node of news) {
      const old = olds.get(node.dataset.part);
      if (sig(old) === sig(node)) continue;
      // A dot's start is worked out for a picture that starts now; this
      // picture has run `clock` seconds.
      node.querySelectorAll("animateMotion").forEach((m) => {
        m.setAttribute("begin", `${(Number.parseFloat(m.getAttribute("begin")) + clock).toFixed(2)}s`);
      });
      old.replaceWith(node);
    }
    return true;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._liveSub) this._subscribeLive();
    const house = hass.states[HOUSE];
    const devices = this._devices(hass);
    // Settings and what decides the layout draw at once; live values at
    // most every LIVE_MS (v0.56.0: before, every new house reading, every
    // 2 s or more often, drew the whole page again).
    const key = this._stateKey(hass, this._settingIds(hass, devices))
      + `#${devices.map((d) => `${d.slug}:${d.type}:${d.name}:${d.color || ""}`).join(",")}`
      + `#${hass.language}#${this._dark(hass)}#${this._simple()}#${this._details}#${this._tab}#${this._device}#${house ? 1 : 0}`;
    const live = this._stateKey(hass, this._liveIds(hass, devices));
    if (key === this._key && live === this._liveKey) return;
    // The delete history form keeps what was typed (v0.68.0).
    if (this._wipe && this._wipe.open && this._tab === "settings") {
      this._pending = true;
      return;
    }
    // ... and so do an import in progress and the report form (v0.87.0).
    if ((this._xfer && (this._xfer.busy || this._xfer.reading) && this._tab === "settings")
      || (this._report && this._report.open && this._tab === "overview")) {
      this._pending = true;
      return;
    }
    // ... and so does the inverter profile form (v0.69.0).
    if (this._profileEdit && this._tab !== "overview" && this._tab !== "settings") {
      this._pending = true;
      return;
    }
    if (this._held()) {
      this._pending = true;
      return;
    }
    if (key === this._key) {
      const wait = LIVE_MS - (Date.now() - (this._drawnAt || 0));
      if (wait > 0) {
        if (!this._liveTimer) {
          this._liveTimer = setTimeout(() => {
            this._liveTimer = null;
            if (this._hass) this.hass = this._hass;
          }, wait);
        }
        return;
      }
    }
    this._key = key;
    this._liveKey = live;
    this._render();
  }

  set narrow(value) {
    this._narrow = value;
    if (this._menu) this._menu.narrow = value;
  }

  set panel(value) {
    this._panel = value;
  }

  // Eco now or later (v0.35.0): what it is and why.
  _ecoLine(t, a, running) {
    const h = t.hp;
    // v0.41.1: the entity is in Eco although this is no Eco hour.
    if (a.eco_outside_hours && a.mode !== "read" && a.eco_expensive && a.control_type !== "onoff") {
      // v0.42.0: Control takes Eco away whoever set it.
      const why = a.mode !== "control" ? h.ecoOutsideWould
        : !a.eco_entity ? h.ecoNoEntity
        : h.ecoReleasing;
      return `<div class="plan-now"><b class="warn-text">${this._eco(h.ecoOutside)}</b><span class="plan-label">· ${this._eco(why)}</span></div>`;
    }
    if (!a.eco_expensive || !a.eco_reason || a.eco_reason === "read_mode" || a.control_type === "onoff") return "";
    const why = h.ecoReasons[a.eco_reason] || "";
    const hours = this._ecoRanges(a.eco_hours);
    if (a.eco_now) {
      const control = { owned: h.ecoSet, pending: h.ecoPending, failed: h.ecoFailed, by_hand: h.ecoByHand };
      // Control says what it does, Shadow what it would do (v0.39.0).
      const who = a.mode !== "control" ? h.ecoWould
        : !a.eco_entity ? h.ecoNoEntity
        : control[a.eco_control] || (a.eco_set_by_powerpilot ? h.ecoSet : h.ecoSets);
      // Eco is a saving mode, not off: running is expected (v0.38.0).
      const runs = running ? `<p class="muted small">${this._eco(h.ecoRunning)}</p>` : "";
      return `<div class="plan-now eco-now"><b>${h.ecoNow}</b><span class="plan-label">· ${this._eco(why)}${who ? ` · ${this._eco(who)}` : ""}</span></div>${runs}`;
    }
    return `<p class="muted small">${hours ? `${this._eco(h.ecoHours.replace("{hours}", hours))} · ` : ""}${this._eco(why)}</p>`;
  }

  // "17–19, 21–22" from a list of hour starts.
  _ecoRanges(list) {
    if (!Array.isArray(list) || !list.length) return "";
    const ms = list.map((x) => new Date(x).getTime()).sort((x, y) => x - y);
    const ranges = [];
    let from = ms[0];
    let to = ms[0];
    for (const v of ms.slice(1)) {
      if (v === to + 3600e3) { to = v; continue; }
      ranges.push([from, to]);
      from = v; to = v;
    }
    ranges.push([from, to]);
    return ranges.map(([x, y]) => `${this._hourLabel(new Date(x).toISOString())}–${this._hourLabel(new Date(y + 3600e3).toISOString())}`).join(", ");
  }

  /* ---------- devices ---------- */

  _devices(hass) {
    const house = (hass || this._hass).states[HOUSE];
    const list = house && Array.isArray(house.attributes.devices) ? house.attributes.devices : [];
    return list.filter((d) => d && typeof d.slug === "string");
  }

  // A heat pump's or EV charger's colour (v0.50.0); null for other types.
  // A device without one (an older PowerPilot) gets one by its place.
  _deviceColor(d) {
    if (!d || !COLOR_TYPES.includes(d.type)) return null;
    if (DEVICE_PALETTE[d.color]) return DEVICE_PALETTE[d.color];
    const names = Object.keys(DEVICE_PALETTE);
    const idx = this._devices().filter((x) => COLOR_TYPES.includes(x.type)).findIndex((x) => x.slug === d.slug);
    return DEVICE_PALETTE[names[Math.max(0, idx) % names.length]];
  }

  // The coloured dot by a device's name (v0.50.0).
  _colorDot(d) {
    const color = this._deviceColor(d);
    return color ? `<i class="cdot" style="background:${color}" aria-hidden="true"></i>`
      : `<i class="cdot none" aria-hidden="true"></i>`;
  }

  // One row per device under the price chart's bars (v0.50.0): a heat
  // pump's Eco hours and an EV charger's planned charging, in the device's
  // colour and in the device list's order. Devices in Read have none.
  _deviceLanes() {
    const lanes = [];
    for (const d of this._devices()) {
      if (d.type === "heat_pump") {
        const st = this._hass.states[this._scheduleId(d)];
        const a = st ? st.attributes : null;
        if (!a || a.mode === "read" || !Array.isArray(a.eco_hours)) continue;
        const hours = new Map(a.eco_hours.map((x) => [new Date(x).getTime(), 1]));
        lanes.push({ slug: d.slug, name: d.name, color: this._deviceColor(d), kind: "eco", hours });
      } else if (d.type === "ev_charger") {
        const st = this._hass.states[this._chargePlanId(d)];
        const by = st && st.attributes.mode !== "read" ? st.attributes.planned_kwh_by_hour : null;
        if (!by || typeof by !== "object") continue;
        const hours = new Map();
        for (const [start, kwh] of Object.entries(by)) {
          if (Number(kwh) > 0) hours.set(new Date(start).getTime(), Number(kwh));
        }
        lanes.push({ slug: d.slug, name: d.name, color: this._deviceColor(d), kind: "ev", hours });
      }
    }
    return lanes;
  }

  // The lanes with a mark among the chart's columns, each column given its
  // devices for the readout (``c.devs``). EV charging the battery plan
  // counts that no charger's lane shows (an hour the charger's own plan no
  // longer lists, e.g. a past one) gets a lane of its own in the old blue.
  _chartLanes(t, cols) {
    const at = (c) => new Date(c.start).getTime();
    const lanes = this._deviceLanes().filter((l) => cols.some((c) => l.hours.get(at(c)) > 0));
    const evLanes = lanes.filter((l) => l.kind === "ev");
    const loose = cols.some((c) => Number(c.ev) > 0 && !evLanes.some((l) => l.hours.get(at(c)) > 0));
    if (loose) {
      const hours = new Map(cols.filter((c) => Number(c.ev) > 0 && !evLanes.some((l) => l.hours.get(at(c)) > 0))
        .map((c) => [at(c), Number(c.ev)]));
      lanes.push({ slug: "", name: t.evCharging, color: "#58a6ff", kind: "ev", hours, plain: true });
    }
    // v0.90.1: a heat pump's Eco line stays in every column's readout, a
    // grey dot where the hour has no Eco, so the readout does not jump
    // while a finger drags along the chart.
    cols.forEach((c) => {
      c.devs = lanes.filter((l) => l.kind === "eco" || l.hours.get(at(c)) > 0)
        .map((l) => ({ name: l.name, color: l.color, kind: l.kind, kwh: l.hours.get(at(c)), plain: l.plain,
          off: !(l.hours.get(at(c)) > 0) }));
    });
    return lanes;
  }

  // A column's lane marks: one row per lane, empty where it has none.
  _laneMarks(lanes, c) {
    if (!lanes.length) return "";
    const ms = new Date(c.start).getTime();
    return `<span class="np-lanes">${lanes.map((l) => (l.hours.get(ms) > 0
      ? `<i style="background:${l.color}"></i>` : "<i class=\"none\"></i>")).join("")}</span>`;
  }

  _laneLegend(t, lanes) {
    return lanes.map((l) => {
      const text = l.plain ? this._esc(l.name)
        : l.kind === "eco" ? this._eco(t.laneEco.replace("{name}", this._esc(l.name)))
          : t.laneEv.replace("{name}", this._esc(l.name));
      return `<span><i class="dot lane" style="background:${l.color}"></i>${text}</span>`;
    }).join("");
  }

  _statusId(d) {
    return `sensor.powerpilot_${d.slug}_status`;
  }

  _energyId(d) {
    return `sensor.powerpilot_${d.slug}_energy_today`;
  }

  // Home battery cycles today (v0.51.0).
  _cyclesId(d) {
    return `sensor.powerpilot_${d.slug}_cycles_today`;
  }

  _scheduleId(d) {
    return `sensor.powerpilot_${d.slug}_schedule`;
  }

  _chargePlanId(d) {
    return `sensor.powerpilot_${d.slug}_charge_plan`;
  }

  _hpId(d, domain, key) {
    return `${domain}.powerpilot_${d.slug}_${key}`;
  }

  // Only a device's own PowerPilot settings: a heat pump's (v0.9.0) or an
  // EV charger's (v0.16.0), of a device PowerPilot lists.
  _isHpSetting(entityId, domain) {
    const lists = { heat_pump: HP_SETTINGS, ev_charger: EV_SETTINGS, car: CAR_SETTINGS };
    return this._devices().filter((d) => lists[d.type]).some((d) =>
      lists[d.type].some(([dom, key]) => dom === domain && entityId === this._hpId(d, dom, key)));
  }

  // The EV chargers and heat pumps (Eco, v0.35.0) PowerPilot controls.
  _controlled(devices) {
    return devices.filter((d) => {
      if (d.type !== "ev_charger" && d.type !== "heat_pump") return false;
      const m = this._hass.states[this._hpId(d, "select", "mode")];
      return m && m.state === "control";
    });
  }

  /* ---------- Simple / Advanced view (v0.66.0) ---------- */

  _admin() {
    return Boolean(this._hass && this._hass.user && this._hass.user.is_admin);
  }

  // The user's own choice, or null while none is known.
  _userView() {
    const hass = this._hass;
    const user = hass && hass.user ? hass.user.id || "" : "";
    if (VIEW_STATE.user !== user) {
      VIEW_STATE.user = user;
      VIEW_STATE.value = null;
      VIEW_STATE.loading = null;
      try {
        const saved = window.localStorage.getItem(VIEW_KEY + user);
        if (VIEWS.includes(saved)) VIEW_STATE.value = saved;
      } catch (err) {
        // No storage: wait for the user data.
      }
    }
    if (!VIEW_STATE.loading && hass && typeof hass.callWS === "function") {
      VIEW_STATE.loading = Promise.resolve()
        .then(() => hass.callWS({ type: "frontend/get_user_data", key: VIEW_DATA_KEY }))
        .then((res) => {
          const value = res && res.value;
          if (!VIEWS.includes(value) || value === VIEW_STATE.value || VIEW_STATE.user !== user) return;
          VIEW_STATE.value = value;
          this._keepView(user, value);
          window.dispatchEvent(new CustomEvent(VIEW_EVENT));
        })
        .catch(() => { /* older frontend or no connection: by role */ });
    }
    return VIEW_STATE.value;
  }

  _keepView(user, value) {
    try {
      window.localStorage.setItem(VIEW_KEY + user, value);
    } catch (err) {
      // Not kept in this browser: the user data still has it.
    }
  }

  // Users who are not administrators are held on Simple.
  _viewLocked() {
    const st = this._hass && this._hass.states[VIEW_LOCK];
    return Boolean(st && st.state === "on" && !this._admin());
  }

  _simple() {
    if (this._viewLocked()) return true;
    const view = this._userView();
    if (view) return view === "simple";
    return !this._admin();
  }

  async _setView(view) {
    if (!VIEWS.includes(view) || !this._hass || this._viewLocked()) return;
    const user = this._hass.user ? this._hass.user.id || "" : "";
    VIEW_STATE.user = user;
    VIEW_STATE.value = view;
    this._keepView(user, view);
    window.dispatchEvent(new CustomEvent(VIEW_EVENT));
    try {
      await this._hass.callWS({ type: "frontend/set_user_data", key: VIEW_DATA_KEY, value: view });
    } catch (err) {
      // Kept in this browser only.
    }
  }

  _viewCard(t) {
    const v = t.view;
    const simple = this._simple();
    const lock = this._admin() && this._hass.states[VIEW_LOCK];
    return `
      <div class="card" data-xp-key="view">
        <h2>${v.title}</h2>
        <div class="segmented">
          <button data-view="simple" class="${simple ? "on" : ""}">${v.simple}</button>
          <button data-view="advanced" class="${simple ? "" : "on"}">${v.advanced}</button>
        </div>
        <p class="muted small${simple ? "" : " xp"}">${v.note}</p>
        ${lock ? `
        <div class="setting view-lock">
          <span class="setting-name">${v.lock}</span>
          ${this._switchButton(VIEW_LOCK, v.lock)}
        </div>
        <p class="muted small${simple ? "" : " xp"}">${v.lockNote}</p>` : ""}
      </div>`;
  }

  // One plain line per device for the Simple view: what it does now and
  // when, in everyday words.
  _plainLine(t, d) {
    const p = t.plain;
    const state = this._deviceStateText(t, d.type, d.status, d.eco);
    const time = (ms) => this._clock(new Date(ms));
    if (d.type === "heat_pump") {
      const st = this._hass.states[this._scheduleId(d)];
      const a = st ? st.attributes : null;
      if (!a || a.mode === "read" || !Array.isArray(a.hours)) return state;
      const eco = new Set((Array.isArray(a.eco_hours) ? a.eco_hours : []).map((x) => new Date(x).getTime()));
      if (a.eco_now && eco.size) {
        const hour = new Date();
        hour.setMinutes(0, 0, 0);
        let end = hour.getTime();
        while (eco.has(end)) end += 3600e3;
        return p.hpEcoNow.replace("{time}", time(end));
      }
      if (a.schedule_used && a.plan_state === "off") {
        const next = a.hours.find((x) => Number(x.run) > 0);
        return next ? p.hpOff.replace("{time}", time(new Date(next.start).getTime())) : p.hpOffNow;
      }
      const ranges = this._ecoRanges(a.eco_hours);
      return ranges ? p.hpEcoLater.replace("{hours}", ranges) : p.hpNormal;
    }
    if (d.type === "ev_charger") return this._chargerLine(t, d);
    if (d.type === "battery") {
      const st = this._hass.states[this._statusId(d)];
      const level = st ? st.attributes.level : null;
      return this._hasPrice(level) ? `${this._num(Number(level), 0)} % · ${state}` : state;
    }
    if (d.type === "solar") {
      const st = this._hass.states[this._statusId(d)];
      const kwh = st ? st.attributes.forecast_today_kwh : null;
      return this._hasPrice(kwh) ? `${state} · ${p.solarToday.replace("{kwh}", this._num(Number(kwh), 1))}` : state;
    }
    if (d.type === "car") {
      const run = this._plannedRun(t, d);
      return run ? run.text : state;
    }
    return state;
  }

  // An EV charger's line in the automation and device cards (v0.74.0):
  // what happens, nothing more. "EX90 · not connected", "EX90 · waiting",
  // "Charging 01–04", "Charging now · 7.2 kW · 3.1 kWh". Plain text (the
  // caller escapes it).
  _chargerLine(t, d) {
    const p = t.plain;
    const own = this._hass.states[this._chargePlanId(d)];
    const pa = own ? own.attributes : {};
    const plans = pa.mode !== undefined && pa.mode !== "read";
    const status = d.status;
    if (status === "charging") {
      const today = this._hass.states[this._hpId(d, "sensor", "charged_today")];
      const kwh = today && this._hasPrice(today.state) ? Number(today.state) : null;
      return [p.evCharging, this._power(d.power_w), kwh === null ? "" : `${this._num(kwh, 1)} kWh`]
        .filter(Boolean).join(" · ");
    }
    const next = plans ? this._nextCharge(t, pa.planned_hours) : null;
    if (next && !["no_car", "complete", "offline"].includes(status)) return p.evAt.replace("{when}", next.when);
    const word = status === "no_car" ? p.evNoCar
      : status === "connected" && plans ? p.evWaiting
        : this._deviceStateText(t, d.type, status).replace(/^./, (c) => c.toLowerCase());
    const car = pa.car ? this._carName(t, pa.car) : "";
    return car ? `${car} · ${word}` : word.replace(/^./, (c) => c.toUpperCase());
  }

  // The Simple view's device card: a plain line per device and, unless the
  // view is locked, each device's automation on / off (as on the
  // Overview's automation card).
  _simpleDevicesCard(t, devices) {
    if (!devices.length) return "";
    const toggles = !this._viewLocked();
    const rows = devices.map((d) => {
      const entityId = this._autoModeEntity(d);
      const st = entityId && this._hass.states[entityId];
      const on = st ? st.state !== "read" : null;
      const toggle = toggles && st ? `
          <button class="toggle ${on ? "on" : ""}" data-auto-toggle="${this._esc(d.slug)}" role="switch"
            aria-checked="${on}" aria-label="${this._esc(t.auto.toggle.replace("{name}", d.name))}"><i></i></button>` : "";
      return `
        <div class="auto-row${on === false ? " off" : ""}">
          <div class="device-row plain">
            ${this._colorDot(d)}
            <ha-icon icon="${DEVICE_ICONS[d.type] || DEVICE_ICONS.other}"
              style="color:${DEVICE_COLORS[d.type] || DEVICE_COLORS.other}"></ha-icon>
            <span class="device-name">${this._esc(d.name)}
              <small>${this._eco(this._esc(this._plainLine(t, d)))}</small></span>
            <b>${this._power(d.power_w)}</b>
          </div>
          ${toggle}
        </div>`;
    }).join("");
    return `<div class="card"><h2>${t.devices}</h2>${rows}</div>`;
  }

  // The price now green in the day's cheapest hours, red in its most
  // expensive ones, neutral else; no word, since cheap is a matter of
  // opinion (v0.74.1). v0.84.0: judged against the whole calendar day
  // 00-24 (the price sensor's `level`; the quarter now against the day's
  // quarters, `quarter_level`, in the 15 min view), not the hours ahead.
  _priceTone(price, quarter = false) {
    const a = (price && price.attributes) || {};
    const level = quarter && a.quarter_level ? a.quarter_level : a.level;
    return level === "low" ? "p-cheap" : level === "high" ? "p-dear" : "";
  }


  // Tabs: overview, one per device (or one "devices" tab), settings.
  // Simple: the overview and, unless locked, the settings (the view only).
  _tabList(devices) {
    const tabs = [{ id: "overview" }];
    if (this._simple()) {
      if (!this._viewLocked()) tabs.push({ id: "settings" });
      return tabs;
    }
    if (devices.length > MAX_DEVICE_TABS) {
      tabs.push({ id: "devices" });
    } else {
      devices.forEach((d) => tabs.push({ id: `device:${d.slug}`, name: d.name }));
    }
    tabs.push({ id: "settings" });
    return tabs;
  }

  // The device a tab shows, or null.
  _tabDevice(devices) {
    if (this._tab === "devices") {
      return devices.find((d) => d.slug === this._device) || devices[0] || null;
    }
    if (this._tab.startsWith("device:")) {
      const slug = this._tab.slice(7);
      return devices.find((d) => d.slug === slug) || null;
    }
    return null;
  }

  _openDevice(slug, devices) {
    this._device = slug;
    this._tab = devices.length > MAX_DEVICE_TABS ? "devices" : `device:${slug}`;
    this._remember();
    this._key = "";
    this._render();
  }

  _remember() {
    try {
      window.localStorage.setItem(TAB_KEY, this._tab);
      window.localStorage.setItem(DEVICE_KEY, this._device || "");
    } catch (err) {
      // Not kept: fine.
    }
  }

  // Every "Eco" in a text in green (v0.42.0): it is Eco. HTML text only,
  // never attributes or SVG.
  _eco(text) {
    return String(text === null || text === undefined ? "" : text)
      .replace(/\bEco\b/g, '<span class="eco-text">Eco</span>');
  }

  _deviceStateText(t, type, state, eco) {
    if (type === "heat_pump") return this._hpLine(t, state, eco);
    const states = t.deviceState[type] || t.deviceState.other;
    return states[state] || state || t.deviceState.other.unknown;
  }

  // A heat pump's run state and its Eco apart (v0.52.0). ``status`` is the
  // status sensor's state (off / on / eco / eco_off / unknown), ``eco`` its
  // Eco reading (null without an Eco entity). pump: true running, false
  // stopped, null unknown; eco: true on, false off, null not known.
  _hpParts(status, eco) {
    const pump = status === "on" || status === "eco" ? true
      : status === "off" || status === "eco_off" ? false : null;
    const ecoOn = status === "eco" || status === "eco_off" ? true
      : eco === true ? true : eco === false ? false : null;
    return { pump, eco: ecoOn };
  }

  // One line for lists: "Pump running · Eco on" (Eco only when known).
  _hpLine(t, status, eco) {
    const p = this._hpParts(status, eco);
    const h = t.hpState;
    if (p.pump === null) return t.deviceState.heat_pump.unknown;
    const pump = p.pump ? h.pumpRunning : h.pumpStopped;
    if (p.eco === null) return pump;
    return `${pump} · ${p.eco ? h.ecoOn : h.ecoOff}`;
  }

  // Home Assistant's dark theme (the design's light / dark tokens follow it).
  _dark(hass) {
    const h = hass || this._hass;
    return !!(h && h.themes && h.themes.darkMode);
  }

  _t() {
    const lang = (this._hass && this._hass.language) || "en";
    return lang.startsWith("sv") ? TEXT.sv : TEXT.en;
  }

  _num(value, digits) {
    const lang = (this._hass && this._hass.language) || "en";
    return new Intl.NumberFormat(lang, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
  }

  _power(w) {
    if (w === null || w === undefined || Number.isNaN(Number(w))) return "–";
    const v = Math.abs(Number(w));
    return v < 1000 ? `${this._num(v, 0)} W` : `${this._num(v / 1000, 1)} kW`;
  }

  _render() {
    const t = this._t();
    const house = this._hass.states[HOUSE];
    const price = this._hass.states[PRICE];
    const plan = this._hass.states[PLAN];
    const devices = this._devices();
    const tabs = this._tabList(devices);
    // Few devices: one tab each; many: one Devices tab with a dropdown.
    if (this._tab.startsWith("device:") && devices.length > MAX_DEVICE_TABS) {
      this._device = this._tab.slice(7);
      this._tab = "devices";
    } else if (this._tab === "devices" && devices.length <= MAX_DEVICE_TABS && this._device) {
      this._tab = `device:${this._device}`;
    }
    // A tab that is gone (device removed): the overview. Before the house
    // sensor exists the saved tab is kept.
    if (house && !tabs.some((tab) => tab.id === this._tab)) this._tab = "overview";
    const device = this._tabDevice(devices);
    let body;
    if (this._tab === "settings") {
      body = this._settingsTab(t);
    } else if (this._simple()) {
      // The Simple view (v0.66.0): the house, the price and the devices.
      body = `
          ${this._houseCard(t, house, devices)}
          ${this._chargerCards(t, devices)}
          ${this._priceCard(t, price, plan)}
          ${this._simpleMonthCard(t)}
          ${this._simpleDevicesCard(t, devices)}`;
    } else if (device || this._tab === "devices") {
      body = this._deviceTab(t, devices, device);
    } else {
      // The main mode AI / Manual is gone since v0.73.0.
      body = `
          ${this._houseCard(t, house, devices)}
          ${this._chargerCards(t, devices)}
          ${this._flowCard(t, true, true)}
          ${this._monthCard(t)}
          ${this._fuseCard(t)}
          ${this._autoCard(t, devices)}
          ${this._day ? this._priceDayCard(t) : this._priceCard(t, price, plan)}
          ${this._devicesCard(t, devices)}`;
    }
    // The EV Smart Charger design (v0.25.0, "Liquid Aurora"): an aurora
    // background with two slow glow blobs and a grain, glass cards on top,
    // pill tabs. Light or dark follows Home Assistant's theme.
    const controlledList = this._controlled(devices);
    const controlled = controlledList.length > 0;
    const types = new Set(controlledList.map((d) => d.type));
    const controlText = types.size > 1 ? t.controlsDevices : types.has("heat_pump") ? t.controlsHp : t.controlsEv;
    this._drawnAt = Date.now();
    // A list that scrolls on its own (the recent notices) keeps where the
    // user scrolled to over a redraw (v0.74.2).
    const scrolled = {};
    this.shadowRoot.querySelectorAll("[data-keep-scroll]").forEach((el) => {
      scrolled[el.dataset.keepScroll] = el.scrollTop;
    });
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <div class="shell${this._dark() ? " dark" : ""}">
        <div class="aurora aurora-a"></div><div class="aurora aurora-b"></div><div class="grain"></div>
        <div class="toolbar">
          <span class="menu"></span>
          <div class="title">${t.title}</div>
          <span class="badge${controlled ? " live" : ""}"><i></i>${controlled ? this._eco(controlText) : t.readOnly}</span>
        </div>
        <div class="tabs-wrap"${tabs.length > 1 ? "" : " hidden"}>
          <div class="tabs" role="tablist">
            ${tabs.map((tab) => `
              <button role="tab" data-tab="${this._esc(tab.id)}" class="${this._tab === tab.id ? "on" : ""}"
                aria-selected="${this._tab === tab.id}"><i class="tab-dot"></i>${this._esc(tab.name || t.tabs[tab.id])}</button>`).join("")}
          </div>
        </div>
        <div class="content">${body}</div>
      </div>`;
    this.shadowRoot.querySelectorAll("[data-keep-scroll]").forEach((el) => {
      const top = scrolled[el.dataset.keepScroll];
      if (top) el.scrollTop = top;
    });
    this._mountMenu();
    this._mountExplain(t);
    this._wire(devices);
  }

  // Whether a redraw waits: a pressed pointer (HOLD_MS), a finger dragging
  // along a price chart (DRAG_HOLD_MS, v0.90.1) or an open dropdown.
  _held() {
    const now = Date.now();
    return (this._pointer && now - this._pointer < HOLD_MS)
      || (this._drag && now - this._drag < DRAG_HOLD_MS)
      || (this._select && now - this._select < SELECT_HOLD_MS);
  }

  // The listeners of what was just drawn (v0.53.0: shared with the
  // dashboard cards, which draw single cards with the same methods).
  _wire(devices) {
    // Tap a column to read its price and decision (touch has no hover).
    // Hovering with a mouse reads it too (v0.31.0).
    const readCol = (node) => {
      const data = this._cols;
      const col = data && data.cols[Number(node.dataset.idx)];
      if (!col || col.start === this._sel && node.classList.contains("sel")) return;
      this._sel = col.start;
      this.shadowRoot.querySelectorAll("[data-idx]").forEach((n) => n.classList.toggle("sel", n === node));
      const out = this.shadowRoot.querySelector("[data-readout]");
      if (out) out.innerHTML = this._readout(this._t(), col, data.unit);
    };
    this.shadowRoot.querySelectorAll("[data-idx]").forEach((node) => {
      node.addEventListener("click", () => readCol(node));
      node.addEventListener("pointerenter", (ev) => { if (ev.pointerType === "mouse") readCol(node); });
    });
    // v0.65.3: drag a finger along the chart to read the columns, no need
    // to lift and tap again. The card keeps touch-action: pan-y, so an
    // upward or downward swipe still scrolls the page (the browser then
    // cancels the pointer).
    this.shadowRoot.querySelectorAll(".np-chart").forEach((chart) => {
      const cols = [...chart.querySelectorAll("[data-idx]")];
      if (!cols.length) return;
      let active = null;
      const at = (x) => cols.find((n) => {
        const r = n.getBoundingClientRect();
        return x >= r.left && x < r.right;
      });
      const follow = (ev) => {
        if (active !== ev.pointerId) return;
        const node = at(ev.clientX);
        if (node) readCol(node);
      };
      const stop = (ev) => {
        if (active !== ev.pointerId) return;
        active = null;
        this._drag = 0;
      };
      // v0.90.1: no redraw while the finger is on the chart (it would
      // replace the chart under the finger); the page catches up on release.
      chart.addEventListener("pointerdown", (ev) => {
        if (ev.pointerType === "mouse") return;
        active = ev.pointerId;
        this._drag = Date.now();
        follow(ev);
      });
      chart.addEventListener("pointermove", follow);
      chart.addEventListener("pointerup", stop);
      chart.addEventListener("pointercancel", stop);
      // v0.89.0: a mouse leaving the chart takes the readout back to the
      // hour (or quarter) now; a finger lifted leaves it where it was.
      chart.addEventListener("pointerleave", (ev) => {
        if (ev.pointerType !== "mouse" || !this._cols) return;
        const home = cols.find((n) => Number(n.dataset.idx) === this._cols.home);
        this._sel = null;
        if (!home) return;
        this.shadowRoot.querySelectorAll("[data-idx]").forEach((n) => n.classList.toggle("sel", n === home));
        const out = this.shadowRoot.querySelector("[data-readout]");
        const col = this._cols.cols[this._cols.home];
        if (out && col) out.innerHTML = this._readout(this._t(), col, this._cols.unit);
      });
    });
    this.shadowRoot.querySelectorAll("[data-tab]").forEach((node) => {
      node.addEventListener("click", () => {
        this._tab = node.dataset.tab;
        if (this._tab.startsWith("device:")) this._device = this._tab.slice(7);
        this._remember();
        this._key = "";
        this._render();
      });
    });
    // Energy statistics (v0.46.0): tap a box to follow its energy, tap it
    // again (or beside the boxes) to see everything.
    this.shadowRoot.querySelectorAll("[data-flow-area]").forEach((area) => {
      area.addEventListener("click", (ev) => {
        const node = ev.target.closest("[data-flow-node]");
        const id = node ? node.dataset.flowNode : null;
        this._flowSel = id && id !== this._flowSel ? id : null;
        this._key = "";
        this._render();
      });
    });
    this.shadowRoot.querySelectorAll("[data-open-device]").forEach((node) => {
      node.addEventListener("click", () => this._openDevice(node.dataset.openDevice, devices));
    });
    // The monthly report's bars (v0.89.0): tap (or hover with a mouse) a
    // day to read it; the mouse leaving the bars goes back to the last day,
    // a tapped day stays.
    const readDay = (idx, pick) => {
      const got = this._monthDays;
      const d = got && got.days[idx];
      if (!d) return;
      if (pick) this._monthDay = d.date;
      this.shadowRoot.querySelectorAll("[data-month-day]").forEach((n) => n.classList.toggle("sel", Number(n.dataset.monthDay) === idx));
      const out = this.shadowRoot.querySelector("[data-month-readout]");
      if (out) out.innerHTML = this._monthReadout(this._t(), idx);
    };
    this.shadowRoot.querySelectorAll("[data-month-day]").forEach((node) => {
      node.addEventListener("click", () => readDay(Number(node.dataset.monthDay), true));
      node.addEventListener("pointerenter", (ev) => { if (ev.pointerType === "mouse") readDay(Number(node.dataset.monthDay), false); });
    });
    this.shadowRoot.querySelectorAll("[data-month-bars]").forEach((bars) => {
      bars.addEventListener("pointerleave", (ev) => {
        const got = this._monthDays;
        if (ev.pointerType !== "mouse" || !got) return;
        const idx = got.days.findIndex((d) => d.date === this._monthDay);
        readDay(idx >= 0 ? idx : got.home, false);
      });
    });
    const monthRedraw = () => { this._key = ""; this._render(); };
    this.shadowRoot.querySelectorAll("[data-month-view]").forEach((node) => {
      node.addEventListener("click", () => { this._monthView = node.dataset.monthView; monthRedraw(); });
    });
    this.shadowRoot.querySelectorAll("[data-month-step]").forEach((node) => {
      node.addEventListener("click", () => {
        const to = node.dataset.monthStep;
        if (this._monthView === "year") this._monthYear = to;
        else { this._month = to; this._monthDay = null; }
        monthRedraw();
      });
    });
    this.shadowRoot.querySelectorAll("[data-month-go]").forEach((node) => {
      node.addEventListener("click", () => {
        this._month = node.dataset.monthGo;
        this._monthDay = null;
        this._monthView = "month";
        monthRedraw();
      });
    });
    const picker = this.shadowRoot.querySelector("[data-device-select]");
    if (picker) {
      picker.addEventListener("change", () => {
        this._device = picker.value;
        this._remember();
        this._key = "";
        this._render();
      });
    }
    this.shadowRoot.querySelectorAll("[data-select-entity]").forEach((node) => {
      node.addEventListener("click", () => this._selectOption(node.dataset.selectEntity, node.dataset.option));
    });
    this.shadowRoot.querySelectorAll("[data-learn-apply]").forEach((node) => {
      node.addEventListener("click", () => this._applySuggestion(Number(node.dataset.learnApply)));
    });
    this.shadowRoot.querySelectorAll("[data-time-entity]").forEach((node) => {
      node.addEventListener("change", () => this._selectOption(node.dataset.timeEntity, node.value));
    });
    this.shadowRoot.querySelectorAll("[data-time-step]").forEach((node) => {
      node.addEventListener("click", () => this._stepTime(node.dataset.timeStep, Number(node.dataset.dir)));
    });
    this.shadowRoot.querySelectorAll("[data-all-ready]").forEach((node) => {
      node.addEventListener("click", () => this._toggleAll(node.dataset.allReady.split(",")));
    });
    this.shadowRoot.querySelectorAll("[data-toggle]").forEach((node) => {
      node.addEventListener("click", () => this._toggle(node.dataset.toggle));
    });
    this.shadowRoot.querySelectorAll("[data-view]").forEach((node) => {
      node.addEventListener("click", () => this._setView(node.dataset.view));
    });
    this.shadowRoot.querySelectorAll("[data-auto-toggle]").forEach((node) => {
      node.addEventListener("click", () => this._autoToggle(node.dataset.autoToggle));
    });
    this.shadowRoot.querySelectorAll("[data-mode]").forEach((node) => {
      node.addEventListener("click", () => this._setMode(node.dataset.mode));
    });
    this.shadowRoot.querySelectorAll("[data-step]").forEach((node) => {
      node.addEventListener("click", () => this._stepSetting(node.dataset.entity, Number(node.dataset.step)));
    });
    this.shadowRoot.querySelectorAll("[data-day-step]").forEach((node) => {
      node.addEventListener("click", () => this._shiftDay(Number(node.dataset.dayStep)));
    });
    this.shadowRoot.querySelectorAll("[data-day-today]").forEach((node) => {
      node.addEventListener("click", () => this._shiftDay(0));
    });
    this.shadowRoot.querySelectorAll("[data-tomorrow]").forEach((node) => {
      node.addEventListener("click", () => this._showTomorrow(node.dataset.tomorrow === "1"));
    });
    this._wireWipe();
    this._wireXfer();
    this._wireReport();
    this._wireProfiles();
    const toggle = this.shadowRoot.querySelector("[data-details]");
    if (toggle) {
      toggle.addEventListener("click", () => {
        this._details = !this._details;
        this._key = "";
        this._render();
      });
    }
    this._fitReadouts();
  }

  // v0.91.1: a chart's readout keeps the height of its tallest text, so
  // reading another hour or day never moves the chart under the pointer.
  // Every text the readout can show is measured once (in a hidden copy of
  // the same width) and the tallest sets its min-height; a new width (the
  // window, a phone turned) measures again.
  _fitReadouts() {
    const t = this._t();
    const fit = [];
    const price = this.shadowRoot.querySelector("[data-readout]");
    if (price && this._cols) {
      const { cols, unit } = this._cols;
      fit.push([price, () => [this._readout(t, null, unit), ...cols.map((c) => this._readout(t, c, unit))]]);
    }
    const month = this.shadowRoot.querySelector("[data-month-readout]");
    if (month && this._monthDays) {
      fit.push([month, () => this._monthDays.days.map((_, i) => this._monthReadout(t, i))]);
    }
    if (!this._readoutFit) this._readoutFit = new Map();
    if (this._readoutSize) this._readoutSize.disconnect();
    this._readoutSize = null;
    if (!fit.length) return;
    const measure = (node, texts) => {
      const width = node.clientWidth;
      if (!width) return;
      const inner = getComputedStyle(node).width;
      const all = texts();
      const key = `${width}|${all.join("\u0001")}`;
      let tallest = this._readoutFit.get(key);
      if (tallest === undefined) {
        const probe = node.cloneNode(false);
        probe.removeAttribute("data-readout");
        probe.removeAttribute("data-month-readout");
        probe.style.cssText = `position:absolute;visibility:hidden;pointer-events:none;left:0;top:0;width:${inner};min-height:0;margin:0`;
        node.parentNode.appendChild(probe);
        tallest = 0;
        for (const html of all) {
          probe.innerHTML = html;
          tallest = Math.max(tallest, probe.getBoundingClientRect().height);
        }
        probe.remove();
        if (this._readoutFit.size > 40) this._readoutFit.clear();
        this._readoutFit.set(key, tallest);
      }
      node.style.minHeight = tallest ? `${Math.ceil(tallest)}px` : "";
      node.dataset.fitWidth = String(width);
    };
    fit.forEach(([node, texts]) => measure(node, texts));
    if (typeof ResizeObserver === "undefined") return;
    this._readoutSize = new ResizeObserver(() => {
      fit.forEach(([node, texts]) => {
        if (node.isConnected && String(node.clientWidth) !== node.dataset.fitWidth) measure(node, texts);
      });
    });
    fit.forEach(([node]) => this._readoutSize.observe(node));
  }

  // Explanations, help texts and legends (class "xp") are hidden behind an
  // (i) in their card's title (v0.45.0). Warnings, errors and states stay
  // visible. The card's key is the tab and its title, so it stays open over
  // renders and visits.
  _mountExplain(t) {
    // The Simple view has no explanations (v0.66.0).
    if (this._simple()) return;
    this.shadowRoot.querySelectorAll(".card").forEach((card, idx) => {
      if (!card.querySelector(".xp")) return;
      const head = card.querySelector("h2");
      const title = head ? head.textContent.replace(/\s+/g, " ").trim() : "";
      const key = `${this._tab}|${card.dataset.xpKey || title || idx}`;
      const open = this._explain.has(key);
      card.classList.toggle("xp-open", open);
      const btn = document.createElement("button");
      btn.className = head ? "xp-btn" : "xp-btn xp-corner";
      btn.type = "button";
      btn.textContent = "i";
      const label = () => (card.classList.contains("xp-open") ? t.explainHide : t.explain);
      btn.setAttribute("aria-label", label());
      btn.title = label();
      btn.setAttribute("aria-expanded", String(open));
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const now = !card.classList.contains("xp-open");
        card.classList.toggle("xp-open", now);
        if (now) this._explain.add(key); else this._explain.delete(key);
        btn.setAttribute("aria-expanded", String(now));
        btn.setAttribute("aria-label", label());
        btn.title = label();
        try {
          window.localStorage.setItem(EXPLAIN_KEY, JSON.stringify([...this._explain].slice(-200)));
        } catch (err) {
          // No storage: open for this visit only.
        }
      });
      if (head) head.appendChild(btn); else card.prepend(btn);
    });
  }

  _mountMenu() {
    const slot = this.shadowRoot.querySelector(".menu");
    if (!slot || !customElements.get("ha-menu-button")) return;
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    slot.appendChild(this._menu);
  }

  /* ---------- house ---------- */

  _esc(text) {
    return String(text === null || text === undefined ? "" : text)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  // The house view (v0.20.0): an illustrated house with the energy flowing
  // between the sun, the grid, the home battery, the heat pump, the car and
  // the house. Only what exists is drawn (modular): no solar, no panels; no
  // battery, no battery on the wall. Dots run along each flow, faster with
  // more power; the phase follows the clock, so a re-render does not make
  // them jump. House styles (`select.powerpilot_house_style`): the 3D house
  // and Neon glass (since v0.84.0 only these two); each style is a layout
  // (where each part sits and where its flow runs) and its drawing.
  _houseCard(t, house, devices) {
    if (!house) return `<div class="card"><p class="muted">${t.noGrid}</p></div>`;
    if (!house.attributes.has_grid) return `<div class="card"><p class="muted">${t.noGrid}</p></div>`;
    // The live powers over the sensor's (v0.57.0).
    const { a, houseW } = this._liveHouse(house);
    const grid = Number(a.grid_w);
    const solar = Number(a.solar_w);
    const battery = Number(a.battery_w);
    const list = (devices || []).map((d) => this._liveDevice(d));
    const pump = list.find((d) => d.type === "heat_pump");
    const charger = list.find((d) => d.type === "ev_charger");
    const others = list.filter((d) => !HOUSE_NODE_TYPES.includes(d.type) && d !== pump && d !== charger);
    let still = false;
    try { still = window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (err) { /* old browser */ }
    const style = this._houseStyle();
    const L = HOUSE_LAYOUTS[style];

    const flows = [];
    const labels = [];
    // A flow from a node to the house: dir -1 = into the house, +1 = out of
    // it, 0 = nothing flows.
    // Each flow is a part of its own (v0.57.0), so a live value swaps only
    // the flows whose direction or speed changed. The speed goes in steps
    // of half a kW, so meter noise does not restart the dots every second.
    const flow = (path, color, watts, dir, key) => {
      const active = dir !== 0;
      const kw = Math.round((Math.abs(watts) / 1000) * 2) / 2;
      const dur = Math.max(0.9, Math.round((3.2 - 0.45 * kw) * 10) / 10);
      if (L.neon) {
        const html = this._neonFlow(path, color, kw, dir, still, dur);
        flows.push(`<g data-part="flow-${key}" data-sig="${this._esc(`${key}|${color}|${dir}|${active && !still ? dur : 0}|${kw}`)}">${html}</g>`);
        return;
      }
      let html = `<path class="sc-track${active ? "" : " idle"}" d="${path}"
        stroke="${active ? color : COLORS.idle}"/>`;
      if (active && !still) {
        const phase = (Date.now() / 1000) % dur;
        const keys = dir < 0 ? "0;1" : "1;0";
        for (let k = 0; k < 3; k += 1) {
          const begin = -(phase + (k * dur) / 3);
          html += `<circle class="sc-dot" r="3.4" fill="${color}">
            <animateMotion dur="${dur}s" begin="${begin.toFixed(2)}s" repeatCount="indefinite"
              keyPoints="${keys}" keyTimes="0;1" calcMode="linear" path="${path}"/></circle>`;
        }
      }
      flows.push(`<g data-part="flow-${key}" data-sig="${this._esc(`${key}|${color}|${dir}|${active && !still ? dur : 0}`)}">${html}</g>`);
    };
    // A label: name, value (in the flow's colour while it flows) and a line.
    // The 3D house (v0.72.0): a small box with the value and one line.
    // `level`: the home battery's level, a bar under the text (v0.83.0).
    const label = ([x, y], name, value, sub, color, active, level = null) => {
      labels.push(this._isoChip(labels.length, x, y, value, [name, sub].filter(Boolean).join(" · "), color, active, level));
    };

    // What is there and what it does, for the drawing.
    const s = { solar: a.has_solar, battery: a.has_battery, pump: !!pump, charger: !!charger };

    // The grid: always (the house view needs the grid meter).
    const gridDir = grid >= GRID_IDLE_W ? -1 : grid <= -GRID_IDLE_W ? 1 : 0;
    const gridColor = grid < 0 ? COLORS.gridOut : COLORS.gridIn;
    flow(L.paths.grid, gridColor, grid, gridDir, "grid");
    label(L.labels.grid, t.grid, this._power(grid),
      gridDir < 0 ? t.import : gridDir > 0 ? t.export : t.idle, gridColor, gridDir !== 0);

    // Solar panels on the roof, the sun above while they produce.
    s.sunny = a.has_solar && solar > IDLE_W;
    if (a.has_solar) {
      flow(L.paths.solar, COLORS.solar, solar, s.sunny ? -1 : 0, "solar");
      label(L.labels.solar, t.solar, this._power(solar), "", COLORS.solar, s.sunny);
    }

    // The home battery, filled to its level.
    if (a.has_battery) {
      const dir = battery > IDLE_W ? 1 : battery < -IDLE_W ? -1 : 0;
      flow(L.paths.battery, COLORS.battery, battery, dir, "battery");
      // The level: the house's, else the battery device's own (v0.74.1:
      // the house reading can miss it for a moment).
      let soc = a.battery_soc;
      if (!this._hasPrice(soc)) {
        const dev = list.find((d) => d.type === "battery");
        const st = dev && this._hass.states[this._statusId(dev)];
        soc = st ? st.attributes.level : null;
      }
      s.soc = this._hasPrice(soc) ? Math.max(0, Math.min(100, Number(soc))) : null;
      s.batDir = dir;
      // The power big, like the other boxes; what it does and the level
      // on the line under it (v0.74.0), also while it rests (v0.74.1).
      label(L.labels.battery, t.battery, this._power(battery),
        `${dir > 0 ? t.iso.in : dir < 0 ? t.iso.out : t.idle.toLowerCase()}${s.soc === null ? "" : ` · ${this._num(s.soc, 0)} %`}`,
        COLORS.battery, true, s.soc);
    }

    // The heat pump's outdoor unit.
    if (pump) {
      const w = Number(pump.power_w);
      // The pump's run state and Eco on lines of their own (v0.52.0), so a
      // pump standing still never reads as Eco turned off.
      const hp = this._hpParts(pump.status, pump.eco);
      s.running = w > IDLE_W || hp.pump === true;
      flow(L.paths.pump, DEVICE_COLORS.heat_pump, w, s.running ? 1 : 0, "pump");
      const h = t.hpState;
      // Off, On (running, Eco off) or Eco in green (v0.72.0).
      const word = hp.eco ? `<tspan class="sc-eco">Eco</tspan>`
        : hp.pump === null ? this._esc(t.deviceState.heat_pump.unknown)
          : hp.pump || s.running ? this._esc(h.on) : this._esc(h.off);
      s.eco = !!hp.eco;
      label(L.labels.pump, this._short(pump.name), this._power(pump.power_w),
        word, this._deviceColor(pump) || DEVICE_COLORS.heat_pump, true);
    }

    // The EV charger and a car: the charger's session in the picture
    // (v0.72.0).
    if (charger) {
      const w = Number(charger.power_w);
      s.charging = w > IDLE_W;
      const info = this._chargerInfo(t, charger);
      s.car = info.car;
      s.evColor = this._deviceColor(charger) || DEVICE_COLORS.ev_charger;
      flow(L.paths.ev, s.evColor, w, s.charging ? 1 : 0, "ev");
      labels.push(this._isoChargerChip(t, L.labels.ev, info, s.evColor));
    }

    s.lit = houseW > IDLE_W;
    s.still = still;
    label(L.labels.house, "", this._power(houseW), t.house, "#9d6cf2", true);
    return this._isoCard(t, a, s, flows, labels, others, style);
  }

  // The house picture's style: the page's select (a dashboard card may
  // pick its own, v0.78.0).
  _houseStyle() {
    const styleState = this._hass.states[HOUSE_STYLE];
    const style = styleState && styleState.state;
    // A removed style (gabled, villa: v0.84.0) or none draws Neon glass.
    return HOUSE_STYLE_KEYS.includes(style) ? style : "neon";
  }

  // The 3D house's card (v0.72.0): a heading with the price now, the
  // picture with its labels, the other devices and the situation.
  _isoCard(t, a, s, flows, labels, others, style) {
    const situation = t.situation[a.situation] || "";
    const chips = others.map((d) => `
      <button class="sc-chip" data-open-device="${this._esc(d.slug)}">
        <ha-icon icon="${DEVICE_ICONS[d.type] || DEVICE_ICONS.other}" style="color:${DEVICE_COLORS[d.type] || DEVICE_COLORS.other}"></ha-icon>
        <span>${this._esc(d.name)}</span><b data-part="chip-${this._esc(d.slug)}">${this._power(d.power_w)}</b>
      </button>`).join("");
    const dark = this._dark();
    const neon = !!(HOUSE_LAYOUTS[style] || {}).neon;
    const artSig = `${style}|${dark ? 1 : 0}|${["solar", "sunny", "battery", "pump", "running", "eco", "charger", "charging", "car", "lit", "evColor", "still"].map((k) => s[k]).join(",")}|${s.soc === null || s.soc === undefined ? "-" : Math.round(s.soc)}|${s.batDir || 0}`;
    const parts = ["solar", "battery", "pump", "charger"].filter((k) => s[k]).join("-");
    return `
      <div class="card iso-card${neon ? " neon-card" : ""}" data-live-card="house">
        <div class="iso-head"><h2>${t.iso.title}</h2><span class="iso-price" data-part="iso-price">${this._isoPrice(t)}</span></div>
        <svg class="scene iso" viewBox="0 ${ISO.TOP} ${ISO.W} ${ISO.H - ISO.TOP}" role="img" aria-label="${this._esc(situation || t.house)}">
          <g data-part="frame-iso-${parts}"></g>
          <g data-part="art" data-sig="${this._esc(artSig)}">${neon ? this._neonArt(s) : this._isoArt(s, dark)}</g>
          ${flows.join("")}
          ${labels.join("")}
        </svg>
        ${chips ? `<div class="sc-chips">${chips}</div>` : ""}
        <p class="situation" data-part="situation">${situation}</p>
        ${this._solarStrip(t, a)}
      </div>`;
  }

  // The 3D house's heading (v0.73.0): the buy price now and the sell
  // price under it; no cheap / expensive word (it is relative to the day).
  _isoPrice(t) {
    const price = this._hass.states[PRICE];
    if (!price || !this._hasPrice(price.state)) return "";
    const unit = this._esc(price.attributes.unit_of_measurement || "");
    const house = this._hass.states[HOUSE];
    const sell = house && house.attributes.export_price;
    // Green when cheap, red when expensive (v0.74.1).
    const tone = this._priceTone(price);
    // The outdoor temperature now (v0.85.0), where there is one.
    const out = house && house.attributes.outdoor_now;
    return `<span>${t.price} <b${tone ? ` class="${tone}"` : ""}>${this._num(Number(price.state), 2)}</b> ${unit}</span>${
      this._hasPrice(sell) ? `<span>${t.iso.sell} <b>${this._num(Number(sell), 2)}</b> ${unit}</span>` : ""}${
      this._hasPrice(out) ? `<span>${t.iso.outdoor} <b>${this._num(Number(out), 0)}</b> °C</span>` : ""}`;
  }

  // Solar under the house picture (v0.81.0, was one line in the 3D
  // house's heading since v0.76.0): produced today against today's
  // forecast, tomorrow's forecast and the solar meters' total. Each
  // figure only where it exists; summed over the solar devices.
  _solarStrip(t, a) {
    const solars = this._devices().filter((x) => x.type === "solar");
    if (!solars.length) return "";
    const sum = (key, all) => {
      let total = null;
      for (const d of solars) {
        const st = this._hass.states[this._statusId(d)];
        const v = st ? st.attributes[key] : null;
        if (this._hasPrice(v)) total = (total || 0) + Number(v);
        else if (all) return null;
      }
      return total;
    };
    const today = sum("forecast_today_kwh");
    const tomorrow = sum("forecast_tomorrow_kwh");
    // The meter's reading needs every solar device to have one. Since
    // v0.86.0 each solar device gives produced today / in all from its
    // daily and / or lifetime sensor (the missing one worked out).
    const totalOwn = sum("produced_total_kwh", true);
    const total = totalOwn !== null ? totalOwn : sum("energy_kwh", true);
    const day = a.solar_today;
    const madeOwn = sum("produced_today_kwh", true);
    const made = madeOwn !== null ? madeOwn
      : day && (this._hasPrice(day.self_use_kwh) || this._hasPrice(day.export_kwh))
        ? Number(day.self_use_kwh || 0) + Number(day.export_kwh || 0) : null;
    if (made === null && today === null && tomorrow === null && total === null) return "";
    const s = t.solarStrip;
    const kwh = (v, digits) => `<b>${this._num(v, digits)}</b> <small>kWh</small>`;
    const tiles = [];
    if (made !== null || today !== null) {
      // v0.87.0: the bar's scale reaches the larger of produced and the
      // forecast; a marker shows 100 % of the forecast, the share in words.
      const pct = made !== null && today ? made / today : null;
      const scale = pct === null ? null : Math.max(made, today);
      const fill = pct === null ? 0 : Math.max(0, made) / scale;
      const mark = pct === null ? 0 : today / scale;
      const sub = today === null ? "" : s.ofForecast.replace("{kwh}", this._num(today, 1));
      const pctText = pct === null ? "" : `<b class="sol-pct">${this._num(pct * 100, 0)} %</b> `;
      tiles.push(`<div class="sol-tile sol-main">
          <span class="sol-label"><ha-icon icon="mdi:solar-power-variant" style="color:${DEVICE_COLORS.solar}"></ha-icon>${made !== null ? s.madeToday : s.forecastToday}</span>
          <span class="sol-value">${kwh(made !== null ? made : today, 1)}</span>
          ${made !== null && sub ? `<span class="sol-sub">${pctText}${sub}</span>` : ""}
          ${pct !== null ? `<span class="sol-bar" role="img" aria-label="${this._num(pct * 100, 0)} %"><i style="width:${(fill * 100).toFixed(1)}%"></i><em class="sol-mark" style="left:${(mark * 100).toFixed(1)}%"></em></span>` : ""}
        </div>`);
    }
    if (tomorrow !== null) {
      // The learnt correction (v0.85.0): the corrected figure, the
      // forecast as it stands under it.
      const learn = a.solar_learning || {};
      const fixed = learn.enabled && this._hasPrice(learn.tomorrow_corrected)
        && Math.abs(Number(learn.tomorrow_corrected) - tomorrow) >= 0.05 ? Number(learn.tomorrow_corrected) : null;
      tiles.push(`<div class="sol-tile"><span class="sol-label">${s.forecastTomorrow}</span>
          <span class="sol-value">${kwh(fixed !== null ? fixed : tomorrow, 1)}</span>${
          fixed !== null ? `<span class="sol-sub">${t.solarLearn.raw.replace("{kwh}", `${this._num(tomorrow, 1)} kWh`)}</span>` : ""}</div>`);
    }
    if (total !== null) {
      tiles.push(`<div class="sol-tile"><span class="sol-label">${s.total}</span>
          <span class="sol-value">${kwh(total, 0)}</span></div>`);
    }
    return `<div class="sol-strip" data-part="solar-strip" style="grid-template-columns:repeat(${tiles.length}, minmax(0, 1fr))">${tiles.join("")}</div>`;
  }

  // Text width in the picture, roughly (no layout pass for SVG text).
  _isoWidth(html, px) {
    const text = String(html).replace(/<[^>]*>/g, "").replace(/&[a-z]+;/g, "x");
    return text.length * px;
  }

  // A label of the 3D house: a box with a dot, the value and one line.
  _isoChip(n, x, y, value, sub, color, active, level = null) {
    const vw = this._isoWidth(value, 7.6) + 12;
    const sw = this._isoWidth(sub, 5.5);
    const w = Math.max(vw, sw) + 18;
    // The home battery's level as a bar under the text (v0.83.0).
    const lw = w - 24;
    const bar = level === null || level === undefined ? "" : `
        <rect x="${(-lw / 2).toFixed(1)}" y="18" width="${lw.toFixed(1)}" height="4" rx="2" style="fill:currentColor;fill-opacity:.16;stroke:none"/>
        <rect x="${(-lw / 2).toFixed(1)}" y="18" width="${(lw * Math.max(0, Math.min(100, level)) / 100).toFixed(1)}" height="4" rx="2" style="fill:${levelColor(level)};fill-opacity:1;stroke:none"/>`;
    const cx = Math.max(w / 2 + 2, Math.min(ISO.W - w / 2 - 2, x));
    const dot = active && color ? `<circle cx="${(-vw / 2 + 4).toFixed(1)}" cy="-6" r="3.4" fill="${color}"/>` : "";
    return `
      <g class="iso-chip" data-part="label-${n}" transform="translate(${cx.toFixed(1)} ${y})">
        <rect x="${(-w / 2).toFixed(1)}" y="-17" width="${w.toFixed(1)}" height="${bar ? 45 : 34}" rx="10"/>
        ${color ? `<rect class="iso-accent" x="${(-w / 2 + 9).toFixed(1)}" y="-18" width="${(w - 18).toFixed(1)}" height="2" rx="1" style="fill:${color};color:${color}"/>` : ""}
        ${dot}
        <text class="iso-v" x="${dot ? 6 : 0}" y="-1">${value}</text>
        <text class="iso-s" x="0" y="12">${sub}</text>${bar}
      </g>`;
  }

  // The charger's label in the 3D house: status, power and the car's
  // level, what it charged today and the next planned charge.
  _isoChargerChip(t, [x, y], info, color) {
    const lines = [
      `${this._power(info.power_w)}${info.soc === null ? "" : ` · ${this._esc(t.iso.car.replace("{soc}", this._num(info.soc, 0)))}`}`,
      info.kwh === null ? "" : `${this._esc(t.iso.today.replace("{kwh}", this._num(info.kwh, 1)))}${info.cost === null ? "" : ` · ${this._num(info.cost, 2)} ${this._esc(info.money)}`}`,
      info.next ? this._esc(t.iso.next.replace("{when}", info.next.when)) : "",
    ];
    const w = Math.max(this._isoWidth(info.word, 6.2) + 30, this._isoWidth(lines[0], 7.4), this._isoWidth(lines[1], 5.6), this._isoWidth(lines[2], 5.8)) + 20;
    const h = 30 + 16 + (lines[1] ? 13 : 0) + (lines[2] ? 13 : 0);
    const tone = CHARGER_TONES[info.tone] || "var(--evsc-fg-mid)";
    const pw = this._isoWidth(info.word, 6.2) + 24;
    return `
      <g class="iso-chip ev" data-part="label-ev" transform="translate(${x} ${y})">
        <rect x="0" y="0" width="${w.toFixed(1)}" height="${h}" rx="12" style="stroke:${color}"/>
        <rect class="iso-pill" x="10" y="8" width="${pw.toFixed(1)}" height="17" rx="8.5" style="fill:${tone};stroke:${tone}"/>
        <circle cx="19" cy="16.5" r="3" fill="${tone}"/>
        <text class="iso-p" x="27" y="20.5" style="fill:${tone}">${this._esc(info.word)}</text>
        <text class="iso-v left" x="12" y="41">${lines[0]}</text>
        ${lines[1] ? `<text class="iso-s left" x="12" y="54">${lines[1]}</text>` : ""}
        ${lines[2] ? `<text class="iso-s left" x="12" y="${lines[1] ? 67 : 54}" style="fill:${color}">${lines[2]}</text>` : ""}
      </g>`;
  }

  // What the Overview shows of an EV charger (v0.72.0): its status in
  // words and a tone, the power, the car's level and target, what it
  // charged today and its cost, and the next planned charge.
  _chargerInfo(t, d) {
    const plan = this._hass.states[this._chargePlanId(d)];
    const pa = plan ? plan.attributes : {};
    const today = this._hass.states[this._hpId(d, "sensor", "charged_today")];
    const status = d.status;
    const next = this._nextCharge(t, pa.planned_hours);
    const tone = status === "charging" ? "charging" : status === "complete" ? "complete"
      : status === "connected" && next ? "waiting" : "";
    const word = tone === "waiting" ? t.iso.waiting : this._deviceStateText(t, "ev_charger", status);
    const num = (v) => (this._hasPrice(v) ? Number(v) : null);
    const raw = ((today && today.attributes.unit) || "").split("/")[0];
    return {
      status, tone, word, next,
      power_w: d.power_w,
      car: ["charging", "connected", "complete"].includes(status),
      soc: num(pa.car_soc),
      target: num(pa.target_soc),
      deadline: pa.deadline ? new Date(pa.deadline) : null,
      carName: pa.car && !pa.car_guest ? pa.car : null,
      kwh: today ? num(today.state) : null,
      cost: today ? num(today.attributes.cost) : null,
      money: raw === "SEK" && t === TEXT.sv ? "kr" : raw,
      plannedKwh: num(pa.planned_kwh),
    };
  }

  // The next planned charge: "01–04", or "now–04" while it runs.
  _nextCharge(t, hours) {
    if (!Array.isArray(hours) || !hours.length) return null;
    const starts = [...new Set(hours.map((h) => new Date(h).getTime()).filter((v) => Number.isFinite(v)))].sort((x, y) => x - y);
    const now = Date.now();
    const HOUR = 3600000;
    let i = 0;
    while (i < starts.length) {
      const first = starts[i];
      let end = first + HOUR;
      i += 1;
      while (i < starts.length && starts[i] === end) { end += HOUR; i += 1; }
      if (end > now) {
        const hh = (ms) => String(new Date(ms).getHours()).padStart(2, "0");
        return { start: first, end, when: `${first <= now ? t.iso.now : hh(first)}–${hh(end)}` };
      }
    }
    return null;
  }

  // The 3D house's picture: ground, power pole, house, solar panels, home
  // battery, heat pump, charger and car; only what exists. Light theme: a
  // light ground, dark theme: a dark one.
  _isoArt(s, dark) {
    const P = isoPt;
    const pts = (a) => a.map((q) => P(...q).map((v) => v.toFixed(1)).join(",")).join(" ");
    const poly = (a, fill, extra = "") => `<polygon points="${pts(a)}" fill="${fill}" ${extra}/>`;
    const box = (x0, y0, z0, x1, y1, z1, top, left, right, extra = "") =>
      poly([[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], top, extra)
      + poly([[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]], left, extra)
      + poly([[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]], right, extra);
    const line = (a, b, stroke, width, extra = "") => {
      const [p, q] = [P(...a), P(...b)];
      return `<line x1="${p[0].toFixed(1)}" y1="${p[1].toFixed(1)}" x2="${q[0].toFixed(1)}" y2="${q[1].toFixed(1)}" stroke="${stroke}" stroke-width="${width}" ${extra}/>`;
    };
    const c = dark
      ? { g0: "#2a3a3a", g1: "#151a1c", gs: "#0f1314", ge: "#0b0e0f", drive: "#262a2e", pole: "#7d7f96", wire: "#55576a", winLit: ["#ffd98a", "#e8a03c"], win: ["#3a4458", "#262d3b"] }
      : { g0: "#dfe8e4", g1: "#c3cfca", gs: "#a9b5b0", ge: "#97a39e", drive: "#b7bec3", pole: "#6b6e85", wire: "#8a8ca0", winLit: ["#ffd98a", "#e8a03c"], win: ["#9fb4cc", "#7f96b2"] };
    const win = s.lit ? c.winLit : c.win;
    let o = `<defs>
      <radialGradient id="iso-ground" cx=".5" cy=".5" r=".6"><stop offset="0" stop-color="${c.g0}"/><stop offset="1" stop-color="${c.g1}"/></radialGradient>
      <linearGradient id="iso-roof" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a3a46"/><stop offset="1" stop-color="#2a2a33"/></linearGradient>
      <linearGradient id="iso-panel" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2d4f8f"/><stop offset=".55" stop-color="#1d3566"/><stop offset="1" stop-color="#2b5aa8"/></linearGradient>
      <linearGradient id="iso-win" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${win[0]}"/><stop offset="1" stop-color="${win[1]}"/></linearGradient>
      <linearGradient id="iso-car" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f07ab8"/><stop offset=".45" stop-color="#d4589a"/><stop offset="1" stop-color="#8f2f63"/></linearGradient>
      <linearGradient id="iso-glass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5d6f94"/><stop offset=".5" stop-color="#232b3d"/><stop offset="1" stop-color="#3b4a6b"/></linearGradient>
      <filter id="iso-blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="2.5"/></filter>
    </defs>`;
    // Ground and the drive.
    o += poly([[-0.3, -0.3, 0], [10.2, -0.3, 0], [10.2, 9.2, 0], [-0.3, 9.2, 0]], "url(#iso-ground)", 'stroke="rgba(127,127,127,.15)"');
    o += poly([[-0.3, 9.2, 0], [10.2, 9.2, 0], [10.2, 9.2, -0.4], [-0.3, 9.2, -0.4]], c.gs);
    o += poly([[10.2, -0.3, 0], [10.2, 9.2, 0], [10.2, 9.2, -0.4], [10.2, -0.3, -0.4]], c.ge);
    if (s.charger) o += poly([[0.6, 5.6, 0], [5.6, 5.6, 0], [5.6, 9.2, 0], [0.6, 9.2, 0]], c.drive);
    // The power pole.
    const [px, py] = ISO_PYLON;
    o += line([px, py, 0], [px, py, 5.6], c.pole, 3);
    o += line([px - 1.3, py + 1.3, 4.9], [px + 1.3, py - 1.3, 4.9], c.pole, 2.4);
    o += line([px - 0.9, py + 0.9, 5.4], [px + 0.9, py - 0.9, 5.4], c.pole, 2.4);
    { const a = P(px - 0.1, py - 2.2, 4.9); const b = P(px, py, 5.6);
      o += `<path d="M${a[0].toFixed(1)},${a[1].toFixed(1)} q10,6 ${(b[0] - a[0] - 14).toFixed(1)},${(b[1] - a[1] + 6).toFixed(1)}" stroke="${c.wire}" stroke-width="1" fill="none"/>`; }
    // The house.
    const X0 = 2, X1 = 7, Y0 = 1, Y1 = 5, Z = 3.0, RZ = 4.7, RY = 3;
    o += poly([[X0 - 0.3, Y0 - 0.3, Z - 0.15], [X1 + 0.3, Y0 - 0.3, Z - 0.15], [X1 + 0.3, RY, RZ], [X0 - 0.3, RY, RZ]], "#2b2b35");
    o += box(X0, Y0, 0, X1, Y1, Z, "#3b3b45", "#e7e3dc", "#c9c4bc");
    o += poly([[X1, Y0, Z], [X1, Y1, Z], [X1, RY, RZ]], "#c9c4bc");
    const wy = (xa, xb, za, zb) => poly([[xa, Y1, za], [xb, Y1, za], [xb, Y1, zb], [xa, Y1, zb]], "url(#iso-win)", 'stroke="#5a4a36" stroke-width="1"');
    const wx = (ya, yb, za, zb) => poly([[X1, ya, za], [X1, yb, za], [X1, yb, zb], [X1, ya, zb]], "url(#iso-win)", 'stroke="#5a4a36" stroke-width="1"');
    o += wy(4.6, 6.4, 1.2, 2.4) + poly([[3.2, Y1, 0], [4.1, Y1, 0], [4.1, Y1, 2.2], [3.2, Y1, 2.2]], "#4a3c30");
    o += wx(1.6, 2.6, 1.3, 2.4) + wx(3.4, 4.4, 1.3, 2.4) + wx(2.55, 3.45, 3.2, 3.9);
    o += poly([[X0 - 0.3, RY, RZ], [X1 + 0.3, RY, RZ], [X1 + 0.3, Y1 + 0.35, Z - 0.2], [X0 - 0.3, Y1 + 0.35, Z - 0.2]], "url(#iso-roof)", 'stroke="#1d1d24" stroke-width="1"');
    o += poly([[X0 - 0.3, Y1 + 0.35, Z - 0.2], [X1 + 0.3, Y1 + 0.35, Z - 0.2], [X1 + 0.3, Y1 + 0.35, Z - 0.4], [X0 - 0.3, Y1 + 0.35, Z - 0.4]], "#1b1b21");
    o += poly([[X1 + 0.3, RY, RZ], [X1 + 0.3, Y1 + 0.35, Z - 0.2], [X1 + 0.3, Y1 + 0.35, Z - 0.4], [X1 + 0.3, RY, RZ - 0.2]], "#24242c");
    // Solar panels on the roof's front side.
    if (s.solar) {
      const roof = (x, f) => [x, RY + 0.15 + f * (Y1 + 0.1 - RY - 0.15), RZ - 0.05 - f * (RZ - 0.05 - (Z - 0.1)) + 0.04];
      for (let r = 0; r < 2; r += 1) {
        for (let k = 0; k < 5; k += 1) {
          const xa = X0 + 0.25 + k * 0.95; const xb = xa + 0.85; const fa = 0.06 + r * 0.48; const fb = fa + 0.42;
          o += poly([roof(xa, fa), roof(xb, fa), roof(xb, fb), roof(xa, fb)], "url(#iso-panel)",
            `stroke="#8fb3ff" stroke-opacity="${s.sunny ? 0.7 : 0.35}" stroke-width=".8"`);
        }
      }
    }
    // The home battery by the right wall, its level as a gauge on its
    // side (v0.83.0, was five lights).
    if (s.battery) {
      o += box(7.35, 1.4, 0, 8.15, 2.4, 1.9, "#e8eef0", "#cfd7da", "#b7c0c4", 'stroke="rgba(0,0,0,.15)" stroke-width=".6"');
      o += levelGauge(8.15, 1.62, 8.15, 2.18, 0.18, 1.72, s.soc, s.batDir || 0,
        { track: "#5d6a6e", frame: "rgba(0,0,0,.25)", id: "iso-level", still: !!s.still });
    }
    // The heat pump's outdoor unit; its fan turns while it runs.
    if (s.pump) {
      o += box(7.35, 3.2, 0, 8.55, 4.5, 1.05, "#d9dcde", "#c4c8cb", "#aeb3b7", 'stroke="rgba(0,0,0,.15)" stroke-width=".6"');
      const f = P(8.55, 3.85, 0.52).map((v) => v.toFixed(1));
      const spin = s.running && !s.still
        ? `<animateTransform attributeName="transform" type="rotate" from="0 ${f[0]} ${f[1]}" to="360 ${f[0]} ${f[1]}" dur="1.6s" repeatCount="indefinite" additive="sum"/>` : "";
      o += `<ellipse cx="${f[0]}" cy="${f[1]}" rx="8.5" ry="11" transform="rotate(-30 ${f[0]} ${f[1]})" fill="#5d6368" stroke="#8a9095"/>
        <g transform="translate(${f[0]} ${f[1]}) rotate(-30) scale(0.77 1) translate(${-f[0]} ${-f[1]})"><g>${spin}
          <path d="M${f[0]} ${f[1]} l0 -9 M${f[0]} ${f[1]} l7.8 4.5 M${f[0]} ${f[1]} l-7.8 4.5" stroke="#2e3236" stroke-width="2.4" stroke-linecap="round"/></g></g>
        <circle cx="${f[0]}" cy="${f[1]}" r="2.6" fill="#2e3236"/>`;
      if (s.eco) {
        const e = P(8.55, 4.35, 0.95).map((v) => v.toFixed(1));
        o += `<circle cx="${e[0]}" cy="${e[1]}" r="2" fill="#2fbf71"/>`;
      }
    }
    // The charger on the front wall and, while a car is plugged in, the car.
    if (s.charger) {
      const ev = s.evColor || DEVICE_COLORS.ev_charger;
      if (s.car) {
        const a = P(2.6, Y1 + 0.05, 0.85); const b = P(1.75, 6.55, 0.95);
        o += `<path d="M${a[0].toFixed(1)},${a[1].toFixed(1)} C${(a[0] - 2).toFixed(1)},${(a[1] + 16).toFixed(1)} ${(b[0] + 4).toFixed(1)},${(b[1] - 10).toFixed(1)} ${b[0].toFixed(1)},${b[1].toFixed(1)}" stroke="#0d0d10" stroke-width="2.6" fill="none" stroke-linecap="round"/>`;
      }
      o += poly([[2.35, Y1 + 0.02, 0.8], [2.85, Y1 + 0.02, 0.8], [2.85, Y1 + 0.02, 1.9], [2.35, Y1 + 0.02, 1.9]], "#24242b", `stroke="${ev}" stroke-width="1"`);
      const l = P(2.6, Y1 + 0.03, 1.55).map((v) => v.toFixed(1));
      const light = s.charging ? "#00d35a" : s.car ? "#ffb547" : "#6b7280";
      o += `<circle cx="${l[0]}" cy="${l[1]}" r="2.6" fill="${light}"/>${s.charging ? `<circle cx="${l[0]}" cy="${l[1]}" r="6" fill="${light}" opacity=".35" filter="url(#iso-blur)"/>` : ""}`;
      if (s.car) o += this._isoCar(P, pts, poly);
    }
    return o;
  }

  // The car: a side profile pulled out along y, glass all round, wheels
  // drawn as circles on the near side.
  _isoCar(P, pts, poly) {
    const y0 = 6.5;
    const y1 = 7.95;
    let o = `<polygon points="${pts([[0.8, y0 - 0.1, 0], [5.2, y0 - 0.1, 0], [5.2, y1 + 0.25, 0], [0.8, y1 + 0.25, 0]])}" fill="#000" opacity=".45" filter="url(#iso-blur)"/>`;
    const body = [[1.0, 0.38], [4.78, 0.38], [4.9, 0.58], [4.82, 0.82], [4.15, 1.02], [3.95, 1.06], [1.45, 1.08], [1.08, 1.0], [0.98, 0.78]];
    const cab = [[1.5, 1.06], [3.9, 1.06], [3.05, 1.66], [1.95, 1.68], [1.62, 1.38]];
    const pink = (k) => `rgb(${Math.round(150 + 105 * k)},${Math.round(45 + 70 * k)},${Math.round(95 + 70 * k)})`;
    const glass = (k) => `rgb(${Math.round(30 + 40 * k)},${Math.round(36 + 52 * k)},${Math.round(52 + 70 * k)})`;
    const extrude = (prof, ya, yb, colour) => {
      let out = "";
      const n = prof.length;
      const cx = prof.reduce((sum, q) => sum + q[0], 0) / n;
      const cz = prof.reduce((sum, q) => sum + q[1], 0) / n;
      for (let i = 0; i < n; i += 1) {
        const A = prof[i]; const B = prof[(i + 1) % n];
        let nx = B[1] - A[1]; let nz = -(B[0] - A[0]);
        if (nx * ((A[0] + B[0]) / 2 - cx) + nz * ((A[1] + B[1]) / 2 - cz) < 0) { nx = -nx; nz = -nz; }
        const len = Math.hypot(nx, nz); nx /= len; nz /= len;
        if (nx + nz <= 0.02) continue;
        const k = Math.max(0, Math.min(1, 0.55 + 0.45 * nz - 0.1 * nx));
        out += poly([[A[0], ya, A[1]], [B[0], ya, B[1]], [B[0], yb, B[1]], [A[0], yb, A[1]]], colour(nx, nz, k), 'stroke="rgba(0,0,0,.25)" stroke-width=".5"');
      }
      return out;
    };
    o += extrude(body, y0, y1, (nx, nz, k) => pink(k));
    o += extrude(cab, y0 + 0.18, y1 - 0.18, (nx, nz, k) => (nz > 0.9 ? "#1c2230" : glass(k)));
    const side = (prof, y, fill, extra = "") => poly(prof.map((q) => [q[0], y, q[1]]), fill, extra);
    o += side(body, y1, "url(#iso-car)", 'stroke="rgba(0,0,0,.3)" stroke-width=".6"');
    o += side([[1.68, 1.13], [3.72, 1.13], [3.0, 1.6], [2.0, 1.62], [1.72, 1.36]], y1 - 0.17, "url(#iso-glass)", 'stroke="#14161c" stroke-width=".8"');
    const seg = (a, b, stroke, width, extra = "") => {
      const [p, q] = [P(...a), P(...b)];
      return `<line x1="${p[0].toFixed(1)}" y1="${p[1].toFixed(1)}" x2="${q[0].toFixed(1)}" y2="${q[1].toFixed(1)}" stroke="${stroke}" stroke-width="${width}" ${extra}/>`;
    };
    o += seg([2.62, y1 - 0.17, 1.13], [2.62, y1 - 0.17, 1.62], "#14161c", 2);
    o += seg([1.1, y1 + 0.01, 0.82], [4.7, y1 + 0.01, 0.8], "#ffd0e8", 0.8, 'stroke-opacity=".55"');
    o += seg([2.62, y1 + 0.01, 0.45], [2.62, y1 + 0.01, 1.06], "rgba(0,0,0,.35)", 0.7);
    const circ = (xc, y, zc, r) => Array.from({ length: 28 }, (_, i) => {
      const a = (i / 28) * 2 * Math.PI;
      return [xc + r * Math.cos(a), y, zc + r * Math.sin(a)];
    });
    [1.75, 4.05].forEach((x) => {
      o += poly(circ(x, y1 + 0.005, 0.42, 0.47), "#141418");
      o += poly(circ(x, y1 + 0.02, 0.38, 0.38), "#0b0b0d");
      o += poly(circ(x, y1 + 0.03, 0.38, 0.24), "#b9bfc8", 'stroke="#7d848f" stroke-width=".6"');
      o += poly(circ(x, y1 + 0.035, 0.38, 0.08), "#5b616b");
    });
    o += seg([4.88, y1 - 0.08, 0.66], [4.84, y1 - 0.38, 0.7], "#eaf6ff", 2.2, 'stroke-linecap="round"');
    o += seg([4.9, y0 + 0.1, 0.64], [4.86, y0 + 0.4, 0.68], "#eaf6ff", 2.2, 'stroke-linecap="round"');
    o += seg([1.0, y1 + 0.01, 0.85], [1.0, y1 - 0.25, 0.86], "#ff3b4f", 2, 'stroke-linecap="round"');
    return o;
  }

  // Neon glass (v0.82.0): the 3D house's parts and places, drawn as a
  // glass house on a lit floor in the dark, a sleek car and flows that run
  // as light along the floor to a core inside the house. Only what exists.
  _neonArt(s) {
    const P = isoPt;
    const pts = (a) => a.map((q) => P(...q).map((v) => v.toFixed(1)).join(",")).join(" ");
    const poly = (a, fill, extra = "") => `<polygon points="${pts(a)}" fill="${fill}" ${extra}/>`;
    const seg = (a, b, stroke, width, extra = "") => {
      const [p, q] = [P(...a), P(...b)];
      return `<line x1="${p[0].toFixed(1)}" y1="${p[1].toFixed(1)}" x2="${q[0].toFixed(1)}" y2="${q[1].toFixed(1)}" stroke="${stroke}" stroke-width="${width}" ${extra}/>`;
    };
    const move = !s.still;
    const blink = (dur) => (move ? `<animate attributeName="opacity" values="1;.35;1" dur="${dur}s" repeatCount="indefinite"/>` : "");
    const edge = 'stroke="rgba(150,195,255,.8)" stroke-width="1" stroke-linejoin="round"';
    let o = `<defs>
      <linearGradient id="nx-floor" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#18235a" stop-opacity=".95"/><stop offset="1" stop-color="#0b1130"/></linearGradient>
      <linearGradient id="nx-glass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6c8cff" stop-opacity=".34"/><stop offset="1" stop-color="#2a3a90" stop-opacity=".1"/></linearGradient>
      <linearGradient id="nx-win" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${s.lit ? "#ffd58a" : "#7aa8ff"}" stop-opacity=".85"/><stop offset="1" stop-color="${s.lit ? "#ff9a5a" : "#3a5ab0"}" stop-opacity=".45"/></linearGradient>
      <linearGradient id="nx-panel" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2a4cff"/><stop offset=".6" stop-color="#14206a"/><stop offset="1" stop-color="#3b2a8a"/></linearGradient>
      <linearGradient id="nx-sheen" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#ffd27a" stop-opacity=".4"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
      <linearGradient id="nx-car" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4a63c4"/><stop offset=".35" stop-color="#25357e"/><stop offset="1" stop-color="#0c1230"/></linearGradient>
      <linearGradient id="nx-carglass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7fe3ff" stop-opacity=".75"/><stop offset=".5" stop-color="#1c3f86" stop-opacity=".9"/><stop offset="1" stop-color="#0a1534"/></linearGradient>
      <linearGradient id="nx-beam" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#dff8ff" stop-opacity=".5"/><stop offset="1" stop-color="#dff8ff" stop-opacity="0"/></linearGradient>
      <filter id="nx-glow" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="1.6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
      <filter id="nx-blur" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="2.4"/></filter>
      <filter id="nx-soft" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="10"/></filter>
    </defs>`;
    // The sky: the sun while the panels produce, else a few stars.
    if (s.sunny) {
      o += `<circle cx="300" cy="78" r="26" fill="#ffb547" opacity=".22" filter="url(#nx-soft)"/><circle cx="300" cy="78" r="8" fill="#ffd27a" filter="url(#nx-glow)"/>`;
    } else {
      for (let i = 0; i < 18; i += 1) {
        o += `<circle cx="${(i * 97) % 330 + 4}" cy="${(i * 53) % 90 + 48}" r="${i % 3 ? 0.6 : 1}" fill="#fff" opacity=".7">${move ? `<animate attributeName="opacity" values=".2;.8;.2" dur="${2 + (i % 3)}s" begin="${(i * 0.3).toFixed(1)}s" repeatCount="indefinite"/>` : ""}</circle>`;
      }
    }
    // The floor: a lit grid with glowing edges.
    o += poly([[-0.3, -0.3, 0], [10.2, -0.3, 0], [10.2, 9.2, 0], [-0.3, 9.2, 0]], "url(#nx-floor)", 'stroke="rgba(120,170,255,.4)" stroke-width="1"');
    o += poly([[-0.3, 9.2, 0], [10.2, 9.2, 0], [10.2, 9.2, -0.4], [-0.3, 9.2, -0.4]], "rgba(60,90,200,.22)");
    o += poly([[10.2, -0.3, 0], [10.2, 9.2, 0], [10.2, 9.2, -0.4], [10.2, -0.3, -0.4]], "rgba(60,90,200,.12)");
    for (let i = 0; i <= 10; i += 1) o += seg([i, -0.3, 0], [i, 9.2, 0], "rgba(110,150,255,.1)", 1);
    for (let j = 0; j <= 9; j += 1) o += seg([-0.3, j, 0], [10.2, j, 0], "rgba(110,150,255,.1)", 1);
    const [hx, hy] = P(...NEON_HUB).map((v) => v.toFixed(1));
    o += `<ellipse cx="${hx}" cy="${hy}" rx="44" ry="24" fill="#7aa8ff" opacity=".22" filter="url(#nx-soft)"/>`;
    // The power pole: a slim mast, its light ring at the top.
    const [px, py] = ISO_PYLON;
    o += seg([px, py, 0], [px, py, 5.6], "#7c88c8", 2.4);
    o += seg([px - 1.3, py + 1.3, 4.9], [px + 1.3, py - 1.3, 4.9], "#7c88c8", 2);
    o += seg([px - 0.9, py + 0.9, 5.4], [px + 0.9, py - 0.9, 5.4], "#7c88c8", 2);
    { const r = P(px, py, 5.75).map((v) => v.toFixed(1));
      o += `<ellipse cx="${r[0]}" cy="${r[1]}" rx="6" ry="3" fill="none" stroke="#7aa8ff" stroke-width="1.2" filter="url(#nx-glow)">${blink(2)}</ellipse>`; }
    // The house: glass walls with glowing edges; the core inside.
    const X0 = 2, X1 = 7, Y0 = 1, Y1 = 5, Z = 3.0, RZ = 4.7, RY = 3;
    o += poly([[X0, Y0, 0], [X1, Y0, 0], [X1, Y0, Z], [X0, Y0, Z]], "rgba(90,130,255,.06)", 'stroke="rgba(150,195,255,.25)"');
    o += poly([[X0, Y0, 0], [X0, Y1, 0], [X0, Y1, Z], [X0, Y0, Z]], "rgba(90,130,255,.06)", 'stroke="rgba(150,195,255,.25)"');
    o += `<g><ellipse cx="${hx}" cy="${hy}" rx="9" ry="5" fill="none" stroke="#7aa8ff" stroke-width="1.3"/>
      <ellipse cx="${hx}" cy="${hy}" rx="4.5" ry="2.6" fill="#9cc0ff" filter="url(#nx-glow)">${blink(2.4)}</ellipse>
      ${move ? `<ellipse cx="${hx}" cy="${hy}" rx="4" ry="2.2" fill="none" stroke="#7aa8ff" stroke-width="1.2"><animate attributeName="rx" values="4;22" dur="2.4s" repeatCount="indefinite"/><animate attributeName="ry" values="2.2;12" dur="2.4s" repeatCount="indefinite"/><animate attributeName="opacity" values=".9;0" dur="2.4s" repeatCount="indefinite"/></ellipse>` : ""}</g>`;
    o += poly([[X0, Y1, 0], [X1, Y1, 0], [X1, Y1, Z], [X0, Y1, Z]], "url(#nx-glass)", edge);
    o += poly([[X1, Y0, 0], [X1, Y1, 0], [X1, Y1, Z], [X1, RY, RZ], [X1, Y0, Z]], "url(#nx-glass)", `${edge} fill-opacity=".8"`);
    const wy = (xa, xb, za, zb) => poly([[xa, Y1, za], [xb, Y1, za], [xb, Y1, zb], [xa, Y1, zb]], "url(#nx-win)", 'stroke="rgba(255,220,150,.6)" stroke-width=".8"');
    const wx = (ya, yb, za, zb) => poly([[X1, ya, za], [X1, yb, za], [X1, yb, zb], [X1, ya, zb]], "url(#nx-win)", 'stroke="rgba(255,220,150,.6)" stroke-width=".8"');
    o += wy(4.6, 6.4, 1.2, 2.4) + wx(1.6, 2.6, 1.3, 2.4) + wx(3.4, 4.4, 1.3, 2.4) + wx(2.55, 3.45, 3.2, 3.9);
    o += poly([[3.3, Y1, 0], [3.9, Y1, 0], [3.9, Y1, 2.2], [3.3, Y1, 2.2]], "rgba(120,200,255,.3)", 'stroke="rgba(160,220,255,.8)" stroke-width=".8"');
    // The roof: the back side faint, the front side dark with the panels.
    o += poly([[X0 - 0.3, Y0 - 0.3, Z - 0.15], [X1 + 0.3, Y0 - 0.3, Z - 0.15], [X1 + 0.3, RY, RZ], [X0 - 0.3, RY, RZ]], "rgba(30,40,90,.6)", 'stroke="rgba(150,195,255,.4)"');
    o += poly([[X0 - 0.3, RY, RZ], [X1 + 0.3, RY, RZ], [X1 + 0.3, Y1 + 0.35, Z - 0.2], [X0 - 0.3, Y1 + 0.35, Z - 0.2]], "#0d1433", 'stroke="rgba(150,195,255,.9)" stroke-width="1.1" stroke-linejoin="round"');
    if (s.solar) {
      const roof = (x, f) => [x, RY + 0.15 + f * (Y1 + 0.1 - RY - 0.15), RZ - 0.05 - f * (RZ - 0.05 - (Z - 0.1)) + 0.04];
      for (let r = 0; r < 2; r += 1) {
        for (let k = 0; k < 5; k += 1) {
          const xa = X0 + 0.25 + k * 0.95; const xb = xa + 0.85; const fa = 0.06 + r * 0.48; const fb = fa + 0.42;
          o += poly([roof(xa, fa), roof(xb, fa), roof(xb, fb), roof(xa, fb)], "url(#nx-panel)",
            `stroke="${s.sunny ? "rgba(255,190,90,.8)" : "rgba(120,150,255,.45)"}" stroke-width=".7"`);
        }
      }
      if (s.sunny && move) {
        o += poly([roof(X0, 0), roof(X1, 0), roof(X1, 1), roof(X0, 1)], "url(#nx-sheen)", 'opacity=".5"').replace("/>", `><animate attributeName="opacity" values=".1;.8;.1" dur="3s" repeatCount="indefinite"/></polygon>`);
      }
    }
    o += seg([X0 - 0.3, RY, RZ], [X1 + 0.3, RY, RZ], "#bcd4ff", 1.4, 'filter="url(#nx-glow)"');
    // The home battery: a tower, its level as a lit gauge on its front
    // (v0.83.0, was eight lights).
    if (s.battery) {
      const [a0, a1, b0, b1, h] = [7.35, 8.15, 1.4, 2.4, 1.9];
      const bs = 'stroke="rgba(180,150,255,.8)" stroke-width=".8"';
      o += poly([[a1, b0, 0], [a1, b1, 0], [a1, b1, h], [a1, b0, h]], "#141b3f", bs);
      o += poly([[a0, b1, 0], [a1, b1, 0], [a1, b1, h], [a0, b1, h]], "#1b2350", bs);
      o += poly([[a0, b0, h], [a1, b0, h], [a1, b1, h], [a0, b1, h]], "#2a3470", bs);
      o += levelGauge(a0 + 0.13, b1, a1 - 0.13, b1, 0.16, h - 0.16, s.soc, s.batDir || 0,
        { track: "rgba(10,14,40,.9)", frame: "rgba(180,150,255,.45)", glow: "nx-glow", id: "nx-level", still: !move });
    }
    // The heat pump: a box with glowing edges, its fan turns while it runs.
    if (s.pump) {
      const [a0, a1, b0, b1, h] = [7.35, 8.55, 3.2, 4.5, 1.05];
      const ps = 'stroke="rgba(94,242,200,.7)" stroke-width=".8"';
      o += poly([[a1, b0, 0], [a1, b1, 0], [a1, b1, h], [a1, b0, h]], "#141b3f", ps);
      o += poly([[a0, b1, 0], [a1, b1, 0], [a1, b1, h], [a0, b1, h]], "#1a2350", ps);
      o += poly([[a0, b0, h], [a1, b0, h], [a1, b1, h], [a0, b1, h]], "#253070", ps);
      const f = P(8.55, 3.85, 0.52).map((v) => v.toFixed(1));
      const spin = s.running && move
        ? `<animateTransform attributeName="transform" type="rotate" from="0 ${f[0]} ${f[1]}" to="360 ${f[0]} ${f[1]}" dur="1.2s" repeatCount="indefinite" additive="sum"/>` : "";
      o += `<ellipse cx="${f[0]}" cy="${f[1]}" rx="8" ry="10.5" transform="rotate(-30 ${f[0]} ${f[1]})" fill="#0a1030" stroke="#5ef2c8" stroke-width="1"/>
        <g transform="translate(${f[0]} ${f[1]}) rotate(-30) scale(0.77 1) translate(${-f[0]} ${-f[1]})"><g>${spin}
          <path d="M${f[0]} ${f[1]} l0 -8 M${f[0]} ${f[1]} l7 4 M${f[0]} ${f[1]} l-7 4" stroke="#5ef2c8" stroke-width="1.8" stroke-linecap="round"/></g></g>`;
      if (s.eco) {
        const e = P(8.55, 4.35, 0.92).map((v) => v.toFixed(1));
        o += `<circle cx="${e[0]}" cy="${e[1]}" r="2.2" fill="#2fbf71" filter="url(#nx-glow)"/>`;
      }
    }
    // The charger on the front wall and, while a car is plugged in, the car.
    if (s.charger) {
      const ev = s.evColor || DEVICE_COLORS.ev_charger;
      o += poly([[2.35, Y1 + 0.02, 0.8], [2.85, Y1 + 0.02, 0.8], [2.85, Y1 + 0.02, 1.9], [2.35, Y1 + 0.02, 1.9]], "#0f1738", `stroke="${ev}" stroke-width="1"`);
      const l = P(2.6, Y1 + 0.03, 1.55).map((v) => v.toFixed(1));
      const light = s.charging ? "#00d35a" : s.car ? "#ffb547" : "#6b7280";
      o += `<circle cx="${l[0]}" cy="${l[1]}" r="2.4" fill="${light}" filter="url(#nx-glow)">${s.charging ? blink(1.2) : ""}</circle>`;
      if (s.car) o += this._neonCar(P, poly, seg, ev, s);
    }
    return o;
  }

  // The neon car: a sleek side profile pulled out along y, a glass cabin,
  // glowing rims, a light bar in front, red lights behind; its charge port
  // pulses while it charges.
  _neonCar(P, poly, seg, ev, s) {
    const [X, XS, ZS, y0, y1] = [1.0, 1.41, 1.65, 6.5, 7.95];
    const at = (x, y, z) => [X + x * XS, y, z * ZS];
    const body = [[0, 0.2], [0.02, 0.46], [0.12, 0.58], [0.6, 0.64], [1.95, 0.64], [2.5, 0.56], [2.72, 0.47], [2.76, 0.36], [2.74, 0.2]];
    const cabin = [[0.42, 0.62], [0.95, 0.95], [1.25, 1.0], [1.6, 0.98], [2.08, 0.64]];
    const paint = (k) => `rgb(${Math.round(30 + 70 * k)},${Math.round(42 + 90 * k)},${Math.round(92 + 130 * k)})`;
    const glass = (k) => `rgba(${Math.round(25 + 55 * k)},${Math.round(60 + 110 * k)},${Math.round(130 + 90 * k)},.92)`;
    const strips = (prof, ya, yb, colour, stroke) => {
      let out = "";
      for (let i = 0; i < prof.length - 1; i += 1) {
        const [xa, za] = prof[i]; const [xb, zb] = prof[i + 1];
        const nx = -(zb - za) * ZS; const nz = (xb - xa) * XS;
        if (nx + nz <= 0) continue;
        const k = Math.max(0.22, (nx * 0.5 + nz) / Math.hypot(nx, nz));
        out += poly([at(xa, ya, za), at(xb, ya, zb), at(xb, yb, zb), at(xa, yb, za)], colour(k), `stroke="${stroke}" stroke-width=".5" stroke-linejoin="round"`);
      }
      return out;
    };
    const circ = (xc, y, zc, r) => Array.from({ length: 28 }, (_, i) => {
      const a = (i / 28) * 2 * Math.PI;
      return [xc + r * Math.cos(a), y, zc + r * Math.sin(a)];
    });
    const move = !s.still;
    let o = poly([[X - 0.15, y0 - 0.1, 0], [X + 2.76 * XS + 0.15, y0 - 0.1, 0], [X + 2.76 * XS + 0.15, y1 + 0.2, 0], [X - 0.15, y1 + 0.2, 0]], "#000", 'opacity=".45" filter="url(#nx-blur)"');
    o += poly([[X + 0.3, y0 + 0.15, 0], [X + 3.6, y0 + 0.15, 0], [X + 3.6, y1 - 0.1, 0], [X + 0.3, y1 - 0.1, 0]], ev, `opacity="${s.charging ? 0.5 : 0.25}" filter="url(#nx-soft)"`);
    const wheels = [0.55, 2.2].map((w) => X + w * XS);
    wheels.forEach((x) => { o += poly(circ(x, y0 + 0.1, 0.4, 0.38), "#05070f"); });
    o += strips(body, y0, y1, paint, "rgba(120,220,255,.35)");
    o += poly(body.map(([x, z]) => at(x, y1, z)), "url(#nx-car)", 'stroke="rgba(120,220,255,.55)" stroke-width=".7" stroke-linejoin="round"');
    wheels.forEach((x) => {
      o += poly(circ(x, y1 + 0.001, 0.4, 0.5).filter((q) => q[2] >= 0.33), "#070a18");
      o += poly(circ(x, y1 + 0.02, 0.4, 0.4), "#0a0d1c", 'stroke="#1d2550" stroke-width=".8"');
      o += poly(circ(x, y1 + 0.03, 0.4, 0.25), "#16204a", `stroke="${ev}" stroke-width="1" filter="url(#nx-glow)"`);
      for (let k = 0; k < 5; k += 1) {
        const a = (k / 5) * 2 * Math.PI;
        o += seg([x, y1 + 0.035, 0.4], [x + 0.22 * Math.cos(a), y1 + 0.035, 0.4 + 0.22 * Math.sin(a)], "#9fb4e8", 0.9, 'stroke-linecap="round"');
      }
    });
    const ci = 0.25;
    o += strips(cabin, y0 + ci, y1 - ci, glass, "rgba(160,235,255,.7)");
    o += poly(cabin.map(([x, z]) => at(x, y1 - ci, z)), "url(#nx-carglass)", 'stroke="rgba(160,235,255,.8)" stroke-width=".7" stroke-linejoin="round"');
    o += seg(at(1.28, y1 - ci, 0.64), at(1.3, y1 - ci, 0.99), "#0e1430", 2);
    o += seg(at(0.12, y1, 0.5), at(2.6, y1, 0.5), "rgba(160,235,255,.55)", 0.8);
    // The light bars and the headlight's beam on the floor.
    o += `<polyline points="${[at(2.73, y0 + 0.1, 0.47), at(2.73, y1, 0.47), at(2.45, y1, 0.55)].map((q) => P(...q).map((v) => v.toFixed(1)).join(",")).join(" ")}" fill="none" stroke="#e9fbff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" filter="url(#nx-glow)"/>`;
    o += seg(at(0.04, y1, 0.5), at(0.3, y1, 0.57), "#ff4d7a", 1.8, 'stroke-linecap="round" filter="url(#nx-glow)"');
    o += seg(at(0.12, y0 + 0.1, 0.585), at(0.12, y1, 0.585), "#ff4d7a", 1.4, 'opacity=".75" filter="url(#nx-glow)"');
    o += poly([at(2.76, y0 + 0.2, 0), at(3.9, y0 - 0.3, 0), at(3.9, y1 + 0.5, 0), at(2.76, y1 - 0.1, 0)], "url(#nx-beam)", 'opacity=".45"');
    // The charge port, where the cable comes in.
    const q = P(...at(0.35, y1, 0.42)).map((v) => v.toFixed(1));
    o += `<circle cx="${q[0]}" cy="${q[1]}" r="2" fill="${ev}" filter="url(#nx-glow)">${s.charging && move ? '<animate attributeName="r" values="1.6;2.8;1.6" dur="1.2s" repeatCount="indefinite"/>' : ""}</circle>`;
    return o;
  }

  // A neon flow: a soft glow, a thin core, light running along it and
  // glowing dots; more and faster with more power. Nothing moves with
  // reduced motion.
  _neonFlow(path, color, kw, dir, still, dur) {
    if (dir === 0) {
      return `<path class="nx-idle" d="${path}"/>`;
    }
    const w = 1.6 + Math.min(3, kw * 0.45);
    let html = `<path class="nx-glow" d="${path}" stroke="${color}" stroke-width="${(w * 3.6).toFixed(1)}"/>
      <path class="nx-core" d="${path}" stroke="${color}" stroke-width="${(w * 0.6).toFixed(1)}"/>`;
    if (still) return html;
    html += `<path class="nx-run${dir < 0 ? "" : " back"}" d="${path}" stroke="${color}" stroke-width="${w.toFixed(1)}" style="animation-duration:${(dur / 2).toFixed(2)}s"/>`;
    const n = Math.min(6, Math.max(2, Math.round(1.5 + kw * 0.6)));
    const r = 1.9 + Math.min(1.6, kw * 0.25);
    const phase = (Date.now() / 1000) % dur;
    const keys = dir < 0 ? "0;1" : "1;0";
    for (let k = 0; k < n; k += 1) {
      const begin = -(phase + (k * dur) / n);
      const motion = `<animateMotion dur="${dur}s" begin="${begin.toFixed(2)}s" repeatCount="indefinite" keyPoints="${keys}" keyTimes="0;1" calcMode="linear" path="${path}"/>`;
      html += `<circle r="${(r * 2.4).toFixed(1)}" fill="${color}" opacity=".25">${motion}</circle><circle class="nx-dot" r="${r.toFixed(1)}" fill="#fff" style="color:${color}">${motion}</circle>`;
    }
    return html;
  }

  // An EV charger on the Overview (v0.72.0): status, power, the car's
  // level and target, charged today and its cost, the next planned charge
  // and Force charging with its current and target (the charger's own
  // switch and numbers, PowerPilot's settings).
  _chargerCard(t, d) {
    const e = t.ev;
    const info = this._chargerInfo(t, this._liveDevice(d));
    const color = this._deviceColor(d) || DEVICE_COLORS.ev_charger;
    const id = (dom, key) => this._hpId(d, dom, key);
    const force = this._hass.states[id("switch", "boost")];
    const on = force && force.state === "on";
    const mode = this._hass.states[id("select", "mode")];
    const tone = CHARGER_TONES[info.tone];
    const soc = info.soc === null ? "" : `
      <div class="cc-car"><span class="muted">${this._esc(info.carName || "")}</span>
        <span><b>${this._num(info.soc, 0)} %</b>${info.target === null ? "" : ` <span class="muted">→ ${this._esc(t.iso.target.replace("{target}", this._num(info.target, 0)))}${info.deadline ? ` ${this._esc(t.iso.by.replace("{time}", this._clock(info.deadline)))}` : ""}</span>`}</span></div>
      <div class="cc-bar"><div style="width:${Math.max(0, Math.min(100, info.soc))}%;background:${color}"></div>
        ${info.target === null ? "" : `<i style="left:${Math.max(0, Math.min(100, info.target))}%"></i>`}</div>`;
    return `
      <div class="card charger-card">
        <div class="cc-head">
          <div><div class="cc-name" style="color:${color}">${this._esc(d.name)}</div>
            <div class="cc-power">${this._power(info.power_w)}</div></div>
          ${this._chargeBadge(t, d, info, color)}
          <span class="cc-status${tone ? "" : " plain"}" ${tone ? `style="color:${tone};border-color:${tone}"` : ""}><i></i>${this._esc(info.word)}</span>
        </div>
        ${soc}
        <div class="cc-tiles">
          <div class="cc-tile"><span>${t.iso.chargedToday}</span><b>${info.kwh === null ? "–" : `${this._num(info.kwh, 1)} kWh`}</b>
            ${info.cost === null ? "" : `<small>${this._num(info.cost, 2)} ${this._esc(info.money)}</small>`}</div>
          <div class="cc-tile"><span>${t.iso.nextCharge}</span><b>${info.next ? this._esc(info.next.when) : t.iso.noPlan}</b>
            ${info.next && info.plannedKwh ? `<small>≈ ${this._num(info.plannedKwh, 0)} kWh</small>` : ""}</div>
        </div>
        ${force ? `
          <div class="cc-force${on ? " on" : ""}" style="--cc:${color}">
            <div class="cc-force-head">
              <ha-icon icon="mdi:flash"></ha-icon>
              <div><b>${e.boost}</b><small>${t.iso.forceSub}</small></div>
              <button class="cc-go" data-toggle="${id("switch", "boost")}" role="switch" aria-checked="${on}">${on ? t.iso.stop : t.iso.start}</button>
            </div>
            <div class="cc-steps">
              <div><span>${t.iso.current}</span>${this._stepper(t, id("number", "boost_amps"), 0)}</div>
              <div><span>${t.iso.targetLabel}</span>${this._stepper(t, id("number", "boost_target"), 0)}</div>
            </div>
            ${mode && mode.state !== "control" ? `<p class="muted small">${t.iso.needsControl}</p>` : ""}
          </div>` : ""}
      </div>`;
  }

  // The charger card's mode badge (v0.73.0): what decides the charging
  // now, from the charge plan; grey "Charging: Off" when nothing does.
  _chargeBadge(t, d, info, color) {
    const b = t.iso.badge;
    const plan = this._hass.states[this._chargePlanId(d)];
    const pa = plan ? plan.attributes : {};
    const mode = this._hass.states[this._hpId(d, "select", "mode")];
    const reason = pa.reason;
    let text = b.off;
    let tone = "";
    if (pa.stop || reason === "stopped") [text, tone] = [b.stopped, "var(--pp-miss)"];
    else if ((mode && mode.state === "read") || reason === "read_mode") text = b.read;
    else if (pa.boost || reason === "boost") [text, tone] = [b.force, color];
    else if (reason === "solar_surplus") [text, tone] = [b.solar, "var(--pp-flow-solar)"];
    else if (info.next && info.next.start <= Date.now()) [text, tone] = [b.byPlan, color];
    else if (info.next) [text, tone] = [b.plan.replace("{when}", info.next.when), color];
    else if (reason === "waiting_for_prices" || reason === "no_prices") text = b.prices;
    return `<span class="cc-badge${tone ? "" : " plain"}"${tone ? ` style="--cb:${tone}"` : ""}>${this._esc(text)}</span>`;
  }

  _chargerCards(t, devices) {
    return devices.filter((d) => d.type === "ev_charger").map((d) => this._chargerCard(t, d)).join("");
  }

  // A device name short enough for the house view.
  _short(name) {
    const text = String(name || "");
    return this._esc(text.length > 13 ? `${text.slice(0, 12)}…` : text);
  }

  /* ---------- price and plan ---------- */

  // Columns for the chart: a few past hours (plan against outcome) and the
  // hours from now on. Without a plan: the price sensor's hours.
  // Planned EV charging per hour (ms -> kWh) from the chargers' own charge
  // plans (v0.30.0), so the price chart marks it also without a home
  // battery and before the car is plugged in. Chargers in Read count not.
  _evPlanKwh() {
    const out = new Map();
    for (const d of this._devices().filter((x) => x.type === "ev_charger")) {
      const st = this._hass.states[this._chargePlanId(d)];
      const by = st && st.attributes.mode !== "read" ? st.attributes.planned_kwh_by_hour : null;
      if (!by || typeof by !== "object") continue;
      for (const [start, kwh] of Object.entries(by)) {
        const ms = new Date(start).getTime();
        out.set(ms, (out.get(ms) || 0) + (Number(kwh) || 0));
      }
    }
    return out;
  }

  // Hours a heat pump goes to Eco (v0.35.0), as ms, from heat pumps not in
  // Read.
  _ecoPlanHours() {
    const out = new Set();
    for (const d of this._devices().filter((x) => x.type === "heat_pump")) {
      const st = this._hass.states[this._scheduleId(d)];
      const a = st ? st.attributes : null;
      if (!a || a.mode === "read" || !Array.isArray(a.eco_hours)) continue;
      a.eco_hours.forEach((x) => out.add(new Date(x).getTime()));
    }
    return out;
  }

  _columns(price, plan) {
    // What a sold kWh earns per hour (v0.40.0), from the price sensor.
    const sellMap = new Map((price && Array.isArray(price.attributes.hours) ? price.attributes.hours : [])
      .filter((h) => this._hasPrice(h.sell)).map((h) => [new Date(h.start).getTime(), h.sell]));
    const sellAt = (start) => sellMap.get(new Date(start).getTime());
    // The outdoor temperature per hour (v0.85.0), also without a battery.
    const tempMap = new Map((price && Array.isArray(price.attributes.temps) ? price.attributes.temps : [])
      .map(([st, v]) => [new Date(st).getTime(), v]));
    const tempAt = (start) => tempMap.get(new Date(start).getTime());
    const ev = this._evPlanKwh();
    const eco = this._ecoPlanHours();
    const ecoAt = (start) => eco.has(new Date(start).getTime());
    const evAt = (start, fromPlan) => Math.max(ev.get(new Date(start).getTime()) || 0, Number(fromPlan) || 0);
    const nowHour = new Date();
    nowHour.setMinutes(0, 0, 0);
    const now = nowHour.getTime();
    const planHours = plan && Array.isArray(plan.attributes.hours) ? plan.attributes.hours : [];
    // The inverter's own AI (v0.70.0): the hours are PowerPilot's suggestion.
    const suggested = !!(plan && plan.attributes.suggestion);
    if (planHours.length) {
      // Every past hour the plan kept (24 h); the chart keeps today's
      // (v0.54.0, was the last 3, or 12 with Details).
      const history = (Array.isArray(plan.attributes.history) ? plan.attributes.history : [])
        .filter((h) => new Date(h.start).getTime() < now)
        .map((h) => ({
          start: h.start, price: h.price, past: true, action: h.planned,
          actual: h.actual, soc: h.soc, socKwh: h.soc_kwh, followed: h.followed, lasted: h.lasted_longer,
          actualQ: Array.isArray(h.actual_q) ? h.actual_q : null, also: h.also || null,
          socQ: Array.isArray(h.soc_q) ? h.soc_q : null,
          batHouse: h.plan_house_kwh, batSold: h.plan_sold_kwh,
          suggested,
        }));
      const upcoming = planHours.map((h) => ({
        start: h.start, price: h.price, level: h.level, action: h.action,
        reason: h.reason, soc: h.soc, socKwh: h.soc_kwh, socStart: h.soc_start, load: h.load_kwh, ecoCut: h.eco_cut_kwh, solar: h.solar_kwh, ev: evAt(h.start, h.ev_kwh), temp: this._hasPrice(h.temp) ? h.temp : tempAt(h.start),
        eco: ecoAt(h.start), sell: sellAt(h.start), batSold: h.battery_export_kwh, batHouse: h.battery_house_kwh,
        qKwh: Array.isArray(h.quarter_kwh) ? h.quarter_kwh : null,
        suggested,
      }));
      return { cols: history.concat(upcoming), planned: true, suggested };
    }
    const hours = price && Array.isArray(price.attributes.hours) ? price.attributes.hours : [];
    return {
      cols: hours.map((h) => ({ start: h.start, price: h.price, level: h.level, ev: evAt(h.start), eco: ecoAt(h.start), sell: h.sell, temp: tempAt(h.start) })),
      planned: false,
    };
  }

  // The plan's actions in a legend; Sell to the grid only when the strategy
  // sells or an hour shown sells (v0.43.0).
  _actionKeys(cols) {
    const st = this._hass && this._hass.states[STRATEGY];
    const sells = (st && st.state !== "self_use" && st.state in { balanced: 1, profit: 1 })
      || (cols || []).some((c) => c.action === "sell");
    const keys = sells ? ["charge", "solar", "discharge", "sell", "idle"] : ["charge", "solar", "discharge", "idle"];
    // v0.91.0: hours that cover the house and sell, when any is shown.
    if ((cols || []).some((c) => this._coversAndSells(c.action, c))) keys.splice(keys.indexOf("idle"), 0, "both");
    return keys;
  }

  // v0.91.0: a planned hour where the battery both covers the house and
  // sells (each at least BOTH_MIN_KWH) is named for both; the rule that
  // names an hour Sell (more to the grid than to the house) made a large
  // battery look as if the house got nothing.
  _coversAndSells(action, hour) {
    return (action === "sell" || action === "discharge") && !!hour
      && Number(hour.batHouse) >= BOTH_MIN_KWH && Number(hour.batSold) >= BOTH_MIN_KWH;
  }

  // The bar of an hour that covers the house and sells (v0.91.0): green for
  // the house's share at the bottom, turquoise for the sold part above it.
  _bothBar(action, hour) {
    if (!this._coversAndSells(action, hour)) return null;
    const house = Number(hour.batHouse), sold = Number(hour.batSold);
    const pct = Math.round(Math.min(85, Math.max(15, (house / (house + sold)) * 100)));
    return { cls: "both", style: `--both:${pct}%;` };
  }

  _actionName(t, action, hour) {
    if (this._coversAndSells(action, hour)) return t.action.both;
    return t.action[action] || action;
  }

  // The plan's hour now as a readout column (for the "Battery now" line).
  _hourNow(a) {
    const h = a && Array.isArray(a.hours) ? a.hours[0] : null;
    return h ? { batHouse: h.battery_house_kwh, batSold: h.battery_export_kwh } : null;
  }

  _hourLabel(start) {
    return String(new Date(start).getHours()).padStart(2, "0");
  }

  _hasPrice(v) {
    return v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v));
  }

  _priceText(v, unit) {
    if (!this._hasPrice(v)) return "–";
    return `${this._num(Number(v), 2)}${unit ? ` ${unit}` : ""}`;
  }

  // "1,23 kr/kWh · Now 14:00 · Charge from grid · Battery after the hour 65 %".
  _readout(t, col, unit) {
    if (!col) return `<span class="hint xp">${t.tapHint}</span>`;
    const d = new Date(col.start);
    const nowHour = new Date();
    nowHour.setMinutes(0, 0, 0);
    const lang = (this._hass && this._hass.language) || "en";
    let when = `${this._hourLabel(col.start)}:00`;
    if (col.quarter) {
      // A quarter hour (v0.65.0): 21:00–21:15.
      const end = new Date(d.getTime() + 900000);
      when = `${this._clock(d)}–${this._clock(end)}`;
      const nowQ = this._quarterStart(new Date());
      if (d.getTime() === nowQ) when = `${t.now} ${when}`;
    } else if (d.getTime() === nowHour.getTime()) when = `${t.now} ${when}`;
    else if (d.toDateString() !== new Date().toDateString()) {
      when = `${d.toLocaleDateString(lang, { weekday: "short" })} ${when}`;
    }
    const parts = [`<strong>${this._priceText(col.price, unit)}</strong>`, `<span>${when}</span>`];
    // An hour whose price is not published yet (v0.32.0).
    if (!this._hasPrice(col.price)) parts.push(`<span class="muted">${t.priceUnknown}</span>`);
    // What a sold kWh earns the hour, when it differs from the buy price
    // (v0.40.0; past days from the day view).
    if (this._hasPrice(col.sell) && this._hasPrice(col.price) && Number(col.sell) !== Number(col.price)) {
      parts.push(`<span class="muted">${t.sellHour.replace("{price}", this._priceText(col.sell, unit))}</span>`);
    }
    if (col.day) {
      const d2 = t.day;
      if (this._hasPrice(col.imp)) parts.push(`<span>${d2.bought} ${this._num(Number(col.imp), 2)} kWh</span>`);
      if (Number(col.exp) > 0) parts.push(`<span>${d2.sold} ${this._num(Number(col.exp), 2)} kWh</span>`);
    }
    if (col.past) {
      if (col.action) parts.push(`<span class="act a-${col.action}">${col.suggested ? t.suggestion : t.planShort}: ${this._actionName(t, col.action, col)}</span>`);
      if (col.actual) parts.push(`<span class="act a-${col.actual}">${t.outcome}: ${t.action[col.actual] || col.actual}</span>`);
      const also = this._alsoText(t, col);
      if (also) parts.push(`<span class="act a-${col.also.action}">${also}</span>`);
      if (col.followed === true) parts.push(`<span class="followed">✓ ${col.lasted ? t.lastedLonger : t.followed}</span>`);
      if (col.followed === false) parts.push(`<span class="missed">✕ ${t.missed}</span>`);
    } else if (col.action) {
      // The inverter's own AI (v0.70.0): PowerPilot's suggestion, named.
      parts.push(`<span class="act a-${col.action}">${col.suggested ? `${t.suggestion}: ` : ""}${this._actionName(t, col.action, col)}</span>`);
    }
    // A device plan hour (v0.31.0): what the device does in it.
    if (col.planLabel) {
      parts.push(["charge", "solar"].includes(col.kind)
        ? `<span class="act a-${col.kind}">${col.planLabel}</span>` : `<span>${col.planLabel}</span>`);
    }
    // The battery level: planned at the end of a coming hour, measured at
    // the end of a past one (v0.13.0, was a bare percentage). Details also
    // give the energy in the battery in kWh (v0.36.0).
    if (this._hasPrice(col.soc)) {
      let text = (col.past ? t.socMeasured : t.socPlanned).replace("{soc}", this._num(Number(col.soc), 0));
      if (this._details && this._hasPrice(col.socKwh)) text += ` (${this._num(Number(col.socKwh), 1)} kWh)`;
      parts.push(`<span>${text}</span>`);
    }
    // Details: the estimated house use and solar the plan counts on.
    if (this._details && !col.past) {
      if (this._hasPrice(col.load)) {
        // Heat pump Eco's part, taken off (v0.38.0).
        // v0.71.0: below zero is the catch-up after Eco (more use).
        const cutKwh = Number(col.ecoCut) || 0;
        const cut = Math.abs(cutKwh) >= 0.05
          ? ` (${(cutKwh > 0 ? t.ecoCut : t.ecoExtra).replace("{kwh}", this._num(Math.abs(cutKwh), 1))})` : "";
        parts.push(`<span class="muted">${t.loadHour} ${this._num(Number(col.load), 1)} kWh${cut}</span>`);
      }
      if (this._hasPrice(col.temp)) parts.push(`<span class="muted">${t.tempHour} ${this._num(Number(col.temp), 0)} °C</span>`);
      if (Number(col.solar) > 0) parts.push(`<span class="muted">${t.solarHour} ${this._num(Number(col.solar), 1)} kWh</span>`);
    }
    // Planned EV charging, also without Details (v0.30.0).
    // What the battery sells this hour with the plan (v0.43.0).
    // v0.91.0: an hour that both covers the house and sells says how much
    // goes each way.
    if (!col.past && this._coversAndSells(col.action, col)) {
      parts.push(`<span class="act a-sell">${t.batteryBoth.replace("{house}", this._num(Number(col.batHouse), 1)).replace("{sold}", this._num(Number(col.batSold), 1))}</span>`);
    } else if (!col.past && Number(col.batSold) > 0) parts.push(`<span class="act a-sell">${t.batterySold.replace("{kwh}", this._num(Number(col.batSold), 1))}</span>`);
    if (Array.isArray(col.devs)) {
      // Each device's mark this hour, with its colour (v0.50.0).
      col.devs.forEach((m) => {
        const name = this._esc(m.name);
        if (m.off) {
          parts.push(`<span class="dev-mark off"><i></i>${t.laneEco.replace("{name}", name)}</span>`);
          return;
        }
        const text = m.plain ? `${t.evHour} ${this._num(Number(m.kwh), 1)} kWh`
          : m.kind === "eco" ? this._eco(t.laneEco.replace("{name}", name))
            : t.laneEvHour.replace("{name}", name).replace("{kwh}", this._num(Number(m.kwh), 1));
        parts.push(`<span class="dev-mark"><i style="background:${m.color}"></i>${text}</span>`);
      });
    } else {
      if (!col.past && Number(col.ev) > 0) parts.push(`<span class="muted">${t.evHour} ${this._num(Number(col.ev), 1)} kWh</span>`);
      // A heat pump goes to Eco this hour (v0.35.0). v0.90.1: on a chart
      // with Eco hours the line is always there, a grey dot without Eco.
      const eco = !col.past && col.eco;
      if (col.ecoShown) {
        parts.push(eco
          ? `<span class="dev-mark"><i style="background:${col.ecoColor || "#2fbf71"}"></i><span class="eco-text">${t.ecoHour}</span></span>`
          : `<span class="dev-mark off"><i></i>${t.ecoHour}</span>`);
      } else if (eco) parts.push(`<span class="eco-text">${t.ecoHour}</span>`);
    }
    parts.push(`<span class="hint xp">${t.tapHint}</span>`);
    return parts.join("");
  }

  // Why there are no prices: no sensor picked, or waiting for it (v0.12.0).
  _noPricesText(t, price) {
    const a = (price && price.attributes) || {};
    const sensor = this._esc(a.price_sensor || "");
    if (!price || a.source === "not_mapped" || !a.price_sensor) return t.noPrices;
    if (a.source === "sensor_missing") return t.waitSensor.replace("{sensor}", sensor);
    // The sensor exists but carries no price list this page can use, e.g. the
    // core Nord Pool sensor synced from another Home Assistant (v0.34.0).
    if (a.source === "unsupported") {
      return `<span class="price-warn"><b>${t.unsupportedTitle.replace("{sensor}", sensor)}</b>`
        + `<span>${t.unsupportedText}</span><span>${t.unsupportedFix}</span></span>`;
    }
    return t.waitPrices.replace("{sensor}", sensor);
  }

  // The price lines follow the bars' own area (v0.50.0): below the outcome
  // row and above the device rows.
  _gridInset(top, lanes) {
    return `top:${8 + (top ? NP_TOP_PX : 0)}px;bottom:${18 + lanes * NP_LANE_PX}px`;
  }

  // The thin strip above a past bar (under it v0.30.0-v0.49.0): what the
  // battery really did, with a red edge when that did not follow the plan.
  // v0.71.0: an hour whose quarters did different things (a short charge
  // in a discharging hour) shows its four quarters side by side.
  _outcomeStrip(t, c) {
    const qs = Array.isArray(c.actualQ) ? c.actualQ : null;
    const split = qs && qs.length === 4 && qs.some((a) => a && a !== c.actual);
    const cls = ["np-outcome", split ? "split" : c.actual ? `a-${c.actual}` : "", c.followed === false ? "miss" : ""]
      .filter(Boolean).join(" ");
    const title = c.followed === false ? ` title="${t.missed}"` : c.followed === true ? ` title="${t.followed}"` : "";
    const inner = split ? qs.map((a) => `<b class="${a ? `a-${a}` : ""}"></b>`).join("") : "";
    return `<i class="${cls}"${title}>${inner}</i>`;
  }

  // "Also charged 1.1 kWh 17:30–17:45" (v0.71.0) for an hour column.
  _alsoText(t, col) {
    const also = col.also;
    if (col.quarter || !also || !t.alsoMoved[also.action] || !Array.isArray(also.quarters) || !also.quarters.length) return "";
    const hour = new Date(col.start);
    const from = new Date(hour.getTime() + Math.min(...also.quarters) * 900000);
    const to = new Date(hour.getTime() + (Math.max(...also.quarters) + 1) * 900000);
    return t.alsoMoved[also.action]
      .replace("{kwh}", this._num(Number(also.kwh), 1))
      .replace("{when}", `${this._clock(from)}–${this._clock(to)}`);
  }

  // Legend for hours whose price is not published yet (v0.32.0).
  _unknownLegend(t, cols) {
    return cols.some((c) => !this._hasPrice(c.price))
      ? `<span><i class="dot unknown"></i>${t.priceUnknown}</span>` : "";
  }

  _stripLegend(t) {
    return `<span><i class="dot strip"></i>${t.stripLegend}</span>`
      + `<span><i class="dot miss"></i>${t.missLegend}</span>`;
  }

  // The live chart as whole calendar days (v0.54.0): today from 00 to 24,
  // its past hours dimmed with what really happened, and tomorrow on its
  // own page once its prices are out. The plan still runs over every known
  // hour; only the view is cut. A past hour the plan did not keep takes its
  // price from the price sensor's ``earlier``; an hour without a price is
  // the hatched "not known yet" bar.
  _dayFrame(price, all, tomorrow) {
    const start = new Date();
    start.setHours(0, 0, 0, 0);
    if (tomorrow) start.setDate(start.getDate() + 1);
    const end = new Date(start);
    end.setDate(end.getDate() + 1);
    const byMs = new Map(all.map((c) => [new Date(c.start).getTime(), c]));
    const earlier = new Map((price && Array.isArray(price.attributes.earlier) ? price.attributes.earlier : [])
      .map((h) => [new Date(h.start).getTime(), h]));
    const nowHour = new Date();
    nowHour.setMinutes(0, 0, 0);
    const cols = [];
    // Hour by hour in real time, so a DST day gets its 23 or 25 hours.
    for (let ms = start.getTime(); ms < end.getTime(); ms += 3600000) {
      const known = byMs.get(ms);
      if (known) { cols.push(known); continue; }
      const e = earlier.get(ms);
      const iso = new Date(ms).toISOString();
      cols.push(e
        ? { start: e.start, price: e.price, sell: e.sell, past: true }
        : { start: iso, price: null, past: ms < nowHour.getTime() });
    }
    return cols;
  }

  // Whether the live columns reach into tomorrow with a price (v0.54.0).
  _hasTomorrow(all) {
    const start = new Date();
    start.setHours(0, 0, 0, 0);
    start.setDate(start.getDate() + 1);
    const end = new Date(start);
    end.setDate(end.getDate() + 1);
    return all.some((c) => {
      const ms = new Date(c.start).getTime();
      return ms >= start.getTime() && ms < end.getTime() && this._hasPrice(c.price);
    });
  }

  // Quarter-hour prices (v0.65.0): the price sensor's ``quarters``
  // ({start, step, buy, sell}, one value per 15 minutes from start).
  _hasQuarters(price) {
    const q = price && price.attributes && price.attributes.quarters;
    return Boolean(q && Array.isArray(q.buy) && q.buy.some((v) => this._hasPrice(v)));
  }

  // The chart's resolution: the select's (the dashboard price card keeps
  // its own, v0.65.1).
  _resolution() {
    // The Simple view shows hours (v0.66.0).
    if (this._simple()) return "hour";
    const st = this._hass && this._hass.states[RESOLUTION];
    return st ? st.state : "hour";
  }

  _quarterMode(price) {
    return this._resolution() === "quarter" && this._hasQuarters(price);
  }

  _quarterStart(d) {
    const q = new Date(d);
    q.setMinutes(q.getMinutes() - (q.getMinutes() % 15), 0, 0);
    return q.getTime();
  }

  _clock(d) {
    return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }

  // The day's quarters (v0.65.0), each with its hour's column (``hour``)
  // for the plan, the outcome and the device rows. A quarter of an hour
  // planned on quarter prices rests where the plan moves nothing in it.
  _quarterFrame(price, hourCols) {
    const q = price.attributes.quarters;
    const qStart = new Date(q.start).getTime();
    const byHour = new Map(hourCols.map((c) => [new Date(c.start).getTime(), c]));
    if (!hourCols.length) return [];
    const start = new Date(hourCols[0].start).getTime();
    const last = hourCols[hourCols.length - 1];
    const end = new Date(last.start).getTime() + 3600000;
    const nowQ = this._quarterStart(new Date());
    // The cheapest third of the known quarters from now on is "low", like
    // the hours' level (price.price_level, v0.66.0); past quarters have none.
    const ahead = q.buy.filter((v, i) => qStart + i * 900000 >= nowQ && this._hasPrice(v))
      .map(Number).sort((x, y) => x - y);
    const third = Math.floor(ahead.length / 3);
    const lowMax = ahead.length >= 3 && third > 0 ? ahead[third - 1] : null;
    const cols = [];
    for (let ms = start; ms < end; ms += 900000) {
      const at = new Date(ms);
      const hourMs = new Date(ms).setMinutes(0, 0, 0);
      const hour = byHour.get(hourMs) || { start: new Date(hourMs).toISOString() };
      const i = Math.round((ms - qStart) / 900000);
      const buy = i >= 0 && i < q.buy.length ? q.buy[i] : null;
      const sell = Array.isArray(q.sell) && i >= 0 && i < q.sell.length ? q.sell[i] : null;
      let action = hour.action;
      if (!hour.past && Array.isArray(hour.qKwh) && action && action !== "idle") {
        const k = Math.floor(at.getMinutes() / 15);
        if (!(Math.abs(Number(hour.qKwh[k]) || 0) > 0.0125)) action = "idle";
      }
      const level = lowMax !== null && ms >= nowQ && this._hasPrice(buy) && Number(buy) <= lowMax ? "low" : undefined;
      // What the battery did in this very quarter (v0.71.0), else the hour's.
      const k = Math.floor(at.getMinutes() / 15);
      const actual = Array.isArray(hour.actualQ) && hour.actualQ[k] ? hour.actualQ[k] : hour.actual;
      cols.push({
        start: at.toISOString(), price: buy, sell, quarter: true, hour, level,
        past: ms < nowQ, action, actual,
        // The hour's verdict, only on the quarters that did what the hour did.
        followed: actual === hour.actual ? hour.followed : undefined, lasted: hour.lasted,
        suggested: hour.suggested,
      });
    }
    return cols;
  }

  // The stepped price line of the quarter view (v0.65.0): flat over each
  // quarter, a soft fill under it; gaps where a price is not known.
  // v0.66.0: the fill is neutral, like the hour bars; ``kindOf(col)`` colours
  // a quarter's fill: the plan's action, else purple on the cheapest ones.
  _quarterLine(cols, scale, nowIdx, kindOf = () => "") {
    const y = (v) => (100 - scale.pct(Number(v))).toFixed(2);
    // Filled to the zero line (v0.88.0), above or below it.
    const zy = 100 - scale.zero;
    const runs = [];
    let run = [];
    cols.forEach((c, i) => {
      if (!this._hasPrice(c.price)) { if (run.length) runs.push(run); run = []; return; }
      run.push([i, y(c.price)]);
    });
    if (run.length) runs.push(run);
    const marks = cols.map((c, i) => {
      const kind = this._hasPrice(c.price) ? kindOf(c) : "";
      const yv = Number(y(c.price));
      return kind ? `<rect class="q-${kind}" x="${i}" y="${Math.min(yv, zy).toFixed(2)}" width="1.02" height="${Math.abs(zy - yv).toFixed(2)}"/>` : "";
    }).join("");
    const lines = runs.map((r) => r.map(([i, v], k) => `${k ? "L" : "M"}${i},${v} L${i + 1},${v}`).join(" "));
    const fills = runs.map((r, k) => {
      const first = r[0][0];
      const lastX = r[r.length - 1][0] + 1;
      return `<path class="fill" d="${lines[k]} L${lastX},${zy.toFixed(2)} L${first},${zy.toFixed(2)} Z"/>`;
    }).join("");
    const strokes = lines.map((d) => `<path class="line" d="${d}" vector-effect="non-scaling-stroke"/>`).join("");
    // The past dimmed like the past bars, the quarter now marked.
    const now = nowIdx >= 0
      ? `<rect class="past" x="0" y="0" width="${nowIdx}" height="100"/>`
        + `<line class="now" x1="${nowIdx}" x2="${nowIdx}" y1="0" y2="100" vector-effect="non-scaling-stroke"/>` : "";
    return `
      <svg class="np-qline" viewBox="0 0 ${cols.length} 100" preserveAspectRatio="none" aria-hidden="true">
        ${fills}${marks}${strokes}${now}
      </svg>`;
  }

  // 60 min / 15 min above the chart (v0.65.0); greyed without quarters.
  _resolutionToggle(t, price) {
    const st = this._hass && this._hass.states[RESOLUTION];
    if (!st) return "";
    if (!this._hasQuarters(price)) {
      return `<div class="segmented res off" title="${t.noQuarters}">
        <button class="on" disabled>${t.resolution.hour}</button><button disabled>${t.resolution.quarter}</button></div>`;
    }
    return this._segmented(RESOLUTION, t.resolution).replace('class="segmented"', 'class="segmented res"');
  }

  _priceCard(t, price, plan) {
    // The Simple view (v0.66.0): no details, no 15 min, no past days; cheap
    // or expensive now in words.
    const simple = this._simple();
    const detailed = this._details && !simple;
    const live = this._columns(price, plan);
    const planned = live.planned;
    this._tomorrowOk = this._hasTomorrow(live.cols);
    if (!this._tomorrowOk) this._priceTomorrow = false;
    const hourCols = live.cols.length ? this._dayFrame(price, live.cols, this._priceTomorrow) : [];
    const quarters = this._quarterMode(price);
    const cols = quarters ? this._quarterFrame(price, hourCols) : hourCols;
    const unit = (plan && plan.attributes.unit) || (price && price.attributes.unit_of_measurement) || "";
    // Today and Tomorrow on one scale (v0.88.0).
    const otherHours = this._tomorrowOk && live.cols.length ? this._dayFrame(price, live.cols, !this._priceTomorrow) : [];
    const other = quarters && otherHours.length ? this._quarterFrame(price, otherHours) : otherHours;
    const scale = this._priceScale(cols, cols.concat(other));
    const { known, min, max } = scale;
    if (!known.length) {
      return `<div class="card"><h2>${t.price}</h2>${simple ? "" : this._dayNav(t, true)}<div class="muted">${this._noPricesText(t, price)}</div></div>`;
    }

    const nowHour = new Date();
    nowHour.setMinutes(0, 0, 0);
    const nowMs = quarters ? this._quarterStart(new Date()) : nowHour.getTime();
    const nowIdx = cols.findIndex((c) => new Date(c.start).getTime() === nowMs);
    const selIdx = this._selected(cols, unit, nowIdx >= 0 ? nowIdx : 0);

    const step = quarters ? 12 : cols.length > 24 ? 4 : 3;
    // Followed above the bars, controlled below (v0.50.0): the outcome
    // strip (Details) has a row on top, each device a row underneath.
    const lanes = this._chartLanes(t, hourCols);
    const top = detailed && planned;
    const bars = quarters ? this._priceBars(t, cols, unit, selIdx, scale, (c, idx) => idx % step === 0, (c, idx) => {
      // The quarter view (v0.65.0): the line is drawn over the columns; each
      // column keeps its tap target, the plan's strip and the device rows.
      const cls = ["np-qstrip", planned && c.action ? `a-${c.action}` : "", c.past ? "past" : ""]
        .filter(Boolean).join(" ");
      return `${top ? `<span class="np-top">${c.past ? this._outcomeStrip(t, { actual: c.actual, followed: c.followed }) : ""}</span>` : ""}
          <div class="np-barbox"></div>
          ${planned ? `<i class="${cls}"></i>` : ""}
          ${this._laneMarks(lanes, c.hour)}`;
    }) : this._priceBars(t, cols, unit, selIdx, scale, (c, idx) => idx % step === 0, (c, idx, h, has, style) => {
      const isNow = idx === nowIdx;
      // Every bar shows what the plan wanted; for a past hour the strip under
      // it shows what the battery really did, red-edged when that did not
      // follow the plan (v0.30.0; v0.20.0-v0.29.0 coloured past bars by the
      // outcome too, so the plan could not be seen).
      const shown = c.past ? c.action || c.actual : c.action;
      const both = planned && c.action === shown ? this._bothBar(shown, c) : null;
      if (both) style = `${style};${both.style}`;
      const cls = [
        "np-bar",
        planned && shown ? `a-${shown}` : "",
        both ? both.cls : "",
        !planned && c.level === "low" ? "cheap" : "",
        has ? "" : "unknown",
        c.past ? "past" : "",
        isNow ? "now" : "",
      ].filter(Boolean).join(" ");
      return `${top ? `<span class="np-top">${c.past ? this._outcomeStrip(t, c) : ""}</span>` : ""}
          <div class="np-barbox"><div class="${cls}" style="${style}"></div></div>
          ${this._laneMarks(lanes, c)}`;
    });

    // Planned battery level as a line over the bars (details). Each hour's
    // level is its END level (v0.19.1): it is drawn at the hour's right edge,
    // from the level at its start (the hour before, else ``soc_start``) at
    // its left edge. Before, the end level sat at the bar's centre, so the
    // line seemed to fall about half an hour too early.
    let socLine = "";
    if (detailed && planned) {
      const y = (v) => (100 - Math.max(0, Math.min(100, Number(v)))).toFixed(1);
      const points = [];
      // Hour by hour also in the quarter view: same width, same day.
      hourCols.forEach((c, i) => {
        if (!this._hasPrice(c.soc)) return;
        const before = i > 0 && this._hasPrice(hourCols[i - 1].soc) ? hourCols[i - 1].soc : c.socStart;
        if (!points.length && this._hasPrice(before)) points.push(`${i},${y(before)}`);
        // A past hour's level at the end of each quarter (v0.71.0), so a
        // short charge inside the hour shows.
        if (c.past && Array.isArray(c.socQ)) {
          c.socQ.slice(0, 3).forEach((v, k) => {
            if (this._hasPrice(v)) points.push(`${(i + (k + 1) / 4).toFixed(2)},${y(v)}`);
          });
        }
        points.push(`${i + 1},${y(c.soc)}`);
      });
      if (points.length > 1) {
        socLine = `
          <svg class="np-soc" viewBox="0 0 ${hourCols.length} 100" preserveAspectRatio="none" aria-hidden="true">
            <polyline points="${points.join(" ")}" vector-effect="non-scaling-stroke"/>
          </svg>`;
      }
    }

    const a = plan ? plan.attributes : {};
    const legend = planned
      ? (live.suggested ? `<span class="suggest-key" title="${t.suggestionNote}"><b>${t.suggestion}:</b></span>` : "")
        + this._actionKeys(cols).map((k) =>
        `<span><i class="dot a-${k}"></i>${t.action[k]}</span>`).join("")
        + this._laneLegend(t, lanes)
        + (detailed ? `<span><i class="dot soc"></i>${t.socLine}</span>` : "")
        + (detailed && price && (price.attributes.temps || []).length ? `<span><i class="dot temp"></i>${t.weather.line}</span>` : "")
        + (detailed ? (quarters ? `<span><i class="dot qstrip"></i>${t.quarterStrip}</span>` : this._stripLegend(t)) : "")
        + this._unknownLegend(t, cols)
      : `<span><i class="dot cheap"></i>${t.cheap}</span>`
        + this._laneLegend(t, lanes)
        + this._unknownLegend(t, cols);

    let summary = "";
    if (plan) {
      const action = plan.state && t.action[plan.state] && this._actionName(t, plan.state, this._hourNow(a));
      const reason = a.reason && t.reason[a.reason];
      summary = `
        <div class="plan-now">
          <span class="plan-label">${t.batteryNow}</span>
          ${action ? `<b class="act a-${plan.state}">${action}</b>` : ""}
          ${reason && !simple ? `<span class="muted">${action ? "· " : ""}${reason}</span>` : ""}
          ${a.suggestion && t.action[a.suggestion_action] ? `<span class="muted" title="${t.suggestionNote}">· ${t.suggestion}: <b class="act a-${a.suggestion_action}">${this._actionName(t, a.suggestion_action, this._hourNow(a))}</b></span>` : ""}
          ${simple ? "" : a.mode === "shadow"
            ? `<span class="shadow" title="${t.shadowNote}">${t.shadow}</span>`
            : `<span class="shadow">${t.readBadge}</span>`}
        </div>`;
    }

    let current = price && !["unknown", "unavailable"].includes(price.state)
      ? this._num(Number(price.state), 2) : "–";
    // The quarter's own price in the quarter view (v0.65.0).
    if (quarters && this._hasPrice(price.attributes.quarter_price)) {
      current = this._num(Number(price.attributes.quarter_price), 2);
    }
    const stat = (label, value) => `<div><span>${label}</span><b>${value}</b></div>`;
    const details = detailed ? `
      <div class="stats">
        ${stat(t.min, this._priceText(min, ""))}
        ${stat(t.avg, this._priceText(known.reduce((x, y) => x + y, 0) / known.length, ""))}
        ${stat(t.max, this._priceText(max, ""))}
        ${plan && this._hasPrice(a.saving) ? stat(t.saving, this._priceText(a.saving, unit.split("/")[0])) : ""}
        ${plan && this._hasPrice(a.load_kw) ? stat(t.load, `${this._num(Number(a.load_kw), 1)} kW`) : ""}
        ${plan && this._hasPrice(a.solar_kwh) ? stat(t.solarForecast, `${this._num(Number(a.solar_kwh), 1)} kWh`) : ""}
      </div>
      ${plan ? `<p class="muted small xp">${t.shadowNote}</p>` : `<p class="muted small">${t.planHint}</p>`}` : "";

    return `
      <div class="card">
        <div class="price-head">
          <h2>${t.price}</h2>
          <div class="price-now"><b class="${this._priceTone(price, !!quarters && this._hasPrice(price.attributes.quarter_price))}">${current}</b> ${unit}</div>
        </div>
        ${simple
          ? `${this._tomorrowOk ? `<div class="price-tools">${this._simpleDayNav(t)}</div>` : ""}`
          : `<div class="price-tools">${this._dayNav(t, true)}${this._resolutionToggle(t, price)}</div>`}
        ${summary}
        ${this._priceChart(t, cols, unit, selIdx, scale, {
          cls: (detailed ? " detailed" : "") + (quarters ? " quarters" : ""),
          grid: this._gridInset(top, lanes.length),
          extra: (quarters ? this._quarterLine(cols, scale, nowIdx, (c) => {
            if (!planned) return c.level === "low" ? "cheap" : "";
            const shown = c.past ? c.action || c.actual : c.action;
            return ["charge", "solar", "discharge", "sell"].includes(shown) ? shown : "";
          }) : "") + socLine + (detailed ? this._tempLine(t, price, hourCols) : ""), bars, legend,
        })}
        ${details}
        ${simple ? "" : `<button class="link" data-details>${detailed ? t.hideDetails : t.details}</button>`}
      </div>`;
  }

  /* ---------- history per day (v0.24.0) ---------- */

  _isoDay(d) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }

  _dateOf(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d);
  }

  // Step a day back (-1) or forward (+1); 0 = back to today. Today is live,
  // and the furthest back is the day log's 365 days.
  _shiftDay(step) {
    let next = null;
    if (step) {
      const base = this._day ? this._dateOf(this._day) : new Date();
      base.setDate(base.getDate() + step);
      const oldest = new Date();
      oldest.setDate(oldest.getDate() - DAYS_BACK);
      if (base < this._dateOf(this._isoDay(oldest))) return;
      next = this._isoDay(base) >= this._isoDay(new Date()) ? null : this._isoDay(base);
    }
    this._day = next;
    this._priceTomorrow = false;
    this._sel = null;
    this._key = "";
    this._render();
    if (next) this._loadDay(next);
  }

  // The live price chart between today and tomorrow (v0.54.0).
  _showTomorrow(on) {
    this._priceTomorrow = Boolean(on && this._tomorrowOk);
    this._sel = null;
    this._key = "";
    this._render();
  }

  async _loadDay(day) {
    const known = this._days[day];
    // A finished day does not change; yesterday may still get its last
    // hours from the statistics, so it is asked again after 10 minutes.
    if (known && (known.loading || (known.data && Date.now() - known.at < DAY_REFRESH_MS))) return;
    this._days[day] = { ...(known || {}), loading: true };
    let entry;
    try {
      const data = await this._hass.callWS({ type: "powerpilot/day", date: day });
      entry = { data, at: Date.now() };
    } catch (err) {
      entry = { error: true, at: Date.now() };
    }
    this._days[day] = entry;
    if (this._day === day) {
      this._key = "";
      this._render();
    }
  }

  _dayLabel(t) {
    if (!this._day) return t.day.today;
    const d = this._dateOf(this._day);
    const y = new Date();
    y.setDate(y.getDate() - 1);
    if (this._day === this._isoDay(y)) return t.day.yesterday;
    const lang = (this._hass && this._hass.language) || "en";
    const opts = { weekday: "short", day: "numeric", month: "short" };
    if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
    return d.toLocaleDateString(lang, opts);
  }

  // ``price`` (v0.54.0): the live price chart's nav, which also steps
  // from today to tomorrow when tomorrow's prices are out. The other cards
  // stay on today.
  // Today / tomorrow only (the Simple view, v0.66.0).
  _simpleDayNav(t) {
    const tomorrow = this._priceTomorrow;
    return `
      <div class="segmented res">
        <button data-tomorrow="0" class="${tomorrow ? "" : "on"}">${t.day.today}</button>
        <button data-tomorrow="1" class="${tomorrow ? "on" : ""}">${t.day.tomorrow}</button>
      </div>`;
  }

  _dayNav(t, price = false) {
    const oldest = new Date();
    oldest.setDate(oldest.getDate() - DAYS_BACK);
    const atOldest = this._day && this._day <= this._isoDay(oldest);
    if (price && !this._day && this._priceTomorrow) {
      return `
      <div class="day-nav">
        <button class="day-step" data-tomorrow="0" aria-label="${t.day.prev}" title="${t.day.prev}">‹</button>
        <button class="day-label" data-tomorrow="0" title="${t.day.backToday}">${t.day.tomorrow}</button>
        <button class="day-step" aria-label="${t.day.next}" title="${t.day.next}" disabled>›</button>
      </div>`;
    }
    if (price && !this._day && this._tomorrowOk) {
      return `
      <div class="day-nav">
        <button class="day-step" data-day-step="-1" aria-label="${t.day.prev}" title="${t.day.prev}">‹</button>
        <span class="day-label">${t.day.today}</span>
        <button class="day-step" data-tomorrow="1" aria-label="${t.day.next}" title="${t.day.next}">›</button>
      </div>`;
    }
    return `
      <div class="day-nav">
        <button class="day-step" data-day-step="-1" aria-label="${t.day.prev}" title="${t.day.prev}"${atOldest ? " disabled" : ""}>‹</button>
        ${this._day
          ? `<button class="day-label" data-day-today title="${t.day.backToday}">${this._esc(this._dayLabel(t))}</button>`
          : `<span class="day-label">${t.day.today}</span>`}
        <button class="day-step" data-day-step="1" aria-label="${t.day.next}" title="${t.day.next}"${this._day ? "" : " disabled"}>›</button>
      </div>`;
  }

  // The chosen day's answer, or a line saying it is loading / empty / failed.
  _dayState(t) {
    const entry = this._days[this._day];
    if (!entry || (entry.loading && !entry.data)) return { msg: t.day.loading };
    if (entry.error) return { msg: t.day.failed };
    return { data: entry.data };
  }

  _dayNote(t, source) {
    if (source === "log") return t.day.noteLog;
    if (source === "stats") return t.day.noteStats;
    if (source === "mixed") return t.day.noteMixed;
    return "";
  }

  _priceDayCard(t) {
    const { msg, data } = this._dayState(t);
    const head = `<div class="price-head"><h2>${t.price}</h2></div>${this._dayNav(t)}`;
    if (msg) return `<div class="card">${head}<p class="muted">${msg}</p></div>`;
    const unit = data.unit || "";
    const cols = (data.hours || []).map((h) => ({
      start: h.start, price: h.price, level: h.level, past: true, day: true,
      action: h.planned, actual: h.actual, followed: h.followed, lasted: h.lasted_longer, soc: h.soc,
      actualQ: Array.isArray(h.actual_q) ? h.actual_q : null, also: h.also || null,
      imp: h.import_kwh, exp: h.export_kwh, sell: h.sell,
      batHouse: h.plan_house_kwh, batSold: h.plan_sold_kwh,
    }));
    const scale = this._priceScale(cols);
    if (!scale.known.length) return `<div class="card">${head}<p class="muted">${t.day.empty}</p></div>`;
    const tot = data.totals || {};
    const selIdx = this._selected(cols, unit, Math.max(0, cols.findIndex((c) => this._hasPrice(c.price))));
    const planned = cols.some((c) => c.action || c.actual);
    const bars = this._priceBars(t, cols, unit, selIdx, scale, (c, idx) => idx % 3 === 0, (c, idx, h, has, style) => {
      const shown = c.action || c.actual;
      const both = planned && c.action === shown ? this._bothBar(shown, c) : null;
      if (both) style = `${style};${both.style}`;
      const cls = [
        "np-bar",
        planned && shown ? `a-${shown}` : "",
        both ? both.cls : "",
        !planned && c.level === "low" ? "cheap" : "",
        has ? "" : "unknown",
      ].filter(Boolean).join(" ");
      return `${planned ? `<span class="np-top">${this._outcomeStrip(t, c)}</span>` : ""}
          <div class="np-barbox"><div class="${cls}" style="${style}"></div></div>`;
    });
    const legend = planned
      ? this._actionKeys(cols).map((k) =>
        `<span><i class="dot a-${k}"></i>${t.action[k]}</span>`).join("")
        + this._stripLegend(t) + this._unknownLegend(t, cols)
      : `<span><i class="dot cheap"></i>${t.cheap}</span>` + this._unknownLegend(t, cols);
    const stat = (label, value) => `<div><span>${label}</span><b>${value}</b></div>`;
    const kwh = (v) => `${this._num(Number(v), 1)} kWh`;
    return `
      <div class="card">
        <div class="price-head">
          <h2>${t.price}</h2>
          <div class="price-now"><b>${this._priceText(tot.price_avg, "")}</b> ${unit}</div>
        </div>
        ${this._dayNav(t)}
        ${this._priceChart(t, cols, unit, selIdx, scale, {
          cls: " detailed", grid: this._gridInset(planned, 0), bars, legend,
        })}
        <div class="stats">
          ${stat(t.min, this._priceText(tot.price_min, ""))}
          ${stat(t.avg, this._priceText(tot.price_avg, ""))}
          ${stat(t.max, this._priceText(tot.price_max, ""))}
          ${this._hasPrice(tot.house_kwh) ? stat(t.day.house, kwh(tot.house_kwh)) : ""}
          ${Number(tot.solar_kwh) > 0 ? stat(t.day.solar, kwh(tot.solar_kwh)) : ""}
        </div>
        <p class="muted small xp">${this._dayNote(t, data.source)}</p>
      </div>`;
  }

  // The Overview's cost tiles (v0.73.0) for today or the picked day: the
  // net cost (bought less sold, both under it), the average price paid
  // for bought power and, with a home battery, what it saved.
  _costTiles(t, house) {
    const c = t.cost;
    const a = house.attributes;
    let bought;
    let sold;
    let kwh;
    let saved = null;
    let unit;
    if (this._day) {
      const { msg, data } = this._dayState(t);
      if (msg || !data) return "";
      const tot = data.totals || {};
      ({ import_cost: bought, export_value: sold, import_kwh: kwh, saving_actual: saved } = tot);
      unit = data.unit || "";
    } else {
      const today = a.grid_today || {};
      ({ import_cost: bought, export_value: sold, import_kwh: kwh } = today);
      const price = this._hass.states[PRICE];
      unit = (price && price.attributes.unit_of_measurement) || "";
      const plan = this._hass.states[PLAN];
      const days = plan && Array.isArray(plan.attributes.days) ? plan.attributes.days : [];
      const entry = days.find((d) => d && d.date === this._isoDay(new Date()));
      saved = entry ? entry.actual : null;
    }
    if (!this._hasPrice(bought) && !this._hasPrice(sold)) return "";
    const raw = unit.split("/")[0] || "";
    const money = raw === "SEK" && t === TEXT.sv ? "kr" : raw;
    const kr = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 2)}${money ? ` ${this._esc(money)}` : ""}` : "–");
    const num = (v) => (this._hasPrice(v) ? this._num(Number(v), 2) : "–");
    const net = this._hasPrice(bought) ? Number(bought) - (Number(sold) || 0) : null;
    const paid = this._hasPrice(bought) && Number(kwh) > 0 ? Number(bought) / Number(kwh) : null;
    const tiles = [
      [c.cost, kr(net), c.costSub.replace("{bought}", num(bought)).replace("{sold}", kr(sold))],
      [c.paid, paid === null ? "–" : `${this._num(paid, 2)}`, this._esc(unit)],
    ];
    if (a.has_battery) tiles.push([c.saved, kr(saved), ""]);
    return `
      <div class="tiles cost-tiles" style="grid-template-columns:repeat(${tiles.length}, minmax(0, 1fr))">
        ${tiles.map(([label, value, sub]) => `<div class="tile"><span>${label}</span><b>${value}</b>${sub ? `<small>${sub}</small>` : ""}</div>`).join("")}
      </div>`;
  }

  // Energy statistics (v0.46.0): a Sankey of where the day's energy came
  // from (solar, battery, grid) and where it went (battery, house, grid),
  // like the inverter apps. The split is estimated per 5 minutes
  // (energy_flow.py). Today from the house sensor, a past day from the day
  // view. Only boxes with energy are drawn, so a house without solar or a
  // battery gets only what it has.
  // ``nav`` (v0.53.0, the dashboard card): the day arrows also on today.
  // ``money`` (v0.73.0, the Overview): the day's cost tiles on top (was
  // the card "Bought and sold"), one day picker for both.
  _flowCard(t, nav = false, money = false) {
    const house = this._hass.states[HOUSE];
    if (!house || !house.attributes.has_grid) return "";
    const f = t.flow;
    let info = null;
    let msg = "";
    if (this._day) {
      const state = this._dayState(t);
      if (state.msg) msg = state.msg;
      else info = state.data.flows;
    } else {
      info = house.attributes.flows_today;
    }
    if (!msg && (!info || !info.flows)) msg = f.noData;
    const dataText = info && info.data
      ? { "5min": f.data5min, hour: f.dataHour, mixed: f.dataMixed }[info.data] || "" : "";
    const head = `
      <div class="flow-head"><h2>${f.title}</h2>
        ${dataText ? `<span class="flow-sub">${f.estimated} · ${dataText}</span>` : ""}</div>
      ${this._day || nav ? this._dayNav(t) : ""}
      ${money ? this._costTiles(t, house) : ""}`;
    if (msg) return `<div class="card flow-card">${head}<p class="muted">${msg}</p></div>`;
    const fl = info.flows;
    const v = (k) => Math.max(0, Number(fl[k]) || 0);
    const EPS = 0.005;
    const links = [
      ["solar", "battery", v("solar_battery")], ["solar", "load", v("solar_load")],
      ["solar", "grid", v("solar_grid")], ["battery", "load", v("battery_load")],
      ["battery", "grid", v("battery_grid")], ["grid", "battery", v("grid_battery")],
      ["grid", "load", v("grid_load")],
    ].filter((l) => l[2] >= EPS);
    const order = ["solar", "battery", "grid"];
    const tOrder = ["battery", "load", "grid"];
    const sum = (arr) => arr.reduce((a, b) => a + b, 0);
    const srcVal = (n) => sum(links.filter((l) => l[0] === n).map((l) => l[2]));
    const dstVal = (n) => sum(links.filter((l) => l[1] === n).map((l) => l[2]));
    // Every box the house has is always shown, with 0.00 kWh when nothing
    // went through it (v0.52.0, like the inverter apps): Solar only with
    // solar, Battery only with a home battery; Grid and Load always.
    const ha = house.attributes;
    const has = (n) => (n === "solar" ? !!ha.has_solar : n === "battery" ? !!ha.has_battery : true);
    const left = order.filter(has).map((n) => ({ id: `s:${n}`, key: n, side: "s", value: srcVal(n) }));
    const right = tOrder.filter(has).map((n) => ({ id: `t:${n}`, key: n, side: "t", value: dstVal(n) }));
    if (!links.length) return `<div class="card flow-card">${head}<p class="muted">${f.noData}</p></div>`;
    const H = 340;
    const GAP = 10;
    const MIN = 54;
    // Heights in proportion to the energy, but never below what the label
    // needs; returns the px per kWh the proportional boxes got.
    const place = (nodes) => {
      const avail = H - GAP * (nodes.length - 1);
      const small = new Set();
      let k = 0;
      for (let round = 0; round <= nodes.length; round += 1) {
        const rest = sum(nodes.filter((n) => !small.has(n.id)).map((n) => n.value));
        k = rest > 0 ? (avail - MIN * small.size) / rest : 0;
        let changed = false;
        nodes.forEach((n) => {
          if (!small.has(n.id) && n.value * k < MIN) { small.add(n.id); changed = true; }
        });
        if (!changed) break;
      }
      let y = 0;
      nodes.forEach((n) => {
        n.h = small.has(n.id) ? MIN : n.value * k;
        n.y = y;
        y += n.h + GAP;
      });
    };
    place(left);
    place(right);
    const totalL = sum(left.map((n) => n.value));
    const totalR = sum(right.map((n) => n.value));
    const byId = Object.fromEntries([...left, ...right].map((n) => [n.id, n]));
    // Bands stack from each box's top: a source's in the order of the
    // targets, a target's in the order of the sources. Each end takes its
    // share of its own box's height, so the bands fill every box from top
    // to bottom (v0.52.0: a box raised to its smallest height left a gap).
    const outY = {};
    const inY = {};
    left.forEach((n) => { outY[n.key] = n.y; });
    right.forEach((n) => { inY[n.key] = n.y; });
    const bands = [];
    order.forEach((src) => tOrder.forEach((dst) => {
      const l = links.find((x) => x[0] === src && x[1] === dst);
      const a = byId[`s:${src}`];
      const z = byId[`t:${dst}`];
      if (!l || !a || !z) return;
      const w0 = a.value > 0 ? a.h * (l[2] / a.value) : 0;
      const w1 = z.value > 0 ? z.h * (l[2] / z.value) : 0;
      bands.push({ src, dst, kwh: l[2], w0, w1, y0: outY[src], y1: 0 });
      outY[src] += w0;
    }));
    tOrder.forEach((dst) => order.forEach((src) => {
      const b = bands.find((x) => x.src === src && x.dst === dst);
      if (!b) return;
      b.y1 = inY[dst];
      inY[dst] += b.w1;
    }));
    const sel = this._flowSel && byId[this._flowSel] ? byId[this._flowSel] : null;
    const touches = (b) => sel && (sel.side === "s" ? b.src === sel.key : b.dst === sel.key);
    const name = (key) => f[key];
    const kwhText = (x) => this._num(x, 2);
    const colour = { solar: "var(--pp-flow-solar)", battery: "var(--pp-flow-battery)", grid: "var(--pp-flow-grid)", load: "var(--pp-flow-load)" };
    const W = 1000;
    const paths = bands.map((b, i) => {
      const mid = W / 2;
      const d = `M0,${b.y0} C${mid},${b.y0} ${mid},${b.y1} ${W},${b.y1} L${W},${b.y1 + b.w1} C${mid},${b.y1 + b.w1} ${mid},${b.y0 + b.w0} 0,${b.y0 + b.w0} Z`;
      const cls = sel ? (touches(b) ? " on" : " off") : "";
      return `<linearGradient id="pp-fg${i}" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="${W}" y2="0">
          <stop offset="0" style="stop-color:${colour[b.src]}"/><stop offset="1" style="stop-color:${colour[b.dst]}"/></linearGradient>
        <path class="flow-link${cls}" d="${d}" fill="url(#pp-fg${i})"/>`;
    }).join("");
    // With a box picked: each of its bands says its share of the box.
    // Thin bands sit close: the labels are pushed apart to stay readable.
    let lastY = -Infinity;
    const shares = sel ? bands.filter(touches)
      .map((b) => ({ b, y: (sel.side === "s" ? b.y0 : b.y1) + Math.min((sel.side === "s" ? b.w0 : b.w1) / 2, 9) }))
      .sort((a, b) => a.y - b.y)
      .map(({ b, y }) => {
        const top = Math.max(y, lastY + 14);
        lastY = top;
        const pct = sel.value > 0 ? (b.kwh / sel.value) * 100 : 0;
        return `<span class="flow-share ${sel.side === "s" ? "from" : "to"}" style="top:${top.toFixed(1)}px">${this._num(pct, 2)}%</span>`;
      }).join("") : "";
    const nodeHtml = (n) => {
      let value = n.value;
      let dim = false;
      if (sel && n.id !== sel.id) {
        const b = bands.find((x) => (sel.side === "s" ? x.src === sel.key && `t:${x.dst}` === n.id : x.dst === sel.key && `s:${x.src}` === n.id));
        if (b) value = b.kwh; else dim = true;
      }
      const total = n.side === "s" ? totalL : totalR;
      const pct = !sel && n.h >= 96 && total > 0
        ? `<span class="flow-pct">${this._num((n.value / total) * 100, 2)}%</span>` : "";
      // A box nothing went through is greyed out (v0.65.1).
      const empty = n.value < EPS;
      const cls = `flow-node ${n.side === "s" ? "src" : "dst"} n-${n.key}${sel && n.id === sel.id ? " picked" : ""}${dim ? " dim" : ""}${empty ? " empty" : ""}`;
      return `<div class="${cls}" data-flow-node="${n.id}" role="button" tabindex="0"
          style="top:${n.y.toFixed(1)}px;height:${n.h.toFixed(1)}px">
          <span class="flow-name">${this._esc(name(n.key))}</span>
          <b>${kwhText(value)}</b><small>kWh</small>${pct}</div>`;
    };
    const summary = sel ? `
      <div class="flow-total"><b>${kwhText(sel.value)}</b> <span>kWh</span>
        <small>${this._esc((sel.side === "s" ? f.from : f.to)[sel.key])}</small></div>` : "";
    return `
      <div class="card flow-card">
        ${head}
        <div class="flow-area${sel ? " has-sel" : ""}" data-flow-area style="height:${H}px">
          <svg class="flow-links" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${paths}</svg>
          ${left.map(nodeHtml).join("")}${right.map(nodeHtml).join("")}${shares}
        </div>
        ${summary}
        <p class="muted small xp">${f.note}</p>
      </div>`;
  }

  /* ---------- settings tab ---------- */

  // System-wide settings only; a device's own settings are on its tab.
  // Only what spans devices (v0.13.0): battery covers EV, the debug log.
  _settingsTab(t) {
    // Battery covers EV only where it means something (v0.74.0): a home
    // battery that PowerPilot plans (not Read, not the inverter's own AI)
    // and an EV charger. Hidden, the switch keeps its value.
    const types = this._devices().map((d) => d.type);
    const mode = this._hass.states[MODE];
    const planned = !!mode && mode.state !== "read" && !this._inverter();
    const covers = this._hass.states[COVERS_EV] && planned
      && types.includes("battery") && types.includes("ev_charger") ? `
      <div class="card">
        <h2>${t.systemTitle}</h2>
        <div class="setting">
          <span class="setting-name">${t.coversEv}</span>
          ${this._switchButton(COVERS_EV, t.coversEv)}
        </div>
        <p class="muted small xp">${t.coversEvNote}</p>
      </div>` : "";
    // Simple (v0.66.0): only the view.
    if (this._simple()) return this._viewCard(t);
    return `${this._viewCard(t)}${this._strategyCard(t)}${this._houseStyleCard(t)}${this._ceilingCard(t)}${covers}${this._notifyCard(t)}${this._debugCard(t)}${this._xferCard(t)}${this._wipeCard(t)}`;
  }

  // Notifications to the mobile app (v0.22.0): one switch per kind; the
  // phones are picked under Configure -> Notifications.
  _notifyCard(t) {
    const n = t.notify;
    const rows = NOTIFY_EVENTS.filter((e) => this._hass.states[`${NOTIFY_PREFIX}${e}`]).map((e) => `
      <div class="setting">
        <span class="setting-name">${this._eco(n.events[e])}</span>
        ${this._switchButton(`${NOTIFY_PREFIX}${e}`, n.events[e])}
      </div>`).join("");
    return `
      <div class="card">
        <h2>${n.title}</h2>
        ${rows || `<p class="muted">${n.none}</p>`}
        ${rows ? `<p class="muted small xp">${n.note}</p>` : ""}
      </div>
      ${this._recentNoticesCard(t)}`;
  }

  // The latest notices, to read a missed one again (v0.27.0).
  _recentNoticesCard(t) {
    const n = t.notify;
    this._loadNotices();
    const list = (this._notices && this._notices.notices) || [];
    const lang = (this._hass && this._hass.language) || "en";
    const today = this._isoDay(new Date());
    const when = (iso) => {
      const d = new Date(iso);
      if (isNaN(d)) return "";
      const time = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
      if (this._isoDay(d) === today) return time;
      return `${d.toLocaleDateString(lang, { weekday: "short", day: "numeric", month: "short" })} ${time}`;
    };
    const items = list.map((x) => `
      <div class="notice-row">
        <div class="notice-head">
          <span class="notice-title">${this._esc(x.title)}</span>
          <span class="notice-time">${when(x.time)}</span>
        </div>
        <div class="notice-msg">${this._esc(x.message)}</div>
        ${x.sent ? "" : `<div class="notice-unsent">${x.phone_off ? n.phoneOff : n.unsent}</div>`}
      </div>`).join("");
    return `
      <div class="card">
        <h2>${n.recentTitle}</h2>
        ${items ? `<div class="notice-list" data-keep-scroll="notices">${items}</div>` : `<p class="muted">${n.recentNone}</p>`}
        <p class="muted small xp">${n.recentNote}</p>
      </div>`;
  }

  async _loadNotices() {
    const known = this._notices;
    if (this._noticesLoading || (known && Date.now() - known.at < NOTICES_REFRESH_MS)) return;
    this._noticesLoading = true;
    try {
      const data = await this._hass.callWS({ type: "powerpilot/notices" });
      this._notices = { ...data, at: Date.now() };
    } catch (err) {
      this._notices = { notices: (known && known.notices) || [], at: Date.now() };
    }
    this._noticesLoading = false;
    if (this._tab === "settings") {
      this._key = "";
      this._render();
    }
  }

  // The house picture on the Overview (v0.21.0, PowerPilot's own select).
  _houseStyleCard(t) {
    const st = this._hass.states[HOUSE_STYLE];
    if (!st) return "";
    const options = (st.attributes.options || []).filter((o) => t.houseStyles[o]);
    return `
      <div class="card">
        <h2>${t.houseStyleTitle}</h2>
        <div class="segmented">
          ${options.map((o) => `
            <button data-select-entity="${HOUSE_STYLE}" data-option="${o}" class="${st.state === o ? "on" : ""}">${t.houseStyles[o]}</button>`).join("")}
        </div>
        <p class="muted small xp">${t.houseStyleNote}</p>
      </div>`;
  }

  // The price charts' ceiling (v0.88.0, PowerPilot's own number).
  _ceilingCard(t) {
    if (!this._hass.states[CEILING]) return "";
    return `
      <div class="card">
        <h2>${t.ceilingTitle}</h2>
        ${this._settingRow(t, { id: CEILING, key: "ceiling", digits: 1 })}
        <p class="muted small xp">${t.ceilingNote}</p>
        ${this._settingRow(t, { id: GREEN_LINE, key: "greenLine", digits: 2, offAtZero: true })}
        ${this._hass.states[GREEN_LINE] ? `<p class="muted small xp">${t.greenLineNote}</p>` : ""}
      </div>`;
  }

  // The debug log to a file (v0.12.0, PowerPilot's own switch).
  _debugCard(t) {
    if (!this._hass.states[DEBUG_LOG]) return "";
    return `
      <div class="card">
        <h2>${t.debugTitle}</h2>
        <div class="setting">
          <span class="setting-name">${t.debugLog}</span>
          ${this._switchButton(DEBUG_LOG, t.debugLog)}
        </div>
        <p class="muted small xp">${t.debugNote}</p>
      </div>`;
  }

  /* ---------- delete history (v0.68.0) ---------- */

  // Administrators only: PowerPilot's own history, after a warning and the
  // typed word. The form's state lives in this._wipe so a redraw keeps it;
  // while the form is open, state changes do not draw the page.
  _wipeCard(t) {
    if (!this._admin()) return "";
    const w = t.wipe;
    const st = this._wipe;
    const result = st && st.result
      ? `<p class="wipe-result${st.error ? " err" : ""}">${this._esc(st.result)}</p>` : "";
    if (!st || !st.open) {
      return `
      <div class="card">
        <h2>${w.title}</h2>
        <p class="muted small">${w.intro}</p>
        ${result}
        <div class="wipe-actions"><button class="wipe-btn" data-wipe="open">${w.open}</button></div>
        <p class="muted small xp">${w.note}</p>
      </div>`;
    }
    const off = st.busy ? " disabled" : "";
    const cats = WIPE_CATEGORIES.map((c) => `
        <label class="wipe-cat">
          <input type="checkbox" data-wipe-cat="${c}"${st.cats.has(c) ? " checked" : ""}${off}>
          <span><b>${w.cats[c]}</b><small>${w.catNotes[c]}</small></span>
        </label>`).join("");
    return `
      <div class="card wipe-open">
        <h2>${w.title}</h2>
        <div class="wipe-cats">${cats}</div>
        <label class="wipe-field">
          <span>${w.before}</span>
          <input type="date" data-wipe-before value="${this._esc(st.before)}" max="${this._isoDay(new Date())}"${off}>
        </label>
        <p class="muted small">${w.beforeNote}</p>
        <p class="wipe-warn">${w.warning}</p>
        <label class="wipe-field">
          <span>${w.confirm.replace("{word}", `<b>${w.word}</b>`)}</span>
          <input type="text" data-wipe-word autocomplete="off" autocapitalize="off" spellcheck="false" value="${this._esc(st.typed)}"${off}>
        </label>
        ${result}
        <div class="wipe-actions">
          <button class="wipe-cancel" data-wipe="cancel"${off}>${w.cancel}</button>
          <button class="wipe-btn danger" data-wipe="go"${this._wipeReady(t) ? "" : " disabled"}>${st.busy ? w.busy : w.go}</button>
        </div>
      </div>`;
  }

  _wipeReady(t) {
    const st = this._wipe;
    return Boolean(st && st.open && !st.busy && st.cats.size
      && st.typed.trim().toLowerCase() === t.wipe.word.toLowerCase());
  }

  _wireWipe() {
    const root = this.shadowRoot;
    const t = this._t();
    const sync = () => {
      const go = root.querySelector('[data-wipe="go"]');
      if (go) go.disabled = !this._wipeReady(t);
    };
    root.querySelectorAll("[data-wipe]").forEach((node) => {
      node.addEventListener("click", () => this._wipeAction(node.dataset.wipe));
    });
    root.querySelectorAll("[data-wipe-cat]").forEach((node) => {
      node.addEventListener("change", () => {
        if (node.checked) this._wipe.cats.add(node.dataset.wipeCat);
        else this._wipe.cats.delete(node.dataset.wipeCat);
        sync();
      });
    });
    const before = root.querySelector("[data-wipe-before]");
    if (before) before.addEventListener("input", () => { this._wipe.before = before.value || ""; });
    const word = root.querySelector("[data-wipe-word]");
    if (word) word.addEventListener("input", () => { this._wipe.typed = word.value; sync(); });
  }

  async _wipeAction(action) {
    const t = this._t();
    const redraw = () => { this._key = ""; this._render(); };
    if (action === "open") {
      this._wipe = { open: true, cats: new Set(WIPE_CATEGORIES), before: "", typed: "", busy: false, result: "" };
      redraw();
      return;
    }
    if (action === "cancel") {
      this._wipe = null;
      redraw();
      return;
    }
    if (action !== "go" || !this._wipeReady(t)) return;
    const st = this._wipe;
    st.busy = true;
    st.result = "";
    redraw();
    try {
      await this._hass.callWS({
        type: "powerpilot/delete_history",
        categories: [...st.cats],
        before: st.before || null,
      });
      this._wipe = { open: false, result: t.wipe.done, error: false };
      // What the page keeps of past days and notices is read again.
      this._days = {};
      this._notices = null;
    } catch (err) {
      st.busy = false;
      st.error = true;
      st.result = t.wipe.failed.replace("{error}", (err && (err.message || err.code)) || "?");
    }
    redraw();
  }

  /* ---------- export / import (v0.87.0) ---------- */

  // A file to the browser's downloads.
  _download(name, mime, content) {
    const blob = content instanceof Blob ? content : new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  _xferError(t, err) {
    const code = err && (err.error || err.code);
    return (code && t.xfer.errors[code]) || (err && (err.message || code)) || "?";
  }

  // Administrators only: download the settings (and learning) as a file,
  // or import one. The form's state lives in this._xfer; while a file is
  // being imported, state changes do not draw the page.
  _xferCard(t) {
    if (!this._admin()) return "";
    const x = t.xfer;
    const st = this._xfer || (this._xfer = { learning: true });
    const off = st.busy ? " disabled" : "";
    const result = st.result ? `<p class="wipe-result${st.error ? " err" : ""}">${this._esc(st.result)}</p>` : "";
    const missing = (list) => list && list.length ? `
        <p class="xfer-missing-title">${x.missing}</p>
        <ul class="xfer-missing">${list.map((m) => `<li>${this._esc(m.device ? `${m.device}: ${m.key}` : m.key)}</li>`).join("")}</ul>` : "";
    let file = "";
    if (st.file) {
      const info = st.file.info || {};
      const made = info.created ? this._dateOf(String(info.created).slice(0, 10)).toLocaleDateString((this._hass && this._hass.language) || "en") : "?";
      const line = x.fileInfo.replace("{version}", this._esc(info.powerpilot || "?")).replace("{date}", made)
        .replace("{devices}", (info.devices || []).length).replace("{days}", info.days || 0);
      file = `
        <div class="xfer-file">
          <p class="muted small"><ha-icon icon="mdi:file-outline"></ha-icon> ${this._esc(st.file.name)}<br>${line}</p>
          <label class="wipe-cat"><input type="checkbox" data-xfer-part="settings"${st.parts.settings ? " checked" : ""}${off}>
            <span><b>${x.partSettings}</b><small>${x.partSettingsNote}</small></span></label>
          <label class="wipe-cat"><input type="checkbox" data-xfer-part="learning"${st.parts.learning ? " checked" : ""}${info.has_learning ? off : " disabled"}>
            <span><b>${x.partLearning}</b><small>${info.has_learning ? x.partLearningNote : x.noLearning}</small></span></label>
          ${st.parts.settings ? missing(info.missing) : ""}
          <p class="wipe-warn">${x.warning}</p>
          <div class="wipe-actions">
            <button class="wipe-cancel" data-xfer="cancel"${off}>${x.cancel}</button>
            <button class="wipe-btn primary" data-xfer="${st.sure ? "go" : "sure"}"${st.parts.settings || st.parts.learning ? off : " disabled"}>${
              st.busy ? x.busy : st.sure ? x.confirm : x.go}</button>
          </div>
        </div>`;
    }
    return `
      <div class="card" data-part="xfer">
        <h2>${x.title}</h2>
        <p class="muted small">${x.intro}</p>
        <div class="segmented xfer-kind">
          <button class="${st.learning ? "" : "on"}" data-xfer-kind="0"${off}>${x.settingsOnly}</button>
          <button class="${st.learning ? "on" : ""}" data-xfer-kind="1"${off}>${x.withLearning}</button>
        </div>
        ${st.learning ? `<p class="muted small">${x.learningNote}</p>` : ""}
        <div class="wipe-actions start">
          <button class="wipe-btn primary" data-xfer="export"${off}>${st.exporting ? x.downloading : x.download}</button>
          <button class="wipe-cancel" data-xfer="choose"${off}>${st.reading ? x.reading : x.choose}</button>
          <input type="file" accept=".json,application/json" data-xfer-file hidden>
        </div>
        ${file}
        ${result}
        ${st.done ? missing(st.done.missing) : ""}
      </div>`;
  }

  _wireXfer() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-xfer]").forEach((node) => {
      node.addEventListener("click", () => this._xferAction(node.dataset.xfer));
    });
    root.querySelectorAll("[data-xfer-kind]").forEach((node) => {
      node.addEventListener("click", () => {
        this._xfer.learning = node.dataset.xferKind === "1";
        this._key = "";
        this._render();
      });
    });
    root.querySelectorAll("[data-xfer-part]").forEach((node) => {
      node.addEventListener("change", () => {
        this._xfer.parts[node.dataset.xferPart] = node.checked;
        this._xfer.sure = false;
        this._key = "";
        this._render();
      });
    });
    const input = root.querySelector("[data-xfer-file]");
    if (input) input.addEventListener("change", () => this._xferRead(input.files && input.files[0]));
  }

  async _xferRead(f) {
    if (!f) return;
    const t = this._t();
    const st = this._xfer;
    const redraw = () => { this._key = ""; this._render(); };
    Object.assign(st, { reading: true, result: "", error: false, file: null, done: null, sure: false });
    redraw();
    try {
      const text = await f.text();
      const res = await this._hass.fetchWithAuth("/api/powerpilot/import?check=1", {
        method: "POST", body: text, headers: { "Content-Type": "application/json" },
      });
      const info = await res.json();
      if (!res.ok) throw info;
      st.file = { name: f.name, text, info };
      st.parts = { settings: true, learning: Boolean(info.has_learning) };
    } catch (err) {
      st.error = true;
      st.result = t.xfer.failed.replace("{error}", this._xferError(t, err));
    }
    st.reading = false;
    redraw();
  }

  async _xferAction(action) {
    const t = this._t();
    const st = this._xfer;
    const redraw = () => { this._key = ""; this._render(); };
    if (action === "choose") {
      const input = this.shadowRoot.querySelector("[data-xfer-file]");
      if (input) { input.value = ""; input.click(); }
      return;
    }
    if (action === "cancel") {
      this._xfer = { learning: st.learning };
      redraw();
      return;
    }
    if (action === "sure") {
      st.sure = true;
      redraw();
      return;
    }
    if (action === "export") {
      st.exporting = true;
      st.result = "";
      redraw();
      try {
        const res = await this._hass.fetchWithAuth(`/api/powerpilot/export?learning=${st.learning ? 1 : 0}`);
        if (!res.ok) throw await res.json().catch(() => ({ code: res.status }));
        const disposition = res.headers.get("Content-Disposition") || "";
        const match = disposition.match(/filename="([^"]+)"/);
        this._download(match ? match[1] : "powerpilot.json", "application/json", await res.blob());
      } catch (err) {
        st.error = true;
        st.result = t.xfer.failed.replace("{error}", this._xferError(t, err));
      }
      st.exporting = false;
      redraw();
      return;
    }
    if (action !== "go" || !st.file) return;
    const parts = Object.keys(st.parts).filter((k) => st.parts[k]);
    st.busy = true;
    st.result = "";
    redraw();
    try {
      const res = await this._hass.fetchWithAuth(`/api/powerpilot/import?parts=${parts.join(",")}`, {
        method: "POST", body: st.file.text, headers: { "Content-Type": "application/json" },
      });
      const out = await res.json();
      if (!res.ok) throw out;
      const missing = out.missing || [];
      this._xfer = {
        learning: st.learning, done: { missing }, error: false,
        result: `${t.xfer.done.replace("{n}", out.entities || 0)}${missing.length ? ` ${t.xfer.doneMissing}` : ""}`,
      };
      // What the page keeps of past days, months and notices is read again.
      this._days = {};
      this._months = {};
      this._notices = null;
    } catch (err) {
      st.busy = false;
      st.sure = false;
      st.error = true;
      st.result = t.xfer.failed.replace("{error}", this._xferError(t, err));
    }
    redraw();
  }

  /* ---------- the report on demand (v0.87.0) ---------- */

  _reportForm(t) {
    const m = t.month;
    const st = this._report;
    if (!st || !st.open) {
      return `<div class="wipe-actions start"><button class="wipe-cancel" data-report="open"><ha-icon icon="mdi:file-download-outline"></ha-icon> ${m.report}</button></div>`;
    }
    const off = st.busy ? " disabled" : "";
    const today = this._isoDay(new Date());
    const periods = Object.keys(m.periods).map((k) => `
        <button class="${st.period === k ? "on" : ""}" data-report-period="${k}"${off}>${m.periods[k]}</button>`).join("");
    const formats = Object.keys(m.formats).map((k) => `
        <button class="${st.format === k ? "on" : ""}" data-report-format="${k}"${off}>${m.formats[k]}</button>`).join("");
    const dates = st.period === "custom" ? `
        <div class="report-dates">
          <label class="wipe-field"><span>${m.from}</span><input type="date" data-report-date="start" value="${this._esc(st.start)}" max="${today}"${off}></label>
          <label class="wipe-field"><span>${m.to}</span><input type="date" data-report-date="end" value="${this._esc(st.end)}" max="${today}"${off}></label>
        </div>` : "";
    const ready = st.period !== "custom" || (st.start && st.end);
    return `
      <div class="report-form" data-part="report">
        <h3>${m.reportTitle}</h3>
        <div class="segmented">${periods}</div>
        ${dates}
        <div class="segmented">${formats}</div>
        <p class="muted small">${m.reportNote}</p>
        ${st.result ? `<p class="wipe-result err">${this._esc(st.result)}</p>` : ""}
        <div class="wipe-actions">
          <button class="wipe-cancel" data-report="close"${off}>${m.close}</button>
          <button class="wipe-btn primary" data-report="go"${ready ? off : " disabled"}>${st.busy ? m.reportBusy : m.reportGo}</button>
        </div>
      </div>`;
  }

  _wireReport() {
    const root = this.shadowRoot;
    const redraw = () => { this._key = ""; this._render(); };
    root.querySelectorAll("[data-report]").forEach((node) => {
      node.addEventListener("click", () => this._reportAction(node.dataset.report));
    });
    root.querySelectorAll("[data-report-period]").forEach((node) => {
      node.addEventListener("click", () => { this._report.period = node.dataset.reportPeriod; redraw(); });
    });
    root.querySelectorAll("[data-report-format]").forEach((node) => {
      node.addEventListener("click", () => { this._report.format = node.dataset.reportFormat; redraw(); });
    });
    root.querySelectorAll("[data-report-date]").forEach((node) => {
      node.addEventListener("change", () => { this._report[node.dataset.reportDate] = node.value || ""; redraw(); });
    });
  }

  async _reportAction(action) {
    const t = this._t();
    const redraw = () => { this._key = ""; this._render(); };
    if (action === "open") {
      const today = new Date();
      this._report = {
        open: true, period: "this_month", format: "csv", busy: false, result: "",
        start: this._isoDay(new Date(today.getFullYear(), today.getMonth(), 1)), end: this._isoDay(today),
      };
      redraw();
      return;
    }
    if (action === "close") {
      this._report = null;
      redraw();
      return;
    }
    const st = this._report;
    if (action !== "go" || !st || st.busy) return;
    st.busy = true;
    st.result = "";
    redraw();
    try {
      const msg = { type: "powerpilot/report", period: st.period, format: st.format,
        language: (this._hass && this._hass.language) || "en" };
      if (st.period === "custom") Object.assign(msg, { start: st.start, end: st.end });
      const res = await this._hass.callWS(msg);
      if (st.format === "html") {
        // A page to print or save as PDF; downloaded where no window opens.
        const url = URL.createObjectURL(new Blob([res.content], { type: res.mime }));
        const win = window.open(url, "_blank");
        if (!win) this._download(res.filename, res.mime, res.content);
        setTimeout(() => URL.revokeObjectURL(url), 60000);
      } else {
        this._download(res.filename, res.mime, res.content);
      }
    } catch (err) {
      st.result = t.month.reportFailed.replace("{error}", (err && (err.message || err.code)) || "?");
    }
    st.busy = false;
    redraw();
  }

  _modeCard(t) {
    const st = this._hass.states[MODE];
    if (!st) return "";
    // The inverter's own AI (v0.69.0): Read, with the user's profiles.
    if (this._inverter()) return this._inverterCard(t);
    const options = (st.attributes.options || []).filter((o) => t.modes[o]);
    return `
      <div class="card">
        <h2>${t.modeTitle}</h2>
        <div class="segmented">
          ${options.map((o) => `
            <button data-mode="${o}" class="${st.state === o ? "on" : ""}">${t.modes[o]}</button>`).join("")}
        </div>
        <p class="muted small xp">${t.modeNote}</p>
      </div>`;
  }

  // PowerPilot AI on the Settings tab (v0.44.0; the strategy was on the
  // battery's tab in v0.43.0): the strategy and its settings.
  _strategyCard(t) {
    const st = this._hass.states[STRATEGY];
    if (!st) return "";
    const options = (st.attributes.options || []).filter((o) => t.strategies[o]);
    const rows = SETTINGS.filter((def) => def.strategies && def.strategies.includes(st.state))
      .map((def) => this._settingRow(t, def)).join("");
    return `
      <div class="card">
        <h2>${t.aiTitle}</h2>
        <p class="muted small xp">${t.aiNote}</p>
        <div class="segmented">
          ${options.map((o) => `
            <button data-select-entity="${STRATEGY}" data-option="${o}" class="${st.state === o ? "on" : ""}">${t.strategies[o]}</button>`).join("")}
        </div>
        <p class="muted small xp">${t.strategyNotes[st.state] || t.strategyNotes.self_use}</p>
        ${rows}
        <p class="muted small xp">${t.strategyRead}</p>
      </div>`;
  }

  // The inverter's own AI runs the battery (v0.69.0, was Shadow since
  // v0.44.0)?
  _inverter() {
    const strat = this._hass && this._hass.states[STRATEGY];
    return !!strat && strat.state === "inverter";
  }

  _learning() {
    const plan = this._hass && this._hass.states[PLAN];
    const l = plan && plan.attributes.inverter_learning;
    return l && typeof l === "object" ? l : null;
  }

  // Money: "kr" in Swedish for SEK, as plan against outcome.
  _money(t) {
    const plan = this._hass.states[PLAN];
    const raw = ((plan && plan.attributes.unit) || "").split("/")[0];
    return raw === "SEK" && t === TEXT.sv ? "kr" : raw;
  }

  // The inverter's own AI (v0.69.0): PowerPilot only reads the battery.
  // The user's profiles name the inverter's modes (inverters name them
  // differently) and pick the strategy each is compared with; the
  // profile in use is a select entity, the rest goes over the websocket
  // (PowerPilot's own settings). The form's state lives in
  // this._profileEdit, and while it is open nothing redraws the page.
  _inverterCard(t) {
    const v = t.inv;
    const l = this._learning();
    const profiles = l && Array.isArray(l.profiles) ? l.profiles : [];
    const current = profiles.find((p) => p.id === (l && l.profile));
    const ed = this._profileEdit;
    let tools = `
        <div class="wipe-actions start">
          ${current ? `<button class="link-btn" data-prof="edit">${v.edit}</button>` : ""}
          <button class="link-btn" data-prof="new">${v.add}</button>
        </div>`;
    if (ed) {
      const off = ed.busy ? " disabled" : "";
      tools = `
        <div class="prof-edit">
          <h3>${ed.id ? v.editTitle : v.addTitle}</h3>
          <label class="wipe-field">
            <span>${v.name}</span>
            <input type="text" data-prof-name maxlength="40" autocomplete="off" value="${this._esc(ed.name)}" placeholder="${this._esc(v.namePlaceholder)}"${off}>
          </label>
          <p class="muted small">${v.nameNote}</p>
          <span class="setting-name block">${v.compareWith}</span>
          <div class="segmented">
            ${PROFILE_STRATEGIES.map((o) => `
              <button data-prof-strategy="${o}" class="${ed.strategy === o ? "on" : ""}"${off}>${t.strategies[o]}</button>`).join("")}
          </div>
          ${ed.error ? `<p class="wipe-result err">${this._esc(ed.error)}</p>` : ""}
          <div class="wipe-actions">
            ${ed.id && profiles.length > 1 ? `<button class="wipe-cancel" data-prof="remove"${off}>${ed.sure ? v.removeSure : v.remove}</button>` : ""}
            <button class="wipe-cancel" data-prof="cancel"${off}>${v.cancel}</button>
            <button class="wipe-btn primary" data-prof="save"${off}>${v.save}</button>
          </div>
          ${ed.id && profiles.length > 1 ? `<p class="muted small">${v.removeNote}</p>` : ""}
        </div>`;
    }
    // The settings the compared strategy uses (wear cost, reserve).
    const rows = current
      ? SETTINGS.filter((def) => def.strategies && def.strategies.includes(current.strategy))
        .map((def) => this._settingRow(t, def)).join("")
      : "";
    return `
      <div class="card">
        <h2>${v.title}</h2>
        <p class="muted small">${v.intro}</p>
        <span class="setting-name block">${v.profile}</span>
        <div class="segmented">
          ${profiles.map((p) => `
            <button data-select-entity="${PROFILE}" data-option="${this._esc(p.name)}" class="${p.id === (l && l.profile) ? "on" : ""}">${this._esc(p.name)}</button>`).join("")}
        </div>
        ${current ? `<p class="muted small">${v.comparedWith.replace("{strategy}", `<b>${t.strategies[current.strategy] || current.strategy}</b>`)}</p>` : ""}
        ${tools}
        ${rows}
        <p class="muted small xp">${v.note}</p>
      </div>`;
  }

  _wireProfiles() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-prof]").forEach((node) => {
      node.addEventListener("click", () => this._profileAction(node.dataset.prof));
    });
    root.querySelectorAll("[data-prof-strategy]").forEach((node) => {
      node.addEventListener("click", () => {
        if (!this._profileEdit) return;
        this._profileEdit.strategy = node.dataset.profStrategy;
        root.querySelectorAll("[data-prof-strategy]").forEach((b) => b.classList.toggle("on", b === node));
      });
    });
    const name = root.querySelector("[data-prof-name]");
    if (name) name.addEventListener("input", () => { if (this._profileEdit) this._profileEdit.name = name.value; });
  }

  async _profileAction(action) {
    const t = this._t();
    const v = t.inv;
    const l = this._learning();
    const profiles = l && Array.isArray(l.profiles) ? l.profiles : [];
    const current = profiles.find((p) => p.id === (l && l.profile));
    const redraw = () => { this._key = ""; this._render(); };
    if (action === "new") {
      this._profileEdit = { id: null, name: "", strategy: "profit", busy: false, error: "" };
      return redraw();
    }
    if (action === "edit" && current) {
      this._profileEdit = { id: current.id, name: current.name, strategy: current.strategy, busy: false, error: "" };
      return redraw();
    }
    if (action === "cancel") {
      this._profileEdit = null;
      return redraw();
    }
    const ed = this._profileEdit;
    if (!ed) return;
    let msg;
    if (action === "remove") {
      if (!ed.sure) {
        ed.sure = true;
        return redraw();
      }
      msg = { action: "remove", profile: ed.id };
    } else if (action === "save") {
      if (!ed.name.trim()) {
        ed.error = v.errors.name;
        return redraw();
      }
      msg = ed.id
        ? { action: "update", profile: ed.id, name: ed.name, strategy: ed.strategy }
        : { action: "add", name: ed.name, strategy: ed.strategy };
    } else {
      return;
    }
    ed.busy = true;
    ed.error = "";
    redraw();
    try {
      const res = await this._hass.callWS({ type: "powerpilot/inverter_profiles", ...msg });
      // A new profile is the one in use: it was made for the mode the
      // inverter runs now.
      if (msg.action === "add" && res && res.profile) {
        await this._hass.callWS({ type: "powerpilot/inverter_profiles", action: "select", profile: res.profile.id });
      }
      this._profileEdit = null;
    } catch (err) {
      ed.busy = false;
      ed.error = v.errors[err && err.message] || v.errors.failed;
    }
    redraw();
  }

  // What PowerPilot learnt from the inverter's AI (v0.69.0): per hour what
  // it did against PowerPilot's own decision, in money, and suggested
  // settings once there are enough hours. Also shown with PowerPilot's own
  // strategy, from the lessons kept.
  _learningCard(t) {
    const l = this._learning();
    const inverter = this._inverter();
    if (!l || (!inverter && !l.hours)) return "";
    const v = t.inv;
    const money = this._money(t);
    const amount = (n) => `${this._num(Math.abs(Number(n) || 0), 2)} ${money}`;
    const signed = (n) => `${Number(n) < 0 ? "−" : "+"}${amount(n)}`;
    const lines = [];
    if (!l.hours) {
      lines.push(`<p class="muted">${v.noLessons}</p>`);
    } else {
      if (l.today_hours) {
        const key = l.today_gain_kr >= 0.005 ? "todayBetter" : (l.today_gain_kr <= -0.005 ? "todayWorse" : "todaySame");
        lines.push(`<p>${v[key].replace("{amount}", `<b>${amount(l.today_gain_kr)}</b>`).replace("{hours}", l.today_hours)}</p>`);
      }
      const key = l.gain_kr >= 0.005 ? "totalBetter" : (l.gain_kr <= -0.005 ? "totalWorse" : "totalSame");
      lines.push(`<p>${v[key].replace("{amount}", `<b>${amount(l.gain_kr)}</b>`)
        .replace("{days}", l.days).replace("{hours}", l.hours)}</p>`);
      if (l.same_share !== null && l.same_share !== undefined) {
        lines.push(`<p class="muted small">${v.same.replace("{share}", this._num(Math.round(l.same_share * 100), 0))}</p>`);
      }
    }
    const clock = (hours) => (hours || []).map((h) => String(h).padStart(2, "0")).join(", ");
    const patterns = (l.patterns || []).slice(0, 5).map((p) => `
        <div class="learn-row">
          <div>
            <b>${v.patterns[p.pattern] || p.pattern}</b>
            <small>${v.patternHours.replace("{hours}", p.hours).replace("{clock}", clock(p.clock_hours))}${p.quarter_hours ? ` · ${v.quarterHours.replace("{n}", p.quarter_hours)}` : ""}</small>
          </div>
          <b class="${p.kr < 0 ? "loss" : "gain"}">${signed(p.kr)}</b>
        </div>`).join("");
    let state = "";
    if (l.state !== "ready" && l.hours) {
      state = `<p class="muted small">${v.needData.replace("{hours}", l.current_hours).replace("{need}", l.need_hours)
        .replace("{days}", l.current_days).replace("{needDays}", l.need_days)}</p>`;
    } else if (l.state === "ready" && !(l.suggestions || []).length) {
      state = `<p class="muted small">${v.noSuggestions}</p>`;
    }
    const value = (s, x) => (s.setting === "strategy" ? (t.strategies[x] || x) : this._num(Number(x), s.setting === "max_cycles" ? 1 : 2));
    const suggestions = (l.suggestions || []).map((s, i) => `
        <div class="learn-row suggest">
          <div>
            <b>${v.suggest[s.setting] || s.setting}: ${value(s, s.current)} → ${value(s, s.value)}</b>
            <small>${(v.why[s.pattern] || "").replace("{amount}", amount(s.kr)).replace("{hours}", s.hours)}</small>
          </div>
          <button class="wipe-btn primary" data-learn-apply="${i}">${v.apply}</button>
        </div>`).join("");
    return `
      <div class="card">
        <h2>${v.learnTitle}</h2>
        ${!inverter && l.profile_name ? `<p class="muted small">${v.fromProfile.replace("{name}", `<b>${this._esc(l.profile_name)}</b>`)}</p>` : ""}
        ${lines.join("")}
        ${patterns ? `<div class="learn-list">${patterns}</div>` : ""}
        ${suggestions ? `<h3>${v.suggestTitle}</h3><div class="learn-list">${suggestions}</div>` : ""}
        ${state}
        <p class="muted small xp">${v.learnNote}</p>
      </div>`;
  }

  // A suggestion is applied only when the user taps it (v0.69.0): one of
  // PowerPilot's own settings, never the battery.
  async _applySuggestion(index) {
    const l = this._learning();
    const s = l && (l.suggestions || [])[index];
    if (!s || !this._hass) return;
    if (s.setting === "strategy") {
      if (this._inverter() && l.profile) {
        await this._hass.callWS({ type: "powerpilot/inverter_profiles", action: "update", profile: l.profile, strategy: s.value });
      } else {
        await this._selectOption(STRATEGY, s.value);
      }
      return;
    }
    const entityId = LEARN_SETTINGS[s.setting];
    if (!entityId || !this._hass.states[entityId]) return;
    await this._hass.callService("number", "set_value", { entity_id: entityId, value: s.value });
  }

  // The battery's tab names the strategy (v0.44.0) and links to Settings.
  _strategyLine(t) {
    const st = this._hass.states[STRATEGY];
    if (!st) return "";
    const text = `${t.strategyNow}: <b>${t.strategies[st.state] || st.state}</b>`;
    return `
      <div class="card">
        <div class="setting">
          <span class="setting-name">${text}</span>
          <button class="link-btn" data-tab="settings">${t.strategyChange}</button>
        </div>
      </div>`;
  }

  // Only PowerPilot's own mode entity, only the modes it offers.
  async _setMode(option) {
    const st = this._hass && this._hass.states[MODE];
    if (!st || st.state === option || !(st.attributes.options || []).includes(option)) return;
    await this._hass.callService("select", "select_option", { entity_id: MODE, option });
  }

  /* ---------- plan against outcome ---------- */

  // ``onlyActual`` (v0.69.0, the inverter's own AI): what the battery
  // earned, without PowerPilot's plan.
  _historyCard(t, plan, onlyActual = false) {
    // Energy left in the battery at the end of a day counts at what it cost
    // to charge (v0.49.0; since v0.58.0 a running average across days,
    // ``stored_value`` / ``stored_value_plan``);
    // days from before v0.49.0 have neither and show their bare sums.
    const carry = (v, extra) => (this._hasPrice(v) && this._hasPrice(extra) ? Number(v) + Number(extra) : v);
    const days = (Array.isArray(plan.attributes.days) ? plan.attributes.days : []).slice(-14)
      .map((d) => ({ ...d, planned: onlyActual ? null : carry(d.planned, d.stored_value_plan), actual: carry(d.actual, d.stored_value) }));
    const h = t.hist;
    const title = onlyActual ? t.inv.historyTitle : t.history;
    if (!days.length) {
      return `<div class="card"><h2>${title}</h2><p class="muted">${t.historyEmpty}</p></div>`;
    }
    // Money: "kr" in Swedish for SEK (v0.45.0, the maintainer's wish).
    const raw = (plan.attributes.unit || "").split("/")[0];
    const money = raw === "SEK" && t === TEXT.sv ? "kr" : raw;
    const has = (v) => this._hasPrice(v);
    const values = days.flatMap((d) => [d.planned, d.actual]).filter(has).map(Number);
    const posTop = Math.max(0, ...values);
    const negTop = Math.max(0, ...values.map((v) => -v));
    // Positive savings grow up from the zero line, days that cost more
    // than they saved grow down from it; the space follows the largest of
    // each.
    const span = Math.max(0.01, posTop + negTop);
    const posShare = negTop > 0 ? Math.max(0.2, Math.min(0.8, posTop / span)) : 1;
    const many = days.length > 7;
    const digits = many ? 1 : 2;
    const amount = (v) => `${v < 0 ? "−" : ""}${this._num(Math.abs(v), digits)}`;
    const bar = (v, cls, side) => {
      if (!has(v)) return `<i class="hb ${cls} none"></i>`;
      const n = Number(v);
      if ((side === "pos") !== (n >= 0)) return `<i class="hb ${cls} none"></i>`;
      const top = side === "pos" ? posTop : negTop;
      const pct = top > 0 ? Math.max(2, (Math.abs(n) / top) * 100) : 2;
      const label = many && cls === "plan" ? "" : `<em>${amount(n)}</em>`;
      return `<i class="hb ${cls}${n < 0 ? " neg" : ""}" style="height:${pct.toFixed(1)}%"
        title="${cls === "plan" ? t.planned : t.actualSaving}: ${amount(n)} ${money}">${label}</i>`;
    };
    const lang = (this._hass && this._hass.language) || "en";
    const dayName = (iso) => {
      const d = this._dateOf(String(iso).slice(0, 10));
      const wd = d.toLocaleDateString(lang, { weekday: "short" }).replace(/\.$/, "");
      const name = `${wd.charAt(0).toUpperCase()}${wd.slice(1)}`;
      return many ? `${name}<br>${d.getDate()}` : `${name} ${d.getDate()}`;
    };
    // Today is not over yet (v0.57.0): its bars grow until midnight.
    const now = new Date();
    const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const cols = days.map((d) => `
      <div class="hcol${String(d.date).slice(0, 10) === todayIso ? " today" : ""}">
        <div class="hbody"><div class="hpos" style="height:${(posShare * 100).toFixed(1)}%">${bar(d.planned, "plan", "pos")}${bar(d.actual, "out", "pos")}</div>
        ${negTop > 0 ? `<div class="hneg" style="height:${((1 - posShare) * 100).toFixed(1)}%">${bar(d.planned, "plan", "neg")}${bar(d.actual, "out", "neg")}</div>` : ""}</div>
        <span>${dayName(d.date)}${String(d.date).slice(0, 10) === todayIso ? `<small class="hnow">${h.inProgress}</small>` : ""}</span>
      </div>`).join("");
    const sum = (k) => days.reduce((acc, d) => acc + (has(d[k]) ? Number(d[k]) : 0), 0);
    const anyOf = (k) => days.some((d) => has(d[k]));
    const total = (k) => {
      if (!anyOf(k)) return "<b>–</b>";
      const v = sum(k);
      if (Math.abs(v) < 0.005) return `<b>${this._num(0, 2)} ${money}</b>`;
      return v > 0
        ? `<b><small>${h.saved}</small>${this._num(v, 2)} ${money}</b>`
        : `<b class="loss"><small>${h.cost}</small>${this._num(-v, 2)} ${money}</b>`;
    };
    // Outcome against plan: a share when the plan expected a saving and the
    // outcome saved too, how much better or worse when both cost. Since
    // v0.57.0 a plan near zero or an outcome on the other side of the line
    // shows "–": a share of those means nothing (-278 % on 1 December 2026).
    const planned = sum("planned");
    const actual = sum("actual");
    let versus = "<b>–</b>";
    const opposite = (planned > 0 && actual < -0.005) || (planned < 0 && actual > 0.005);
    if (anyOf("planned") && anyOf("actual") && Math.abs(planned) >= 0.05 && !opposite) {
      if (planned >= 0.05) {
        const pct = Math.round((actual / planned) * 100);
        versus = `<b${pct < 0 ? ' class="loss"' : ""}><small>${h.share}</small>${this._num(pct, 0)} %</b>`;
      } else {
        const diff = actual - planned;
        versus = Math.abs(diff) < 0.005
          ? `<b>${h.same}</b>`
          : `<b${diff < 0 ? ' class="loss"' : ""}><small>${diff > 0 ? h.better : h.worse}</small>${this._num(Math.abs(diff), 2)} ${money}</b>`;
      }
    }
    const period = h.days.replace("{n}", days.length);
    return `
      <div class="card">
        <h2>${title}</h2>
        <div class="hchart${many ? " many" : ""}${negTop > 0 ? " split" : ""}">${cols}</div>
        <div class="np-legend xp">
          ${onlyActual ? "" : `<span><i class="dot hplan"></i>${t.planned}</span>`}
          <span><i class="dot hout"></i>${t.actualSaving}</span>
          ${negTop > 0 ? `<span><i class="dot hneg-dot"></i>${h.below}</span>` : ""}
        </div>
        <div class="stats hstats">
          ${onlyActual ? "" : `<div><span>${t.planned} · ${period}</span>${total("planned")}</div>`}
          <div><span>${t.actualSaving} · ${period}</span>${total("actual")}</div>
          ${onlyActual ? "" : `<div><span>${h.versus}</span>${versus}</div>`}
        </div>
        <p class="muted small xp">${onlyActual ? t.inv.historyNote : t.historyNote}</p>
      </div>`;
  }

  /* ---------- planner settings ---------- */

  _settingsCard(t) {
    // The strategy settings live on the Settings tab since v0.44.0.
    const rows = SETTINGS.filter((def) => !def.strategies).map((def) => this._settingRow(t, def)).join("");
    if (!rows.trim()) return "";
    return `
      <div class="card">
        <h2>${t.settings}</h2>
        ${rows}
        <p class="muted small xp">${t.settingsNote}</p>
      </div>`;
  }

  // One planner setting with − / + (PowerPilot's own number entity).
  _settingRow(t, def) {
    const st = this._hass.states[def.id];
    if (!st) return "";
    const off = def.offAtZero && Number(st.state) === 0;
    const value = off ? t.greenLineOff : this._hasPrice(st.state) ? this._num(Number(st.state), def.digits) : "–";
    const unit = off ? "" : st.attributes.unit_of_measurement || "";
    return `
      <div class="setting">
        <span class="setting-name">${t.setting[def.key]}</span>
        <div class="stepper">
          <button data-entity="${def.id}" data-step="-1" aria-label="−">−</button>
          <b>${value}${unit ? ` <small>${unit}</small>` : ""}</b>
          <button data-entity="${def.id}" data-step="1" aria-label="+">+</button>
        </div>
      </div>`;
  }

  // One step up or down, rounded to the step's decimals (0.01 steps add
  // float noise), kept inside min / max. Only PowerPilot's own settings.
  async _stepSetting(entityId, direction) {
    if (!this._hass || !(entityId === CEILING || entityId === GREEN_LINE || SETTINGS.some((x) => x.id === entityId) || this._isHpSetting(entityId, "number"))) return;
    const st = this._hass.states[entityId];
    if (!st) return;
    const current = Number(st.state);
    if (!Number.isFinite(current)) return;
    const step = Number(st.attributes.step || 1);
    const min = Number(st.attributes.min ?? current);
    const max = Number(st.attributes.max ?? current);
    const decimals = (String(step).split(".")[1] || "").length;
    const next = Math.min(max, Math.max(min, Number((current + direction * step).toFixed(decimals))));
    if (next === current) return;
    await this._hass.callService("number", "set_value", { entity_id: entityId, value: next });
  }

  /* ---------- heat pump schedule (v0.9.0) ---------- */

  _stepper(t, entityId, digits) {
    const st = this._hass.states[entityId];
    if (!st) return "–";
    const value = this._hasPrice(st.state) ? this._num(Number(st.state), digits) : "–";
    const unit = st.attributes.unit_of_measurement || "";
    return `
      <div class="stepper">
        <button data-entity="${entityId}" data-step="-1" aria-label="−">−</button>
        <b>${value}${unit ? ` <small>${unit}</small>` : ""}</b>
        <button data-entity="${entityId}" data-step="1" aria-label="+">+</button>
      </div>`;
  }

  _segmented(entityId, labels) {
    const st = this._hass.states[entityId];
    if (!st) return "";
    const options = (st.attributes.options || []).filter((o) => labels[o]);
    return `
      <div class="segmented">
        ${options.map((o) => `
          <button data-select-entity="${entityId}" data-option="${o}" class="${st.state === o ? "on" : ""}">${this._eco(labels[o])}</button>`).join("")}
      </div>`;
  }

  _switchButton(entityId, label, tone) {
    const st = this._hass.states[entityId];
    const on = st && st.state === "on";
    return `<button class="toggle ${on ? "on" : ""}${tone ? ` tone-${tone}` : ""}" data-toggle="${entityId}" role="switch"
      aria-checked="${on}" aria-label="${this._esc(label)}" ${st ? "" : "disabled"}><i></i></button>`;
  }

  _timeSelect(entityId, label) {
    const st = this._hass.states[entityId];
    if (!st) return "";
    return `<select class="time" data-time-entity="${entityId}" aria-label="${this._esc(label)}">
      ${(st.attributes.options || []).map((o) => `<option ${o === st.state ? "selected" : ""}>${o}</option>`).join("")}
    </select>`;
  }

  // Run hours are used only when Control turns the heat pump on / off
  // (v0.41.0); with Eco only it runs every hour.
  _hpUsesSchedule(d) {
    const ctype = this._hass.states[this._hpId(d, "select", "control_type")];
    return !ctype || ["onoff", "both"].includes(ctype.state);
  }

  _hpSettingsCard(t, d) {
    const h = t.hp;
    const sched = this._hass.states[this._hpId(d, "select", "schedule_mode")];
    const manual = sched && sched.state === "manual";
    const ctype = this._hass.states[this._hpId(d, "select", "control_type")];
    const onoffOnly = ctype && ctype.state === "onoff";
    const usesSchedule = this._hpUsesSchedule(d);
    const today = DAYS[(new Date().getDay() + 6) % 7];
    const week = DAYS.map((day) => `
      <div class="day-row${day === today ? " today" : ""}">
        <span class="day-name">${h.days[day]}</span>
        ${this._switchButton(this._hpId(d, "switch", day), h.days[day])}
        ${this._timeSelect(this._hpId(d, "select", `${day}_start`), `${h.days[day]} ${h.start}`)}
        <span class="muted">–</span>
        ${this._timeSelect(this._hpId(d, "select", `${day}_stop`), `${h.days[day]} ${h.stop}`)}
      </div>`).join("");
    return `
      <div class="card">
        <h2>${h.settingsTitle}</h2>
        <div class="setting-block">
          <span class="setting-name">${h.mode}</span>
          ${this._segmented(this._hpId(d, "select", "mode"), t.modes)}
          <p class="muted small xp">${this._eco(h.modeNote)}</p>
        </div>
        ${this._hpControlType(t, d)}
        ${usesSchedule ? `<div class="setting-block">
          <span class="setting-name">${h.schedule}</span>
          ${this._segmented(this._hpId(d, "select", "schedule_mode"), h.schedules)}
          <p class="muted small xp">${manual ? h.manualNote : h.autoNote}</p>
        </div>
        ${manual ? `<div class="week">${week}</div>` : `
          <div class="setting">
            <span class="setting-name">${h.runHours}</span>
            ${this._stepper(t, this._hpId(d, "number", "run_hours"), 0)}
          </div>`}
        <div class="setting">
          <span class="setting-name">${h.outdoorLimit}</span>
          ${this._switchButton(this._hpId(d, "switch", "outdoor_limit"), h.outdoorLimit)}
        </div>
        <div class="setting">
          <span class="setting-name">${h.maxOutdoor}</span>
          ${this._stepper(t, this._hpId(d, "number", "max_outdoor_temp"), 1)}
        </div>` : `<p class="muted small xp">${this._eco(h.noScheduleNote)}</p>`}
        ${onoffOnly ? "" : this._hpEcoSettings(t, d)}
      </div>`;
  }

  // What Control controls (v0.39.0): Eco only / on-off only / both.
  _hpControlType(t, d) {
    const h = t.hp;
    const id = this._hpId(d, "select", "control_type");
    const sel = this._hass.states[id];
    if (!sel) return "";
    const sched = this._hass.states[this._scheduleId(d)];
    const a = sched ? sched.attributes : {};
    const mode = this._hass.states[this._hpId(d, "select", "mode")];
    const onoff = ["onoff", "both"].includes(sel.state);
    let note = "";
    if (onoff && a.power_entity) {
      note = `<p class="muted small">${h.powerEntity.replace("{entity}", this._esc(this._entityName(a.power_entity)))}</p>`;
    } else if (onoff && mode && mode.state === "control") {
      note = `<p class="small warn-text">${h.powerEntityMissing}</p>`;
    }
    return `
        <div class="setting-block">
          <span class="setting-name">${h.controlType}</span>
          ${this._segmented(id, h.controlTypes)}
          <p class="muted small xp">${this._eco(h.controlTypeNote)}</p>
          ${note}
        </div>`;
  }

  // On / off by the schedule now (v0.39.0).
  _powerLine(t, a) {
    const h = t.hp;
    if (!["onoff", "both"].includes(a.control_type) || !a.power_want_off) return "";
    const control = { owned: h.powerSet, pending: h.powerPending, failed: h.powerFailed, by_hand: h.powerByHand };
    const who = a.mode !== "control" ? h.powerWould
      : !a.power_entity ? h.powerNoEntity
      : control[a.power_control] || h.powerTurnsOff;
    return `<div class="plan-now"><b>${h.powerOff}</b><span class="plan-label">· ${who}</span></div>`;
  }

  // Eco on the day's most expensive hours (v0.35.0, v0.41.0).
  _hpEcoSettings(t, d) {
    const h = t.hp;
    const sched = this._hass.states[this._scheduleId(d)];
    const a = sched ? sched.attributes : {};
    const mode = this._hass.states[this._hpId(d, "select", "mode")];
    const control = mode && mode.state === "control";
    const hasBattery = this._devices().some((x) => x.type === "battery");
    let entityNote = "";
    if (a.eco_entity) {
      entityNote = `<p class="muted small">${this._eco(h.ecoEntity.replace("{entity}", this._esc(this._entityName(a.eco_entity))))}</p>`;
    } else if (control) {
      entityNote = `<p class="small warn-text">${this._eco(h.ecoEntityMissing)}</p>`;
    }
    return `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoTitle)}</span>
          ${this._switchButton(this._hpId(d, "switch", "eco_expensive"), h.ecoTitle)}
        </div>
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoMax)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_max_hours"), 0)}
        </div>
        <p class="muted small xp">${this._eco(h.ecoNote)}</p>
        ${this._ecoColdSettings(t, d, a)}
        ${hasBattery ? `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoDuring)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_during_kwh"), 1)}
        </div>
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoRebound)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_rebound_kwh"), 1)}
        </div>
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoReboundHours)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_rebound_hours"), 0)}
        </div>
        <p class="muted small xp">${this._eco(h.ecoLoadNote)}${control ? "" : ` ${this._eco(h.ecoLoadControlOnly)}`}</p>` : ""}
        ${entityNote}`;
  }

  // Fewer Eco hours when it is cold (v0.85.0): the switch, the limit and
  // what the weather leaves of today's and tomorrow's Eco hours.
  _ecoColdSettings(t, d, a) {
    const h = t.hp;
    const sw = this._hpId(d, "switch", "eco_cold_limit");
    if (!this._hass.states[sw]) return "";
    const on = this._hass.states[sw].state === "on";
    const lines = [];
    if (on) {
      const max = Math.ceil(Number(a.eco_max_hours) || 0);
      const counts = a.eco_day_hours || {};
      const temps = a.day_mean_temperatures || {};
      const days = Object.keys(temps).sort();
      days.slice(0, 2).forEach((day, i) => {
        const n = counts[day] !== undefined ? counts[day] : max;
        const text = (i === 0 ? h.ecoColdToday : h.ecoColdTomorrow)
          .replace("{n}", n).replace("{max}", max).replace("{temp}", this._num(Number(temps[day]), 1));
        lines.push(this._eco(text));
      });
    }
    return `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoCold)}</span>
          ${this._switchButton(sw, h.ecoCold)}
        </div>
        ${on ? `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoMinOutdoor)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_min_outdoor"), 0)}
        </div>
        ${lines.length ? `<p class="muted small">${lines.join("<br>")}</p>` : ""}` : ""}
        <p class="muted small xp">${this._eco(h.ecoColdNote)}</p>`;
  }

  _entityName(entityId) {
    const st = this._hass.states[entityId];
    return (st && st.attributes.friendly_name) || entityId;
  }

  /* ---------- EV charging (v0.16.0) ---------- */

  /* Weekly planner (v0.29.0): EV Smart Charger's layout, the days as
     columns (EV target, car ready, ready by), an "All days" toggle, today
     in blue; one card per day on a phone. */
  _weeklyPlanner(t, d) {
    const e = t.ev;
    const id = (dom, key) => this._hpId(d, dom, key);
    const todayIdx = (new Date().getDay() + 6) % 7;
    const cls = (i) => `wp-cell${i === todayIdx ? " today" : ""}`;
    const target = (day) => {
      const ent = id("number", `${day}_target`);
      const st = this._hass.states[ent];
      const v = st && this._hasPrice(st.state) ? this._num(Number(st.state), 0) : "–";
      return `<div class="wp-soc-row">
          <button class="wp-mini" data-entity="${ent}" data-step="-1" aria-label="−">−</button>
          <span class="wp-soc ev">${v}<small>%</small></span>
          <button class="wp-mini" data-entity="${ent}" data-step="1" aria-label="+">+</button>
        </div>`;
    };
    const time = (day) => {
      const ent = id("select", `${day}_ready_time`);
      const st = this._hass.states[ent];
      const v = st ? String(st.state).slice(0, 5) : "--:--";
      return `<div class="wp-soc-row">
          <button class="wp-mini" data-time-step="${ent}" data-dir="-1" aria-label="−">−</button>
          <span class="wp-soc time">${v}</span>
          <button class="wp-mini" data-time-step="${ent}" data-dir="1" aria-label="+">+</button>
        </div>`;
    };
    const ready = (day) => {
      const ent = id("switch", `${day}_ready`);
      const st = this._hass.states[ent];
      const on = st && st.state === "on";
      return `<button class="wp-tog${on ? " on" : ""}" data-toggle="${ent}" role="switch" aria-checked="${on}"
        aria-label="${this._esc(`${t.hp.days[day]} ${e.carReady}`)}" ${st ? "" : "disabled"}></button>`;
    };
    const readyIds = DAYS.map((day) => id("switch", `${day}_ready`)).filter((x) => this._hass.states[x]);
    const allOn = readyIds.length > 0 && readyIds.every((x) => this._hass.states[x].state === "on");
    const allToggle = readyIds.length ? `
      <div class="wp-all">
        <button class="wp-tog${allOn ? " on" : ""}" data-all-ready="${this._esc(readyIds.join(","))}" role="switch"
          aria-checked="${allOn}" aria-label="${this._esc(`${e.carReady} · ${e.allDays}`)}"></button>
        <span class="wp-all-label">${e.allDays}</span>
      </div>` : "<div></div>";
    const headers = DAYS.map((day, i) =>
      `<div class="wp-header${i === todayIdx ? " today" : ""}">${e.dayInitials[i]}</div>`).join("");
    const row = (fn) => DAYS.map((day, i) => `<div class="${cls(i)}">${fn(day)}</div>`).join("");
    const cards = DAYS.map((day, i) => `
      <article class="wp-day-card${i === todayIdx ? " today" : ""}">
        <header class="wp-day-head">
          <span class="wp-day-name">${t.hp.days[day]}${i === todayIdx ? ` <span class="wp-today-badge">${e.today}</span>` : ""}</span>
          <span class="wp-day-ready"><span>${e.carReady}</span>${ready(day)}</span>
        </header>
        <div class="wp-day-row"><span class="wp-kind ev">${e.weekEv}</span>${target(day)}</div>
        <div class="wp-day-row"><span class="wp-kind time">${e.readyBy}</span>${time(day)}</div>
      </article>`).join("");
    return `
      <div class="card weekly">
        <h2>${e.week}</h2>
        <p class="wp-sub">${e.weekSub}</p>
        <div class="wp-grid">
          ${allToggle}${headers}
          <div class="wp-row-label">${e.weekEv}</div>${row(target)}
          <div class="wp-row-label">${e.carReady}</div>${row(ready)}
          <div class="wp-row-label">${e.readyBy}</div>${row(time)}
        </div>
        <div class="wp-mobile">
          ${readyIds.length ? `<div class="wp-mobile-all">${allToggle}</div>` : ""}
          ${cards}
        </div>
        <div class="wp-info xp">${e.weekNote}</div>
      </div>`;
  }

  _evSettingsCard(t, d) {
    const e = t.ev;
    const id = (dom, key) => this._hpId(d, dom, key);
    const mode = this._hass.states[id("select", "mode")];
    const m = mode ? mode.state : "read";
    // Force charging (v0.72.0: the former Boost) with its current and
    // target always shown; the old Force and the Boost schedule are gone.
    return `
      <div class="card">
        <h2>${e.controls}</h2>
        <div class="setting">
          <span class="setting-name">${e.stop}</span>
          ${this._switchButton(id("switch", "stop"), e.stop, "red")}
        </div>
        <div class="setting">
          <span class="setting-name">${e.boost}</span>
          ${this._switchButton(id("switch", "boost"), e.boost, "amber")}
        </div>
        <div class="setting">
          <span class="setting-name">${e.boostAmps}</span>
          ${this._stepper(t, id("number", "boost_amps"), 0)}
        </div>
        <div class="setting">
          <span class="setting-name">${e.boostTarget}</span>
          ${this._stepper(t, id("number", "boost_target"), 0)}
        </div>
        <p class="muted small xp">${e.controlsNote}</p>
      </div>
      ${this._weeklyPlanner(t, d)}
      <div class="card">
        <h2>${t.hp.settingsTitle}</h2>
        <div class="setting-block">
          <span class="setting-name">${t.hp.mode}</span>
          ${this._segmented(id("select", "mode"), t.modes)}
          <p class="muted small xp">${e.modeNotes[m] || e.modeNotes.read}</p>
        </div>
        ${this._hass.states[id("select", "car")] ? `
        <div class="setting">
          <span class="setting-name">${e.car}</span>
          ${this._carSelect(t, id("select", "car"))}
        </div>
        <p class="muted small xp">${e.carNote}</p>` : ""}
        <div class="setting-block">
          <span class="setting-name">${e.profile}</span>
          ${this._segmented(id("select", "profile"), e.profiles)}
        </div>
        <div class="setting">
          <span class="setting-name">${e.nightAmps}</span>
          ${this._stepper(t, id("number", "night_amps"), 0)}
        </div>
        <div class="setting">
          <span class="setting-name">${e.keepWeekly}</span>
          ${this._switchButton(id("switch", "keep_weekly"), e.keepWeekly)}
        </div>
        <p class="muted small xp">${e.keepWeeklyNote}</p>
        <div class="setting">
          <span class="setting-name">${e.solarSkip}</span>
          ${this._stepper(t, id("number", "solar_skip_kwh"), 0)}
        </div>
        <p class="muted small xp">${e.solarSkipNote}</p>
        ${this._hass.states[id("number", "solar_start_offset")] ? `
        <div class="setting">
          <span class="setting-name">${e.solarStart}</span>
          ${this._stepper(t, id("number", "solar_start_offset"), 1)}
        </div>
        <p class="muted small xp">${e.solarStartNote}</p>` : ""}
        ${[["solar_max_amps", e.solarMax, e.solarMaxNote], ["solar_drop_delay", e.solarDrop, e.solarDropNote],
           ["spike_delay", e.spikeDelay, e.spikeDelayNote], ["import_threshold", e.importThreshold, e.importThresholdNote]]
          .filter(([k]) => this._hass.states[id("number", k)]).map(([k, name, note]) => `
        <div class="setting">
          <span class="setting-name">${name}</span>
          ${this._stepper(t, id("number", k), 0)}
        </div>
        <p class="muted small xp">${note}</p>`).join("")}
        ${this._hass.states[id("number", "battery_first")] ? `
        <div class="setting">
          <span class="setting-name">${e.batteryFirst}</span>
          ${this._stepper(t, id("number", "battery_first"), 0)}
        </div>
        <p class="muted small xp">${e.batteryFirstNote}</p>` : ""}
        <p class="muted small xp">${e.settingsNote}</p>
      </div>`;
  }

  // The car on a charger (v0.17.0): the guest shown in the page's language.
  _carSelect(t, entityId) {
    const st = this._hass.states[entityId];
    if (!st) return "";
    const label = (o) => (o === GUEST_CAR ? t.ev.guest : o);
    return `<select class="time" data-time-entity="${entityId}" aria-label="${this._esc(t.ev.car)}">
      ${(st.attributes.options || []).map((o) => `<option value="${this._esc(o)}" ${o === st.state ? "selected" : ""}>${this._esc(label(o))}</option>`).join("")}
    </select>`;
  }

  _carName(t, name) {
    return name === GUEST_CAR ? t.ev.guest : name;
  }

  // ``chartOnly`` (v0.80.0, the charge plan card's "Chart only"): the
  // title and the chart with its readout and legend, no lines or tiles.
  _evPlanCard(t, d, chartOnly = false) {
    const e = t.ev;
    const st = this._hass.states[this._chargePlanId(d)];
    if (!st) return "";
    const a = st.attributes;
    if (a.mode === "read") {
      const excluded = a.fuse_mode && a.fuse_mode !== "none" ? `<p class="muted small">${e.priority.excluded}</p>` : "";
      return `<div class="card"><h2>${e.title}</h2><p class="muted">${e.readNote}</p>${excluded}</div>`;
    }
    const chart = this._evChart(t, a);
    if (chartOnly) {
      return `<div class="card"><h2>${e.title} <span class="shadow">${t.modes[a.mode] || ""}</span></h2>
        ${chart || `<p class="muted">${this._noPricesText(t, this._hass.states[PRICE])}</p>`}</div>`;
    }
    const control = a.mode === "control";
    const now = e.states[st.state] || e.states.idle;
    const reason = e.reasons[a.reason] || "";
    const amps = (v) => `${this._num(Number(v) || 0, 0)} A`;
    // Short (v0.78.0): "Charger off" / "Charger 10 A".
    const action = Number(a.current_a) > 0
      ? (control ? e.sets : e.wouldSet).replace("{a}", amps(a.current_a))
      : (control ? e.sets : e.wouldSet).replace("{a}", e.off);
    const stats = [
      ...(a.car ? [[e.car, this._esc(this._carName(t, a.car))]] : []),
      [e.carLevel, this._hasPrice(a.car_soc) ? `${this._num(Number(a.car_soc), 0)} %` : "–"],
      [e.target, this._hasPrice(a.target_soc) ? `${this._num(Number(a.target_soc), 0)} %` : "–"],
      [e.needed, this._hasPrice(a.needed_kwh) ? `${this._num(Number(a.needed_kwh), 1)} kWh` : "–"],
      [e.planned, `${(a.planned_hours || []).length} h · ${this._num(Number(a.planned_kwh) || 0, 1)} kWh`],
      [e.readyByShort, a.deadline ? this._untilLabel(a.deadline) : "–"],
      [e.charger, a.connected === false ? e.noCar
        : a.charger_state ? this._deviceStateText(t, "ev_charger", a.charger_state)
        : this._esc(a.charger_status || (e.control[a.control] || "–"))],
      [e.wants, amps(a.want_a)],
    ];
    const tripped = ["hard_trip", "stopped", "hold", "invalid_data_stop"].includes(a.fuse_state);
    if (a.fuse_mode === "display") {
      if (a.fuse_would_a !== null && a.fuse_would_a !== undefined) {
        stats.push([e.fuseWould, tripped ? e.trip : amps(a.fuse_would_a)]);
      }
    } else if (a.fuse_mode === "adjust") {
      // v0.75.1: what the main fuse leaves this charger (its ceiling,
      // fuse_would_a), not the current it is set to: a charger that waits
      // for cheaper hours is set to 0 A while the fuse has room.
      const ceiling = a.fuse_would_a;
      const known = ceiling !== null && ceiling !== undefined;
      stats.push([e.fuseAllows, tripped && !(Number(ceiling) > 0) ? e.trip : known ? amps(ceiling) : "–"]);
    }
    const priority = this._priorityText(t, a);
    if (priority) stats.push([e.priority.title, priority]);
    const charged = this._hass.states[this._hpId(d, "sensor", "charged_today")];
    if (charged && this._hasPrice(charged.state)) {
      stats.push([e.chargedToday, `${this._num(Number(charged.state), 1)} kWh`]);
    }
    if (Number(a.solar_hours) > 0) stats.push([t.hp.solarHours, `${this._num(Number(a.solar_hours), 0)} h`]);
    return `
      <div class="card">
        <h2>${e.title} <span class="shadow">${t.modes[a.mode] || ""}</span></h2>
        <div class="plan-now">
          <b>${now}</b>
          ${reason ? `<span class="plan-label">· ${reason}</span>` : ""}
        </div>
        ${a.reason === "no_car" && (a.planned_hours || []).length
          ? `<p class="muted small">${e.plugInPlan.replace("{at}", this._untilLabel(a.planned_hours[0]))}</p>` : ""}
        <p class="muted small">${action}</p>
        ${this._solarLine(e, a)}
        ${a.solar_skip ? `<p class="muted small">${e.reserve}</p>` : ""}
        ${a.fuse_gave_way ? `<p class="muted small">${e.priority.gaveWay}</p>` : ""}
        ${chart}
        <div class="stats">
          ${stats.map(([label, value]) => `<div><span>${label}</span><b>${value}</b></div>`).join("")}
        </div>
      </div>`;
  }

  // The charge plan as a price chart (v0.31.0), like the Overview's.
  // Planned charging filled purple (yellow on solar), the cheapest hours
  // only outlined, the sunny-day reserve striped. Since v0.33.0 it covers
  // the same 24 hours as the heat pump schedule, unpublished hours hatched.
  _evChart(t, a) {
    const e = t.ev;
    const hours = Array.isArray(a.hours) ? a.hours : [];
    const byHour = a.planned_kwh_by_hour && typeof a.planned_kwh_by_hour === "object" ? a.planned_kwh_by_hour : {};
    const kwhAt = (start) => {
      const ms = new Date(start).getTime();
      const key = Object.keys(byHour).find((k) => new Date(k).getTime() === ms);
      return key ? Number(byHour[key]) || 0 : 0;
    };
    const cols = hours.map((h) => {
      const kind = h.charge ? (Number(h.surplus_kwh) > 0 ? "solar" : "charge") : h.cheapest ? "cheap" : "";
      return {
        start: h.start, price: h.price, ev: h.charge ? kwhAt(h.start) : 0, kind, reserve: !!h.reserve,
        planLabel: kind === "solar" ? e.readSolar : kind === "charge" ? e.legendCharge : kind === "cheap" ? e.legendCheap : "",
      };
    });
    const has = (k) => cols.some((c) => c.kind === k);
    const legend = [
      has("charge") || !has("solar") ? `<span><i class="dot a-charge"></i>${e.legendCharge}</span>` : "",
      has("solar") ? `<span><i class="dot a-solar"></i>${t.hp.legendSolar}</span>` : "",
      has("cheap") ? `<span><i class="dot plan-cheap"></i>${e.legendCheap}</span>` : "",
      a.deadline ? `<span><i class="dot ready"></i>${e.chartEnds.replace("{at}", this._untilLabel(a.deadline))}</span>` : "",
      this._unknownLegend(t, cols),
    ].join("");
    // Every known hour is shown (v0.32.0, was cut at the ready time); the
    // ready time is a green line where it falls.
    const ready = a.deadline ? { at: a.deadline, label: e.readyMark.replace("{at}", this._untilLabel(a.deadline)) } : null;
    return this._planChart(t, cols, legend, ready);
  }

  // A heat pump's schedule as a price chart (v0.31.0): run hours filled
  // purple (yellow on solar), hours held back by the outdoor limit outlined.
  _hpChart(t, a, color = null) {
    const h = t.hp;
    // Control: "Will run"; Shadow: "Would run" (v0.39.0).
    const runLabel = a.mode === "control" ? h.legendWillRun : h.legendRun;
    // Eco only (v0.41.0): no run hours, only the prices and the Eco hours.
    const usesSchedule = a.schedule_used !== false;
    const cols = a.hours.map((hour) => {
      const run = usesSchedule ? Number(hour.run) || 0 : 0;
      const blocked = usesSchedule && !run && Number(hour.scheduled) > 0;
      const kind = run > 0 ? (Number(hour.surplus_kwh) > 0 ? "solar" : "charge") : blocked ? "blocked" : "";
      return {
        start: hour.start, price: hour.price, kind, eco: hour.eco === true, ecoColor: color,
        planLabel: kind === "solar" ? h.legendSolar : kind === "charge" ? runLabel : kind === "blocked" ? h.legendBlocked : "",
      };
    });
    const has = (k) => cols.some((c) => c.kind === k);
    if (cols.some((c) => c.eco)) cols.forEach((c) => { c.ecoShown = true; });
    const legend = [
      usesSchedule ? `<span><i class="dot a-charge"></i>${runLabel}</span>` : "",
      has("solar") ? `<span><i class="dot a-solar"></i>${h.legendSolar}</span>` : "",
      has("blocked") ? `<span><i class="dot plan-blocked"></i>${h.legendBlocked}</span>` : "",
      cols.some((c) => c.eco) ? `<span><i class="dot eco"${color ? ` style="background:${color}"` : ""}></i>${this._eco(h.legendEco)}</span>` : "",
      this._unknownLegend(t, cols),
    ].join("");
    return this._planChart(t, cols, legend);
  }

  // A device's plan over the prices (v0.31.0), in the Overview chart's
  // design: bar height = the hour's price, colour = what the device does,
  // tap or hover to read. ``cols``: start, price, kind (charge / solar /
  // cheap / blocked / ""), planLabel, optional ev (kWh) and reserve.
  // ``ready`` (v0.32.0): { at, label }, a green line at that time.
  _planChart(t, cols, legend, ready = null) {
    // One scale over every day the plan has (v0.88.0), also when cut.
    const all = cols;
    // A dashboard card set to today only (v0.53.0): the hours left today.
    if (this._range === "today") {
      const today = this._isoDay(new Date());
      cols = cols.filter((c) => this._isoDay(new Date(c.start)) === today);
    }
    if (!cols.length) return "";
    const priceState = this._hass.states[PRICE];
    const unit = (priceState && priceState.attributes.unit_of_measurement) || "";
    const scale = this._priceScale(cols, all);
    const selIdx = this._selected(cols, unit, 0);
    const step = cols.length > 24 ? 4 : 3;
    const kindCls = { charge: "a-charge", solar: "a-solar", cheap: "plan-cheap", blocked: "plan-blocked" };
    // The ready time's column and where in that hour it falls (v0.32.0).
    let readyIdx = -1;
    let readyFrac = 0;
    if (ready) {
      const pos = (new Date(ready.at).getTime() - new Date(cols[0].start).getTime()) / 3600e3;
      if (pos >= 0 && pos <= cols.length) {
        readyIdx = Math.min(cols.length - 1, Math.floor(pos));
        readyFrac = pos - readyIdx;
      }
    }
    const tick = (c) => new Date(c.start).getHours() % step === 0;
    const bars = this._priceBars(t, cols, unit, selIdx, scale, tick, (c, idx, height, hasPrice, style) => {
      const cls = [
        "np-bar", kindCls[c.kind] || "", c.reserve ? "reserve" : "",
        hasPrice ? "" : "unknown", idx === 0 ? "now" : "",
      ].filter(Boolean).join(" ");
      return `<div class="${cls}" style="${style}"></div>
          ${c.eco ? `<i class="np-eco"${c.ecoColor ? ` style="background:${c.ecoColor}"` : ""}></i>` : ""}
          ${idx === readyIdx ? `<div class="np-ready${readyIdx > cols.length * 0.7 ? " flip" : ""}"
            style="left:calc(${(readyFrac * 100).toFixed(1)}% - ${readyFrac === 0 ? 2.5 : readyFrac === 1 ? -0.5 : 1}px)"
            aria-hidden="true"><span>${ready.label}</span></div>` : ""}`;
    });
    return this._priceChart(t, cols, unit, selIdx, scale, { cls: " plan-chart", bars, legend });
  }

  /* ---------- the price chart's parts (v0.60.0) ---------- */
  // One price chart for the Overview (_priceCard), a past day
  // (_priceDayCard) and the device charts (_planChart): the scale, the
  // dashed max / mid / min lines, the columns with their tap target, title
  // and hour tick, and the readout. Each caller only says what a bar looks
  // like and what sits around it.

  // The bars' scale: the known prices, their range and a bar's height (%).
  // v0.88.0: a fixed axis from 0 to the ceiling (``CEILING``), raised in
  // whole steps only by a higher price in ``scaleCols`` (the columns shown
  // and the other day, so Today and Tomorrow share one scale); the raised
  // top line is orange with an arrow. Before, the axis ran from the day's
  // lowest to its highest price, so a cheap day looked as tall as a dear one.
  _priceScale(cols, scaleCols = cols) {
    const prices = (list) => list.map((c) => c.price).filter((v) => this._hasPrice(v)).map(Number);
    const known = prices(cols);
    const min = known.length ? Math.min(...known) : 0;
    const max = known.length ? Math.max(...known) : 0;
    const st = this._hass && this._hass.states[CEILING];
    const green = this._greenLine();
    // v0.90.0: the green line always fits: a line above the ceiling lifts it.
    const cap = st ? Number(st.state) : NaN;
    const base = Number.isFinite(cap) && cap > 0 ? cap : DEFAULT_CEILING;
    const scale = chartScale(known.concat(prices(scaleCols)), Math.max(base, green));
    const t = this._t ? this._t() : TEXT.en;
    const digits = (v) => (Number.isInteger(v) ? 0 : Number.isInteger(Math.round(v * 1e6) / 1e5) ? 1 : 2);
    const near = (v) => green > 0 && Math.abs(v - green) < 1e-6;
    const greenLine = !known.length || !(green > 0) ? "" : `
      <div class="np-gridline green" style="bottom:${scale.pct(green).toFixed(1)}%">
        <span class="np-axis">${this._num(green, digits(green))}</span>
      </div>`;
    const axis = !known.length ? "" : scale.lines.filter((v) => !near(v) || (scale.raised && v === scale.top)).map((v) => {
      const raised = scale.raised && v === scale.top;
      const cls = ["np-gridline", raised ? "raised" : "", v === 0 && scale.floor < 0 ? "zero" : ""].filter(Boolean).join(" ");
      const label = this._num(v, digits(v));
      return `
      <div class="${cls}" style="bottom:${scale.pct(v).toFixed(1)}%">
        <span class="np-axis"${raised ? ` title="${t.scaleRaised.replace("{v}", label)}"` : ""}>${raised ? `▲ ${label}` : label}</span>
      </div>`;
    }).join("") + greenLine;
    return { ...scale, known, min, max, axis, green };
  }

  // The green line's price (v0.90.0), 0 when none is set.
  _greenLine() {
    const st = this._hass && this._hass.states[GREEN_LINE];
    const v = st ? Number(st.state) : 0;
    return Number.isFinite(v) && v > 0 ? v : 0;
  }

  // A bar from the zero line to its price (v0.88.0): up for a price above
  // 0, down for one below; at least a sliver so a price near 0 shows. An
  // hour without a price fills the column (its hatched placeholder).
  _barStyle(scale, price) {
    if (!this._hasPrice(price)) return "height:100%";
    const v = Number(price);
    const z = scale.zero;
    const p = scale.pct(v);
    if (v >= 0) {
      const h = Math.max(v > 0 ? 2 : 1, p - z);
      return `height:${h.toFixed(1)}%${z > 0 ? `;position:relative;bottom:${z.toFixed(1)}%` : ""}`;
    }
    const h = Math.max(2, z - p);
    return `height:${h.toFixed(1)}%;position:relative;bottom:${Math.max(0, z - h).toFixed(1)}%;border-radius:2px 2px 4px 4px`;
  }

  // The tapped column (kept over redraws), else ``fallback``; the columns
  // are kept for the readout a tap shows.
  _selected(cols, unit, fallback) {
    const idx = cols.findIndex((c) => c.start === this._sel);
    this._cols = { cols, unit, home: fallback };
    return idx >= 0 ? idx : fallback;
  }

  // The columns: ``inner(c, idx, height, hasPrice, style)`` draws what is
  // in a column (``style``: the bar's height and place, ``_barStyle``),
  // ``tick(c, idx)`` says whether it shows its hour.
  _priceBars(t, cols, unit, selIdx, scale, tick, inner) {
    return cols.map((c, idx) => {
      const has = this._hasPrice(c.price);
      const height = has ? Math.round(scale.pct(Number(c.price))) : 100;
      const style = this._barStyle(scale, c.price);
      return `
        <div class="np-col${idx === selIdx ? " sel" : ""}" data-idx="${idx}"
          title="${c.quarter ? this._clock(new Date(c.start)) : `${this._hourLabel(c.start)}:00`} · ${has ? this._priceText(c.price, unit) : t.priceUnknown}">
          ${inner(c, idx, height, has, style)}
          <span class="np-tick">${tick(c, idx) ? this._hourLabel(c.start) : ""}</span>
        </div>`;
    }).join("");
  }

  // The readout, the chart (``cls`` on it, ``grid`` the price lines' inset,
  // ``extra`` drawn with the lines) and the legend.
  _priceChart(t, cols, unit, selIdx, scale, { cls = "", grid = "", extra = "", bars, legend }) {
    return `
      <div class="np-readout" data-readout>${this._readout(t, cols[selIdx], unit)}</div>
      <div class="np-chart${cls}">
        <div class="np-grid" aria-hidden="true"${grid ? ` style="${grid}"` : ""}>${scale.axis}${extra}</div>
        ${bars}
      </div>
      <div class="np-legend xp">${legend}</div>`;
  }

  // The charger's place when the fuse runs short (v0.28.0): "1 of 2 · high".
  _priorityText(t, a) {
    const p = t.ev.priority;
    if (!a.fuse_mode || a.fuse_mode === "none" || !a.priority_rank) return "";
    const fuse = this._hass.states[FUSE];
    const order = fuse && Array.isArray(fuse.attributes.priority_order) ? fuse.attributes.priority_order : [];
    const total = order.filter((r) => r.rank).length || a.priority_rank;
    return `${p.rank.replace("{n}", a.priority_rank).replace("{total}", total)} · ${this._priorityWhy(t, a.priority_why, a.priority_hours_left)}`;
  }

  _priorityWhy(t, why, hoursLeft) {
    const p = t.ev.priority;
    if (why === "deadline") {
      const h = Number(hoursLeft) || 0;
      return p.why.deadline.replace("{h}", h < 1 ? `${this._num(h * 60, 0)} min` : `${this._num(h, h < 10 ? 1 : 0)} h`);
    }
    return p.why[why] || "";
  }

  // A car's priority at the main fuse (v0.28.0), on the car's tab.
  _carSettingsCard(t, d) {
    const p = t.ev.priority;
    const id = this._hpId(d, "select", "priority");
    if (!this._hass.states[id]) return "";
    return `
      <div class="card">
        <h2>${p.title}</h2>
        <div class="setting">
          <span class="setting-name">${p.label}</span>
          ${this._segmented(id, p.options)}
        </div>
        <p class="muted small xp">${p.note}</p>
      </div>`;
  }

  // Solar surplus (v0.18.0, like EV Smart Charger): what there is, what a
  // start needs and what solar charging is about to do.
  _solarLine(e, a) {
    if (a.profile !== "solar_surplus" || a.spare_w === null || a.spare_w === undefined) return "";
    if (["stopped", "no_car", "boost", "planned"].includes(a.reason)) return "";
    const kw = (w) => `${this._num(Math.max(0, Number(w) || 0) / 1000, 1)} kW`;
    const parts = [];
    if (!(Number(a.solar_a) > 0)) {
      parts.push(e.solarLine.replace("{w}", kw(a.spare_w)).replace("{need}", kw(a.start_threshold_w)));
    }
    if (a.solar_pending && e.pending[a.solar_pending]) {
      parts.push(e.pending[a.solar_pending].replace("{s}", `${this._num(Number(a.solar_pending_s) || 0, 0)} s`));
    }
    if (a.hands_off) parts.push(e.handsOff);
    if (a.battery_first_active) {
      parts.push(e.batteryHolds.replace("{soc}", `${this._num(Number(a.battery_first) || 0, 0)} %`));
    }
    return parts.length ? `<p class="muted small">${parts.join(" · ")}</p>` : "";
  }

  // Overview (v0.16.0): the current per phase against the main fuse and the
  // room left for the chargers. Read only.
  _fuseCard(t) {
    const st = this._hass.states[FUSE];
    if (!st) return "";
    const f = t.fuse;
    const a = st.attributes;
    const fuse = Number(a.fuse_a) || 0;
    if (!fuse) return "";
    const phases = Array.isArray(a.phases) ? a.phases : [];
    const rows = phases.map((p) => {
      const grid = Number(p.grid_a);
      const known = p.grid_a !== null && p.grid_a !== undefined && Number.isFinite(grid);
      const pct = known ? Math.max(0, Math.min(100, (grid / fuse) * 100)) : 0;
      const ev = known ? Math.max(0, Math.min(pct, (Number(p.charger_a) / fuse) * 100)) : 0;
      const hot = known && grid > fuse;
      return `
        <div class="phase">
          <span>L${this._esc(p.phase)}</span>
          <div class="phase-bar${hot ? " hot" : ""}">
            <i style="width:${(pct - ev).toFixed(1)}%"></i><i class="ev" style="width:${ev.toFixed(1)}%"></i>
          </div>
          <b>${known ? `${this._num(grid, 1)} A` : "–"}</b>
        </div>`;
    }).join("");
    const room = a.room_a === null || a.room_a === undefined ? "–" : `${this._num(Number(a.room_a), 0)} A`;
    return `
      <div class="card">
        <h2>${f.title} <span class="shadow">${this._num(fuse, 0)} A</span></h2>
        ${a.valid ? rows : `<p class="muted">${f.noData}</p>`}
        <div class="np-legend xp">
          <span><i class="dot fuse-house"></i>${f.house}</span>
          <span><i class="dot a-charge"></i>${f.chargers}</span>
        </div>
        <div class="stats">
          <div><span>${f.room}</span><b>${room}</b></div>
          ${a.overloaded ? `<div><span>${f.status}</span><b>${f.overloaded}</b></div>` : ""}
          ${a.mode ? `<div><span>${f.mode}</span><b>${f.modes[a.mode] || a.mode}</b></div>` : ""}
        </div>
        ${a.hard_trip ? `<p class="muted small">${f.hardTrip}</p>` : ""}
        ${a.battery_self_balancing ? `<p class="muted small">${f.battery}</p>` : ""}
        ${this._fuseOrder(t, a)}
      </div>`;
  }

  // v0.28.0: the chargers in the order they keep their current; the last
  // one is lowered first. Shown from two chargers (or one excluded).
  _fuseOrder(t, a) {
    const f = t.fuse;
    const order = Array.isArray(a.priority_order) ? a.priority_order : [];
    if (order.length < 2) return "";
    const names = Object.fromEntries(this._devices().map((d) => [d.slug, d.name]));
    const rows = order.map((r) => {
      const plan = this._hass.states[`sensor.powerpilot_${r.slug}_charge_plan`];
      const pa = plan ? plan.attributes : {};
      const car = pa.car ? ` · ${this._esc(this._carName(t, pa.car))}` : "";
      const why = r.rank ? this._priorityWhy(t, r.why, pa.priority_hours_left) : f.excluded;
      return `<div><span>${r.rank ? `${r.rank}.` : "–"} ${this._esc(names[r.slug] || r.slug)}${car}</span><b>${why}</b></div>`;
    }).join("");
    return `
        <h3 class="sub">${f.order}</h3>
        <div class="stats">${rows}</div>
        <p class="muted small xp">${f.orderNote}</p>`;
  }

  // Only a device's own selects, only options they offer.
  async _selectOption(entityId, option) {
    // Only PowerPilot's own selects (v0.65.1: the price chart's resolution
    // was missing, so 15 min only flickered).
    if (!this._hass || !(SELECTS_OWN.includes(entityId) || this._isHpSetting(entityId, "select"))) return;
    const st = this._hass.states[entityId];
    if (!st || st.state === option || !(st.attributes.options || []).includes(option)) return;
    await this._hass.callService("select", "select_option", { entity_id: entityId, option });
  }

  // A ready time one option (15 min) earlier or later (v0.29.0).
  async _stepTime(entityId, dir) {
    const st = this._hass && this._hass.states[entityId];
    if (!st) return;
    const options = st.attributes.options || [];
    const i = options.indexOf(st.state);
    if (i < 0 || !options.length) return;
    await this._selectOption(entityId, options[(i + dir + options.length) % options.length]);
  }

  // "All days": every car-ready switch on, or off when all are on (v0.29.0).
  async _toggleAll(entityIds) {
    if (!this._hass) return;
    const ids = entityIds.filter((x) => this._hass.states[x] && this._isHpSetting(x, "switch"));
    if (!ids.length) return;
    const allOn = ids.every((x) => this._hass.states[x].state === "on");
    await this._hass.callService("switch", allOn ? "turn_off" : "turn_on", { entity_id: ids });
  }

  // Only a heat pump's own switches.
  async _toggle(entityId) {
    if (!this._hass || !(entityId === COVERS_EV || entityId === DEBUG_LOG || (entityId === VIEW_LOCK && this._admin())
      || NOTIFY_EVENTS.some((e) => entityId === `${NOTIFY_PREFIX}${e}`) || this._isHpSetting(entityId, "switch"))) return;
    const st = this._hass.states[entityId];
    if (!st) return;
    await this._hass.callService("switch", st.state === "on" ? "turn_off" : "turn_on", { entity_id: entityId });
  }

  _scheduleCard(t, d) {
    const h = t.hp;
    const st = this._hass.states[this._scheduleId(d)];
    if (!st) return "";
    const a = st.attributes;
    if (a.mode === "read" || !Array.isArray(a.hours) || !a.hours.length) {
      return `<div class="card"><h2>${h.title}</h2><p class="muted">${h.readNote}</p></div>`;
    }
    const chart = this._hpChart(t, a, this._deviceColor(d));
    const reason = h.reasons[a.reason] || "";
    return `
      <div class="card">
        <h2>${h.title} <span class="shadow">${t.modes[a.mode] || t.modes.shadow}</span></h2>
        ${(a.eco_now && a.eco_expensive) || a.schedule_used === false ? "" : `<div class="plan-now">
          <b>${a.mode === "control"
            ? (st.state === "run" ? h.willRun : h.willRest)
            : (st.state === "run" ? h.wouldRun : h.wouldRest)}</b>
          ${reason ? `<span class="plan-label">· ${reason}</span>` : ""}
        </div>`}
        ${this._ecoLine(t, a, ["on", "eco"].includes((this._hass.states[this._statusId(d)] || {}).state))}
        ${this._powerLine(t, a)}
        ${chart}
        ${a.schedule_used === false ? `<div class="stats">
          <div><span>${this._eco(h.ecoHoursToday)}</span><b>${(a.eco_hours || []).length} h</b></div>
          <div><span>${this._eco(h.ecoMax)}</span><b>${this._num(Number(a.eco_max_hours) || 0, 0)} h</b></div>
        </div>` : `<div class="stats">
          <div><span>${h.plannedUntil.replace("{until}", this._untilLabel(a.planned_until))}</span>
            <b>${this._num(Number(a.planned_hours) || 0, 1)} h</b></div>
          ${a.schedule_mode === "auto" ? `<div><span>${h.runHours}</span><b>${this._num(Number(a.run_hours) || 0, 0)} h</b></div>` : ""}
          ${Number(a.solar_hours) > 0 ? `<div><span>${h.solarHours}</span><b>${this._num(Number(a.solar_hours), 1)} h</b></div>` : ""}
        </div>`}
      </div>`;
  }

  /* ---------- devices ---------- */

  // Overview: one row per device; tap to open its tab.
  // Overview: what each device does and when it is planned to run (no
  // settings); tap a row to open the device's tab.
  _devicesCard(t, devices) {
    if (!devices.length) return "";
    return `
      <div class="card">
        <h2>${t.devices}</h2>
        ${devices.map((d) => {
          const run = this._plannedRun(t, d);
          return `
          <button class="device-row" data-open-device="${this._esc(d.slug)}">
            ${this._colorDot(d)}
            <ha-icon icon="${DEVICE_ICONS[d.type] || DEVICE_ICONS.other}"
              style="color:${DEVICE_COLORS[d.type] || DEVICE_COLORS.other}"></ha-icon>
            <span class="device-name">${this._esc(d.name)}
              <small>${run ? this._eco(run.text) : t.deviceTypes[d.type] || ""}</small>
              ${run && run.strip ? run.strip : ""}</span>
            <span class="device-state">${this._eco(this._deviceStateText(t, d.type, d.status, d.eco))}</span>
            <b>${this._power(d.power_w)}</b>
          </button>`;
        }).join("")}
      </div>`;
  }

  // When a device is planned to run: heat pump (shadow schedule) or EV
  // charger (charge plan). Null when it has no plan.
  _plannedRun(t, d) {
    const h = t.hp;
    if (d.type === "battery") {
      const plan = this._hass.states[PLAN];
      // With the strategy (v0.43.0).
      const strat = this._hass.states[STRATEGY];
      const name = strat && t.strategies[strat.state] ? t.strategies[strat.state] : "";
      if (plan && t.action[plan.state]) return { text: `${t.planNow}: ${this._actionName(t, plan.state, this._hourNow(plan.attributes))}${name ? ` · ${name}` : ""}` };
      // v0.69.0: the inverter's AI with the profile in use.
      const profile = this._hass.states[PROFILE];
      if (strat && strat.state === "inverter") {
        return { text: profile && profile.state && !["unknown", "unavailable"].includes(profile.state) ? `${name} · ${profile.state}` : name };
      }
      return null;
    }
    if (d.type === "solar") {
      const st = this._hass.states[this._statusId(d)];
      const v = st ? st.attributes.forecast_today_kwh : null;
      return v === null || v === undefined ? null : { text: `${t.forecastToday}: ${this._num(Number(v), 1)} kWh` };
    }
    if (d.type === "heat_pump") {
      const st = this._hass.states[this._scheduleId(d)];
      const a = st ? st.attributes : null;
      if (!a || a.mode === "read" || !Array.isArray(a.hours) || !a.hours.length) return null;
      // Eco hours (v0.35.0).
      const eco = a.eco_now ? h.ecoNow : this._ecoRanges(a.eco_hours);
      const ecoText = eco ? (a.eco_now ? eco : h.ecoHours.replace("{hours}", eco)) : "";
      if (a.schedule_used === false) {
        // Eco only (v0.41.0): it runs every hour; show the Eco hours.
        if (!ecoText) return null;
        return { text: ecoText, strip: this._miniStrip(a.hours.map((x) => [x.start, x.eco ? 1 : 0]), "eco", this._deviceColor(d)) };
      }
      const next = a.hours.find((x) => Number(x.run) > 0);
      const total = `${this._num(Number(a.planned_hours) || 0, 1)} h · ${h.plannedUntil
        .replace("{until}", this._untilLabel(a.planned_until))}`;
      let text = next ? `${total} · ${h.next.replace("{time}", `${this._hourLabel(next.start)}:00`)}` : h.notPlanned;
      if (ecoText) text += ` · ${ecoText}`;
      return { text, strip: this._miniStrip(a.hours.map((x) => [x.start, Number(x.run) || 0])) };
    }
    if (d.type === "ev_charger") {
      // What happens, in a few words (v0.74.0), and the planned hours.
      const own = this._hass.states[this._chargePlanId(d)];
      const planned = own && own.attributes.mode !== "read" && Array.isArray(own.attributes.planned_hours)
        ? own.attributes.planned_hours : [];
      const now = Date.now();
      const ahead = planned.filter((x) => new Date(x).getTime() + 3600e3 > now);
      const text = this._esc(this._chargerLine(t, d));
      if (!ahead.length) return { text };
      const set = new Set(ahead.map((x) => Math.floor(new Date(x).getTime() / 3600e3)));
      const start = new Date(); start.setMinutes(0, 0, 0);
      const last = Math.max(...set);
      const cells = [];
      for (let k = Math.floor(start.getTime() / 3600e3); k <= last && cells.length < 48; k++) {
        cells.push([new Date(k * 3600e3).toISOString(), set.has(k) ? 1 : 0]);
      }
      return { text, strip: this._miniStrip(cells, "ev", this._deviceColor(d)) };
    }
    if (d.type === "car") {
      // A car (v0.17.0): its level and the charger it is on.
      const st = this._hass.states[this._statusId(d)];
      const a = st ? st.attributes : {};
      const parts = [];
      if (this._hasPrice(a.level)) parts.push(`${this._num(Number(a.level), 0)} %`);
      const on = Array.isArray(a.chargers) ? a.chargers : [];
      const names = this._devices().filter((x) => on.includes(x.slug)).map((x) => this._esc(x.name));
      parts.push(names.length ? t.ev.onCharger.replace("{names}", names.join(", ")) : t.ev.carNone);
      return { text: parts.join(" · ") };
    }
    return null;
  }

  // Overview (v0.15.0): the devices PowerPilot runs on automation (Shadow
  // for now, nothing is sent), what they draw now and when they run. Read
  // only, like the rest of the Overview.
  // The mode select that puts a device on automation (v0.20.0): heat pumps
  // and chargers have their own, the home battery the battery mode.
  _autoModeEntity(d) {
    if (d.type === "heat_pump" || d.type === "ev_charger") return this._hpId(d, "select", "mode");
    if (d.type === "battery") return MODE;
    return null;
  }

  // On / off for automation from the Overview (v0.20.0, the user's
  // exception to "no controls on the Overview"): off = Read, on = the mode
  // the device had before it was turned off (Shadow by default; a charger
  // that was in Control goes back to Control). Only PowerPilot's own mode
  // selects are changed; Control itself is carried out by the hub.
  async _autoToggle(slug) {
    const d = this._devices().find((x) => x.slug === slug);
    const entityId = d && this._autoModeEntity(d);
    const st = entityId && this._hass && this._hass.states[entityId];
    if (!st) return;
    const options = st.attributes.options || [];
    const key = `${AUTO_MODE_KEY}${slug}`;
    if (st.state !== "read") {
      try { window.localStorage.setItem(key, st.state); } catch (err) { /* no storage */ }
      if (options.includes("read")) {
        await this._hass.callService("select", "select_option", { entity_id: entityId, option: "read" });
      }
      return;
    }
    let back = "shadow";
    try { back = window.localStorage.getItem(key) || "shadow"; } catch (err) { /* no storage */ }
    if (!options.includes(back)) back = "shadow";
    if (options.includes(back)) {
      await this._hass.callService("select", "select_option", { entity_id: entityId, option: back });
    }
  }

  _autoCard(t, devices) {
    if (!devices.length) return "";
    const a = t.auto;
    const modeOf = (d) => {
      const entityId = this._autoModeEntity(d);
      const st = entityId && this._hass.states[entityId];
      return st ? st.state : null;
    };
    const labelOf = (d) => {
      const mode = modeOf(d);
      if (mode === "control") return a.control;
      if (mode === "shadow") return a.shadow;
      return null;
    };
    // Every device that can be on automation gets a row with its switch.
    const can = devices.filter((d) => modeOf(d) !== null);
    const rest = devices.filter((d) => modeOf(d) === null && d.type !== "solar" && d.type !== "car");
    if (!can.length) {
      return `<div class="card"><h2>${a.title}</h2><p class="muted">${a.none}</p></div>`;
    }
    const auto = can.filter((d) => labelOf(d));
    // Power drawn by the automated devices; a charging battery draws, a
    // discharging one gives (shown, not added).
    const drawn = auto.reduce((sum, d) => {
      const w = Number(d.power_w);
      if (!Number.isFinite(w) || (d.type === "battery" && d.status !== "charging")) return sum;
      return sum + Math.max(0, w);
    }, 0);
    const rows = can.map((d) => {
      const label = labelOf(d);
      const on = modeOf(d) !== "read";
      const run = label ? this._plannedRun(t, d) : null;
      // On a phone the state goes under the name (v0.74.0, CSS).
      const state = this._eco(this._deviceStateText(t, d.type, d.status, d.eco));
      let solar = "";
      const solarOf = d.type === "heat_pump" ? this._scheduleId(d) : d.type === "ev_charger" ? this._chargePlanId(d) : null;
      if (label && solarOf) {
        const st = this._hass.states[solarOf];
        const h = st ? Number(st.attributes.solar_hours) : 0;
        if (h > 0) solar = ` · ${a.onSolar.replace("{h}", this._num(h, 1))}`;
      }
      return `
        <div class="auto-row${on ? "" : " off"}">
          <button class="device-row" data-open-device="${this._esc(d.slug)}">
            ${this._colorDot(d)}
            <ha-icon icon="${DEVICE_ICONS[d.type] || DEVICE_ICONS.other}"
              style="color:${DEVICE_COLORS[d.type] || DEVICE_COLORS.other}"></ha-icon>
            <span class="device-name">${this._esc(d.name)} <span class="shadow">${label || a.readOnly}</span>
              <small class="state-line">${state}</small>
              <small>${run ? this._eco(run.text) : ""}${solar}</small>
              ${run && run.strip ? run.strip : ""}</span>
            <span class="device-state">${state}</span>
            <b>${this._power(d.power_w)}</b>
          </button>
          <button class="toggle ${on ? "on" : ""}" data-auto-toggle="${this._esc(d.slug)}" role="switch"
            aria-checked="${on}" aria-label="${this._esc(a.toggle.replace("{name}", d.name))}"><i></i></button>
        </div>`;
    }).join("");
    return `
      <div class="card">
        <h2>${a.title}</h2>
        <p class="muted">${auto.length
          ? a.summary.replace("{n}", auto.length).replace("{power}", this._power(drawn))
          : a.allOff}</p>
        ${rows}
        <p class="muted small xp">${a.toggleNote}</p>
        ${rest.length ? `<p class="muted small">${a.readOnly}: ${rest.map((d) => this._esc(d.name)).join(", ")}</p>` : ""}
      </div>`;
  }

  // Solar tab (v0.15.0): used at home today and the surplus ahead.
  _solarValueCard(t) {
    const house = this._hass.states[HOUSE];
    if (!house) return "";
    const h = house.attributes;
    const s = t.solarValue;
    const price = this._hass.states[PRICE];
    const unit = (price && price.attributes.unit_of_measurement) || "";
    const money = unit.split("/")[0] || "";
    const kr = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 2)}${money ? ` ${money}` : ""}` : "–");
    const kwh = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 1)} kWh` : "–");
    const today = h.solar_today || {};
    const tiles = [];
    if (h.has_grid) {
      tiles.push([s.usedToday, `${kwh(today.self_use_kwh)} · ${kr(today.self_use_value)}`]);
    }
    const sur = h.solar_surplus_today;
    if (sur && Number(sur.kwh) > 0) {
      tiles.push([s.surplus, s.surplusWorth.replace("{kwh}", this._num(Number(sur.kwh), 1))
        .replace("{sold}", kr(sur.export_value)).replace("{used}", kr(sur.self_use_value))]);
    }
    const buy = price ? Number(price.state) : NaN;
    const now = this._hasPrice(h.export_price) && Number.isFinite(buy)
      ? s.priceNow.replace("{buy}", this._priceText(buy, unit)).replace("{sell}", this._priceText(h.export_price, unit))
      : "";
    if (!tiles.length && !now) return "";
    return `
      <div class="card">
        <h2>${s.title}</h2>
        ${now ? `<p class="muted">${now}</p>` : ""}
        <div class="tiles">
          ${tiles.map(([label, value]) => `<div class="tile"><span>${label}</span><b>${value}</b></div>`).join("")}
        </div>
        <p class="muted small xp">${s.note}</p>
      </div>`;
  }

  // Solar tab (v0.85.0): the forecast against what the panels produced,
  // the last 14 days, what was learnt and the switch for the correction.
  _solarLearnCard(t) {
    const house = this._hass.states[HOUSE];
    const L = house && house.attributes.solar_learning;
    if (!L) return "";
    const s = t.solarLearn;
    const kwh = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 1)} kWh` : "–");
    const days = (Array.isArray(L.recent) ? L.recent : []).slice(-14);
    let chart = "";
    if (days.length) {
      const top = Math.max(0.1, ...days.flatMap((d) => [Number(d.forecast) || 0, Number(d.actual) || 0])) * 1.1;
      const many = days.length > 7;
      const lang = (this._hass && this._hass.language) || "en";
      const dayName = (iso) => {
        const d = this._dateOf(String(iso).slice(0, 10));
        const wd = d.toLocaleDateString(lang, { weekday: "short" }).replace(/\.$/, "");
        const name = `${wd.charAt(0).toUpperCase()}${wd.slice(1)}`;
        return many ? `${name}<br>${d.getDate()}` : `${name} ${d.getDate()}`;
      };
      const cols = days.map((d) => {
        const f = Math.max(2, (Number(d.forecast) / top) * 100);
        const a = Math.max(2, (Number(d.actual) / top) * 100);
        return `
        <div class="hcol">
          <div class="hbody"><div class="hpos">
            <i class="hb slf" style="height:${f.toFixed(1)}%" title="${s.forecast} ${kwh(d.forecast)}"></i>
            <i class="hb sla" style="height:${a.toFixed(1)}%" title="${s.actual} ${kwh(d.actual)}"></i>
          </div></div>
          <span>${dayName(d.date)}</span>
        </div>`;
      }).join("");
      chart = `
        <div class="hchart${many ? " many" : ""}">${cols}</div>
        <div class="np-legend">
          <span><i class="dot slf"></i>${s.forecast}</span>
          <span><i class="dot sla"></i>${s.actual}</span>
        </div>`;
    }
    let verdict;
    if (!L.enabled) verdict = s.off;
    else if (!this._hasPrice(L.factor)) verdict = s.learning.replace("{n}", Math.max(1, Number(L.needs_days) || 1));
    else {
      const pct = Math.round((Number(L.factor) - 1) * 100);
      verdict = Math.abs(pct) < 3 ? s.right
        : pct > 0 ? s.low.replace("{pct}", this._num(pct, 0)) : s.high.replace("{pct}", this._num(-pct, 0));
    }
    const tile = (label, corrected, raw) => {
      if (!this._hasPrice(raw)) return "";
      const changed = this._hasPrice(corrected) && Math.abs(Number(corrected) - Number(raw)) >= 0.05;
      return `<div class="tile"><span>${label}</span><b>${kwh(changed ? corrected : raw)}</b>${
        changed ? `<small class="muted">${s.raw.replace("{kwh}", kwh(raw))}</small>` : ""}</div>`;
    };
    const tiles = tile(s.today, L.today_corrected, L.today_raw) + tile(s.tomorrow, L.tomorrow_corrected, L.tomorrow_raw);
    return `
      <div class="card" data-part="solar-learn">
        <h2>${s.title}</h2>
        <p class="muted">${verdict}</p>
        ${chart}
        ${tiles ? `<div class="tiles">${tiles}</div>` : ""}
        ${this._hass.states[SOLAR_LEARNING] ? `
        <div class="setting">
          <span class="setting-name">${s.switch}</span>
          ${this._switchButton(SOLAR_LEARNING, s.switch)}
        </div>` : ""}
        <p class="muted small xp">${s.note}</p>
      </div>`;
  }

  // The monthly report (v0.85.0): what PowerPilot saved per device in a
  // month. This month comes from the sensor, earlier months from
  // `powerpilot/month`.
  _monthReport() {
    const st = this._hass.states[MONTH];
    if (!st) return null;
    const a = st.attributes;
    const months = Array.isArray(a.months) && a.months.length ? a.months : [a.month];
    const key = this._month && months.includes(this._month) ? this._month : a.month;
    if (key === a.month) {
      return { key, months, report: {
        month: a.month, total: Number(st.state), battery: a.battery, devices: a.devices || [],
        solar_value: a.solar_value, since: a.since, days: a.days || [], unit: st.attributes.unit_of_measurement,
      } };
    }
    const known = (this._months || {})[key];
    if (!known || (!known.data && !known.loading)) this._loadMonth(key);
    return { key, months, report: known && known.data ? known.data : null };
  }

  async _loadMonth(key) {
    this._months = this._months || {};
    if (this._months[key] && this._months[key].loading) return;
    this._months[key] = { loading: true };
    try {
      const data = await this._hass.callWS({ type: "powerpilot/month", month: key });
      this._months[key] = { data };
    } catch (err) {
      this._months[key] = { data: null, error: true };
    }
    if (this._month === key || this._monthView === "year") {
      this._key = "";
      this._render();
    }
  }

  _monthName(key, withYear = true) {
    const [y, m] = String(key || "").split("-").map(Number);
    if (!y || !m) return key || "";
    const lang = (this._hass && this._hass.language) || "en";
    const d = new Date(y, m - 1, 1);
    const text = d.toLocaleDateString(lang, withYear ? { month: "long", year: "numeric" } : { month: "long" });
    return `${text.charAt(0).toUpperCase()}${text.slice(1)}`;
  }

  _monthCard(t) {
    const got = this._monthReport();
    if (!got) return "";
    const m = t.month;
    const { key, months, report } = got;
    const st = this._hass.states[MONTH];
    const money = (report && report.unit) || (st && st.attributes.unit_of_measurement) || "";
    const kr = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 0)}${money ? ` ${money}` : ""}` : "–");
    // v0.89.0: Month / Year, and arrows through the months offered
    // (newest first) in place of the dropdown.
    const year = this._monthView === "year";
    const toggle = `
      <div class="segmented month-view">
        <button data-month-view="month" class="${year ? "" : "on"}">${m.viewMonth}</button>
        <button data-month-view="year" class="${year ? "on" : ""}">${m.viewYear}</button>
      </div>`;
    const years = [...new Set(months.map((k) => k.slice(0, 4)))];
    const yearKey = this._monthYear && years.includes(this._monthYear) ? this._monthYear : key.slice(0, 4);
    const pos = year ? years.indexOf(yearKey) : months.indexOf(key);
    const list = year ? years : months;
    const arrow = (step, icon, label) => {
      const to = list[pos - step];
      return `<button class="month-step" ${to ? `data-month-step="${to}"` : "disabled"} aria-label="${label}"><ha-icon icon="${icon}"></ha-icon></button>`;
    };
    const nav = `
      <div class="month-nav">
        ${arrow(-1, "mdi:chevron-left", m.previous)}
        <b>${year ? yearKey : this._monthName(key)}</b>
        ${arrow(1, "mdi:chevron-right", m.next)}
      </div>`;
    const head = `<div class="price-head"><h2>${m.title}</h2></div>${toggle}${nav}`;
    if (year) return this._yearCard(t, months, yearKey, head);
    if (!report) {
      return `<div class="card" data-part="month">${head}<p class="muted">${m.loading}</p></div>`;
    }
    const tiles = [];
    if (report.battery !== null && report.battery !== undefined) {
      tiles.push(`<div class="tile"><span>${m.battery}</span><b>${kr(report.battery)}</b></div>`);
    }
    for (const d of report.devices || []) {
      const est = d.kind === "heat_pump" ? ` <small class="muted">(${m.estimate})</small>` : "";
      const sub = [];
      if (d.kind === "ev" && Number(d.kwh) > 0) sub.push(m.kwh.replace("{kwh}", this._num(Number(d.kwh), 0)));
      if (Math.abs(Number(d.shadow) || 0) >= 0.5) sub.push(m.shadow.replace("{kr}", kr(d.shadow)));
      tiles.push(`<div class="tile"><span>${this._esc(d.name)}${est}</span><b>${kr(d.saving)}</b>${
        sub.length ? `<small class="muted">${sub.join(" · ")}</small>` : ""}</div>`);
    }
    if (this._hasPrice(report.solar_value)) {
      tiles.push(`<div class="tile month-solar"><span>${m.solar}</span><b>${kr(report.solar_value)}</b><small class="muted">${m.notSaving}</small></div>`);
    }
    const days = Array.isArray(report.days) ? report.days : [];
    const bars = days.length ? this._monthCalendar(t, report, key, days, kr) : "";
    const first = `${key}-01`;
    const since = report.since && report.since > first
      ? `<p class="muted small">${m.since.replace("{date}", this._dateOf(report.since).toLocaleDateString((this._hass && this._hass.language) || "en", { day: "numeric", month: "long" }))}</p>` : "";
    const empty = !tiles.length || (!Number(report.total) && !report.since);
    return `
      <div class="card" data-part="month">
        ${head}
        ${empty ? `<p class="muted">${m.empty}</p>` : `
        <div class="month-total"><b>${kr(report.total)}</b> <span class="muted">${m.saved}</span></div>
        ${bars}
        <div class="tiles">${tiles.join("")}</div>
        ${since}`}
        ${this._reportForm(t)}
        <p class="muted small xp">${m.note}</p>
      </div>`;
  }

  // The month as a calendar (v0.89.0): weeks Monday to Sunday, each day
  // with its amount, green when it saved, red when it cost more (stronger
  // the larger the amount); a tap (or a mouse over it) reads the day and
  // its parts. Days still to come are empty.
  _monthCalendar(t, report, key, days, kr) {
    const m = t.month;
    const [y, mo] = String(key).split("-").map(Number);
    if (!y || !mo) return "";
    const vals = days.map((d) => Number(d.total) || 0);
    const top = Math.max(0.01, ...vals.map((v) => Math.abs(v)));
    const names = new Map((report.devices || []).map((d) => [d.slug, d]));
    this._monthDays = { days, kr, names, home: this._monthHome(days) };
    const sel = this._monthPick(days);
    const lang = (this._hass && this._hass.language) || "en";
    // Monday 2026-01-05 and on: the weekday heads in the user's language.
    const heads = [...Array(7)].map((_, i) => new Date(2026, 0, 5 + i)
      .toLocaleDateString(lang, { weekday: "short" }).replace(".", ""));
    const count = new Date(y, mo, 0).getDate();
    const now = new Date();
    const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const lead = (new Date(y, mo - 1, 1).getDay() + 6) % 7;
    const cells = [];
    for (let i = 0; i < lead; i += 1) cells.push(`<span class="mc-cell mc-pad"></span>`);
    for (let day = 1; day <= count; day += 1) {
      const idx = day - 1;
      const d = days[idx];
      if (!d) {
        cells.push(`<span class="mc-cell mc-future"><span class="mc-day">${day}</span></span>`);
        continue;
      }
      const v = vals[idx];
      const seen = d.seen !== false;
      const r = Math.round(v);
      const tone = !seen || !r ? "" : v < 0 ? " neg" : " pos";
      const strength = tone ? (0.18 + 0.62 * Math.min(1, Math.abs(v) / top)).toFixed(2) : 0;
      cells.push(`
        <button class="mc-cell${tone}${idx === sel ? " sel" : ""}" data-month-day="${idx}" style="--mc-a:${strength}"
          aria-label="${this._esc(`${this._monthDayName(d.date)}: ${seen ? kr(v) : m.dayNothing}`)}">
          <span class="mc-day">${day}</span>${d.date === today ? `<i class="mc-today" title="${m.today}"></i>` : ""}
          <span class="mc-val">${seen ? this._monthAmount(v) : "–"}</span>
        </button>`);
    }
    return `
      <div class="month-readout" data-month-readout>${this._monthReadout(t, sel)}</div>
      <div class="month-cal" data-month-bars>
        ${heads.map((h) => `<span class="mc-head">${this._esc(h)}</span>`).join("")}
        ${cells.join("")}
      </div>
      <p class="muted small month-legend"><span><i class="mb-key"></i>${m.legendSaved}</span><span><i class="mb-key neg"></i>${m.legendLost}</span>${
        days.some((d) => d.date === today) ? `<span><i class="mb-key today"></i>${m.today}</span>` : ""}</p>
      <p class="muted small xp">${m.barsNote}</p>`;
  }

  // The Year view (v0.89.0): each month of the year with its total, green
  // when it saved, red when it cost more; a tap opens the month. Months
  // before the counting began or still to come are empty.
  _yearCard(t, months, yearKey, head) {
    const m = t.month;
    const st = this._hass.states[MONTH];
    const unit = (st && st.attributes.unit_of_measurement) || "";
    const totals = {};
    let loading = false;
    for (const k of months.filter((k) => k.startsWith(yearKey))) {
      if (st && k === st.attributes.month) {
        totals[k] = Number(st.state) || 0;
        continue;
      }
      const known = (this._months || {})[k];
      if (!known || (!known.data && !known.loading && !known.error)) this._loadMonth(k);
      if (known && known.data) totals[k] = Number(known.data.total) || 0;
      else if (!known || known.loading) loading = true;
    }
    const top = Math.max(0.01, ...Object.values(totals).map((v) => Math.abs(v)));
    const lang = (this._hass && this._hass.language) || "en";
    const sum = Object.values(totals).reduce((a, v) => a + v, 0);
    const cells = [...Array(12)].map((_, i) => {
      const k = `${yearKey}-${String(i + 1).padStart(2, "0")}`;
      const name = new Date(Number(yearKey), i, 1).toLocaleDateString(lang, { month: "short" }).replace(".", "");
      if (!(k in totals)) {
        return `<span class="mc-cell mc-future mc-month"><span class="mc-day">${this._esc(name)}</span></span>`;
      }
      const v = totals[k];
      const tone = Math.round(v) ? (v < 0 ? " neg" : " pos") : "";
      const strength = tone ? (0.18 + 0.62 * Math.min(1, Math.abs(v) / top)).toFixed(2) : 0;
      return `
        <button class="mc-cell mc-month${tone}" data-month-go="${k}" style="--mc-a:${strength}">
          <span class="mc-day">${this._esc(name)}</span>
          <span class="mc-val">${this._monthAmount(v)}</span>
        </button>`;
    }).join("");
    return `
      <div class="card" data-part="month">
        ${head}
        <div class="month-total"><b>${this._num(sum, 0)}${unit ? ` ${unit}` : ""}</b> <span class="muted">${m.savedYear}</span></div>
        <div class="month-cal year">${cells}</div>
        ${loading ? `<p class="muted small">${m.loading}</p>` : ""}
        <p class="muted small month-legend"><span><i class="mb-key"></i>${m.legendSaved}</span><span><i class="mb-key neg"></i>${m.legendLost}</span></p>
        <p class="muted small xp">${m.yearNote}</p>
      </div>`;
  }

  // The day the readout shows when nothing is picked: the last day counted.
  _monthHome(days) {
    for (let i = days.length - 1; i >= 0; i -= 1) {
      if (days[i].seen !== false && Number(days[i].total)) return i;
    }
    return Math.max(0, days.length - 1);
  }

  _monthPick(days) {
    const idx = days.findIndex((d) => d.date === this._monthDay);
    return idx >= 0 ? idx : this._monthHome(days);
  }

  // A bar's amount: whole money, a minus for a loss, nothing for 0.
  _monthAmount(v) {
    const r = Math.round(v);
    if (!r) return "0";
    return r < 0 ? `−${this._num(-r, 0)}` : this._num(r, 0);
  }

  _monthDayName(date) {
    const lang = (this._hass && this._hass.language) || "en";
    const text = this._dateOf(date).toLocaleDateString(lang, { weekday: "short", day: "numeric", month: "short" });
    return `${text.charAt(0).toUpperCase()}${text.slice(1)}`;
  }

  // The readout over the bars: the day, saved or cost more, and its parts.
  _monthReadout(t, idx) {
    const got = this._monthDays;
    const d = got && got.days[idx];
    if (!d) return "";
    const m = t.month;
    const v = Number(d.total) || 0;
    if (d.seen === false) {
      return `<b>${this._monthDayName(d.date)}</b> <span class="muted">${m.dayNothing}</span>`;
    }
    const parts = [];
    if (d.battery !== null && d.battery !== undefined) parts.push(`${m.battery} ${got.kr(d.battery)}`);
    for (const [slug, saving] of Object.entries(d.devices || {})) {
      const dev = got.names.get(slug);
      parts.push(`${this._esc(dev ? dev.name : slug)} ${got.kr(saving)}`);
    }
    const word = v < 0 ? m.dayLost : m.daySaved;
    return `<b>${this._monthDayName(d.date)}</b>
      <span class="mr-sum${v < 0 ? " neg" : ""}">${got.kr(Math.abs(v))} ${word}</span>
      ${parts.length > 1 || (parts.length && v < 0) ? `<span class="muted mr-parts">${parts.join(" · ")}</span>` : ""}`;
  }

  // The Simple view's one line (v0.85.0).
  _simpleMonthCard(t) {
    const st = this._hass.states[MONTH];
    if (!st || !this._hasPrice(st.state) || !Number(st.state)) return "";
    const money = st.attributes.unit_of_measurement || "";
    const kr = `${this._num(Number(st.state), 0)}${money ? ` ${money}` : ""}`;
    const text = t.month.simple.replace("{kr}", `<b>${kr}</b>`)
      .replace("{month}", this._monthName(st.attributes.month, false).toLowerCase());
    return `<div class="card month-simple"><ha-icon icon="mdi:piggy-bank-outline"></ha-icon><span>${text}</span></div>`;
  }

  // Battery tab (v0.85.0): the weather in the plan, the house use ahead
  // and what one degree colder costs.
  _weatherCard(t) {
    const plan = this._hass.states[PLAN];
    if (!plan) return "";
    const a = plan.attributes;
    const hours = (Array.isArray(a.hours) ? a.hours : []).slice(0, 24);
    const temps = hours.filter((h) => this._hasPrice(h.temp));
    if (!temps.length) return "";
    const w = t.weather;
    const load = hours.reduce((x, h) => x + (Number(h.load_kwh) || 0), 0);
    const mean = temps.reduce((x, h) => x + Number(h.temp), 0) / temps.length;
    const slope = Number(a.load_slope_kw_per_c);
    return `
      <div class="card">
        <h2>${w.title}</h2>
        <p>${w.ahead.replace("{h}", hours.length).replace("{kwh}", this._num(load, 1)).replace("{temp}", this._num(mean, 1))}</p>
        <p class="muted small">${slope > 0 ? w.slope.replace("{kw}", this._num(slope, 2)) : w.noSlope}</p>
      </div>`;
  }

  // The outdoor temperature over the price chart (v0.85.0, details): a
  // thin line, the coldest and warmest hour marked by their value.
  _tempLine(t, price, hourCols) {
    const list = price && Array.isArray(price.attributes.temps) ? price.attributes.temps : [];
    if (!list.length || !hourCols.length) return "";
    const map = new Map(list.map(([s, v]) => [new Date(s).getTime(), Number(v)]));
    const pts = [];
    hourCols.forEach((c, i) => {
      const v = map.get(new Date(c.start).getTime());
      if (Number.isFinite(v)) pts.push([i + 0.5, v]);
    });
    if (pts.length < 2) return "";
    const lo = Math.min(...pts.map((p) => p[1]));
    const hi = Math.max(...pts.map((p) => p[1]));
    const span = Math.max(4, hi - lo);
    const y = (v) => (88 - ((v - lo) / span) * 70).toFixed(1);
    const at = (v) => pts.find((p) => p[1] === v);
    const label = (p) => `<span class="np-temp-label" style="left:${Math.min(90, Math.max(4, (p[0] / hourCols.length) * 100)).toFixed(1)}%;top:${y(p[1])}%">${this._num(p[1], 0)}°</span>`;
    return `
      <svg class="np-temp" viewBox="0 0 ${hourCols.length} 100" preserveAspectRatio="none" aria-hidden="true">
        <polyline points="${pts.map((p) => `${p[0]},${y(p[1])}`).join(" ")}" vector-effect="non-scaling-stroke"/>
      </svg>
      ${label(at(lo))}${hi !== lo ? label(at(hi)) : ""}`;
  }

  // Battery tab (v0.19.0): the battery used at home, now and today.
  _batteryValueCard(t) {
    const house = this._hass.states[HOUSE];
    if (!house) return "";
    const h = house.attributes;
    if (!h.has_grid || !h.battery_today) return "";
    const b = t.batteryValue;
    const price = this._hass.states[PRICE];
    const unit = (price && price.attributes.unit_of_measurement) || "";
    const money = unit.split("/")[0] || "";
    const kr = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 2)}${money ? ` ${money}` : ""}` : "–");
    const kwh = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 1)} kWh` : "–");
    const today = h.battery_today;
    const tiles = [
      [b.homeNow, this._power(h.battery_home_w)],
      [b.homeToday, `${kwh(today.self_use_kwh)} · ${kr(today.self_use_value)}`],
    ];
    return `
      <div class="card">
        <h2>${b.title}</h2>
        <div class="tiles">
          ${tiles.map(([label, value]) => `<div class="tile"><span>${label}</span><b>${value}</b></div>`).join("")}
        </div>
        <p class="muted small xp">${b.note}</p>
      </div>`;
  }

  // Battery tab (v0.51.0): cycles per day, the last 14 days as bars with
  // the battery plan's daily limit as a dashed line when it has one.
  _cyclesCard(t, device) {
    const st = this._hass.states[this._cyclesId(device)];
    if (!st) return "";
    const c = t.cycles;
    const a = st.attributes;
    if (!this._hasPrice(a.capacity_kwh)) {
      return `<div class="card"><h2>${c.title}</h2><p class="muted">${c.noSize}</p></div>`;
    }
    const days = (Array.isArray(a.days) ? a.days : []).filter((d) => this._hasPrice(d.cycles)).slice(-14);
    if (!days.length) {
      return `<div class="card"><h2>${c.title}</h2><p class="muted">${c.empty}</p></div>`;
    }
    const limitSt = this._hass.states["number.powerpilot_max_battery_cycles"];
    const limit = limitSt && Number(limitSt.state) > 0 ? Number(limitSt.state) : null;
    const top = Math.max(0.1, limit || 0, ...days.map((d) => Number(d.cycles))) * 1.08;
    const many = days.length > 7;
    const lang = (this._hass && this._hass.language) || "en";
    const dayName = (iso) => {
      const d = this._dateOf(String(iso).slice(0, 10));
      const wd = d.toLocaleDateString(lang, { weekday: "short" }).replace(/\.$/, "");
      const name = `${wd.charAt(0).toUpperCase()}${wd.slice(1)}`;
      return many ? `${name}<br>${d.getDate()}` : `${name} ${d.getDate()}`;
    };
    const line = limit ? `<i class="cyc-limit" style="bottom:${((limit / top) * 100).toFixed(1)}%"></i>` : "";
    const cols = days.map((d) => {
      const n = Number(d.cycles);
      const pct = Math.max(2, (n / top) * 100);
      return `
      <div class="hcol">
        <div class="hbody"><div class="hpos"><div class="cyc-area"><i class="hb cyc" style="height:${pct.toFixed(1)}%"
          title="${this._num(n, 2)} · ${c.out.replace("{kwh}", this._num(Number(d.discharged_kwh), 1))}"><em>${this._num(n, 1)}</em></i>${line}</div></div></div>
        <span>${dayName(d.date)}</span>
      </div>`;
    }).join("");
    // The limit line sits in the bars' area (below the 16 px label room).
    const finished = (Array.isArray(a.days) ? a.days : []).filter((d) => this._hasPrice(d.cycles)).length - (this._hasPrice(st.state) ? 1 : 0);
    const today = this._hasPrice(st.state)
      ? `<b><small>${c.out.replace("{kwh}", this._num(Number(a.discharged_today_kwh), 1))}</small>${this._num(Number(st.state), 2)}</b>`
      : "<b>–</b>";
    const avg = this._hasPrice(a.average_cycles) ? `<b>${this._num(Number(a.average_cycles), 2)}</b>` : "<b>–</b>";
    return `
      <div class="card">
        <h2>${c.title}</h2>
        <div class="hchart${many ? " many" : ""}">${cols}</div>
        <div class="np-legend xp">
          <span><i class="dot cyc"></i>${c.legend}</span>
          ${limit ? `<span><i class="dot cyc-line"></i>${c.legendLimit}</span>` : ""}
        </div>
        <div class="stats hstats">
          <div><span>${c.today}</span>${today}</div>
          <div><span>${c.average.replace("{n}", Math.max(0, finished))}</span>${avg}</div>
          <div><span>${c.limit}</span><b>${limit ? this._num(limit, 1) : c.noLimit}</b></div>
        </div>
        <p class="muted small xp">${c.note}</p>
      </div>`;
  }

  // ``color`` (v0.50.0): the device's colour for the hours it marks.
  _miniStrip(cells, kind, color) {
    return `<span class="mini${kind ? ` ${kind}` : ""}">${cells.map(([, run]) =>
      `<i style="opacity:${run > 0 ? Math.max(0.35, run) : 1}${run > 0 && color ? `;background:${color}` : ""}" class="${run > 0 ? "on" : ""}"></i>`).join("")}</span>`;
  }

  // "Fri 24:00" for the end of the plan (midnight reads as 24:00 of the day before).
  _untilLabel(iso) {
    if (!iso) return "–";
    let d = new Date(iso);
    let time = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    if (d.getHours() === 0 && d.getMinutes() === 0) {
      d = new Date(d.getTime() - 60e3);
      time = "24:00";
    }
    const lang = (this._hass && this._hass.language) || "en";
    const day = new Intl.DateTimeFormat(lang, { weekday: "short" }).format(d);
    return `${day} ${time}`;
  }


  _deviceTab(t, devices, device) {
    if (!devices.length || !device) {
      return `<div class="card"><p class="muted">${t.devicesEmpty}</p></div>`;
    }
    const picker = this._tab === "devices" ? `
      <div class="card">
        <select class="device-select" data-device-select aria-label="${t.devices}">
          ${devices.map((d) => `<option value="${this._esc(d.slug)}" ${d.slug === device.slug ? "selected" : ""}>
            ${this._esc(d.name)}</option>`).join("")}
        </select>
      </div>` : "";
    let extra = "";
    if (device.type === "solar") extra = this._solarValueCard(t) + this._solarLearnCard(t);
    if (device.type === "ev_charger" && this._hass.states[this._chargePlanId(device)]) {
      extra = this._evPlanCard(t, device) + this._evSettingsCard(t, device);
    }
    if (device.type === "car") extra = this._carSettingsCard(t, device);
    if (device.type === "heat_pump") {
      extra = this._scheduleCard(t, device) + this._hpSettingsCard(t, device);
    } else if (device.type === "battery") {
      // The battery's own mode, plan settings and plan against outcome (v0.13.0).
      const plan = this._hass.states[PLAN];
      extra = plan
        ? `${this._batteryValueCard(t)}${this._cyclesCard(t, device)}${this._weatherCard(t)}${this._modeCard(t)}${this._learningCard(t)}${this._strategyLine(t)}${this._settingsCard(t)}${this._historyCard(t, plan, this._inverter())}`
        : `${this._batteryValueCard(t)}${this._cyclesCard(t, device)}<div class="card"><p class="muted">${t.planHint}</p></div>`;
    }
    return picker + this._deviceCard(t, device) + extra;
  }

  _deviceCard(t, device) {
    const status = this._hass.states[this._statusId(device)];
    const energy = this._hass.states[this._energyId(device)];
    const a = status ? status.attributes : {};
    const temp = (v) => (v === null || v === undefined ? "–" : `${this._num(Number(v), 1)} °C`);
    const kwh = energy && !Number.isNaN(Number(energy.state))
      ? `${this._num(Number(energy.state), 1)} kWh` : "–";
    const state = status ? status.state : device.status;
    const tiles = [
      [t.deviceTypes[device.type] || "", this._eco(this._deviceStateText(t, device.type, state))],
      [t.power, this._power(a.power_w !== undefined ? a.power_w : device.power_w)],
    ];
    if (device.type === "heat_pump") {
      // The pump and Eco in tiles of their own (v0.52.0).
      const hp = this._hpParts(state, a.eco !== undefined ? a.eco : device.eco);
      const h = t.hpState;
      tiles[0] = [h.pump, hp.pump === null ? t.deviceState.heat_pump.unknown : hp.pump ? h.running : h.stopped];
      if (hp.eco !== null) tiles.splice(1, 0, [this._eco(h.eco), hp.eco ? h.on : h.off]);
    }
    if (!["battery", "car", "ev_charger"].includes(device.type)) tiles.push([t.energyToday, kwh]);
    const kwhOf = (v) => (v === null || v === undefined || Number.isNaN(Number(v)) ? "–" : `${this._num(Number(v), 1)} kWh`);
    if (device.type === "battery") {
      tiles.push([t.level, a.level === null || a.level === undefined ? "–" : `${this._num(Number(a.level), 0)} %`]);
      // What the house can still take from it before the plan's lowest level (v0.36.0).
      if (this._hasPrice(a.usable_kwh)) tiles.push([t.usableEnergy, kwhOf(a.usable_kwh)]);
      const plan = this._hass.states[PLAN];
      if (plan && t.action[plan.state]) tiles.push([t.planNow, this._actionName(t, plan.state, this._hourNow(plan.attributes))]);
      // The house use estimate follows the outdoor temperature (v0.14.0).
      const pa = plan ? plan.attributes : {};
      if (this._hasPrice(pa.outdoor_temperature)) tiles.push([t.outdoorNow, `${this._num(Number(pa.outdoor_temperature), 1)} °C`]);
      if (Number(pa.load_slope_kw_per_c) > 0) tiles.push([t.tempEffect, `+${this._num(Number(pa.load_slope_kw_per_c), 2)} kW`]);
    }
    if (device.type === "solar") {
      const house = this._hass.states[HOUSE];
      const h = house ? house.attributes : {};
      tiles.push([t.forecastToday, kwhOf(a.forecast_today_kwh)], [t.forecastTomorrow, kwhOf(a.forecast_tomorrow_kwh)]);
      // Sold is one figure for the whole house on the Overview (v0.20.0).
      if (h.has_grid) tiles.push([t.selfUse, this._power(h.solar_self_use_w)]);
    }
    if (device.type === "heat_pump") {
      tiles.push([t.indoor, temp(a.indoor_temperature)], [t.outdoor, temp(a.outdoor_temperature)]);
    }
    if (device.type === "car") {
      const e = t.ev;
      const pct = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 0)} %` : "–");
      const on = Array.isArray(a.chargers) ? a.chargers : [];
      const names = this._devices().filter((x) => on.includes(x.slug)).map((x) => this._esc(x.name));
      // The car has no power of its own: drop the power tile.
      tiles.splice(1, 1);
      tiles.push([e.carLevel2, pct(a.level)], [e.carLimit, pct(a.limit)],
        [e.carBattery, this._hasPrice(a.capacity_kwh) ? `${this._num(Number(a.capacity_kwh), 0)} kWh` : "–"],
        [e.carOn, names.length ? names.join(", ") : e.carNone]);
    }
    if (device.type === "ev_charger" && a.charger_status) {
      tiles.push([t.chargerStatus, this._esc(a.charger_status)]);
    }
    const tileHtml = tiles.map(([label, value]) => `<div class="tile"><span>${label}</span><b>${value}</b></div>`).join("");
    if (["ev_charger", "car", "battery"].includes(device.type)) return this._heroCard(t, device, a, tileHtml);
    return `
      <div class="card">
        <h2><ha-icon icon="${DEVICE_ICONS[device.type] || DEVICE_ICONS.other}"
          style="color:${DEVICE_COLORS[device.type] || DEVICE_COLORS.other}"></ha-icon>
          ${this._esc(device.name)}</h2>
        <div class="tiles">${tileHtml}</div>
      </div>`;
  }

  // The EV Smart Charger hero (v0.25.0): a ring with the level, a banner
  // while something live happens and the device's tiles beside it.
  // Charger: the car's level (outer, green, a mark at the target) and the
  // home battery (inner, violet) only when it is set to cover the car
  // (v0.32.0; was always, an EV Smart Charger leftover). Car: its level and a
  // mark at its charge limit. Home battery: its level.
  _heroCard(t, device, a, tileHtml) {
    const e = t.ev;
    const pct = (v) => (this._hasPrice(v) ? Math.max(0, Math.min(100, Number(v))) : null);
    const pctText = (v) => `${this._num(v, 0)}%`;
    const house = this._hass.states[HOUSE];
    const h = house ? house.attributes : {};
    let outer = null;
    let inner = null;
    let tick = null;
    let banner = "";
    let status = "";
    let tone = "";
    let sub = "";
    const legend = [];
    if (device.type === "ev_charger") {
      const plan = this._hass.states[this._chargePlanId(device)];
      const pa = plan ? plan.attributes : {};
      outer = pct(pa.car_soc);
      tick = pct(pa.target_soc);
      const covers = this._hass.states[COVERS_EV];
      if (h.has_battery && covers && covers.state === "on") inner = pct(h.battery_soc);
      const on = (key) => {
        const st = this._hass.states[this._hpId(device, "switch", key)];
        return st && st.state === "on";
      };
      const w = Number(a.power_w !== undefined ? a.power_w : device.power_w);
      const charging = w > IDLE_W;
      if (on("stop")) banner = "stop";
      else if (on("boost") && charging) banner = "boost";
      else if (plan && plan.state === "paused") banner = "paused";
      else if (charging && pa.reason === "planned") banner = "plan";
      else if (charging) banner = "charging";
      if (plan) {
        status = e.states[plan.state] || e.states.idle;
        const reason = e.reasons[pa.reason];
        if (reason) status += ` · ${reason}`;
        tone = charging ? "charging" : plan.state === "paused" ? "alert" : "";
      }
      const name = pa.car ? this._esc(this._carName(t, pa.car)) : e.ringCar;
      legend.push(`<div class="ring-ev"><span class="ring-dot"></span>${name}${tick !== null ? ` · ${e.ringTarget.replace("{v}", pctText(tick))}` : ""}</div>`);
      if (inner !== null) legend.push(`<div class="ring-home"><span class="ring-dot"></span>${e.ringBattery}</div>`);
    } else if (device.type === "car") {
      outer = pct(a.level);
      tick = pct(a.limit);
      status = this._deviceStateText(t, device.type, a.status || device.status);
      legend.push(`<div class="ring-ev"><span class="ring-dot"></span>${e.ringCar}${tick !== null ? ` · ${e.ringLimit.replace("{v}", pctText(tick))}` : ""}</div>`);
    } else {
      inner = null;
      outer = pct(a.level);
      // The energy in the home battery under its level (v0.36.0).
      if (outer !== null && this._hasPrice(a.stored_kwh)) {
        sub = this._hasPrice(a.capacity_kwh)
          ? `${this._num(Number(a.stored_kwh), 1)} / ${this._num(Number(a.capacity_kwh), 1)} kWh`
          : `${this._num(Number(a.stored_kwh), 1)} kWh`;
      }
      status = this._deviceStateText(t, device.type, a.status || device.status);
      legend.push(`<div class="ring-home"><span class="ring-dot"></span>${e.ringBattery}</div>`);
    }
    const R = 96;
    const r = 76;
    const C = 2 * Math.PI * R;
    const c = 2 * Math.PI * r;
    const outerColor = device.type === "battery" ? "var(--evsc-aurora-violet)" : "var(--evsc-aurora-green)";
    const mark = (radius, v) => {
      if (v === null) return "";
      const ang = (v / 100) * 360;
      return `<g class="ring-target" transform="rotate(${ang.toFixed(1)} 110 110)">
        <line x1="${110 + radius - 10}" y1="110" x2="${110 + radius + 10}" y2="110"/></g>`;
    };
    const ring = `
      <div class="hero-ring-wrap">
        <div class="hero-ring">
          <svg viewBox="0 0 220 220" aria-hidden="true">
            <circle class="ring-track" cx="110" cy="110" r="${R}" stroke-width="13"/>
            ${outer !== null ? `<circle class="ring-progress" cx="110" cy="110" r="${R}" stroke-width="13"
              style="color:${outerColor};stroke:${outerColor}" stroke-dasharray="${C.toFixed(1)}"
              stroke-dashoffset="${(C * (1 - outer / 100)).toFixed(1)}"/>` : ""}
            ${inner !== null ? `<circle class="ring-track" cx="110" cy="110" r="${r}" stroke-width="13"/>
            <circle class="ring-progress" cx="110" cy="110" r="${r}" stroke-width="13"
              style="color:var(--evsc-aurora-violet);stroke:var(--evsc-aurora-violet)" stroke-dasharray="${c.toFixed(1)}"
              stroke-dashoffset="${(c * (1 - inner / 100)).toFixed(1)}"/>` : ""}
            ${mark(R, tick)}
          </svg>
          <div class="hero-ring-center">
            <div class="ring-headline" style="color:${outerColor}">${outer !== null ? pctText(outer) : "–"}</div>
            ${inner !== null ? `<div class="ring-inner">${pctText(inner)}</div>` : ""}
            ${sub ? `<div class="ring-sub">${sub}</div>` : ""}
          </div>
        </div>
        <div class="hero-ring-legend">${legend.join("")}</div>
      </div>`;
    return `
      <div class="hero${banner ? ` hero-state-${banner}` : ""}">
        ${banner ? `<div class="hero-banner banner-${banner}" role="status"><span class="hero-banner-dot"></span>${e.banner[banner]}</div>` : ""}
        <div class="hero-body">
          ${ring}
          <div class="hero-main">
            <h1><ha-icon icon="${DEVICE_ICONS[device.type] || DEVICE_ICONS.other}"></ha-icon>${this._esc(device.name)}</h1>
            ${status ? `<p class="hero-status"${tone ? ` data-tone="${tone}"` : ""}>${status}</p>` : ""}
            <div class="tiles">${tileHtml}</div>
          </div>
        </div>
      </div>`;
  }
}

const STYLE = `
  /* The EV Smart Charger design, "Liquid Aurora" (v0.25.0): tokens from its
     DESIGN.md. Light and dark follow Home Assistant's theme (.shell.dark). */
  :host { --pp-purple: #a371f7; --pp-indigo: #6e40c9; --pp-solar: #f5a623; --pp-green: #3fb950;
    --pp-soc: #58a6ff; --pp-miss: #f85149; --pp-sell: #2bb7c4; display: block; min-height: 100vh; overflow-x: hidden; overflow-x: clip; }
  *, *::before, *::after { box-sizing: border-box; }
  .shell {
    --evsc-font: -apple-system, "SF Pro Display", "SF Pro Text", BlinkMacSystemFont, "Inter", "Segoe UI", system-ui, sans-serif;
    --evsc-bg-1: #f2f2f7; --evsc-bg-2: #e5e5ea;
    --evsc-surface: rgba(255, 255, 255, 0.62); --evsc-surface-strong: rgba(255, 255, 255, 0.78);
    --evsc-solid: #ffffff;
    --evsc-stroke: rgba(0, 0, 0, 0.07); --evsc-stroke-strong: rgba(0, 0, 0, 0.12);
    --evsc-fg: #1c1c1e; --evsc-fg-mid: rgba(60, 60, 67, 0.78); --evsc-fg-low: rgba(60, 60, 67, 0.55);
    --evsc-sys-blue: #007aff; --evsc-sys-green: #34c759; --evsc-sys-mint: #00c7be; --evsc-sys-teal: #30b0c7;
    --evsc-sys-indigo: #5856d6; --evsc-sys-purple: #af52de; --evsc-sys-red: #ff3b30; --evsc-sys-orange: #ff9500;
    --evsc-sys-cyan: #32ade6; --evsc-deep-orange: #ff6b00;
    --evsc-aurora-green: #00d35a; --evsc-aurora-cyan: #00d4ff; --evsc-aurora-violet: #b794ff;
    --evsc-shadow-soft: 0 1px 2px rgba(0, 0, 0, 0.04), 0 8px 24px rgba(0, 0, 0, 0.06);
    --evsc-shadow-lift: 0 1px 2px rgba(0, 0, 0, 0.06), 0 12px 36px rgba(0, 0, 0, 0.1);
    --evsc-blur: saturate(180%) blur(40px); --evsc-blur-light: saturate(160%) blur(20px);
    --evsc-spring: cubic-bezier(0.32, 0.72, 0, 1);
    --evsc-radius: 22px; --evsc-radius-lg: 28px;
    /* Home Assistant's colours inside the page follow the design, so the
       house picture, the price chart and the rest take it over. */
    --primary-text-color: var(--evsc-fg); --secondary-text-color: var(--evsc-fg-mid);
    --card-background-color: var(--evsc-solid); --secondary-background-color: var(--evsc-surface-strong);
    --divider-color: var(--evsc-stroke-strong);
    position: relative; min-height: 100vh; overflow: hidden; overflow: clip;
    color: var(--evsc-fg); font-family: var(--evsc-font);
    font-feature-settings: "tnum" on; -webkit-font-smoothing: antialiased; letter-spacing: -0.011em;
    background:
      radial-gradient(1200px 600px at 8% -10%, color-mix(in srgb, var(--evsc-sys-cyan) 22%, transparent), transparent 60%),
      radial-gradient(1000px 500px at 110% 10%, color-mix(in srgb, var(--evsc-sys-purple) 22%, transparent), transparent 60%),
      radial-gradient(900px 600px at 50% 110%, color-mix(in srgb, var(--evsc-sys-mint) 18%, transparent), transparent 70%),
      linear-gradient(160deg, var(--evsc-bg-1) 0%, var(--evsc-bg-2) 100%);
  }
  .shell.dark {
    --evsc-bg-1: #000000; --evsc-bg-2: #1c1c1e;
    --evsc-surface: rgba(28, 28, 30, 0.62); --evsc-surface-strong: rgba(44, 44, 46, 0.82);
    --evsc-solid: #1c1c1e;
    --evsc-stroke: rgba(255, 255, 255, 0.08); --evsc-stroke-strong: rgba(255, 255, 255, 0.16);
    --evsc-fg: #f2f2f7; --evsc-fg-mid: rgba(235, 235, 245, 0.6); --evsc-fg-low: rgba(235, 235, 245, 0.4);
    --evsc-shadow-soft: 0 1px 2px rgba(0, 0, 0, 0.4), 0 12px 32px rgba(0, 0, 0, 0.5);
    --evsc-shadow-lift: 0 1px 2px rgba(0, 0, 0, 0.5), 0 16px 48px rgba(0, 0, 0, 0.6);
  }
  .aurora { position: absolute; filter: blur(96px); opacity: 0.55; pointer-events: none;
    animation: floatGlow 28s ease-in-out infinite; will-change: transform, opacity; }
  .aurora-a { width: 440px; height: 440px; top: -120px; right: -100px;
    background: radial-gradient(circle, color-mix(in srgb, var(--evsc-aurora-cyan) 38%, transparent), transparent 65%); }
  .aurora-b { width: 520px; height: 520px; top: 55vh; left: -160px;
    background: radial-gradient(circle, color-mix(in srgb, var(--evsc-aurora-violet) 32%, transparent), transparent 70%);
    animation-delay: -11s; animation-duration: 36s; }
  @keyframes floatGlow {
    0%, 100% { transform: translate3d(0, 0, 0) scale(1); opacity: 0.48; }
    50% { transform: translate3d(28px, -22px, 0) scale(1.12); opacity: 0.72; }
  }
  .grain { position: absolute; inset: 0; pointer-events: none; opacity: 0.04; mix-blend-mode: overlay;
    background-image:
      radial-gradient(circle at 20% 20%, rgba(255, 255, 255, 0.6) 0, transparent 14%),
      radial-gradient(circle at 80% 35%, rgba(255, 255, 255, 0.4) 0, transparent 10%),
      radial-gradient(circle at 40% 78%, rgba(255, 255, 255, 0.45) 0, transparent 12%); }
  .toolbar, .tabs-wrap, .content { position: relative; z-index: 1; }
  .toolbar { display: flex; align-items: center; gap: 8px; height: 56px; padding: 0 16px; color: var(--evsc-fg); }
  .title { font-size: 20px; font-weight: 700; letter-spacing: -0.02em; flex: 1; }
  .badge { display: inline-flex; align-items: center; gap: 7px; font-size: 12px; font-weight: 600;
    padding: 5px 12px; border-radius: 999px; color: var(--evsc-fg-mid);
    background: var(--evsc-surface); border: 1px solid var(--evsc-stroke);
    backdrop-filter: var(--evsc-blur-light); -webkit-backdrop-filter: var(--evsc-blur-light); }
  .badge i { width: 7px; height: 7px; border-radius: 50%; background: var(--evsc-fg-low); }
  .badge.live { color: var(--evsc-aurora-green);
    border-color: color-mix(in srgb, var(--evsc-aurora-green) 35%, transparent);
    background: color-mix(in srgb, var(--evsc-aurora-green) 12%, var(--evsc-surface)); }
  .badge.live i { background: currentColor; box-shadow: 0 0 8px currentColor; animation: evsc-pulse-slow 3.2s ease-in-out infinite; }
  @keyframes evsc-pulse-slow { 0%, 100% { opacity: 1; } 50% { opacity: 0.55; } }
  .tabs-wrap { display: flex; justify-content: center; padding: 4px 16px 0; }
  .tabs-wrap[hidden] { display: none !important; }
  /* The Simple view (v0.66.0). */
  .device-row.plain { cursor: default; }
  .view-lock { margin-top: 12px; }
  .tabs { display: inline-flex; flex-wrap: wrap; justify-content: center; gap: 2px; padding: 4px; max-width: 100%;
    background: var(--evsc-surface); border: 1px solid var(--evsc-stroke); border-radius: 999px;
    box-shadow: var(--evsc-shadow-soft); backdrop-filter: var(--evsc-blur); -webkit-backdrop-filter: var(--evsc-blur); }
  .tabs button { appearance: none; border: none; background: transparent; color: var(--evsc-fg-mid);
    font: inherit; font-size: 13px; font-weight: 600; padding: 9px 16px; border-radius: 999px; cursor: pointer;
    display: inline-flex; align-items: center; gap: 6px; transition: all 280ms var(--evsc-spring);
    touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
  .tabs button.on { background: var(--evsc-surface-strong); color: var(--evsc-fg);
    box-shadow: 0 1px 0 rgba(255, 255, 255, 0.5) inset, 0 6px 14px -6px rgba(15, 17, 40, 0.18); }
  .tab-dot { display: none; width: 6px; height: 6px; border-radius: 50%; background: var(--evsc-sys-green);
    box-shadow: 0 0 8px var(--evsc-sys-green); }
  .tabs button.on .tab-dot { display: inline-block; }
  .segmented { display: flex; flex-wrap: wrap; gap: 8px; }
  .segmented button { appearance: none; cursor: pointer; padding: 9px 14px; border-radius: 999px;
    font: inherit; font-size: 0.92rem; font-weight: 600; color: var(--evsc-fg);
    border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong);
    transition: transform 160ms var(--evsc-spring), background 160ms ease;
    touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
  .segmented button:active { transform: scale(0.96); }
  .segmented button.on { background: var(--evsc-sys-blue); color: #fff; border-color: var(--evsc-sys-blue);
    box-shadow: 0 4px 16px color-mix(in srgb, var(--evsc-sys-blue) 35%, transparent); }
  .phase { display: grid; grid-template-columns: 28px 1fr 64px; align-items: center; gap: 8px; margin: 6px 0; }
  .phase span { font-size: 13px; color: var(--secondary-text-color); }
  .phase b { text-align: right; font-size: 14px; }
  .phase-bar { display: flex; height: 12px; border-radius: 6px; overflow: hidden;
    background: var(--divider-color, rgba(0,0,0,0.12)); }
  .phase-bar i { display: block; height: 100%; background: var(--pp-soc); }
  .phase-bar i.ev { background: var(--pp-purple); }
  .phase-bar.hot i { background: #f85149; }
  .dot.fuse-house { background: var(--pp-soc); }
  .card:not(.xp-open) .xp { display: none !important; }
  .xp-btn { appearance: none; position: relative; flex: none; display: inline-flex; align-items: center; justify-content: center;
    width: 18px; height: 18px; min-width: 0; min-height: 0; padding: 0; margin: 0; border-radius: 50%; cursor: pointer;
    border: 1.5px solid currentColor; background: transparent; color: var(--evsc-fg-low);
    font: italic 700 11px/1 Georgia, "Times New Roman", serif; text-transform: none; letter-spacing: 0;
    transition: background 0.15s, color 0.15s, border-color 0.15s; }
  .xp-btn::after { content: ""; position: absolute; inset: -12px; }
  .xp-btn:hover { color: var(--evsc-fg-mid); }
  .card.xp-open .xp-btn { background: var(--evsc-sys-blue); border-color: var(--evsc-sys-blue); color: #fff; }
  .xp-btn.xp-corner { position: absolute; top: 14px; right: 14px; }
  .hchart { display: flex; height: 170px; margin: 8px 0 4px; }
  .hcol { flex: 1; display: flex; flex-direction: column; align-items: stretch; height: 100%; min-width: 0; padding: 0 3px; }
  .hcol > span { font-size: 11px; color: var(--secondary-text-color); margin-top: 6px; text-align: center; white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis; }
  .hbody { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  .hcol .hnow { display: block; font-size: 10px; font-style: italic; color: var(--evsc-fg-low); }
  .hcol.today .hb { opacity: 0.75; }
  .hpos, .hneg { display: flex; justify-content: center; gap: 4px; box-sizing: border-box; min-height: 0; }
  .hpos { align-items: flex-end; padding-top: 16px; flex: none; }
  .hneg { align-items: flex-start; padding: 0 3px 16px; margin: 0 -3px; flex: none; border-top: 1px dashed var(--evsc-fg-low); }
  .hchart.many .hneg { padding: 0 1px 16px; margin: 0 -1px; }
  .hchart:not(.split) .hpos { flex: 1; height: auto !important; border-bottom: 1px solid color-mix(in srgb, var(--evsc-fg) 12%, transparent); }
  .hb { position: relative; display: block; width: 42%; max-width: 40px; border-radius: 6px 6px 2px 2px; }
  .hneg .hb { border-radius: 2px 2px 6px 6px; }
  .hb em { position: absolute; left: 50%; transform: translateX(-50%); bottom: 100%; margin-bottom: 3px; font-style: normal;
    font-size: 11px; font-weight: 600; white-space: nowrap; color: var(--evsc-fg-mid); font-variant-numeric: tabular-nums; }
  .hneg .hb em { bottom: auto; top: 100%; margin: 3px 0 0; }
  .hb.out em { color: var(--evsc-fg); }
  .hchart.many .hb em { font-size: 9px; }
  .hchart.many .hpos, .hchart.many .hneg { gap: 2px; }
  .hchart.many .hcol { padding: 0 1px; }
  .hchart.many .hcol > span { font-size: 9px; line-height: 1.2; overflow: visible; }
  .hb.plan, .dot.hplan { background: var(--pp-purple); }
  .hb.out, .dot.hout { background: var(--pp-green); }
  .hb.neg { background-image: repeating-linear-gradient(135deg, rgba(0,0,0,0.28) 0 3px, transparent 3px 6px); opacity: 0.8; }
  .dot.hneg-dot { background: repeating-linear-gradient(135deg, var(--evsc-fg-mid) 0 2px, transparent 2px 4px); }
  .hb.none { height: 0; }
  .hb.cyc, .dot.cyc { background: var(--evsc-aurora-violet); }
  .hb.slf, .dot.slf { background: transparent; border: 1.5px dashed #f5a623; box-sizing: border-box; width: 34%; }
  .hb.sla, .dot.sla { background: #f5a623; width: 34%; }
  .dot.slf, .dot.sla { width: 10px; }
  .month-total { display: flex; align-items: baseline; gap: 8px; margin: 4px 0 8px; }
  .month-total b { font-size: 2rem; font-weight: 700; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }
  .month-readout { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; min-height: 1.4em; margin: 2px 0 6px; font-size: 0.86rem; }
  .month-readout .mr-sum { font-weight: 600; color: var(--pp-green); font-variant-numeric: tabular-nums; }
  .month-readout .mr-sum.neg { color: var(--evsc-sys-red, #ff453a); }
  .month-readout .mr-parts { flex-basis: 100%; font-size: 0.78rem; }
  .month-cal { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; margin: 4px 0 6px; }
  .mc-head { text-align: center; font-size: 0.68rem; color: var(--evsc-fg-mid); text-transform: capitalize; padding-bottom: 2px; }
  .mc-cell { appearance: none; position: relative; display: flex; flex-direction: column; justify-content: space-between; min-height: 48px;
    padding: 5px 6px; border: 1px solid color-mix(in srgb, var(--evsc-fg) 10%, transparent); border-radius: 10px;
    background: color-mix(in srgb, var(--evsc-fg) 4%, transparent); color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .mc-cell.pos { background: color-mix(in srgb, var(--pp-green) calc(var(--mc-a) * 100%), transparent); border-color: color-mix(in srgb, var(--pp-green) 45%, transparent); }
  .mc-cell.neg { background: color-mix(in srgb, var(--evsc-sys-red, #ff453a) calc(var(--mc-a) * 100%), transparent); border-color: color-mix(in srgb, var(--evsc-sys-red, #ff453a) 45%, transparent); }
  .mc-cell.sel { outline: 2px solid var(--evsc-fg); outline-offset: 1px; }
  .mc-pad { visibility: hidden; }
  .mc-future { cursor: default; opacity: 0.45; background: none; border-style: dashed; }
  .mc-day { font-size: 0.68rem; color: var(--evsc-fg-mid); line-height: 1; }
  .mc-cell.pos .mc-day, .mc-cell.neg .mc-day { color: inherit; opacity: 0.8; }
  .mc-val { align-self: flex-end; font-size: 0.95rem; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.1; white-space: nowrap; }
  @media (max-width: 600px) {
    .month-cal { gap: 3px; }
    .mc-cell { min-height: 42px; padding: 4px; border-radius: 8px; }
    .mc-val { font-size: 0.8rem; align-self: center; }
  }
  .month-legend { display: flex; align-items: center; gap: 4px 14px; flex-wrap: wrap; margin: 2px 0 10px; }
  .month-legend span { display: inline-flex; align-items: center; gap: 6px; }
  .mb-key { display: inline-block; width: 10px; height: 10px; border-radius: 2px; background: var(--pp-green); }
  .mb-key.neg { background: var(--evsc-sys-red, #ff453a); }
  .tile.month-solar b { color: #f5a623; }
  .tile small { display: block; margin-top: 2px; font-size: 0.72rem; }
  .month-view { margin: 2px 0 8px; gap: 4px; }
  .month-view button { padding: 5px 14px; font-size: 12px; }
  .month-nav { display: flex; align-items: center; justify-content: center; gap: 14px; margin: 0 0 8px; }
  .month-nav b { min-width: 9em; text-align: center; font-weight: 600; }
  .month-step { appearance: none; display: inline-flex; padding: 4px; border: 0; border-radius: 50%; background: none; color: var(--evsc-fg); cursor: pointer; }
  .month-step:disabled { opacity: 0.25; cursor: default; }
  .month-step ha-icon { --mdc-icon-size: 20px; }
  .month-cal.year { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .mc-cell.mc-month { min-height: 54px; }
  .mc-today { position: absolute; top: 5px; right: 6px; width: 6px; height: 6px; border-radius: 50%; background: var(--evsc-aurora-violet, #a78bfa); box-shadow: 0 0 6px var(--evsc-aurora-violet, #a78bfa); }
  .mb-key.today { background: var(--evsc-aurora-violet, #a78bfa); border-radius: 50%; width: 8px; height: 8px; }
  .month-simple { display: flex; align-items: center; gap: 10px; }
  .month-simple ha-icon { color: var(--pp-green); }
  .np-temp { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
  .np-temp polyline { fill: none; stroke: #64d2ff; stroke-width: 1.5; stroke-dasharray: 4 3; opacity: 0.85; }
  .np-temp-label { position: absolute; transform: translate(-50%, -130%); font-size: 10px; font-weight: 600;
    color: #64d2ff; pointer-events: none; font-variant-numeric: tabular-nums; }
  .dot.temp { background: none; border-top: 2px dashed #64d2ff; border-radius: 0; height: 0; width: 12px; }
  .cyc-area { position: relative; width: 100%; height: 100%; display: flex; justify-content: center; align-items: flex-end; }
  .cyc-limit { position: absolute; left: -3px; right: -3px; height: 0; border-top: 2px dashed var(--evsc-sys-red, #ff453a);
    opacity: 0.6; pointer-events: none; }
  .dot.cyc-line { background: none; border-top: 2px dashed var(--evsc-sys-red, #ff453a); border-radius: 0; height: 0; width: 12px; }
  .card .stats.hstats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .hstats b { display: flex; flex-direction: column; align-items: center; text-align: center; }
  .hstats b small { font-size: 0.72rem; font-weight: 600; color: var(--evsc-fg-mid); margin-bottom: 2px; }
  .hstats b.loss, .hstats b.loss small { color: var(--evsc-sys-red); }
  @media (max-width: 520px) {
    .card .stats.hstats { gap: 6px; }
    .card .stats.hstats > div { padding-left: 6px; padding-right: 6px; }
    .card .stats.hstats span { letter-spacing: 0.04em; font-size: 0.6rem; }
    .card .stats.hstats b { font-size: 0.95rem; white-space: nowrap; }
  }
  .content { max-width: 1180px; margin: 0 auto; padding: clamp(14px, 2.6vw, 36px);
    display: grid; gap: clamp(14px, 1.6vw, 22px); }
  .content > * { min-width: 0; }
  .card, .hero { position: relative; background: var(--evsc-surface); border: 1px solid var(--evsc-stroke);
    border-radius: var(--evsc-radius-lg); box-shadow: var(--evsc-shadow-soft); padding: 22px;
    backdrop-filter: var(--evsc-blur); -webkit-backdrop-filter: var(--evsc-blur); transform: translateZ(0);
    touch-action: pan-y; }
  h2 { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin: 0 0 14px;
    font-size: 13px; font-weight: 600; color: var(--evsc-fg-low); text-transform: uppercase; letter-spacing: 0.08em; }
  h2 > ha-icon { --mdc-icon-size: 18px; }
  h2 .shadow { text-transform: none; letter-spacing: 0; }
  h3.sub { margin: 16px 0 8px; font-size: 12px; font-weight: 600; color: var(--evsc-fg-low);
    text-transform: uppercase; letter-spacing: 0.08em; }
  .muted { color: var(--secondary-text-color); margin: 0; }
  .small { font-size: 12px; margin-top: 8px; }

  .scene { display: block; width: 100%; height: auto; max-height: 460px; overflow: visible; }
  /* The 3D house and the charger card (v0.72.0). */
  .iso-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; flex-wrap: wrap; }
  .iso-head h2 { margin: 0; }
  .iso-price { font-size: 12px; color: var(--evsc-fg-mid); display: flex; flex-direction: column; align-items: flex-end; gap: 1px; }
  .iso-price b { color: var(--evsc-fg); }
  /* Solar under the house picture (v0.81.0). */
  .sol-strip { display: grid; align-items: start; gap: 12px 16px; margin-top: 12px; padding-top: 12px;
    border-top: 1px solid var(--evsc-stroke); }
  .sol-label ha-icon { --mdc-icon-size: 16px; margin-right: 4px; vertical-align: -3px; }
  .sol-tile { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .sol-label { font-size: 12px; color: var(--evsc-fg-mid); }
  .sol-value b { font-size: 20px; font-weight: 650; color: var(--evsc-fg); font-variant-numeric: tabular-nums; }
  .sol-value small { font-size: 12px; color: var(--evsc-fg-mid); }
  .sol-sub { font-size: 12px; color: var(--evsc-fg-mid); }
  .sol-bar { position: relative; display: block; height: 5px; border-radius: 3px; background: var(--evsc-stroke); margin-top: 5px; }
  .sol-bar i { display: block; height: 100%; border-radius: 3px; background: #f5a623; }
  .sol-mark { position: absolute; top: -3px; width: 2px; height: 11px; margin-left: -1px; border-radius: 1px;
    background: var(--evsc-fg); opacity: .75; }
  .sol-pct { color: var(--evsc-fg); font-weight: 650; font-variant-numeric: tabular-nums; }
  .iso-price b.p-cheap, .price-now b.p-cheap { color: var(--pp-green); }
  .iso-price b.p-dear, .price-now b.p-dear { color: var(--evsc-sys-red); }
  .scene.iso { max-height: 520px; margin: 4px auto 0; }
  .iso-chip rect { fill: var(--evsc-solid); fill-opacity: 0.9; stroke: var(--evsc-stroke-strong); stroke-width: 1; }
  .iso-chip rect.iso-pill { fill-opacity: 0.14; stroke-opacity: 0.4; }
  .iso-chip.ev > rect:first-child { stroke-opacity: 0.6; }
  .iso-chip text { text-anchor: middle; }
  .iso-chip text.left { text-anchor: start; }
  .iso-v { font-size: 13px; font-weight: 700; fill: var(--evsc-fg); }
  .iso-s { font-size: 9.5px; font-weight: 600; fill: var(--evsc-fg-mid); }
  .iso-p { font-size: 10px; font-weight: 700; text-anchor: start !important; }
  /* Neon glass (v0.82.0): always dark, its own glass labels and flows. */
  .card.neon-card {
    --evsc-solid: #0c122c; --evsc-stroke: rgba(140, 170, 255, 0.14); --evsc-stroke-strong: rgba(140, 170, 255, 0.22);
    --evsc-fg: #eef1ff; --evsc-fg-mid: rgba(200, 210, 255, 0.68); --evsc-fg-low: rgba(200, 210, 255, 0.45);
    --primary-text-color: var(--evsc-fg); --secondary-text-color: var(--evsc-fg-mid);
    color: var(--evsc-fg);
    background: radial-gradient(120% 70% at 50% 0%, #16204a 0%, #0a0f24 48%, #05070f 100%);
    border: 1px solid rgba(120, 160, 255, 0.16); }
  .neon-card h2 { color: #8d97c8; }
  .neon-card .iso-chip rect { fill: rgba(12, 18, 44, 0.78); fill-opacity: 1; stroke: rgba(140, 170, 255, 0.24); }
  .neon-card .iso-chip rect.iso-pill { fill-opacity: 0.16; }
  .iso-accent { display: none; }
  .neon-card .iso-accent { display: inline; filter: drop-shadow(0 0 3px currentColor); }
  .neon-card .sc-chip { background: rgba(255, 255, 255, 0.06); border-color: rgba(140, 170, 255, 0.2); color: var(--evsc-fg); }
  .nx-idle { fill: none; stroke: rgba(140, 160, 220, 0.3); stroke-width: 1.1; stroke-dasharray: 2 5; }
  .nx-glow { fill: none; stroke-linecap: round; stroke-linejoin: round; opacity: 0.16; filter: blur(2.4px); }
  .nx-core { fill: none; stroke-linecap: round; stroke-linejoin: round; opacity: 0.75; }
  .nx-run { fill: none; stroke-linecap: round; stroke-dasharray: 2 20; opacity: 0.9; animation: nx-run linear infinite; }
  .nx-run.back { animation-name: nx-run-back; }
  .nx-dot { filter: drop-shadow(0 0 3px currentColor); }
  @keyframes nx-run { to { stroke-dashoffset: -22; } }
  @keyframes nx-run-back { to { stroke-dashoffset: 22; } }
  .charger-card .cc-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .charger-card .cc-head > div:first-child { margin-right: auto; }
  .cc-badge { font-size: 11px; font-weight: 700; padding: 4px 9px; border-radius: 999px; white-space: nowrap;
    color: var(--cb); background: color-mix(in srgb, var(--cb) 14%, transparent); border: 1px solid color-mix(in srgb, var(--cb) 45%, transparent); }
  .cc-badge.plain { --cb: var(--evsc-fg-mid); background: transparent; border-color: var(--evsc-stroke-strong); }
  .cc-name { font-size: 12px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; }
  .cc-power { font-size: 22px; font-weight: 700; margin-top: 2px; }
  .cc-status { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 700; padding: 4px 10px;
    border-radius: 999px; border: 1px solid; background: color-mix(in srgb, currentColor 13%, transparent); white-space: nowrap; }
  .cc-status i { width: 7px; height: 7px; border-radius: 50%; background: currentColor; box-shadow: 0 0 8px currentColor; }
  .cc-status.plain { color: var(--evsc-fg-mid); border-color: var(--evsc-stroke-strong); }
  .cc-status.plain i { box-shadow: none; }
  .cc-car { display: flex; justify-content: space-between; gap: 8px; font-size: 12px; margin: 12px 0 4px; }
  .cc-bar { position: relative; height: 6px; border-radius: 3px; background: var(--evsc-stroke-strong); }
  .cc-bar div { height: 100%; border-radius: 3px; }
  .cc-bar i { position: absolute; top: -2px; width: 2px; height: 10px; background: var(--evsc-fg); opacity: 0.7; }
  .cc-tiles { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; }
  .cc-tile { padding: 8px 10px; border-radius: 14px; border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong); }
  .cc-tile span { display: block; font-size: 11px; font-weight: 600; color: var(--evsc-fg-mid); }
  .cc-tile b { font-size: 16px; }
  .cc-tile small { font-size: 11px; font-weight: 600; color: var(--evsc-fg-mid); margin-left: 4px; }
  .cc-force { margin-top: 12px; padding: 12px; border-radius: 16px;
    border: 1.5px solid color-mix(in srgb, var(--cc) 55%, transparent);
    background: linear-gradient(135deg, color-mix(in srgb, var(--cc) 16%, transparent), color-mix(in srgb, var(--cc) 5%, transparent)); }
  .cc-force-head { display: flex; align-items: center; gap: 10px; }
  .cc-force-head ha-icon { color: var(--cc); --mdc-icon-size: 20px; width: 30px; height: 30px; display: grid; place-items: center;
    border-radius: 50%; background: color-mix(in srgb, var(--cc) 18%, transparent); flex: none; }
  .cc-force-head div { flex: 1; min-width: 0; }
  .cc-force-head b { display: block; font-size: 15px; }
  .cc-force-head small { display: block; font-size: 11px; font-weight: 600; color: var(--evsc-fg-mid); }
  .cc-go { flex: none; cursor: pointer; font: inherit; font-size: 12px; font-weight: 700; color: #fff; background: var(--cc);
    border: 1px solid var(--cc); padding: 6px 14px; border-radius: 999px; }
  .cc-force.on .cc-go { background: none; color: var(--cc); }
  .cc-steps { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 10px; }
  .cc-steps > div { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 6px 4px;
    border-radius: 12px; border: 1px solid var(--evsc-stroke-strong); background: var(--evsc-surface); }
  .cc-steps span { font-size: 10px; font-weight: 600; color: var(--evsc-fg-mid); }
  .cc-force p { margin: 8px 0 0; }
  .sc-track { fill: none; stroke-width: 2.6; stroke-linecap: round; opacity: 0.35; }
  .sc-track.idle { stroke-width: 1.6; stroke-dasharray: 2 5; opacity: 0.6; }
  .sc-dot { filter: drop-shadow(0 0 3px currentColor); }
  .sc-eco { fill: #2fbf71; font-weight: 600; }
  .sc-chips { display: flex; flex-wrap: wrap; gap: 6px; justify-content: center; margin-top: 6px; }
  .sc-chip { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 14px;
    border: 1px solid var(--divider-color, rgba(127,127,127,0.3)); background: none; color: inherit;
    font: inherit; font-size: 12px; cursor: pointer; }
  .sc-chip ha-icon { --mdc-icon-size: 16px; }
  .situation { text-align: center; margin: 12px 0 0; }
  @media (max-width: 520px) {
    .content { padding: 12px; }
  }

  .price-head { display: flex; justify-content: space-between; align-items: baseline; }
  .day-nav { display: flex; align-items: center; justify-content: center; gap: 6px; margin: 2px 0 8px; }
  .day-step { width: 34px; height: 30px; border-radius: 15px; border: 1px solid var(--divider-color, rgba(127,127,127,.3));
    background: none; color: var(--primary-text-color); font-size: 20px; line-height: 1; cursor: pointer; }
  .day-step:disabled { opacity: .3; cursor: default; }
  .day-label { min-width: 120px; text-align: center; font-weight: 600; font-size: 14px; background: none; border: none;
    color: var(--primary-text-color); padding: 4px 8px; font-family: inherit; }
  button.day-label { cursor: pointer; color: var(--primary-color); }
  .price-now b { font-size: 22px; }
  .np-chart { position: relative; display: flex; align-items: flex-end; gap: 3px;
    height: 120px; padding: 8px 40px 18px 6px; margin: 2px 0 6px; border-radius: 14px;
    background: radial-gradient(60% 100% at 50% 100%,
      color-mix(in srgb, var(--pp-purple) 18%, transparent), transparent 75%); }
  .np-chart.detailed { height: 170px; }
  /* The quarter view (v0.65.0): a stepped line over 96 thin columns, the
     plan as a strip under it. */
  .np-chart.quarters { gap: 0; }
  .np-qline { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  .np-qline .line { fill: none; stroke: color-mix(in srgb, var(--primary-text-color) 45%, transparent);
    stroke-width: 1.5; stroke-linejoin: round; }
  .np-qline .fill { fill: color-mix(in srgb, var(--primary-text-color) 12%, transparent); stroke: none; }
  /* v0.66.0: only the cheapest quarters purple (as the cheap hours), or the
     plan's action per quarter, like the hour bars. */
  .np-qline .q-cheap { fill: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .np-qline .q-charge { fill: var(--pp-purple); }
  .np-qline .q-solar { fill: var(--pp-solar); }
  .np-qline .q-discharge { fill: var(--pp-green); }
  .np-qline .q-sell { fill: var(--pp-sell); }
  .np-qline .past { fill: var(--card-background-color); opacity: 0.55; }
  .np-qline .now { stroke: var(--primary-text-color); stroke-width: 1.5; stroke-dasharray: 3 3; }
  .np-qstrip { display: block; flex: none; height: 6px; margin-top: 3px;
    background: color-mix(in srgb, var(--primary-text-color) 12%, transparent); }
  .np-qstrip.a-charge { background: var(--pp-purple); }
  .np-qstrip.a-solar { background: var(--pp-solar); }
  .np-qstrip.a-discharge { background: var(--pp-green); }
  .np-qstrip.a-sell { background: var(--pp-sell); }
  .np-qstrip.past { opacity: 0.45; }
  .np-chart.quarters .np-col.sel::after { content: ""; position: absolute; top: 0; bottom: 0; left: 50%;
    border-left: 2px solid var(--pp-purple); pointer-events: none; }
  .dot.qstrip { height: 4px; width: 14px; vertical-align: 1px; background: linear-gradient(90deg, var(--pp-purple) 0 33%, var(--pp-solar) 33% 66%, var(--pp-green) 66%); }
  .price-tools { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 10px; }
  .segmented.res { gap: 4px; }
  .wipe-btn.primary { background: var(--evsc-sys-blue); color: #fff; border-color: var(--evsc-sys-blue); }
  .setting-name.block { display: block; margin: 10px 0 6px; }
  .prof-edit { margin-top: 12px; display: grid; gap: 8px; }
  .prof-edit h3, .card h3 { margin: 8px 0 4px; font-size: 15px; }
  .wipe-actions.start { justify-content: flex-start; gap: 16px; }
  .learn-list { display: grid; gap: 6px; margin: 8px 0; }
  .learn-row { display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 8px 10px; border-radius: 12px; background: var(--evsc-fill, rgba(127,127,127,0.08)); }
  .learn-row > div { display: grid; gap: 2px; min-width: 0; }
  .learn-row small { color: var(--secondary-text-color); font-size: 12px; }
  .learn-row .gain { color: var(--evsc-sys-green, #2e7d32); white-space: nowrap; }
  .learn-row .loss { color: var(--evsc-sys-red); white-space: nowrap; }
  .segmented.res button { padding: 4px 10px; font-size: 12px; }
  .segmented.res.off { opacity: 0.45; }
  .np-grid { position: absolute; top: 8px; bottom: 18px; left: 6px; right: 40px; pointer-events: none; }
  .np-gridline { position: absolute; left: 0; right: 0;
    border-top: 1px dashed color-mix(in srgb, var(--primary-text-color) 18%, transparent); }
  .np-axis { position: absolute; left: calc(100% + 5px); top: -7px; font-size: 9px; font-weight: 600;
    color: var(--secondary-text-color); font-variant-numeric: tabular-nums; white-space: nowrap; }
  /* v0.88.0: the top line when a price raised the scale over the ceiling,
     and the zero line on a day with negative prices. */
  .np-gridline.raised { border-top: 1.5px solid var(--evsc-sys-orange, #ff9500); }
  .np-gridline.raised .np-axis { color: var(--evsc-sys-orange, #ff9500); font-weight: 700; pointer-events: auto; }
  /* v0.90.0: the user's green line, over the bars. */
  .np-gridline.green { border-top: 2.5px solid var(--evsc-sys-green, #34c759); z-index: 2;
    box-shadow: 0 0 6px color-mix(in srgb, var(--evsc-sys-green, #34c759) 60%, transparent); }
  .np-gridline.green .np-axis { color: var(--evsc-sys-green, #34c759); font-weight: 800; font-size: 10px; }
  .np-gridline.zero { border-top: 1px solid color-mix(in srgb, var(--primary-text-color) 40%, transparent); }
  .np-soc { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  .np-soc polyline { fill: none; stroke: var(--pp-soc); stroke-width: 2; stroke-linejoin: round; }
  .np-readout { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; min-height: 20px;
    margin: 8px 0 4px 6px; font-size: 12px; color: var(--secondary-text-color);
    font-variant-numeric: tabular-nums; }
  .np-readout strong { font-size: 15px; color: var(--primary-text-color); }
  .np-readout .hint { margin-left: auto; font-size: 10px; opacity: 0.8; }
  .np-col { flex: 1 1 0; min-width: 0; height: 100%; display: flex; flex-direction: column;
    justify-content: flex-end; position: relative; cursor: pointer;
    -webkit-tap-highlight-color: transparent; }
  .np-bar { width: 100%; border-radius: 4px 4px 2px 2px;
    background: color-mix(in srgb, var(--primary-text-color) 16%, transparent);
    transition: height 280ms ease; }
  .np-bar.cheap { background: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .np-bar.a-charge { background: linear-gradient(180deg, var(--pp-purple), var(--pp-indigo));
    box-shadow: 0 0 10px color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .np-bar.a-solar { background: linear-gradient(180deg, var(--pp-solar), color-mix(in srgb, var(--pp-solar) 60%, #c77d00)); }
  .np-bar.a-discharge { background: linear-gradient(180deg, var(--pp-green), color-mix(in srgb, var(--pp-green) 65%, #0b6b2a)); }
  .np-bar.a-sell { background: linear-gradient(180deg, var(--pp-sell), color-mix(in srgb, var(--pp-sell) 60%, #0a5d66)); }
  /* An hour whose price is not published yet (v0.32.0): a faint hatched
     placeholder over the whole height, so it never looks like cheap power. */
  .np-bar.unknown, .np-bar.unknown[class*="a-"], .np-bar.unknown[class*="plan-"] {
    background: repeating-linear-gradient(135deg,
      color-mix(in srgb, var(--primary-text-color) 14%, transparent) 0 3px, transparent 3px 7px);
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 18%, transparent);
    opacity: 0.7; }
  .dot.unknown { background: repeating-linear-gradient(135deg,
      color-mix(in srgb, var(--primary-text-color) 40%, transparent) 0 2px, transparent 2px 4px);
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 30%, transparent); }
  /* The ready time in the charge plan (v0.32.0): a green line on the edge
     of the hour it falls in, with its label. */
  .np-ready { position: absolute; top: -4px; bottom: 0; width: 0; z-index: 2; pointer-events: none;
    border-left: 2px solid var(--pp-green); }
  .np-ready span { position: absolute; top: -2px; left: 4px; white-space: nowrap; font-size: 9px;
    font-weight: 700; color: var(--pp-green); background: color-mix(in srgb, var(--card-background-color, #000) 70%, transparent);
    padding: 0 3px; border-radius: 3px; }
  .np-ready.flip span { left: auto; right: 4px; }
  .dot.ready { width: 2px; height: 10px; border-radius: 1px; vertical-align: -2px; background: var(--pp-green); }
  /* Charge plan (v0.31.0): the cheapest hours only outlined, so planned
     charging (filled) stands out. */
  .np-bar.plan-cheap { background: color-mix(in srgb, var(--primary-text-color) 10%, transparent);
    box-shadow: inset 0 0 0 1.5px color-mix(in srgb, var(--pp-purple) 70%, transparent); }
  .np-bar.plan-blocked { background: color-mix(in srgb, var(--primary-text-color) 10%, transparent);
    box-shadow: inset 0 0 0 1.5px var(--pp-solar); }
  .dot.plan-blocked { background: transparent; box-shadow: inset 0 0 0 1.5px var(--pp-solar); }
  .np-bar.reserve { background-image: repeating-linear-gradient(135deg,
    color-mix(in srgb, var(--pp-solar) 35%, transparent) 0 3px, transparent 3px 6px); }
  .dot.plan-cheap { background: color-mix(in srgb, var(--primary-text-color) 10%, transparent);
    box-shadow: inset 0 0 0 1.5px color-mix(in srgb, var(--pp-purple) 70%, transparent); }
  /* v0.91.0: covers the house (green, bottom) and sells (turquoise). */
  .np-bar.both { background: linear-gradient(0deg, var(--pp-green) 0 var(--both, 50%), var(--pp-sell) var(--both, 50%) 100%); }
  .dot.a-both { background: linear-gradient(0deg, var(--pp-green) 0 50%, var(--pp-sell) 50% 100%); }
  .np-bar.past { opacity: 0.4; }
  .np-bar.now { outline: 2px solid var(--primary-text-color); outline-offset: 1px; }
  .np-col.sel .np-bar { outline: 2px solid var(--pp-purple); outline-offset: 1px; }
  .np-col.sel .np-bar.now { outline-color: var(--primary-text-color); }
  .np-outcome { display: block; height: 4px; margin-top: 3px; border-radius: 2px; }
  /* v0.50.0: followed above the bars, controlled below. */
  .np-barbox { flex: 1 1 auto; min-height: 0; display: flex; align-items: flex-end; }
  .np-top { flex: none; height: 10px; display: flex; flex-direction: column; justify-content: flex-start; }
  .np-top .np-outcome, .np-top .np-outcome.miss { margin-top: 0; }
  .np-lanes { flex: none; display: flex; flex-direction: column; }
  .np-lanes i { display: block; height: 3px; margin-top: 2px; border-radius: 2px; }
  .np-lanes i.none { background: none; }
  .dot.lane { height: 3px; width: 14px; vertical-align: 2px; }
  .dev-mark i { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 5px; vertical-align: 0; }
  .dev-mark.off { color: var(--evsc-fg-low); }
  .dev-mark.off i { background: var(--evsc-fg-low); opacity: 0.5; }
  .cdot { display: inline-block; flex: none; width: 10px; height: 10px; border-radius: 50%;
    box-shadow: 0 0 0 2px color-mix(in srgb, var(--card-background-color, #000) 60%, transparent); }
  .cdot.none { background: none; box-shadow: none; }
  .np-outcome.a-charge { background: var(--pp-purple); }
  .np-outcome.a-solar { background: var(--pp-solar); }
  .np-outcome.a-discharge { background: var(--pp-green); }
  .np-outcome.a-sell { background: var(--pp-sell); }
  .np-outcome.a-idle { background: color-mix(in srgb, var(--primary-text-color) 30%, transparent); }
  .np-outcome.miss { height: 6px; margin-top: 2px; box-shadow: 0 0 0 1.5px var(--pp-miss); }
  .np-outcome.split { display: flex; gap: 1px; overflow: hidden; }
  .np-outcome.split b { flex: 1; height: 100%; }
  .np-outcome.split b.a-charge { background: var(--pp-purple); }
  .np-outcome.split b.a-solar { background: var(--pp-solar); }
  .np-outcome.split b.a-discharge { background: var(--pp-green); }
  .np-outcome.split b.a-sell { background: var(--pp-sell); }
  .np-outcome.split b.a-idle { background: color-mix(in srgb, var(--primary-text-color) 30%, transparent); }
  .np-tick { position: absolute; bottom: -16px; left: 0; font-size: 9px; font-weight: 600;
    color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .np-legend { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 10px;
    color: var(--secondary-text-color); padding-left: 6px; }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 5px;
    vertical-align: -1px; background: color-mix(in srgb, var(--primary-text-color) 16%, transparent); }
  .dot.cheap { background: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .dot.a-charge { background: var(--pp-purple); }
  .dot.a-solar { background: var(--pp-solar); }
  .dot.a-discharge { background: var(--pp-green); }
  .dot.a-sell { background: var(--pp-sell); }
  .dot.soc { height: 2px; vertical-align: 2px; background: var(--pp-soc); }
  .dot.miss { height: 6px; width: 14px; vertical-align: 0; background: var(--pp-purple);
    box-shadow: 0 0 0 1.5px var(--pp-miss); }
  .followed { color: var(--pp-green); font-weight: 600; }
  .missed { color: var(--pp-miss); font-weight: 600; }
  .dot.strip { height: 4px; width: 14px; vertical-align: 1px; background: linear-gradient(90deg, var(--pp-purple) 0 33%, var(--pp-solar) 33% 66%, var(--pp-green) 66%); }
  .plan-now { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; margin: 4px 0 0;
    font-size: 14px; }
  .plan-label { color: var(--secondary-text-color); font-size: 12px; }
  .act.a-charge { color: var(--pp-purple); }
  .act.a-solar { color: var(--pp-solar); }
  .act.a-discharge { color: var(--pp-green); }
  .act.a-sell { color: var(--pp-sell); }
  .link-btn { background: none; border: 0; padding: 4px 0; color: var(--evsc-sys-blue); font: inherit; font-size: 13px; cursor: pointer; text-decoration: underline; }
  .shadow { margin-left: auto; font-size: 11px; padding: 1px 8px; border-radius: 10px;
    border: 1px solid color-mix(in srgb, var(--pp-purple) 50%, transparent); color: var(--pp-purple); }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(100px, 1fr)); gap: 8px;
    margin-top: 12px; text-align: center; }
  .stats div { display: flex; flex-direction: column; align-items: center; }
  .stats span, .tile span { font-size: 12px; color: var(--secondary-text-color); }
  .setting { display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 6px 0; border-bottom: 1px solid var(--divider-color, rgba(0,0,0,0.08)); }
  .setting:last-of-type { border-bottom: none; }
  .setting-name { font-size: 14px; }
  .stepper { display: flex; align-items: center; gap: 10px; }
  .stepper b { min-width: 72px; text-align: center; font-variant-numeric: tabular-nums; }
  .stepper small { font-weight: normal; color: var(--secondary-text-color); }
  .stepper button { width: 32px; height: 32px; border-radius: 50%; cursor: pointer; font-size: 18px; line-height: 1;
    border: 1px solid var(--divider-color, rgba(0,0,0,0.15)); background: none; color: var(--primary-text-color); }
  .link { margin-top: 8px; background: none; border: none; padding: 4px 0; cursor: pointer;
    color: var(--primary-color); font-size: 14px; }

  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; }
  .tile { display: flex; flex-direction: column; padding: 10px; border-radius: 8px;
    background: var(--secondary-background-color); }
  .tile b { font-size: 16px; }
  .tile small { font-size: 11px; color: var(--secondary-text-color); margin-top: 3px; }
  .cost-tiles { margin: 4px 0 12px; }
  h2 ha-icon { --mdc-icon-size: 20px; vertical-align: -3px; margin-right: 4px; }
  .device-row { display: flex; align-items: center; gap: 10px; width: 100%; padding: 10px 4px;
    background: none; border: none; border-bottom: 1px solid var(--divider-color, rgba(0,0,0,0.08));
    color: var(--primary-text-color); font-size: 14px; text-align: left; cursor: pointer; }
  .device-row:last-child { border-bottom: none; }
  .auto-row { display: flex; align-items: center; gap: 8px;
    border-bottom: 1px solid var(--divider-color, rgba(127,127,127,0.2)); }
  .auto-row:last-of-type { border-bottom: none; }
  .auto-row .device-row { border-bottom: none; flex: 1; min-width: 0; }
  .auto-row .toggle { flex: none; }
  .auto-row.off .device-row { opacity: 0.6; }
  .device-name { flex: 1; min-width: 0; }
  .device-name small { display: block; font-size: 11px; color: var(--secondary-text-color); }
  .device-state { font-size: 12px; color: var(--secondary-text-color); }
  .device-name small.state-line { display: none; }
  /* A phone (v0.74.0): in the automation card the mode badge on its own
     line under the name, the state on its own line, nothing beside them. */
  @media (max-width: 600px) {
    .auto-row .device-name .shadow { display: table; margin: 4px 0 2px; }
    .auto-row .device-name small.state-line { display: block; }
    .auto-row .device-row > .device-state { display: none; }
  }
  .device-select { width: 100%; padding: 8px; border-radius: 8px; font-size: 14px;
    background: var(--card-background-color, #fff); color: var(--primary-text-color);
    border: 1px solid var(--divider-color, rgba(0,0,0,0.15)); }
  .tabs { flex-wrap: wrap; }
  .setting-block { padding: 6px 0 10px; border-bottom: 1px solid var(--divider-color, rgba(0,0,0,0.08)); }
  .setting-block .setting-name { display: block; margin-bottom: 6px; }
  .week { padding: 6px 0; border-bottom: 1px solid var(--divider-color, rgba(0,0,0,0.08)); }
  .day-row { display: flex; align-items: center; gap: 8px; padding: 4px 0; }
  .day-name { width: 40px; font-size: 14px; }
  select.time { padding: 4px 6px; border-radius: 6px; font-size: 14px;
    background: var(--card-background-color, #fff); color: var(--primary-text-color);
    border: 1px solid var(--divider-color, rgba(0,0,0,0.15)); }
  .toggle { position: relative; width: 40px; height: 22px; border-radius: 11px; cursor: pointer; padding: 0;
    border: none; background: color-mix(in srgb, var(--primary-text-color) 25%, transparent); flex: none; }
  .toggle i { position: absolute; top: 3px; left: 3px; width: 16px; height: 16px; border-radius: 50%;
    background: #fff; transition: left 150ms ease; }
  .toggle.on { background: var(--pp-indigo); }
  .toggle.on i { left: 21px; }
  .toggle:disabled { opacity: 0.4; cursor: default; }
  .sched { display: flex; gap: 2px; height: 36px; margin: 10px 0 20px; }
  .sched-cell { position: relative; flex: 1 1 0; min-width: 0; display: flex; align-items: flex-end;
    border-radius: 3px; background: color-mix(in srgb, var(--primary-text-color) 10%, transparent); }
  .sched-cell i { display: block; width: 100%; border-radius: 3px;
    background: linear-gradient(180deg, var(--pp-purple), var(--pp-indigo)); }
  .sched-cell.blocked { outline: 1px dashed var(--pp-solar); outline-offset: -1px; }
  .sched-cell.solar i { background: linear-gradient(180deg, var(--pp-solar), #d4880f); }
  .sched-cell.cheap i { background: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .dot.a-cheap { background: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .day-row.head span:not(.day-name) { flex: 1; }
  .day-row .stepper { margin-left: auto; }
  .dot.a-solar { background: var(--pp-solar); }
  .sched-cell.now { outline: 2px solid var(--primary-text-color); outline-offset: 1px; }
  .sched-tick { position: absolute; bottom: -16px; left: 0; font-size: 9px; font-weight: 600;
    color: var(--secondary-text-color); }
  .dot.blocked { background: none; outline: 1px dashed var(--pp-solar); }
  .mini { display: flex; gap: 1px; height: 6px; margin-top: 4px; max-width: 260px; }
  .mini i { flex: 1 1 0; min-width: 0; border-radius: 1px;
    background: color-mix(in srgb, var(--primary-text-color) 10%, transparent); }
  .mini i.on { background: var(--pp-purple); }
  .mini.ev i.on { background: #58a6ff; }
  .mini.eco i.on { background: #2fbf71; }
  .np-ev { display: block; height: 3px; margin-top: 2px; border-radius: 2px; background: #58a6ff; }
  .np-eco { display: block; height: 3px; margin-top: 2px; border-radius: 2px; background: #2fbf71; }
  .dot.eco { background: #2fbf71; height: 3px; vertical-align: 2px; }
  .eco-text, .tile span.eco-text { color: #2fbf71; font-weight: 600; }
  .segmented button.on .eco-text { color: inherit; }
  .eco-now b { color: #2fbf71; }
  .warn-text { color: var(--warning-color, #f0a020); }
  .xfer-kind { margin: 10px 0 4px; }
  .xfer-file { margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--evsc-stroke); display: grid; gap: 10px; }
  .xfer-file ha-icon { --mdc-icon-size: 16px; vertical-align: -3px; }
  .xfer-missing-title { margin: 4px 0 0; font-size: 13px; font-weight: 600; }
  .xfer-missing { margin: 0; padding-left: 18px; font-size: 13px; color: var(--evsc-fg-mid); }
  .report-form { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--evsc-stroke); display: grid; gap: 10px; }
  .report-form h3 { margin: 0; font-size: 15px; }
  .report-dates { display: flex; gap: 12px; flex-wrap: wrap; }
  .report-dates .wipe-field { flex: 0 1 auto; display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
  [data-report="open"] ha-icon { --mdc-icon-size: 18px; vertical-align: -4px; }
  .wipe-actions { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; margin-top: 12px; }
  .wipe-btn, .wipe-cancel { appearance: none; cursor: pointer; padding: 9px 16px; border-radius: 999px;
    font: inherit; font-size: 0.92rem; font-weight: 600; color: var(--evsc-fg);
    border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong);
    touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
  .wipe-btn { color: var(--evsc-sys-red); border-color: color-mix(in srgb, var(--evsc-sys-red) 45%, transparent); }
  .wipe-btn.danger { background: var(--evsc-sys-red); color: #fff; border-color: var(--evsc-sys-red); }
  .wipe-btn:disabled, .wipe-cancel:disabled { opacity: 0.45; cursor: default; }
  .wipe-cats { display: grid; gap: 10px; margin: 4px 0 14px; }
  .wipe-cat { display: flex; gap: 10px; align-items: flex-start; cursor: pointer; }
  .wipe-cat input { width: 18px; height: 18px; margin: 2px 0 0; accent-color: var(--evsc-sys-red); flex: none; }
  .wipe-cat span { display: grid; gap: 2px; font-size: 14px; }
  .wipe-cat b { font-weight: 600; }
  .wipe-cat small { color: var(--evsc-fg-mid, var(--secondary-text-color)); font-size: 12px; }
  .wipe-field { display: flex; align-items: center; justify-content: space-between; gap: 10px;
    flex-wrap: wrap; margin: 10px 0 4px; font-size: 14px; }
  .wipe-field input { font: inherit; font-size: 14px; padding: 7px 10px; border-radius: 10px;
    border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong); color: var(--evsc-fg);
    min-width: 0; max-width: 100%; }
  .wipe-field input[type="text"] { width: 140px; }
  .wipe-warn { color: var(--evsc-sys-red); font-weight: 600; font-size: 14px; margin: 12px 0 0; }
  .wipe-result { font-size: 14px; margin: 10px 0 0; color: var(--evsc-sys-green); }
  .wipe-result.err { color: var(--evsc-sys-red); }
  .dot.ev { background: #58a6ff; height: 3px; vertical-align: 2px; }

  /* ---------- EV Smart Charger components (v0.25.0) ---------- */
  .muted { color: var(--evsc-fg-mid); }
  .small { font-size: 12px; line-height: 1.5; color: var(--evsc-fg-low); }
  button, select { touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
  .shadow { border-radius: 999px; padding: 2px 10px; font-weight: 600;
    background: color-mix(in srgb, var(--pp-purple) 14%, transparent); }
  .link { font-weight: 600; color: var(--evsc-sys-blue); }

  /* Metric tiles: glass, eyebrow label, a coloured corner per tile. */
  .tiles { grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
  .tile, .stats > div { position: relative; overflow: hidden; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 6px; text-align: center; min-width: 0;
    padding: 12px 14px; border-radius: var(--evsc-radius); border: 1px solid var(--evsc-stroke);
    background: var(--evsc-surface-strong); box-shadow: var(--evsc-shadow-soft),
      inset 0 1px 0 color-mix(in srgb, white 25%, transparent);
    overflow-wrap: anywhere; transition: transform 200ms var(--evsc-spring), box-shadow 200ms var(--evsc-spring); }
  .tile::before, .stats > div::before { content: ""; position: absolute; inset: 0; pointer-events: none; opacity: 0.18;
    background: radial-gradient(120% 80% at 100% 0%, var(--evsc-tone, transparent), transparent 60%); }
  .tile:nth-child(4n+1), .stats > div:nth-child(4n+1) { --evsc-tone: var(--evsc-sys-orange); }
  .tile:nth-child(4n+2), .stats > div:nth-child(4n+2) { --evsc-tone: var(--evsc-sys-red); }
  .tile:nth-child(4n+3), .stats > div:nth-child(4n+3) { --evsc-tone: var(--evsc-sys-teal); }
  .tile:nth-child(4n+4), .stats > div:nth-child(4n+4) { --evsc-tone: var(--evsc-sys-cyan); }
  .tile span, .stats span { font-size: 0.7rem; font-weight: 600; letter-spacing: 0.14em; text-transform: uppercase;
    color: var(--evsc-fg-low); }
  .tile b { font-size: clamp(1.1rem, 2vw, 1.5rem); font-weight: 700; letter-spacing: -0.02em; line-height: 1.1; }
  .stats { grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin-top: 14px; }
  .stats b { font-size: 1.05rem; font-weight: 700; letter-spacing: -0.01em; }

  /* Settings: each one a control card inside the card. */
  .setting, .setting-block { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 10px 12px; margin: 0 0 10px; padding: 14px 16px; border: 1px solid var(--evsc-stroke);
    border-radius: var(--evsc-radius); background: var(--evsc-surface-strong); }
  .setting:last-of-type { border-bottom: 1px solid var(--evsc-stroke); }
  .setting-block { display: block; }
  .setting-name { flex: 1 1 140px; min-width: 0; font-size: 0.98rem; font-weight: 600; line-height: 1.2; }
  .setting-block .setting-name { margin-bottom: 10px; }
  .setting + .muted.small, .setting-block .muted.small { margin: -4px 4px 12px; }
  .price-warn { display: flex; flex-direction: column; gap: 6px; padding: 12px 14px; border-radius: 12px;
    border: 1px solid rgba(245,166,35,.55); background: rgba(245,166,35,.10); color: var(--evsc-fg-mid); line-height: 1.45; }
  .price-warn b { color: var(--evsc-fg, inherit); }
  .notice-list { display: flex; flex-direction: column; gap: 8px; max-height: 420px; overflow-y: auto; }
  .notice-row { padding: 10px 12px; border-radius: 12px; background: var(--evsc-glass-2, rgba(127,127,127,.08)); }
  .notice-head { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
  .notice-title { font-weight: 600; }
  .notice-time { font-size: 12px; color: var(--evsc-fg-low); white-space: nowrap; }
  .notice-msg { font-size: 13px; line-height: 1.45; color: var(--evsc-fg-mid); margin-top: 4px; }
  .notice-unsent { font-size: 12px; color: var(--evsc-fg-low); margin-top: 4px; font-style: italic; }
  .setting-block .muted.small { margin: 10px 0 0; }

  /* iOS toggle, green when on (red for stop, orange for boost). */
  .toggle { width: 51px; height: 31px; border-radius: 999px; padding: 2px;
    background: color-mix(in srgb, var(--evsc-fg-low) 24%, transparent); transition: background 250ms var(--evsc-spring); }
  .toggle i { top: 2px; left: 2px; width: 27px; height: 27px;
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.06), 0 3px 8px rgba(0, 0, 0, 0.15);
    transition: left 280ms var(--evsc-spring); }
  .toggle.on { background: var(--evsc-sys-green); }
  .toggle.on.tone-red { background: var(--evsc-sys-red); }
  .toggle.on.tone-amber { background: var(--evsc-deep-orange); }
  .toggle.on i { left: 22px; }

  /* Stepper: − value + in their own boxes. */
  .stepper { display: grid; grid-template-columns: auto minmax(84px, auto) auto; gap: 8px; align-items: center; }
  .stepper button { width: auto; height: auto; min-width: 44px; min-height: 40px; padding: 8px 12px;
    border-radius: 14px; border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong);
    color: var(--evsc-fg); font: inherit; font-weight: 600; font-size: 1rem;
    transition: transform 160ms var(--evsc-spring), background 160ms ease; }
  .stepper button:hover { background: color-mix(in srgb, var(--evsc-sys-blue) 12%, var(--evsc-surface-strong));
    border-color: color-mix(in srgb, var(--evsc-sys-blue) 30%, var(--evsc-stroke)); }
  .stepper button:active { transform: scale(0.96); }
  .stepper b { display: flex; align-items: center; justify-content: center; gap: 5px; min-height: 40px; padding: 0 12px;
    border-radius: 14px; border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong);
    font-size: 1.05rem; font-weight: 700; letter-spacing: -0.02em; min-width: 84px; }
  .stepper small { font-size: 0.78rem; font-weight: 500; color: var(--evsc-fg-mid); }

  select.time, .device-select { appearance: auto; padding: 8px 10px; border-radius: 14px; font: inherit; font-size: 14px;
    font-weight: 600; color: var(--evsc-fg); background: var(--evsc-surface-strong); border: 1px solid var(--evsc-stroke); }
  .device-select { padding: 12px 14px; }

  /* Lists of devices (Overview). */
  .device-row, .auto-row { border-bottom-color: var(--evsc-stroke); }
  .device-row { color: var(--evsc-fg); font: inherit; font-size: 15px; font-weight: 600; padding: 12px 4px; }
  .device-name small { font-weight: 400; }
  .auto-row .device-row { font-size: 15px; }

  /* Weekly planner: one glass row per day, today in blue. */
  .week { border-bottom: none; display: grid; gap: 8px; }
  .day-row { gap: 10px; padding: 8px 12px; border-radius: 16px; border: 1px solid var(--evsc-stroke);
    background: var(--evsc-surface-strong); }
  .day-row.head { background: none; border: none; padding: 0 12px; font-size: 11px; font-weight: 700;
    letter-spacing: 0.08em; text-transform: uppercase; color: var(--evsc-fg-low); }
  .day-row.today { border-color: color-mix(in srgb, var(--evsc-sys-blue) 55%, transparent);
    background: color-mix(in srgb, var(--evsc-sys-blue) 10%, var(--evsc-surface-strong)); }
  .day-row.today .day-name { color: var(--evsc-sys-blue); }
  .day-name { font-weight: 700; }
  .day-row .stepper { grid-template-columns: auto minmax(64px, auto) auto; gap: 4px; }
  .day-row .stepper button { min-width: 34px; min-height: 34px; padding: 4px 8px; }
  .day-row .stepper b { min-width: 64px; min-height: 34px; font-size: 0.95rem; }
  .cc-steps .stepper { grid-template-columns: auto minmax(52px, 1fr) auto; gap: 4px; width: 100%; }
  .cc-steps .stepper button { min-width: 32px; min-height: 32px; padding: 2px 6px; border-radius: 50%; }
  .cc-steps .stepper b { min-width: 0; min-height: 32px; padding: 0 4px; font-size: 1rem; }

  /* Weekly planner for a charger (v0.29.0): EV Smart Charger's layout. */
  .wp-sub { margin: -6px 0 14px; font-size: 11px; color: var(--evsc-fg-low); }
  .wp-grid { display: grid; grid-template-columns: 70px repeat(7, minmax(0, 1fr)); gap: 6px; align-items: center; }
  .wp-grid > * { min-width: 0; }
  .wp-header { font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--evsc-fg-low);
    font-weight: 700; text-align: center; padding: 4px 0; }
  .wp-header.today { color: var(--evsc-sys-blue); }
  .wp-row-label { font-size: 12px; color: var(--evsc-fg-mid); font-weight: 600; padding-right: 6px; }
  .wp-cell { padding: 6px 2px; border-radius: 12px; background: color-mix(in srgb, var(--evsc-fg) 4%, transparent);
    border: 1px solid var(--evsc-stroke); text-align: center; min-height: 26px; display: grid; place-items: center; }
  .wp-cell.today { background: color-mix(in srgb, var(--evsc-sys-blue) 14%, transparent);
    border-color: color-mix(in srgb, var(--evsc-sys-blue) 35%, transparent); }
  .wp-soc-row { display: flex; align-items: center; justify-content: center; gap: 2px; }
  .wp-soc { min-width: 28px; font-size: 13px; font-weight: 700; font-variant-numeric: tabular-nums; letter-spacing: -0.01em; }
  .wp-soc.ev { color: var(--evsc-sys-blue); }
  .wp-soc.time { color: var(--evsc-sys-purple); min-width: 38px; }
  .wp-soc small { font-size: 9px; color: var(--evsc-fg-low); font-weight: 600; margin-left: 1px; }
  .card .wp-mini { appearance: none; border: none; background: transparent; width: 18px; height: 18px; min-width: 0;
    min-height: 0; padding: 0; border-radius: 5px; font-size: 13px; font-weight: 600; color: var(--evsc-fg-mid);
    cursor: pointer; line-height: 1; box-shadow: none; }
  .card .wp-mini:hover { background: color-mix(in srgb, var(--evsc-fg) 8%, transparent); }
  .card .wp-tog { appearance: none; width: 38px; height: 22px; min-width: 0; min-height: 0; border: none;
    border-radius: 999px; background: rgba(120, 120, 128, 0.32); position: relative; cursor: pointer;
    transition: background 240ms var(--evsc-spring); margin: 0 auto; padding: 0; box-shadow: none; }
  .card .wp-tog::after { content: ""; width: 18px; height: 18px; background: #fff; border-radius: 50%; position: absolute;
    top: 2px; left: 2px; transition: transform 240ms var(--evsc-spring); box-shadow: 0 2px 4px rgba(0, 0, 0, 0.15); }
  .card .wp-tog.on { background: var(--evsc-sys-purple); }
  .card .wp-tog.on::after { transform: translateX(16px); }
  .wp-all { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; gap: 4px; }
  .wp-all .wp-tog { margin: 0; }
  .wp-all-label { font-size: 10px; font-weight: 600; letter-spacing: 0.04em; color: var(--evsc-fg-mid); white-space: nowrap; }
  .wp-info { margin-top: 14px; padding: 12px 14px; border-radius: 12px; background: color-mix(in srgb, var(--evsc-fg) 5%, transparent);
    border: 1px solid var(--evsc-stroke); font-size: 12px; line-height: 1.5; color: var(--evsc-fg-mid); }
  .wp-mobile { display: none; }
  .wp-mobile-all .wp-all { flex-direction: row; justify-content: flex-end; gap: 8px; padding: 0 4px 8px; }
  .wp-day-card { padding: 14px 16px; border-radius: var(--evsc-radius); background: var(--evsc-surface-strong);
    border: 1px solid var(--evsc-stroke); display: grid; gap: 10px; }
  .wp-day-card.today { border-color: color-mix(in srgb, var(--evsc-sys-blue) 40%, var(--evsc-stroke));
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--evsc-sys-blue) 22%, transparent); }
  .wp-day-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: 10px;
    border-bottom: 1px solid color-mix(in srgb, var(--evsc-fg) 6%, transparent); }
  .wp-day-name { font-size: 17px; font-weight: 700; letter-spacing: -0.02em; }
  .wp-day-card.today .wp-day-name { color: var(--evsc-sys-blue); }
  .wp-today-badge { display: inline-block; margin-left: 8px; padding: 3px 9px; border-radius: 999px; background: var(--evsc-sys-blue);
    color: #fff; font-size: 10px; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase; vertical-align: middle; }
  .wp-day-ready { display: flex; align-items: center; gap: 8px; font-size: 12px; font-weight: 600; color: var(--evsc-fg-mid); }
  .wp-day-ready .wp-tog { margin: 0; }
  .wp-day-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 12px; }
  .wp-kind { font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; }
  .wp-kind.ev { color: var(--evsc-sys-blue); }
  .wp-kind.time { color: var(--evsc-sys-purple); }
  @media (max-width: 768px) {
    .wp-grid { display: none; }
    .wp-mobile { display: flex; flex-direction: column; gap: 10px; }
    .wp-day-card .wp-soc-row { justify-content: flex-end; gap: 6px; }
    .card .wp-day-card .wp-mini { width: 30px; height: 30px; font-size: 17px; border-radius: 9px; font-weight: 500;
      background: color-mix(in srgb, var(--evsc-fg) 6%, transparent); }
    .wp-day-card .wp-soc { font-size: 16px; min-width: 42px; text-align: center; }
  }

  /* House view and prices. */
  .situation { font-size: 0.95rem; font-weight: 600; color: var(--evsc-fg-mid); }
  .sc-chip { background: var(--evsc-surface-strong); border-color: var(--evsc-stroke); font-weight: 600; }
  .price-now b { font-size: 26px; font-weight: 700; letter-spacing: -0.03em; }
  .plan-now b { font-weight: 700; }

  /* Hero: ring with the level, a banner while something live happens. */
  .hero { padding: 0; overflow: hidden; }
  .hero-body { display: grid; grid-template-columns: minmax(0, auto) minmax(0, 1fr); gap: 26px; align-items: center; padding: 26px; }
  .hero-main { min-width: 0; }
  .hero-main h1 { display: flex; align-items: center; gap: 8px; margin: 0 0 4px;
    font-size: clamp(20px, 1.8vw, 26px); font-weight: 700; letter-spacing: -0.02em; }
  .hero-main h1 ha-icon { --mdc-icon-size: 22px; color: var(--evsc-fg-mid); }
  .hero-status { margin: 0 0 14px; font-size: 0.92rem; line-height: 1.4; color: var(--evsc-fg-mid); }
  .hero-status[data-tone="charging"] { color: var(--evsc-sys-green); }
  .hero-status[data-tone="alert"] { color: var(--evsc-sys-red); }
  .hero-ring-wrap { display: flex; flex-direction: column; align-items: center; }
  .hero-ring { position: relative; width: 200px; height: 200px; display: grid; place-items: center; }
  .hero-ring svg { width: 100%; height: 100%; transform: rotate(-90deg); display: block; }
  .hero-ring circle { fill: none; stroke-linecap: round; }
  .hero-ring .ring-track { stroke: var(--evsc-stroke-strong); }
  .hero-ring .ring-progress { transition: stroke-dashoffset 800ms var(--evsc-spring);
    filter: drop-shadow(0 0 6px color-mix(in srgb, currentColor 50%, transparent)); }
  .hero-ring .ring-target line { stroke: var(--evsc-fg); stroke-width: 4; stroke-linecap: round; opacity: 0.9; }
  .hero-ring-center { position: absolute; inset: 0; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 2px; }
  .ring-headline { font-size: 2.2rem; font-weight: 700; letter-spacing: -0.04em; }
  .ring-sub { margin-top: 2px; font-size: 0.85rem; font-weight: 600; color: var(--evsc-fg-mid); }
  .ring-inner { font-size: 1.3rem; font-weight: 700; letter-spacing: -0.02em; color: var(--evsc-aurora-violet); }
  .hero-ring-legend { display: flex; flex-direction: column; align-items: center; gap: 4px; margin-top: 12px;
    font-size: 0.78rem; color: var(--evsc-fg-mid); }
  .hero-ring-legend > div { display: flex; align-items: center; gap: 6px; }
  .ring-ev { color: var(--evsc-aurora-green); }
  .ring-home { color: var(--evsc-aurora-violet); }
  .ring-dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor;
    box-shadow: 0 0 8px color-mix(in srgb, currentColor 60%, transparent); }
  .hero-banner { position: relative; overflow: hidden; display: flex; align-items: center; gap: 10px;
    padding: 11px 22px; font-weight: 600; font-size: 0.85rem; letter-spacing: 0.1em; text-transform: uppercase; color: #fff; }
  .banner-stop, .banner-paused { background: var(--evsc-sys-red); }
  .banner-boost { background: var(--evsc-deep-orange); }
  .banner-plan { background: var(--evsc-sys-indigo); }
  .banner-charging { background: linear-gradient(90deg, #00b34a 0%, var(--evsc-aurora-green) 50%, #00b34a 100%);
    background-size: 220% 100%; animation: evsc-charge-flow 3.2s ease-in-out infinite; }
  .banner-charging::after { content: ""; position: absolute; inset: 0; pointer-events: none; transform: translateX(-100%);
    background: linear-gradient(100deg, transparent 38%, rgba(255, 255, 255, 0.45) 50%, transparent 62%);
    animation: evsc-charge-sweep 2.2s linear infinite; }
  @keyframes evsc-charge-flow { 0%, 100% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } }
  @keyframes evsc-charge-sweep { 0% { transform: translateX(-100%); } 100% { transform: translateX(120%); } }
  .hero-banner-dot { width: 8px; height: 8px; border-radius: 50%; background: #fff;
    box-shadow: 0 0 8px rgba(255, 255, 255, 0.6); animation: evsc-dot 1.4s ease-in-out infinite; }
  @keyframes evsc-dot { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.5; transform: scale(0.7); } }
  .hero[class*="hero-state-"] { --hero-accent: var(--evsc-sys-green);
    box-shadow: 0 0 0 2px var(--hero-accent), 0 0 24px 4px color-mix(in srgb, var(--hero-accent) 45%, transparent), var(--evsc-shadow-soft); }
  .hero-state-stop, .hero-state-paused { --hero-accent: var(--evsc-sys-red) !important; }
  .hero-state-boost { --hero-accent: var(--evsc-deep-orange) !important; }
  .hero-state-plan { --hero-accent: var(--evsc-sys-indigo) !important; }
  @media (max-width: 720px) {
    .hero-body { grid-template-columns: minmax(0, 1fr); gap: 22px; padding: 22px; }
  }
  @media (max-width: 480px) {
    .card { padding: 18px 16px; }
    .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .tile { padding: 10px; }
    .setting, .setting-block { padding: 12px 14px; }
  }
  @media (prefers-reduced-motion: reduce) {
    .aurora, .badge.live i, .banner-charging, .hero-banner-dot { animation: none; }
    .banner-charging::after { content: none; }
  }
  /* Energy statistics (v0.46.0): the inverter apps' Sankey. */
  .flow-card { --pp-flow-solar: #e9d16b; --pp-flow-battery: #6fd6d0; --pp-flow-grid: #8f8dfb; --pp-flow-load: #9d6cf2; }
  .flow-head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; flex-wrap: wrap; }
  .flow-head h2 { margin-bottom: 14px; font-size: 1rem; font-weight: 700; color: var(--evsc-fg);
    text-transform: none; letter-spacing: -0.01em; }
  .flow-sub { font-size: 0.8rem; color: var(--evsc-fg-mid); margin-left: auto; font-feature-settings: normal; }
  .flow-area, .flow-total { max-width: 720px; margin-left: auto; margin-right: auto; }
  .flow-area { position: relative; margin-top: 4px; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  .flow-links { position: absolute; top: 0; bottom: 0; left: 78px; right: 78px; width: calc(100% - 156px); height: 100%; overflow: visible; }
  .flow-link { opacity: 0.5; transition: opacity 0.25s ease; }
  .flow-link.on { opacity: 0.9; }
  .flow-link.off { opacity: 0.1; }
  .flow-node { position: absolute; width: 78px; box-sizing: border-box; padding: 6px 8px; border-radius: 6px;
    display: flex; flex-direction: column; align-items: flex-start; color: #1b1b29; overflow: hidden;
    border: 2px solid transparent; transition: opacity 0.25s ease, border-color 0.25s ease; outline: none; }
  .flow-node.src { left: 0; }
  .flow-node.dst { right: 0; }
  .flow-node.n-solar { background: var(--pp-flow-solar); }
  .flow-node.n-battery { background: var(--pp-flow-battery); }
  .flow-node.n-grid { background: var(--pp-flow-grid); }
  .flow-node.n-load { background: var(--pp-flow-load); }
  .flow-node.picked { border-color: #fff; box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.25); }
  .flow-node.dim { opacity: 0.35; }
  .flow-node.empty { background: color-mix(in srgb, var(--primary-text-color) 12%, transparent) !important;
    color: var(--secondary-text-color) !important; filter: grayscale(1); opacity: 0.6; }
  .flow-name { font-size: 0.66rem; font-weight: 700; letter-spacing: 0.02em; text-transform: uppercase; line-height: 1.2; }
  .flow-node b { font-size: 1.05rem; font-weight: 700; line-height: 1.15; letter-spacing: -0.01em; }
  .flow-node small { font-size: 0.68rem; line-height: 1.1; }
  .flow-pct { position: absolute; left: 8px; bottom: 6px; font-size: 0.68rem; }
  .flow-share { position: absolute; transform: translateY(-50%); font-size: 0.68rem; font-weight: 700; color: #fff;
    text-shadow: 0 0 3px rgba(0, 0, 0, 0.9), 0 1px 2px rgba(0, 0, 0, 0.8); pointer-events: none; white-space: nowrap; }
  .flow-share.from { left: 84px; }
  .flow-share.to { right: 84px; }
  .flow-total { margin-top: 18px; padding: 16px; border-radius: 14px; text-align: center;
    border: 1px solid var(--evsc-stroke-strong); background: color-mix(in srgb, var(--evsc-fg) 4%, transparent); }
  .flow-total b { font-size: 1.6rem; font-weight: 700; letter-spacing: -0.02em; }
  .flow-total span { color: var(--evsc-fg-mid); }
  .flow-total small { display: block; margin-top: 2px; color: var(--evsc-fg-mid); font-size: 0.8rem; }
`;

// The element name carries the file's hash (`?h=` in the module url, the
// same name the integration registers). After an update Home Assistant often
// reconnects without reloading the page; a custom element can not be
// defined twice, so under a fixed name the old panel stayed in use until a
// hard refresh (v0.14.1).
const PANEL_TAG = (() => {
  try {
    const h = new URL(import.meta.url).searchParams.get("h");
    return h && /^[0-9a-f]+$/.test(h) ? `powerpilot-panel-${h}` : "powerpilot-panel";
  } catch (err) {
    return "powerpilot-panel";
  }
})();
if (!customElements.get(PANEL_TAG)) {
  customElements.define(PANEL_TAG, class extends PowerPilotPanel {});
}

// The dashboard cards (powerpilot-cards.js, v0.53.0) draw single cards with
// the page's own methods and styles.
export { PowerPilotPanel, STYLE, TEXT };
