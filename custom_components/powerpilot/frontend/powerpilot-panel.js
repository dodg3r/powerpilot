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
  ["select", "mode"], ["select", "schedule_mode"], ["number", "run_hours"],
  ["switch", "outdoor_limit"], ["number", "max_outdoor_temp"],
  ...DAYS.flatMap((d) => [["switch", d], ["select", `${d}_start`], ["select", `${d}_stop`]]),
];
// An EV charger's own settings (v0.16.0 / v0.17.0): [domain, entity key].
const EV_SETTINGS = [
  ["select", "mode"], ["select", "profile"], ["select", "car"],
  ["number", "night_amps"], ["number", "solar_skip_kwh"], ["number", "boost_amps"], ["number", "boost_target"],
  ["number", "solar_start_offset"], ["number", "battery_first"], ["sensor", "charged_today"],
  ["switch", "keep_weekly"], ["switch", "boost"], ["switch", "stop"], ["switch", "force"],
  ...DAYS.flatMap((d) => [["switch", `${d}_ready`], ["select", `${d}_ready_time`], ["number", `${d}_target`]]),
];
// The car profile without sensors (v0.17.0), as the integration names it.
const GUEST_CAR = "Guest";
const FUSE = "sensor.powerpilot_main_fuse";
// Longest a render is held for a pressed pointer (ms).
const HOLD_MS = 3000;
// Longest a render is held while a dropdown (select) is open (ms, v0.19.1).
const SELECT_HOLD_MS = 30000;
const PLAN = "sensor.powerpilot_battery_plan";
const MODE = "select.powerpilot_battery_mode";
const TAB_KEY = "powerpilot-tab";
const COVERS_EV = "switch.powerpilot_battery_covers_ev";
const DEBUG_LOG = "switch.powerpilot_debug_log";
// Planner settings (PowerPilot's own number entities).
const SETTINGS = [
  { id: "number.powerpilot_min_battery_level", key: "minLevel", digits: 0 },
  { id: "number.powerpilot_max_battery_cycles", key: "maxCycles", digits: 1 },
  { id: "number.powerpilot_min_price_spread", key: "minSpread", digits: 2 },
];
const IDLE_W = 30;
// The grid node says buying / selling only from this much (v0.15.1).
const GRID_IDLE_W = 50;

const TEXT = {
  en: {
    title: "PowerPilot",
    readOnly: "Read only",
    settings: "Planner settings",
    settingsNote: "Changes are used by the plan at once. 0 cycles = no limit, 0 spread = off.",
    setting: {
      minLevel: "Min battery level",
      maxCycles: "Max cycles per day",
      minSpread: "Min price spread",
    },
    house: "House",
    solar: "Solar",
    grid: "Grid",
    battery: "Battery",
    heatPump: "Heat pump",
    deviceTypes: { heat_pump: "Heat pump", ev_charger: "EV charger", car: "Car", solar: "Solar panels", battery: "Home battery", other: "Device" },
    level: "Level",
    forecastToday: "Forecast today",
    forecastTomorrow: "Forecast tomorrow",
    selfUse: "Used at home now",
    exportNow: "Sold now",
    planNow: "Plan now",
    auto: {
      title: "Automation",
      summary: "{n} on automation · drawing {power} now",
      none: "No device is on automation yet. Set a heat pump, the home battery or an EV charger to Shadow on its tab.",
      control: "Auto (control)",
      shadow: "Auto (shadow)",
      evsc: "Auto (EV Smart Charger)",
      readOnly: "Read only",
      onSolar: "{h} h on solar",
    },
    solarValue: {
      title: "What the solar is worth",
      usedToday: "Used at home today",
      soldToday: "Sold today",
      priceNow: "Now: use {buy} · sell {sell}",
      surplus: "Surplus left today",
      surplusWorth: "{kwh} kWh: worth {sold} sold, {used} used at home",
      note: "Used at home saves the total price (with markup and VAT); sold earns the spot price. Heat pumps on Auto are placed on the surplus when that is cheaper.",
    },
    batteryValue: {
      title: "What the battery is worth",
      homeNow: "Used at home now",
      soldNow: "Sold now",
      homeToday: "Used at home today",
      soldToday: "Sold today",
      note: "Used at home saves the total price (with markup and VAT); sold earns the spot price. Sold counts only what the solar could not have sold itself.",
    },
    systemTitle: "Whole system",
    devices: "Devices",
    devicesEmpty: "No devices. Add solar panels, a home battery, heat pumps, EV chargers and more under Configure → Devices.",
    energyToday: "Energy today",
    hp: {
      title: "Schedule",
      mode: "Mode",
      modeNote: "Read: PowerPilot only shows the heat pump. Shadow: it also shows when the heat pump would run. Nothing is ever sent to the heat pump.",
      schedule: "Schedule",
      schedules: { auto: "Auto", manual: "Manual" },
      autoNote: "Auto: the heat pump would run the day's cheapest hours. An hour with forecast solar surplus counts at what the solar would sell for.",
      manualNote: "Manual: start and stop per weekday. A stop before the start runs past midnight.",
      runHours: "Run hours per day",
      outdoorLimit: "Only below outdoor temperature",
      maxOutdoor: "Outdoor temperature below",
      days: { monday: "Mon", tuesday: "Tue", wednesday: "Wed", thursday: "Thu", friday: "Fri", saturday: "Sat", sunday: "Sun" },
      start: "Start",
      stop: "Stop",
      wouldRun: "Would run now",
      wouldRest: "Would not run now",
      plannedUntil: "Planned until {until}",
      settingsTitle: "Settings",
      next: "next {time}",
      notPlanned: "not planned",
      readNote: "Read mode: no schedule. Pick Shadow below.",
      reasons: { auto: "cheapest hours", manual: "manual schedule", outdoor_limit: "too warm outside", no_prices: "no prices yet" },
      legendRun: "Would run",
      legendBlocked: "Stopped by the outdoor limit",
      legendSolar: "On solar surplus",
      solarHours: "On solar",
    },
    chargerStatus: "Charger status",
    deviceState: {
      heat_pump: { off: "Off", on: "Running", eco: "Eco", unknown: "Unknown" },
      ev_charger: { charging: "Charging", idle: "Not charging", unknown: "Unknown" },
      car: { connected: "Home, plugged in", home: "Home", away: "Away", unknown: "Unknown" },
      solar: { producing: "Producing", idle: "Idle", unknown: "Unknown" },
      battery: { charging: "Charging", discharging: "Discharging", idle: "Resting", unknown: "Unknown" },
      other: { on: "On", off: "Off", unknown: "Unknown" },
    },
    import: "Buying",
    export: "Selling",
    charging: "Charging",
    discharging: "Discharging",
    idle: "Idle",
    price: "Electricity price",
    now: "Now",
    details: "Details",
    hideDetails: "Hide details",
    min: "Lowest",
    avg: "Average",
    max: "Highest",
    noPrices: "No price sensor picked. Pick one under Configure.",
    waitSensor: "Waiting for the price sensor {sensor}…",
    waitPrices: "Waiting for prices from {sensor}… If this stays, the sensor may have no price list PowerPilot can read.",
    debugTitle: "Troubleshooting",
    debugLog: "Debug log to file",
    debugNote: "Writes everything PowerPilot logs to custom_components/powerpilot/logs/, one file per day, the last 14 days kept.",
    noGrid: "Pick a grid meter under Configure to see the house.",
    planHint: "Give the battery its size, both powers and its level (Configure → Devices) and pick a price sensor to see the battery plan here.",
    tapHint: "Tap a bar",
    batteryNow: "Battery now",
    shadow: "Shadow mode",
    shadowNote: "Shadow mode: the plan is only shown, the battery is not controlled.",
    planShort: "Plan",
    outcome: "Outcome",
    cheap: "Cheap hour",
    socLine: "Battery level",
    tempHour: "Outdoor",
    outdoorNow: "Outdoor now",
    tempEffect: "Use per °C colder",
    socPlanned: "Battery after the hour {soc} %",
    socMeasured: "Battery at the end of the hour {soc} %",
    saving: "Estimated saving",
    load: "House use (estimate)",
    solarForecast: "Solar in the plan",
    loadHour: "House",
    evHour: "Car",
    evCharging: "Car charges (charge plan)",
    coversEv: "Battery covers EV charging",
    coversEvNote: "Off: the battery does not discharge into the car in the charge plan's hours.",
    plannedCharging: "Planned charging",
    solarHour: "Solar",
    action: {
      charge: "Charge from grid",
      solar: "Charge from solar",
      discharge: "Cover the house",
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
      no_soc: "the battery level is missing",
      no_prices: "no prices yet",
      read_mode: "read mode, no plan",
    },
    tabs: { overview: "Overview", settings: "Settings", devices: "Devices" },
    modeTitle: "Battery mode",
    modeNote: "Read: PowerPilot only shows the battery. Shadow: it also plans and shows the plan. Nothing is ever sent to the battery.",
    modes: { read: "Read", shadow: "Shadow", control: "Control" },
    controlsEv: "Controls EV charging",
    ev: {
      title: "Charge plan",
      readNote: "Read mode: no charge plan. Pick Shadow to see what PowerPilot would do, Control to let it charge the car.",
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
      boost: "Boost",
      force: "Force charging",
      boostAmps: "Boost current",
      boostTarget: "Boost target",
      controlsNote: "Stop charging wins over everything. Force charging charges at the highest current. Boost charges at its current until its target, then turns itself off.",
      week: "Weekly planner",
      carReady: "Car ready",
      readyTime: "Ready time",
      weekNote: "On a day with car ready on, the car is charged to that day's target by its ready time, on the cheapest hours. Days off: solar surplus only.",
      plan: "Charge plan",
      profile: "Charging profile",
      profiles: { manual: "Manual", solar_surplus: "Solar surplus" },
      nightAmps: "Charge plan current",
      keepWeekly: "Keep weekly charging",
      keepWeeklyNote: "Off: a car-ready day turns itself off once its ready time has passed (one-off days).",
      solarSkip: "Skip night before sunny day",
      solarSkipNote: "With at least this solar forecast for the next day the night before it is only a reserve (0 = off).",
      settingsNote: "The missing energy is placed on the cheapest hours before the ready time; an hour with forecast solar surplus counts at what the solar would sell for. With the profile Solar surplus the car takes live surplus outside those hours.",
      states: { charge: "Charging", solar: "Charging on solar", idle: "Not charging", paused: "Paused by the main fuse" },
      reasons: {
        planned: "planned hour", solar_surplus: "solar surplus", target_reached: "target reached",
        waiting: "planned later", waiting_for_prices: "waiting for prices to the ready time",
        no_car_level: "no car level", no_capacity: "no battery size set",
        no_prices: "no prices yet", fuse_limit: "main fuse", guest: "guest car, cheapest hours",
        no_ready_day: "no car-ready day, solar only", no_car: "no car plugged in",
        stopped: "Stop charging is on", force: "Force charging", boost: "Boost", boost_done: "Boost target reached",
      },
      readyDay: "Ready day",
      reserve: "Night before a sunny day: reserve only",
      charger: "Charger",
      noCar: "No car plugged in",
      control: { switch: "switch", buttons: "start / stop buttons" },
      legendCheap: "Cheapest hours",
      wouldSet: "Would set the charger to {a}",
      sets: "Sets the charger to {a}",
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
      solarStartNote: "Moves the surplus needed to start (6.5 A per phase) and to keep charging (5.5 A). Negative: starts earlier, some power is bought.",
      batteryFirst: "Home battery first up to",
      batteryFirstNote: "Below this level the home battery keeps its solar charging and the car gets only what would be sold (0 = car first, 100 = battery always first).",
      solarLine: "Solar surplus {w}, needs {need} to start",
      batteryHolds: "home battery first ({soc})",
      pending: {
        start: "starts in {s}", increase: "raises in {s}", decrease: "lowers in {s}",
        stop: "stops in {s}", deadband_start: "starts at the lowest current in {s}",
        start_block: "start blocked for {s}",
      },
      legendCharge: "Planned charging",
      car: "Car",
      guest: "Guest",
      carNote: "Guest = a car without sensors, charged on the cheapest hours before the ready-by time. A car that comes home and is plugged in is picked by itself.",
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
      room: "Room for the chargers",
      status: "Status",
      overloaded: "Over the fuse",
      hardTrip: "Above the hard limit: chargers stopped",
      mode: "Load balancing",
      modes: { adjust: "shows and limits", display: "only shows", none: "off" },
      battery: "The home battery balances itself; its grid charging is credited back",
      noData: "No current readings yet (phase current sensors or the grid meter).",
    },
    readBadge: "Read mode",
    history: "Plan against outcome",
    historyNote: "Per day: what the plan counted on saving and what the battery really saved (from the meters).",
    historyEmpty: "Shows up after the first finished hours.",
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
    settingsNote: "Ändringar används av planen direkt. 0 cykler = ingen gräns, 0 i prisskillnad = av.",
    setting: {
      minLevel: "Lägsta batterinivå",
      maxCycles: "Max cykler per dygn",
      minSpread: "Minsta prisskillnad",
    },
    house: "Hus",
    solar: "Sol",
    grid: "Nät",
    battery: "Batteri",
    heatPump: "Värmepump",
    deviceTypes: { heat_pump: "Värmepump", ev_charger: "Billaddare", car: "Bil", solar: "Solceller", battery: "Hemmabatteri", other: "Enhet" },
    level: "Nivå",
    forecastToday: "Prognos idag",
    forecastTomorrow: "Prognos imorgon",
    selfUse: "Används hemma nu",
    exportNow: "Säljs nu",
    planNow: "Plan nu",
    auto: {
      title: "Automatik",
      summary: "{n} på automatik · drar {power} nu",
      none: "Ingen enhet går på automatik än. Sätt en värmepump, hemmabatteriet eller en elbilsladdare på Skugga under dess flik.",
      control: "Auto (styr)",
      shadow: "Auto (skugga)",
      evsc: "Auto (EV Smart Charger)",
      readOnly: "Bara läsning",
      onSolar: "{h} h på sol",
    },
    solarValue: {
      title: "Vad solen är värd",
      usedToday: "Använt hemma idag",
      soldToday: "Sålt idag",
      priceNow: "Nu: använda {buy} · sälja {sell}",
      surplus: "Överskott resten av dagen",
      surplusWorth: "{kwh} kWh: värt {sold} sålt, {used} använt hemma",
      note: "Använd hemma sparar hela priset (med påslag och moms); såld ger spotpriset. Värmepumpar på Auto läggs på överskottet när det blir billigare.",
    },
    batteryValue: {
      title: "Vad batteriet är värt",
      homeNow: "Används hemma nu",
      soldNow: "Säljs nu",
      homeToday: "Använt hemma idag",
      soldToday: "Sålt idag",
      note: "Använt hemma sparar hela priset (med påslag och moms); sålt ger spotpriset. Sålt räknar bara det som solen inte själv kunde ha sålt.",
    },
    systemTitle: "Hela systemet",
    devices: "Enheter",
    devicesEmpty: "Inga enheter. Lägg till solceller, hemmabatteri, värmepumpar, billaddare med mera under Konfigurera → Enheter.",
    energyToday: "Energi i dag",
    hp: {
      title: "Schema",
      mode: "Läge",
      modeNote: "Läsa: PowerPilot visar bara värmepumpen. Skugga: den visar också när värmepumpen skulle gå. Inget skickas någonsin till värmepumpen.",
      schedule: "Schema",
      schedules: { auto: "Auto", manual: "Manuellt" },
      autoNote: "Auto: värmepumpen skulle gå dygnets billigaste timmar. En timme med prognostiserat solöverskott räknas till vad solelen skulle säljas för.",
      manualNote: "Manuellt: start och stopp per veckodag. Ett stopp före starten går över midnatt.",
      runHours: "Drifttimmar per dygn",
      outdoorLimit: "Bara under utetemperatur",
      maxOutdoor: "Utetemperatur under",
      days: { monday: "Mån", tuesday: "Tis", wednesday: "Ons", thursday: "Tor", friday: "Fre", saturday: "Lör", sunday: "Sön" },
      start: "Start",
      stop: "Stopp",
      wouldRun: "Skulle gå nu",
      wouldRest: "Skulle inte gå nu",
      plannedUntil: "Planerat till {until}",
      settingsTitle: "Inställningar",
      next: "nästa {time}",
      notPlanned: "inget planerat",
      readNote: "Läsläge: inget schema. Välj Skugga nedan.",
      reasons: { auto: "billigaste timmarna", manual: "manuellt schema", outdoor_limit: "för varmt ute", no_prices: "inga priser än" },
      legendRun: "Skulle gå",
      legendBlocked: "Stoppad av utetemperaturen",
      legendSolar: "På solöverskott",
      solarHours: "På sol",
    },
    chargerStatus: "Laddarens status",
    deviceState: {
      heat_pump: { off: "Av", on: "Går", eco: "Eco", unknown: "Okänt" },
      ev_charger: { charging: "Laddar", idle: "Laddar inte", unknown: "Okänt" },
      car: { connected: "Hemma, inkopplad", home: "Hemma", away: "Borta", unknown: "Okänt" },
      solar: { producing: "Producerar", idle: "Vilar", unknown: "Okänt" },
      battery: { charging: "Laddar", discharging: "Laddar ur", idle: "Vilar", unknown: "Okänt" },
      other: { on: "På", off: "Av", unknown: "Okänt" },
    },
    import: "Köper",
    export: "Säljer",
    charging: "Laddar",
    discharging: "Laddar ur",
    idle: "Vilar",
    price: "Elpris",
    now: "Nu",
    details: "Detaljer",
    hideDetails: "Dölj detaljer",
    min: "Lägst",
    avg: "Snitt",
    max: "Högst",
    noPrices: "Ingen prissensor vald. Välj en under Konfigurera.",
    waitSensor: "Väntar på prissensorn {sensor}…",
    waitPrices: "Väntar på priser från {sensor}… Om det står kvar saknar sensorn kanske en prislista som PowerPilot kan läsa.",
    debugTitle: "Felsökning",
    debugLog: "Debuglogg till fil",
    debugNote: "Skriver allt PowerPilot loggar till custom_components/powerpilot/logs/, en fil per dag, de senaste 14 dagarna sparas.",
    noGrid: "Välj en nätmätare under Konfigurera för att se huset.",
    planHint: "Ge batteriet storlek, båda effekterna och nivå (Konfigurera → Enheter) och välj en prissensor för att se batteriplanen här.",
    tapHint: "Tryck på en stapel",
    batteryNow: "Batteriet nu",
    shadow: "Skuggläge",
    shadowNote: "Skuggläge: planen visas bara, batteriet styrs inte.",
    planShort: "Plan",
    outcome: "Utfall",
    cheap: "Billig timme",
    socLine: "Batterinivå",
    tempHour: "Ute",
    outdoorNow: "Ute nu",
    tempEffect: "Förbrukning per °C kallare",
    socPlanned: "Batteri efter timmen {soc} %",
    socMeasured: "Batteri vid timmens slut {soc} %",
    saving: "Beräknad besparing",
    load: "Husets förbrukning (uppskattad)",
    solarForecast: "Sol i planen",
    loadHour: "Huset",
    evHour: "Bilen",
    evCharging: "Bilen laddar (laddplan)",
    coversEv: "Batteriet täcker billaddning",
    coversEvNote: "Av: batteriet laddar inte ur till bilen under laddplanens timmar.",
    plannedCharging: "Planerad laddning",
    solarHour: "Sol",
    action: {
      charge: "Laddar från nätet",
      solar: "Laddar med sol",
      discharge: "Täcker huset",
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
      no_soc: "batterinivån saknas",
      no_prices: "inga priser än",
      read_mode: "läsläge, ingen plan",
    },
    tabs: { overview: "Översikt", settings: "Inställningar", devices: "Enheter" },
    modeTitle: "Batteriets läge",
    modeNote: "Läsa: PowerPilot visar bara batteriet. Skugga: planen görs också och visas. Inget skickas någonsin till batteriet.",
    modes: { read: "Läsa", shadow: "Skugga", control: "Styra" },
    controlsEv: "Styr elbilsladdning",
    ev: {
      title: "Laddplan",
      readNote: "Läsläge: ingen laddplan. Välj Skugga för att se vad PowerPilot skulle göra, Styra för att låta den ladda bilen.",
      modeNotes: {
        read: "Läsa: PowerPilot visar bara laddaren.",
        shadow: "Skugga: PowerPilot planerar laddningen och visar vad den skulle ställa in. Inget skickas till laddaren.",
        control: "Styra: PowerPilot ställer in laddarens ström och slår på och av den, inom huvudsäkringen.",
      },
      target: "Mål",
      readyBy: "Klar till",
      readyByShort: "Klar till",
      controls: "Styrning",
      stop: "Stoppa laddning",
      boost: "Boost",
      force: "Tvinga laddning",
      boostAmps: "Boostström",
      boostTarget: "Boostmål",
      controlsNote: "Stoppa laddning går före allt. Tvinga laddning laddar med högsta strömmen. Boost laddar med sin ström till sitt mål och stänger sedan av sig själv.",
      week: "Veckoplanerare",
      carReady: "Bil klar",
      readyTime: "Klar tid",
      weekNote: "En dag med bil klar på laddas bilen till dagens mål till klar-tiden, på de billigaste timmarna. Dagar av: bara solöverskott.",
      plan: "Laddplan",
      profile: "Laddprofil",
      profiles: { manual: "Manuell", solar_surplus: "Solöverskott" },
      nightAmps: "Laddplanens ström",
      keepWeekly: "Behåll veckoladdning",
      keepWeeklyNote: "Av: en dag med bil klar stänger av sig själv när klar-tiden har passerat (engångsdagar).",
      solarSkip: "Hoppa över natten före solig dag",
      solarSkipNote: "Med minst så här stor solprognos för nästa dag är natten före bara en reserv (0 = av).",
      settingsNote: "Energin som saknas läggs på de billigaste timmarna före klar-tiden; en timme med prognosat solöverskott räknas till vad solelen skulle säljas för. Med profilen Solöverskott tar bilen överskott direkt utanför de timmarna.",
      states: { charge: "Laddar", solar: "Laddar på sol", idle: "Laddar inte", paused: "Pausad av huvudsäkringen" },
      reasons: {
        planned: "planerad timme", solar_surplus: "solöverskott", target_reached: "målet nått",
        waiting: "planerad senare", waiting_for_prices: "väntar på priser till klar-tiden",
        no_car_level: "ingen bilnivå", no_capacity: "ingen batteristorlek angiven",
        no_prices: "inga priser än", fuse_limit: "huvudsäkringen", guest: "gästbil, billigaste timmarna",
        no_ready_day: "ingen dag med bil klar, bara sol", no_car: "ingen bil inkopplad",
        stopped: "Stoppa laddning är på", force: "Tvinga laddning", boost: "Boost", boost_done: "Boostmålet nått",
      },
      readyDay: "Klar-dag",
      reserve: "Natten före en solig dag: bara reserv",
      charger: "Laddare",
      noCar: "Ingen bil inkopplad",
      control: { switch: "switch", buttons: "start-/stoppknappar" },
      legendCheap: "Billigaste timmarna",
      wouldSet: "Skulle ställa laddaren på {a}",
      sets: "Ställer laddaren på {a}",
      off: "av",
      carLevel: "Bilens nivå",
      needed: "Energi som behövs",
      planned: "Planerat",
      wants: "Vill ha",
      fuseAllows: "Säkringen tillåter",
      fuseWould: "Lastbalanseringen skulle tillåta",
      chargedToday: "Laddat i dag",
      solarStart: "Solstartgräns",
      solarStartNote: "Flyttar överskottet som behövs för att starta (6,5 A per fas) och för att fortsätta ladda (5,5 A). Negativ: startar tidigare, en del köps från nätet.",
      batteryFirst: "Husbatteriet först upp till",
      batteryFirstNote: "Under den här nivån behåller husbatteriet sin solladdning och bilen får bara det som annars skulle säljas (0 = bilen först, 100 = batteriet alltid först).",
      solarLine: "Solöverskott {w}, behöver {need} för att starta",
      batteryHolds: "husbatteriet först ({soc})",
      pending: {
        start: "startar om {s}", increase: "höjer om {s}", decrease: "sänker om {s}",
        stop: "stoppar om {s}", deadband_start: "startar på lägsta ström om {s}",
        start_block: "start spärrad i {s}",
      },
      trip: "stopp",
      legendCharge: "Planerad laddning",
      car: "Bil",
      guest: "Gäst",
      carNote: "Gäst = en bil utan sensorer, som laddas de billigaste timmarna före klar-tiden. En bil som kommer hem och kopplas in väljs av sig själv.",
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
      room: "Utrymme för laddarna",
      status: "Status",
      overloaded: "Över säkringen",
      hardTrip: "Över den hårda gränsen: laddarna stoppade",
      mode: "Lastbalansering",
      modes: { adjust: "visar och begränsar", display: "bara visar", none: "av" },
      battery: "Husbatteriet balanserar själv; dess laddning från nätet räknas tillbaka",
      noData: "Inga strömvärden än (fasströmsensorer eller nätmätaren).",
    },
    readBadge: "Läsläge",
    history: "Plan mot utfall",
    historyNote: "Per dygn: vad planen räknade med att spara och vad batteriet faktiskt sparade (från mätarna).",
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
const DEVICE_ICONS = { heat_pump: "mdi:heat-pump", ev_charger: "mdi:ev-station", car: "mdi:car", solar: "mdi:solar-power-variant",
  battery: "mdi:home-battery", other: "mdi:power-plug" };
// Solar and the battery are drawn as their own nodes in the house view; a
// car draws no power of its own (its charger does), so it is not drawn.
const HOUSE_NODE_TYPES = ["solar", "battery", "car"];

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
    this._key = "";
    this.attachShadow({ mode: "open" });
    // A state change between press and release would replace the pressed
    // button and the click would be lost (tabs needing two taps): hold
    // renders while a pointer is down, catch up on release.
    this._pointer = 0;
    this._pending = false;
    this.shadowRoot.addEventListener("pointerdown", () => { this._pointer = Date.now(); }, true);
    this._catchUp = () => {
      if (!this._pending) return;
      this._pending = false;
      // After the click that follows the release.
      setTimeout(() => { if (this._hass) this.hass = this._hass; }, 0);
    };
    this._release = () => {
      if (!this._pointer) return;
      this._pointer = 0;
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
    window.addEventListener("pointerup", this._release, true);
    window.addEventListener("pointercancel", this._release, true);
  }

  disconnectedCallback() {
    window.removeEventListener("pointerup", this._release, true);
    window.removeEventListener("pointercancel", this._release, true);
  }

  set hass(hass) {
    this._hass = hass;
    const house = hass.states[HOUSE];
    const deviceIds = this._devices(hass).flatMap((d) => [
      this._statusId(d), this._energyId(d),
      ...(d.type === "heat_pump" ? [this._scheduleId(d), ...HP_SETTINGS.map(([dom, key]) => this._hpId(d, dom, key))] : []),
      ...(d.type === "ev_charger" ? [this._chargePlanId(d), ...EV_SETTINGS.map(([dom, key]) => this._hpId(d, dom, key))] : []),
    ]);
    const key = [HOUSE, PRICE, PLAN, MODE, COVERS_EV, DEBUG_LOG, FUSE, ...SETTINGS.map((x) => x.id), ...deviceIds]
      .map((id) => {
        const s = hass.states[id];
        return s ? `${s.state}|${s.last_updated}` : "-";
      })
      .join("#") + `#${hass.language}#${this._details}#${this._tab}#${this._device}#${house ? 1 : 0}`;
    if (key === this._key) return;
    if ((this._pointer && Date.now() - this._pointer < HOLD_MS)
      || (this._select && Date.now() - this._select < SELECT_HOLD_MS)) {
      this._pending = true;
      return;
    }
    this._key = key;
    this._render();
  }

  set narrow(value) {
    this._narrow = value;
    if (this._menu) this._menu.narrow = value;
  }

  set panel(value) {
    this._panel = value;
  }

  /* ---------- devices ---------- */

  _devices(hass) {
    const house = (hass || this._hass).states[HOUSE];
    const list = house && Array.isArray(house.attributes.devices) ? house.attributes.devices : [];
    return list.filter((d) => d && typeof d.slug === "string");
  }

  _statusId(d) {
    return `sensor.powerpilot_${d.slug}_status`;
  }

  _energyId(d) {
    return `sensor.powerpilot_${d.slug}_energy_today`;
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
    const lists = { heat_pump: HP_SETTINGS, ev_charger: EV_SETTINGS };
    return this._devices().filter((d) => lists[d.type]).some((d) =>
      lists[d.type].some(([dom, key]) => dom === domain && entityId === this._hpId(d, dom, key)));
  }

  // The EV chargers PowerPilot controls (mode Control).
  _controlled(devices) {
    return devices.filter((d) => {
      if (d.type !== "ev_charger") return false;
      const m = this._hass.states[this._hpId(d, "select", "mode")];
      return m && m.state === "control";
    });
  }

  // Tabs: overview, one per device (or one "devices" tab), settings.
  _tabList(devices) {
    const tabs = [{ id: "overview" }];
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

  _deviceStateText(t, type, state) {
    const states = t.deviceState[type] || t.deviceState.other;
    return states[state] || state || t.deviceState.other.unknown;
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
    } else if (device || this._tab === "devices") {
      body = this._deviceTab(t, devices, device);
    } else {
      body = `
          ${this._houseCard(t, house, devices)}
          ${this._fuseCard(t)}
          ${this._autoCard(t, devices)}
          ${this._priceCard(t, price, plan)}
          ${this._devicesCard(t, devices)}`;
    }
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <div class="toolbar">
        <span class="menu"></span>
        <div class="title">${t.title}</div>
        <span class="badge">${this._controlled(devices).length ? t.controlsEv : t.readOnly}</span>
      </div>
      <div class="tabs" role="tablist">
        ${tabs.map((tab) => `
          <button role="tab" data-tab="${this._esc(tab.id)}" class="${this._tab === tab.id ? "on" : ""}"
            aria-selected="${this._tab === tab.id}">${this._esc(tab.name || t.tabs[tab.id])}</button>`).join("")}
      </div>
      <div class="content">${body}</div>`;
    this._mountMenu();
    // Tap a column to read its price and decision (touch has no hover).
    this.shadowRoot.querySelectorAll("[data-idx]").forEach((node) => {
      node.addEventListener("click", () => {
        const data = this._cols;
        const col = data && data.cols[Number(node.dataset.idx)];
        if (!col) return;
        this._sel = col.start;
        this.shadowRoot.querySelectorAll("[data-idx]").forEach((n) => n.classList.toggle("sel", n === node));
        const out = this.shadowRoot.querySelector("[data-readout]");
        if (out) out.innerHTML = this._readout(this._t(), col, data.unit);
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
    this.shadowRoot.querySelectorAll("[data-open-device]").forEach((node) => {
      node.addEventListener("click", () => this._openDevice(node.dataset.openDevice, devices));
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
    this.shadowRoot.querySelectorAll("[data-time-entity]").forEach((node) => {
      node.addEventListener("change", () => this._selectOption(node.dataset.timeEntity, node.value));
    });
    this.shadowRoot.querySelectorAll("[data-toggle]").forEach((node) => {
      node.addEventListener("click", () => this._toggle(node.dataset.toggle));
    });
    this.shadowRoot.querySelectorAll("[data-mode]").forEach((node) => {
      node.addEventListener("click", () => this._setMode(node.dataset.mode));
    });
    this.shadowRoot.querySelectorAll("[data-step]").forEach((node) => {
      node.addEventListener("click", () => this._stepSetting(node.dataset.entity, Number(node.dataset.step)));
    });
    const toggle = this.shadowRoot.querySelector("[data-details]");
    if (toggle) {
      toggle.addEventListener("click", () => {
        this._details = !this._details;
        this._key = "";
        this._render();
      });
    }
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

  _houseCard(t, house, devices) {
    if (!house) return `<div class="card"><p class="muted">${t.noGrid}</p></div>`;
    const a = house.attributes;
    if (!a.has_grid) return `<div class="card"><p class="muted">${t.noGrid}</p></div>`;
    const grid = Number(a.grid_w);
    const solar = Number(a.solar_w);
    const battery = Number(a.battery_w);

    // Each node: where it sits (percent of the stage), its line to the house.
    const nodes = [];
    if (a.has_solar) {
      nodes.push(this._node("solar", 50, 13, "mdi:solar-power-variant", t.solar,
        this._power(solar), "", COLORS.solar, solar > IDLE_W ? -1 : 0));
    }
    nodes.push(this._node("grid", 16, 50, "mdi:transmission-tower", t.grid,
      this._power(grid),
      grid >= GRID_IDLE_W ? t.import : grid <= -GRID_IDLE_W ? t.export : t.idle,
      grid < 0 ? COLORS.gridOut : COLORS.gridIn,
      grid >= GRID_IDLE_W ? -1 : grid <= -GRID_IDLE_W ? 1 : 0));
    if (a.has_battery) {
      const soc = a.battery_soc === null || a.battery_soc === undefined
        ? "" : ` · ${this._num(Number(a.battery_soc), 0)} %`;
      nodes.push(this._node("battery", 84, 50, "mdi:home-battery", t.battery,
        this._power(battery),
        (battery > IDLE_W ? t.charging : battery < -IDLE_W ? t.discharging : t.idle) + soc,
        COLORS.battery, battery > IDLE_W ? 1 : battery < -IDLE_W ? -1 : 0));
    }
    // Devices along the bottom (at most three; the rest are on their tabs).
    const shown = (devices || []).filter((d) => !HOUSE_NODE_TYPES.includes(d.type)).slice(0, 3);
    const xs = shown.length === 1 ? [50] : shown.length === 2 ? [30, 70] : [16, 50, 84];
    shown.forEach((d, i) => {
      const w = Number(d.power_w);
      nodes.push(this._node(d.slug, xs[i], 87, DEVICE_ICONS[d.type] || DEVICE_ICONS.other,
        this._esc(d.name), this._power(d.power_w), this._deviceStateText(t, d.type, d.status),
        DEVICE_COLORS[d.type] || DEVICE_COLORS.other, w > IDLE_W ? 1 : 0));
    });

    const lines = nodes.map((n) => {
      const color = n.dir === 0 ? COLORS.idle : n.color;
      const cls = n.dir === 0 ? "idle" : n.dir > 0 ? "out" : "in";
      return `<line class="flow ${cls}" x1="50" y1="50" x2="${n.x}" y2="${n.y}"
        stroke="${color}" vector-effect="non-scaling-stroke"/>`;
    }).join("");

    const situation = t.situation[a.situation] || "";
    return `
      <div class="card">
        <div class="stage">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">${lines}</svg>
          ${nodes.map((n) => n.html).join("")}
          <div class="node house" style="left:50%;top:50%">
            <ha-icon icon="mdi:home"></ha-icon>
            <div class="label">${t.house}</div>
            <div class="value">${this._power(house.state)}</div>
          </div>
        </div>
        <p class="situation">${situation}</p>
      </div>`;
  }

  // dir: +1 = flows from the house to the node, -1 = from the node to the house
  _node(id, x, y, icon, label, value, sub, color, dir) {
    const html = `
      <div class="node" style="left:${x}%;top:${y}%;--accent:${color}">
        <ha-icon icon="${icon}"></ha-icon>
        <div class="label">${label}</div>
        <div class="value">${value}</div>
        ${sub ? `<div class="sub">${sub}</div>` : ""}
      </div>`;
    return { id, x, y, color, dir, html };
  }

  /* ---------- price and plan ---------- */

  // Columns for the chart: a few past hours (plan against outcome) and the
  // hours from now on. Without a plan: the price sensor's hours.
  _columns(price, plan) {
    const nowHour = new Date();
    nowHour.setMinutes(0, 0, 0);
    const now = nowHour.getTime();
    const planHours = plan && Array.isArray(plan.attributes.hours) ? plan.attributes.hours : [];
    if (planHours.length) {
      const keep = this._details ? 12 : 3;
      const history = (Array.isArray(plan.attributes.history) ? plan.attributes.history : [])
        .filter((h) => new Date(h.start).getTime() < now)
        .slice(-keep)
        .map((h) => ({
          start: h.start, price: h.price, past: true, action: h.planned,
          actual: h.actual, soc: h.soc,
        }));
      const upcoming = planHours.map((h) => ({
        start: h.start, price: h.price, level: h.level, action: h.action,
        reason: h.reason, soc: h.soc, socStart: h.soc_start, load: h.load_kwh, solar: h.solar_kwh, ev: h.ev_kwh, temp: h.temp,
      }));
      return { cols: history.concat(upcoming), planned: true };
    }
    const hours = price && Array.isArray(price.attributes.hours) ? price.attributes.hours : [];
    return {
      cols: hours.map((h) => ({ start: h.start, price: h.price, level: h.level })),
      planned: false,
    };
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
    if (!col) return `<span class="hint">${t.tapHint}</span>`;
    const d = new Date(col.start);
    const nowHour = new Date();
    nowHour.setMinutes(0, 0, 0);
    const lang = (this._hass && this._hass.language) || "en";
    let when = `${this._hourLabel(col.start)}:00`;
    if (d.getTime() === nowHour.getTime()) when = `${t.now} ${when}`;
    else if (d.toDateString() !== new Date().toDateString()) {
      when = `${d.toLocaleDateString(lang, { weekday: "short" })} ${when}`;
    }
    const parts = [`<strong>${this._priceText(col.price, unit)}</strong>`, `<span>${when}</span>`];
    if (col.past) {
      if (col.action) parts.push(`<span class="act a-${col.action}">${t.planShort}: ${t.action[col.action] || col.action}</span>`);
      if (col.actual) parts.push(`<span class="act a-${col.actual}">${t.outcome}: ${t.action[col.actual] || col.actual}</span>`);
    } else if (col.action) {
      parts.push(`<span class="act a-${col.action}">${t.action[col.action] || col.action}</span>`);
    }
    // The battery level: planned at the end of a coming hour, measured at
    // the end of a past one (v0.13.0, was a bare percentage).
    if (this._hasPrice(col.soc)) {
      const text = (col.past ? t.socMeasured : t.socPlanned).replace("{soc}", this._num(Number(col.soc), 0));
      parts.push(`<span>${text}</span>`);
    }
    // Details: the estimated house use and solar the plan counts on.
    if (this._details && !col.past) {
      if (this._hasPrice(col.load)) parts.push(`<span class="muted">${t.loadHour} ${this._num(Number(col.load), 1)} kWh</span>`);
      if (this._hasPrice(col.temp)) parts.push(`<span class="muted">${t.tempHour} ${this._num(Number(col.temp), 0)} °C</span>`);
      if (Number(col.solar) > 0) parts.push(`<span class="muted">${t.solarHour} ${this._num(Number(col.solar), 1)} kWh</span>`);
      if (Number(col.ev) > 0) parts.push(`<span class="muted">${t.evHour} ${this._num(Number(col.ev), 1)} kWh</span>`);
    }
    parts.push(`<span class="hint">${t.tapHint}</span>`);
    return parts.join("");
  }

  // Why there are no prices: no sensor picked, or waiting for it (v0.12.0).
  _noPricesText(t, price) {
    const a = (price && price.attributes) || {};
    const sensor = this._esc(a.price_sensor || "");
    if (!price || a.source === "not_mapped" || !a.price_sensor) return t.noPrices;
    if (a.source === "sensor_missing") return t.waitSensor.replace("{sensor}", sensor);
    return t.waitPrices.replace("{sensor}", sensor);
  }

  _priceCard(t, price, plan) {
    const { cols, planned } = this._columns(price, plan);
    const unit = (plan && plan.attributes.unit) || (price && price.attributes.unit_of_measurement) || "";
    const known = cols.map((c) => c.price).filter((v) => this._hasPrice(v)).map(Number);
    if (!known.length) {
      return `<div class="card"><h2>${t.price}</h2><p class="muted">${this._noPricesText(t, price)}</p></div>`;
    }
    const min = Math.min(...known);
    const max = Math.max(...known);
    const pct = (v) => (max > min ? 18 + ((v - min) / (max - min)) * 82 : 59);
    const axisVals = max > min ? [max, (max + min) / 2, min] : [max];
    const axis = axisVals.map((v) => `
      <div class="np-gridline" style="bottom:${pct(v).toFixed(1)}%">
        <span class="np-axis">${this._num(v, 2)}</span>
      </div>`).join("");

    const nowHour = new Date();
    nowHour.setMinutes(0, 0, 0);
    const nowIdx = cols.findIndex((c) => new Date(c.start).getTime() === nowHour.getTime());
    let selIdx = cols.findIndex((c) => c.start === this._sel);
    if (selIdx < 0) selIdx = nowIdx >= 0 ? nowIdx : 0;
    this._cols = { cols, unit };

    const step = cols.length > 24 ? 4 : 3;
    const bars = cols.map((c, idx) => {
      const has = this._hasPrice(c.price);
      const h = has ? Math.round(pct(Number(c.price))) : 6;
      const isNow = idx === nowIdx;
      const cls = [
        "np-bar",
        planned && c.action ? `a-${c.action}` : "",
        !planned && c.level === "low" ? "cheap" : "",
        has ? "" : "unknown",
        c.past ? "past" : "",
        isNow ? "now" : "",
      ].filter(Boolean).join(" ");
      const label = idx % step === 0 ? this._hourLabel(c.start) : "";
      const outcome = this._details && planned
        ? `<i class="np-outcome${c.actual ? ` a-${c.actual}` : ""}"></i>` : "";
      return `
        <div class="np-col${idx === selIdx ? " sel" : ""}" data-idx="${idx}"
          title="${this._hourLabel(c.start)}:00 · ${this._priceText(c.price, unit)}">
          <div class="${cls}" style="height:${h}%"></div>
          ${Number(c.ev) > 0 ? `<i class="np-ev"></i>` : ""}
          ${outcome}
          <span class="np-tick">${label}</span>
        </div>`;
    }).join("");

    // Planned battery level as a line over the bars (details). Each hour's
    // level is its END level (v0.19.1): it is drawn at the hour's right edge,
    // from the level at its start (the hour before, else ``soc_start``) at
    // its left edge. Before, the end level sat at the bar's centre, so the
    // line seemed to fall about half an hour too early.
    let socLine = "";
    if (this._details && planned) {
      const y = (v) => (100 - Math.max(0, Math.min(100, Number(v)))).toFixed(1);
      const points = [];
      cols.forEach((c, i) => {
        if (!this._hasPrice(c.soc)) return;
        const before = i > 0 && this._hasPrice(cols[i - 1].soc) ? cols[i - 1].soc : c.socStart;
        if (!points.length && this._hasPrice(before)) points.push(`${i},${y(before)}`);
        points.push(`${i + 1},${y(c.soc)}`);
      });
      if (points.length > 1) {
        socLine = `
          <svg class="np-soc" viewBox="0 0 ${cols.length} 100" preserveAspectRatio="none" aria-hidden="true">
            <polyline points="${points.join(" ")}" vector-effect="non-scaling-stroke"/>
          </svg>`;
      }
    }

    const a = plan ? plan.attributes : {};
    const legend = planned
      ? ["charge", "solar", "discharge", "idle"].map((k) =>
        `<span><i class="dot a-${k}"></i>${t.action[k]}</span>`).join("")
        + (cols.some((c) => Number(c.ev) > 0) ? `<span><i class="dot ev"></i>${t.evCharging}</span>` : "")
        + (this._details ? `<span><i class="dot soc"></i>${t.socLine}</span>` : "")
      : `<span><i class="dot cheap"></i>${t.cheap}</span>`;

    let summary = "";
    if (plan) {
      const action = plan.state && t.action[plan.state];
      const reason = a.reason && t.reason[a.reason];
      summary = `
        <div class="plan-now">
          <span class="plan-label">${t.batteryNow}</span>
          ${action ? `<b class="act a-${plan.state}">${action}</b>` : ""}
          ${reason ? `<span class="muted">${action ? "· " : ""}${reason}</span>` : ""}
          ${a.mode === "shadow"
            ? `<span class="shadow" title="${t.shadowNote}">${t.shadow}</span>`
            : `<span class="shadow">${t.readBadge}</span>`}
        </div>`;
    }

    const current = price && !["unknown", "unavailable"].includes(price.state)
      ? this._num(Number(price.state), 2) : "–";
    const pa = price ? price.attributes : {};
    const stat = (label, value) => `<div><span>${label}</span><b>${value}</b></div>`;
    const details = this._details ? `
      <div class="stats">
        ${stat(t.min, this._priceText(pa.min, ""))}
        ${stat(t.avg, this._priceText(pa.average, ""))}
        ${stat(t.max, this._priceText(pa.max, ""))}
        ${plan && this._hasPrice(a.saving) ? stat(t.saving, this._priceText(a.saving, unit.split("/")[0])) : ""}
        ${plan && this._hasPrice(a.load_kw) ? stat(t.load, `${this._num(Number(a.load_kw), 1)} kW`) : ""}
        ${plan && this._hasPrice(a.solar_kwh) ? stat(t.solarForecast, `${this._num(Number(a.solar_kwh), 1)} kWh`) : ""}
      </div>
      ${plan ? `<p class="muted small">${t.shadowNote}</p>` : `<p class="muted small">${t.planHint}</p>`}` : "";

    return `
      <div class="card">
        <div class="price-head">
          <h2>${t.price}</h2>
          <div class="price-now"><b>${current}</b> ${unit}</div>
        </div>
        ${summary}
        <div class="np-readout" data-readout>${this._readout(t, cols[selIdx], unit)}</div>
        <div class="np-chart${this._details ? " detailed" : ""}">
          <div class="np-grid" aria-hidden="true">${axis}${socLine}</div>
          ${bars}
        </div>
        <div class="np-legend">${legend}</div>
        ${details}
        <button class="link" data-details>${this._details ? t.hideDetails : t.details}</button>
      </div>`;
  }

  /* ---------- settings tab ---------- */

  // System-wide settings only; a device's own settings are on its tab.
  // Only what spans devices (v0.13.0): battery covers EV, the debug log.
  _settingsTab(t) {
    const covers = this._hass.states[COVERS_EV] ? `
      <div class="card">
        <h2>${t.systemTitle}</h2>
        <div class="setting">
          <span class="setting-name">${t.coversEv}</span>
          ${this._switchButton(COVERS_EV, t.coversEv)}
        </div>
        <p class="muted small">${t.coversEvNote}</p>
      </div>` : "";
    return `${covers}${this._debugCard(t)}`;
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
        <p class="muted small">${t.debugNote}</p>
      </div>`;
  }

  _modeCard(t) {
    const st = this._hass.states[MODE];
    if (!st) return "";
    const options = (st.attributes.options || []).filter((o) => t.modes[o]);
    return `
      <div class="card">
        <h2>${t.modeTitle}</h2>
        <div class="segmented">
          ${options.map((o) => `
            <button data-mode="${o}" class="${st.state === o ? "on" : ""}">${t.modes[o]}</button>`).join("")}
        </div>
        <p class="muted small">${t.modeNote}</p>
      </div>`;
  }

  // Only PowerPilot's own mode entity, only the modes it offers.
  async _setMode(option) {
    const st = this._hass && this._hass.states[MODE];
    if (!st || st.state === option || !(st.attributes.options || []).includes(option)) return;
    await this._hass.callService("select", "select_option", { entity_id: MODE, option });
  }

  /* ---------- plan against outcome ---------- */

  _historyCard(t, plan) {
    const days = (Array.isArray(plan.attributes.days) ? plan.attributes.days : []).slice(-14);
    const money = (plan.attributes.unit || "").split("/")[0];
    if (!days.length) {
      return `<div class="card"><h2>${t.history}</h2><p class="muted">${t.historyEmpty}</p></div>`;
    }
    const values = days.flatMap((d) => [d.planned, d.actual]).filter((v) => this._hasPrice(v)).map(Number);
    const top = Math.max(0.01, ...values.map((v) => Math.abs(v)));
    const bar = (v, cls) => {
      if (!this._hasPrice(v)) return `<i class="hb ${cls} none"></i>`;
      const h = Math.max(2, (Math.abs(Number(v)) / top) * 100);
      return `<i class="hb ${cls}${Number(v) < 0 ? " neg" : ""}" style="height:${h.toFixed(1)}%"
        title="${this._num(Number(v), 2)} ${money}"></i>`;
    };
    const sum = (k) => days.reduce((acc, d) => acc + (this._hasPrice(d[k]) ? Number(d[k]) : 0), 0);
    const cols = days.map((d) => `
      <div class="hcol">
        <div class="hbars">${bar(d.planned, "plan")}${bar(d.actual, "out")}</div>
        <span>${String(d.date).slice(8, 10)}</span>
      </div>`).join("");
    return `
      <div class="card">
        <h2>${t.history}</h2>
        <div class="hchart">${cols}</div>
        <div class="np-legend">
          <span><i class="dot hplan"></i>${t.planned}</span>
          <span><i class="dot hout"></i>${t.actualSaving}</span>
        </div>
        <div class="stats">
          <div><span>${t.planned} · ${t.total}</span><b>${this._num(sum("planned"), 2)} ${money}</b></div>
          <div><span>${t.actualSaving} · ${t.total}</span><b>${this._num(sum("actual"), 2)} ${money}</b></div>
        </div>
        <p class="muted small">${t.historyNote}</p>
      </div>`;
  }

  /* ---------- planner settings ---------- */

  _settingsCard(t) {
    const rows = SETTINGS.map((def) => {
      const st = this._hass.states[def.id];
      if (!st) return "";
      const value = this._hasPrice(st.state) ? this._num(Number(st.state), def.digits) : "–";
      const unit = st.attributes.unit_of_measurement || "";
      return `
        <div class="setting">
          <span class="setting-name">${t.setting[def.key]}</span>
          <div class="stepper">
            <button data-entity="${def.id}" data-step="-1" aria-label="−">−</button>
            <b>${value}${unit ? ` <small>${unit}</small>` : ""}</b>
            <button data-entity="${def.id}" data-step="1" aria-label="+">+</button>
          </div>
        </div>`;
    }).join("");
    if (!rows.trim()) return "";
    return `
      <div class="card">
        <h2>${t.settings}</h2>
        ${rows}
        <p class="muted small">${t.settingsNote}</p>
      </div>`;
  }

  // One step up or down, rounded to the step's decimals (0.01 steps add
  // float noise), kept inside min / max. Only PowerPilot's own settings.
  async _stepSetting(entityId, direction) {
    if (!this._hass || !(SETTINGS.some((x) => x.id === entityId) || this._isHpSetting(entityId, "number"))) return;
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
          <button data-select-entity="${entityId}" data-option="${o}" class="${st.state === o ? "on" : ""}">${labels[o]}</button>`).join("")}
      </div>`;
  }

  _switchButton(entityId, label) {
    const st = this._hass.states[entityId];
    const on = st && st.state === "on";
    return `<button class="toggle ${on ? "on" : ""}" data-toggle="${entityId}" role="switch"
      aria-checked="${on}" aria-label="${this._esc(label)}" ${st ? "" : "disabled"}><i></i></button>`;
  }

  _timeSelect(entityId, label) {
    const st = this._hass.states[entityId];
    if (!st) return "";
    return `<select class="time" data-time-entity="${entityId}" aria-label="${this._esc(label)}">
      ${(st.attributes.options || []).map((o) => `<option ${o === st.state ? "selected" : ""}>${o}</option>`).join("")}
    </select>`;
  }

  _hpSettingsCard(t, d) {
    const h = t.hp;
    const sched = this._hass.states[this._hpId(d, "select", "schedule_mode")];
    const manual = sched && sched.state === "manual";
    const week = DAYS.map((day) => `
      <div class="day-row">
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
          <p class="muted small">${h.modeNote}</p>
        </div>
        <div class="setting-block">
          <span class="setting-name">${h.schedule}</span>
          ${this._segmented(this._hpId(d, "select", "schedule_mode"), h.schedules)}
          <p class="muted small">${manual ? h.manualNote : h.autoNote}</p>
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
        </div>
      </div>`;
  }

  /* ---------- EV charging (v0.16.0) ---------- */

  _evSettingsCard(t, d) {
    const e = t.ev;
    const id = (dom, key) => this._hpId(d, dom, key);
    const mode = this._hass.states[id("select", "mode")];
    const m = mode ? mode.state : "read";
    const boost = this._hass.states[id("switch", "boost")];
    const week = DAYS.map((day) => `
      <div class="day-row">
        <span class="day-name">${t.hp.days[day]}</span>
        ${this._switchButton(id("switch", `${day}_ready`), `${t.hp.days[day]} ${e.carReady}`)}
        ${this._timeSelect(id("select", `${day}_ready_time`), `${t.hp.days[day]} ${e.readyTime}`)}
        ${this._stepper(t, id("number", `${day}_target`), 0)}
      </div>`).join("");
    return `
      <div class="card">
        <h2>${e.controls}</h2>
        <div class="setting">
          <span class="setting-name">${e.stop}</span>
          ${this._switchButton(id("switch", "stop"), e.stop)}
        </div>
        <div class="setting">
          <span class="setting-name">${e.boost}</span>
          ${this._switchButton(id("switch", "boost"), e.boost)}
        </div>
        ${boost && boost.state === "on" ? `
        <div class="setting">
          <span class="setting-name">${e.boostAmps}</span>
          ${this._stepper(t, id("number", "boost_amps"), 0)}
        </div>
        <div class="setting">
          <span class="setting-name">${e.boostTarget}</span>
          ${this._stepper(t, id("number", "boost_target"), 0)}
        </div>` : ""}
        <div class="setting">
          <span class="setting-name">${e.force}</span>
          ${this._switchButton(id("switch", "force"), e.force)}
        </div>
        <p class="muted small">${e.controlsNote}</p>
      </div>
      <div class="card">
        <h2>${e.week}</h2>
        <div class="week">
          <div class="day-row head muted small">
            <span class="day-name"></span><span>${e.carReady}</span><span>${e.readyTime}</span><span>${e.target}</span>
          </div>
          ${week}
        </div>
        <p class="muted small">${e.weekNote}</p>
      </div>
      <div class="card">
        <h2>${t.hp.settingsTitle}</h2>
        <div class="setting-block">
          <span class="setting-name">${t.hp.mode}</span>
          ${this._segmented(id("select", "mode"), t.modes)}
          <p class="muted small">${e.modeNotes[m] || e.modeNotes.read}</p>
        </div>
        ${this._hass.states[id("select", "car")] ? `
        <div class="setting">
          <span class="setting-name">${e.car}</span>
          ${this._carSelect(t, id("select", "car"))}
        </div>
        <p class="muted small">${e.carNote}</p>` : ""}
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
        <p class="muted small">${e.keepWeeklyNote}</p>
        <div class="setting">
          <span class="setting-name">${e.solarSkip}</span>
          ${this._stepper(t, id("number", "solar_skip_kwh"), 0)}
        </div>
        <p class="muted small">${e.solarSkipNote}</p>
        ${this._hass.states[id("number", "solar_start_offset")] ? `
        <div class="setting">
          <span class="setting-name">${e.solarStart}</span>
          ${this._stepper(t, id("number", "solar_start_offset"), 1)}
        </div>
        <p class="muted small">${e.solarStartNote}</p>` : ""}
        ${this._hass.states[id("number", "battery_first")] ? `
        <div class="setting">
          <span class="setting-name">${e.batteryFirst}</span>
          ${this._stepper(t, id("number", "battery_first"), 0)}
        </div>
        <p class="muted small">${e.batteryFirstNote}</p>` : ""}
        <p class="muted small">${e.settingsNote}</p>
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

  _evPlanCard(t, d) {
    const e = t.ev;
    const st = this._hass.states[this._chargePlanId(d)];
    if (!st) return "";
    const a = st.attributes;
    if (a.mode === "read") {
      return `<div class="card"><h2>${e.title}</h2><p class="muted">${e.readNote}</p></div>`;
    }
    const hours = Array.isArray(a.hours) ? a.hours : [];
    const cells = hours.map((hour, i) => {
      const date = new Date(hour.start);
      const on = hour.charge ? 1 : (hour.cheapest ? 0.35 : 0);
      const solar = hour.charge && Number(hour.surplus_kwh) > 0;
      const tick = date.getHours() % 3 === 0
        ? `<span class="sched-tick">${String(date.getHours()).padStart(2, "0")}</span>` : "";
      return `<div class="sched-cell ev${i === 0 ? " now" : ""}${solar ? " solar" : ""}${!hour.charge && hour.cheapest ? " cheap" : ""}${hour.reserve ? " blocked" : ""}"
        title="${this._hourLabel(hour.start)}"><i style="height:${on * 100}%"></i>${tick}</div>`;
    }).join("");
    const control = a.mode === "control";
    const now = e.states[st.state] || e.states.idle;
    const reason = e.reasons[a.reason] || "";
    const amps = (v) => `${this._num(Number(v) || 0, 0)} A`;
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
      [e.charger, a.connected === false ? e.noCar : this._esc(a.charger_status || (e.control[a.control] || "–"))],
      [e.wants, amps(a.want_a)],
    ];
    const tripped = ["hard_trip", "stopped", "hold", "invalid_data_stop"].includes(a.fuse_state);
    if (a.fuse_mode === "display") {
      if (a.fuse_would_a !== null && a.fuse_would_a !== undefined) {
        stats.push([e.fuseWould, tripped ? e.trip : amps(a.fuse_would_a)]);
      }
    } else if (a.fuse_mode === "adjust") {
      stats.push([e.fuseAllows, tripped && !(Number(a.current_a) > 0) ? e.trip : amps(a.current_a)]);
    }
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
        <p class="muted small">${action}</p>
        ${this._solarLine(e, a)}
        ${a.solar_skip ? `<p class="muted small">${e.reserve}</p>` : ""}
        ${cells ? `<div class="sched">${cells}</div>
        <div class="np-legend">
          <span><i class="dot a-charge"></i>${e.legendCharge}</span>
          ${(a.cheapest_hours || []).length ? `<span><i class="dot a-cheap"></i>${e.legendCheap}</span>` : ""}
          ${Number(a.solar_hours) > 0 ? `<span><i class="dot a-solar"></i>${t.hp.legendSolar}</span>` : ""}
        </div>` : ""}
        <div class="stats">
          ${stats.map(([label, value]) => `<div><span>${label}</span><b>${value}</b></div>`).join("")}
        </div>
      </div>`;
  }

  // Solar surplus (v0.18.0, like EV Smart Charger): what there is, what a
  // start needs and what solar charging is about to do.
  _solarLine(e, a) {
    if (a.profile !== "solar_surplus" || a.spare_w === null || a.spare_w === undefined) return "";
    if (["stopped", "no_car", "force", "boost", "planned"].includes(a.reason)) return "";
    const kw = (w) => `${this._num(Math.max(0, Number(w) || 0) / 1000, 1)} kW`;
    const parts = [];
    if (!(Number(a.solar_a) > 0)) {
      parts.push(e.solarLine.replace("{w}", kw(a.spare_w)).replace("{need}", kw(a.start_threshold_w)));
    }
    if (a.solar_pending && e.pending[a.solar_pending]) {
      parts.push(e.pending[a.solar_pending].replace("{s}", `${this._num(Number(a.solar_pending_s) || 0, 0)} s`));
    }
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
        <div class="np-legend">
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
      </div>`;
  }

  // Only a device's own selects, only options they offer.
  async _selectOption(entityId, option) {
    if (!this._hass || !this._isHpSetting(entityId, "select")) return;
    const st = this._hass.states[entityId];
    if (!st || st.state === option || !(st.attributes.options || []).includes(option)) return;
    await this._hass.callService("select", "select_option", { entity_id: entityId, option });
  }

  // Only a heat pump's own switches.
  async _toggle(entityId) {
    if (!this._hass || !(entityId === COVERS_EV || entityId === DEBUG_LOG || this._isHpSetting(entityId, "switch"))) return;
    const st = this._hass.states[entityId];
    if (!st) return;
    await this._hass.callService("switch", st.state === "on" ? "turn_off" : "turn_on", { entity_id: entityId });
  }

  _scheduleCard(t, d) {
    const h = t.hp;
    const st = this._hass.states[this._scheduleId(d)];
    if (!st) return "";
    const a = st.attributes;
    if (a.mode !== "shadow" || !Array.isArray(a.hours) || !a.hours.length) {
      return `<div class="card"><h2>${h.title}</h2><p class="muted">${h.readNote}</p></div>`;
    }
    const cells = a.hours.map((hour, i) => {
      const date = new Date(hour.start);
      const run = Number(hour.run) || 0;
      const blocked = !run && Number(hour.scheduled) > 0;
      const solar = run > 0 && Number(hour.surplus_kwh) > 0;
      const tick = date.getHours() % 3 === 0
        ? `<span class="sched-tick">${String(date.getHours()).padStart(2, "0")}</span>` : "";
      return `<div class="sched-cell${i === 0 ? " now" : ""}${blocked ? " blocked" : ""}${solar ? " solar" : ""}"
        title="${this._hourLabel(hour.start)}">
        <i style="height:${(run * 100).toFixed(0)}%"></i>${tick}</div>`;
    }).join("");
    const reason = h.reasons[a.reason] || "";
    return `
      <div class="card">
        <h2>${h.title} <span class="shadow">${t.modes.shadow}</span></h2>
        <div class="plan-now">
          <b>${st.state === "run" ? h.wouldRun : h.wouldRest}</b>
          ${reason ? `<span class="plan-label">· ${reason}</span>` : ""}
        </div>
        <div class="sched">${cells}</div>
        <div class="np-legend">
          <span><i class="dot a-charge"></i>${h.legendRun}</span>
          ${Number(a.solar_hours) > 0 ? `<span><i class="dot a-solar"></i>${h.legendSolar}</span>` : ""}
          ${a.outdoor_limit ? `<span><i class="dot blocked"></i>${h.legendBlocked}</span>` : ""}
        </div>
        <div class="stats">
          <div><span>${h.plannedUntil.replace("{until}", this._untilLabel(a.planned_until))}</span>
            <b>${this._num(Number(a.planned_hours) || 0, 1)} h</b></div>
          ${a.schedule_mode === "auto" ? `<div><span>${h.runHours}</span><b>${this._num(Number(a.run_hours) || 0, 0)} h</b></div>` : ""}
          ${Number(a.solar_hours) > 0 ? `<div><span>${h.solarHours}</span><b>${this._num(Number(a.solar_hours), 1)} h</b></div>` : ""}
        </div>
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
            <ha-icon icon="${DEVICE_ICONS[d.type] || DEVICE_ICONS.other}"
              style="color:${DEVICE_COLORS[d.type] || DEVICE_COLORS.other}"></ha-icon>
            <span class="device-name">${this._esc(d.name)}
              <small>${run ? run.text : t.deviceTypes[d.type] || ""}</small>
              ${run && run.strip ? run.strip : ""}</span>
            <span class="device-state">${this._deviceStateText(t, d.type, d.status)}</span>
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
      return plan && t.action[plan.state] ? { text: `${t.planNow}: ${t.action[plan.state]}` } : null;
    }
    if (d.type === "solar") {
      const st = this._hass.states[this._statusId(d)];
      const v = st ? st.attributes.forecast_today_kwh : null;
      return v === null || v === undefined ? null : { text: `${t.forecastToday}: ${this._num(Number(v), 1)} kWh` };
    }
    if (d.type === "heat_pump") {
      const st = this._hass.states[this._scheduleId(d)];
      const a = st ? st.attributes : null;
      if (!a || a.mode !== "shadow" || !Array.isArray(a.hours) || !a.hours.length) return null;
      const next = a.hours.find((x) => Number(x.run) > 0);
      const total = `${this._num(Number(a.planned_hours) || 0, 1)} h · ${h.plannedUntil
        .replace("{until}", this._untilLabel(a.planned_until))}`;
      const text = next ? `${total} · ${h.next.replace("{time}", `${this._hourLabel(next.start)}:00`)}` : h.notPlanned;
      return { text, strip: this._miniStrip(a.hours.map((x) => [x.start, Number(x.run) || 0])) };
    }
    if (d.type === "ev_charger") {
      const own = this._hass.states[this._chargePlanId(d)];
      const st = own && own.attributes.mode !== "read" ? own : this._hass.states[this._statusId(d)];
      const planned = st && Array.isArray(st.attributes.planned_hours) ? st.attributes.planned_hours : null;
      if (!planned) return null;
      // The car on the charger (v0.17.0).
      const car = own && own.attributes.car ? ` · ${this._esc(this._carName(t, own.attributes.car))}` : "";
      const now = Date.now();
      const ahead = planned.filter((x) => new Date(x).getTime() + 3600e3 > now);
      if (!ahead.length) return { text: `${t.plannedCharging}: ${h.notPlanned}${car}` };
      const text = `${t.plannedCharging}: ${ahead.length} h · ${h.next.replace("{time}", `${this._hourLabel(ahead[0])}:00`)}${car}`;
      const set = new Set(ahead.map((x) => Math.floor(new Date(x).getTime() / 3600e3)));
      const start = new Date(); start.setMinutes(0, 0, 0);
      const last = Math.max(...set);
      const cells = [];
      for (let k = Math.floor(start.getTime() / 3600e3); k <= last && cells.length < 48; k++) {
        cells.push([new Date(k * 3600e3).toISOString(), set.has(k) ? 1 : 0]);
      }
      return { text, strip: this._miniStrip(cells, "ev") };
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
  _autoCard(t, devices) {
    if (!devices.length) return "";
    const a = t.auto;
    const autoOf = (d) => {
      if (d.type === "heat_pump") {
        const m = this._hass.states[this._hpId(d, "select", "mode")];
        return m && m.state === "shadow" ? a.shadow : null;
      }
      if (d.type === "battery") {
        const m = this._hass.states[MODE];
        return m && m.state === "shadow" ? a.shadow : null;
      }
      if (d.type === "ev_charger") {
        const m = this._hass.states[this._hpId(d, "select", "mode")];
        if (m && m.state === "control") return a.control;
        if (m && m.state === "shadow") return a.shadow;
        const st = this._hass.states[this._statusId(d)];
        return st && Array.isArray(st.attributes.planned_hours) ? a.evsc : null;
      }
      return null;
    };
    const auto = devices.map((d) => [d, autoOf(d)]).filter(([, label]) => label);
    const rest = devices.filter((d) => !autoOf(d) && d.type !== "solar" && d.type !== "car");
    if (!auto.length) {
      return `<div class="card"><h2>${a.title}</h2><p class="muted">${a.none}</p></div>`;
    }
    // Power drawn by the automated devices; a charging battery draws, a
    // discharging one gives (shown, not added).
    const drawn = auto.reduce((sum, [d]) => {
      const w = Number(d.power_w);
      if (!Number.isFinite(w) || (d.type === "battery" && d.status !== "charging")) return sum;
      return sum + Math.max(0, w);
    }, 0);
    const rows = auto.map(([d, label]) => {
      const run = this._plannedRun(t, d);
      let solar = "";
      const solarOf = d.type === "heat_pump" ? this._scheduleId(d) : d.type === "ev_charger" ? this._chargePlanId(d) : null;
      if (solarOf) {
        const st = this._hass.states[solarOf];
        const h = st ? Number(st.attributes.solar_hours) : 0;
        if (h > 0) solar = ` · ${a.onSolar.replace("{h}", this._num(h, 1))}`;
      }
      return `
        <button class="device-row" data-open-device="${this._esc(d.slug)}">
          <ha-icon icon="${DEVICE_ICONS[d.type] || DEVICE_ICONS.other}"
            style="color:${DEVICE_COLORS[d.type] || DEVICE_COLORS.other}"></ha-icon>
          <span class="device-name">${this._esc(d.name)} <span class="shadow">${label}</span>
            <small>${run ? run.text : ""}${solar}</small>
            ${run && run.strip ? run.strip : ""}</span>
          <span class="device-state">${this._deviceStateText(t, d.type, d.status)}</span>
          <b>${this._power(d.power_w)}</b>
        </button>`;
    }).join("");
    return `
      <div class="card">
        <h2>${a.title}</h2>
        <p class="muted">${a.summary.replace("{n}", auto.length).replace("{power}", this._power(drawn))}</p>
        ${rows}
        ${rest.length ? `<p class="muted small">${a.readOnly}: ${rest.map((d) => this._esc(d.name)).join(", ")}</p>` : ""}
      </div>`;
  }

  // Solar tab (v0.15.0): used at home against sold, today and ahead.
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
      tiles.push([s.soldToday, `${kwh(today.export_kwh)} · ${kr(today.export_value)}`]);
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
        <p class="muted small">${s.note}</p>
      </div>`;
  }

  // Battery tab (v0.19.0): the battery used at home against sold, now and today.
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
      [b.soldNow, this._power(h.battery_export_w)],
      [b.homeToday, `${kwh(today.self_use_kwh)} · ${kr(today.self_use_value)}`],
      [b.soldToday, `${kwh(today.export_kwh)} · ${kr(today.export_value)}`],
    ];
    return `
      <div class="card">
        <h2>${b.title}</h2>
        <div class="tiles">
          ${tiles.map(([label, value]) => `<div class="tile"><span>${label}</span><b>${value}</b></div>`).join("")}
        </div>
        <p class="muted small">${b.note}</p>
      </div>`;
  }

  _miniStrip(cells, kind) {
    return `<span class="mini${kind ? ` ${kind}` : ""}">${cells.map(([, run]) =>
      `<i style="opacity:${run > 0 ? Math.max(0.35, run) : 1}" class="${run > 0 ? "on" : ""}"></i>`).join("")}</span>`;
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
    if (device.type === "solar") extra = this._solarValueCard(t);
    if (device.type === "ev_charger" && this._hass.states[this._chargePlanId(device)]) {
      extra = this._evPlanCard(t, device) + this._evSettingsCard(t, device);
    }
    if (device.type === "heat_pump") {
      extra = this._scheduleCard(t, device) + this._hpSettingsCard(t, device);
    } else if (device.type === "battery") {
      // The battery's own mode, plan settings and plan against outcome (v0.13.0).
      const plan = this._hass.states[PLAN];
      extra = plan
        ? `${this._batteryValueCard(t)}${this._modeCard(t)}${this._settingsCard(t)}${this._historyCard(t, plan)}`
        : `${this._batteryValueCard(t)}<div class="card"><p class="muted">${t.planHint}</p></div>`;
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
      [t.deviceTypes[device.type] || "", this._deviceStateText(t, device.type, state)],
      [t.power, this._power(a.power_w !== undefined ? a.power_w : device.power_w)],
    ];
    if (device.type !== "battery" && device.type !== "car") tiles.push([t.energyToday, kwh]);
    const kwhOf = (v) => (v === null || v === undefined || Number.isNaN(Number(v)) ? "–" : `${this._num(Number(v), 1)} kWh`);
    if (device.type === "battery") {
      tiles.push([t.level, a.level === null || a.level === undefined ? "–" : `${this._num(Number(a.level), 0)} %`]);
      const plan = this._hass.states[PLAN];
      if (plan && t.action[plan.state]) tiles.push([t.planNow, t.action[plan.state]]);
      // The house use estimate follows the outdoor temperature (v0.14.0).
      const pa = plan ? plan.attributes : {};
      if (this._hasPrice(pa.outdoor_temperature)) tiles.push([t.outdoorNow, `${this._num(Number(pa.outdoor_temperature), 1)} °C`]);
      if (Number(pa.load_slope_kw_per_c) > 0) tiles.push([t.tempEffect, `+${this._num(Number(pa.load_slope_kw_per_c), 2)} kW`]);
    }
    if (device.type === "solar") {
      const house = this._hass.states[HOUSE];
      const h = house ? house.attributes : {};
      tiles.push([t.forecastToday, kwhOf(a.forecast_today_kwh)], [t.forecastTomorrow, kwhOf(a.forecast_tomorrow_kwh)]);
      if (h.has_grid) tiles.push([t.selfUse, this._power(h.solar_self_use_w)], [t.exportNow, this._power(h.solar_export_w !== undefined ? h.solar_export_w : h.export_w)]);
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
    if (device.type === "ev_charger" && Array.isArray(a.planned_hours)) {
      const next = a.planned_hours.map((x) => new Date(x)).filter((d) => d.getTime() + 3600e3 > Date.now());
      tiles.push([t.plannedCharging, next.length
        ? `${next.length} h · ${this._hourLabel(next[0])}:00` : "–"]);
    }
    return `
      <div class="card">
        <h2><ha-icon icon="${DEVICE_ICONS[device.type] || DEVICE_ICONS.other}"
          style="color:${DEVICE_COLORS[device.type] || DEVICE_COLORS.other}"></ha-icon>
          ${this._esc(device.name)}</h2>
        <div class="tiles">
          ${tiles.map(([label, value]) => `<div class="tile"><span>${label}</span><b>${value}</b></div>`).join("")}
        </div>
      </div>`;
  }
}

const STYLE = `
  :host { --pp-purple: #a371f7; --pp-indigo: #6e40c9; --pp-solar: #f5a623; --pp-green: #3fb950;
    --pp-soc: #58a6ff; display: block; min-height: 100vh; background: var(--primary-background-color);
    color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, inherit); }
  .toolbar { display: flex; align-items: center; gap: 8px; height: 56px; padding: 0 16px;
    background: var(--app-header-background-color, var(--primary-color));
    color: var(--app-header-text-color, #fff); }
  .title { font-size: 20px; flex: 1; }
  .badge { font-size: 12px; padding: 2px 10px; border-radius: 12px;
    background: rgba(255,255,255,0.18); }
  .tabs { display: flex; gap: 4px; max-width: 760px; margin: 0 auto; padding: 12px 16px 0; }
  .tabs button, .segmented button { flex: 1; padding: 8px 12px; border-radius: 10px; cursor: pointer;
    font-size: 14px; border: 1px solid var(--divider-color, rgba(0,0,0,0.15)); background: none;
    color: var(--primary-text-color); }
  .tabs button.on, .segmented button.on { background: var(--pp-indigo); border-color: var(--pp-indigo); color: #fff; }
  .segmented { display: flex; gap: 6px; }
  .phase { display: grid; grid-template-columns: 28px 1fr 64px; align-items: center; gap: 8px; margin: 6px 0; }
  .phase span { font-size: 13px; color: var(--secondary-text-color); }
  .phase b { text-align: right; font-size: 14px; }
  .phase-bar { display: flex; height: 12px; border-radius: 6px; overflow: hidden;
    background: var(--divider-color, rgba(0,0,0,0.12)); }
  .phase-bar i { display: block; height: 100%; background: var(--pp-soc); }
  .phase-bar i.ev { background: var(--pp-purple); }
  .phase-bar.hot i { background: #f85149; }
  .dot.fuse-house { background: var(--pp-soc); }
  .hchart { display: flex; align-items: flex-end; gap: 4px; height: 120px; margin: 8px 0; }
  .hcol { flex: 1; display: flex; flex-direction: column; align-items: center; height: 100%; min-width: 0; }
  .hcol span { font-size: 10px; color: var(--secondary-text-color); margin-top: 2px; }
  .hbars { flex: 1; width: 100%; display: flex; align-items: flex-end; justify-content: center; gap: 2px; }
  .hb { display: block; width: 40%; max-width: 12px; border-radius: 3px 3px 0 0; }
  .hb.plan, .dot.hplan { background: var(--pp-purple); }
  .hb.out, .dot.hout { background: var(--pp-green); }
  .hb.neg { opacity: 0.45; }
  .hb.none { height: 0; }
  .content { max-width: 760px; margin: 0 auto; padding: 16px; display: grid; gap: 16px; }
  .card { background: var(--card-background-color, #fff); border-radius: 12px; padding: 16px;
    box-shadow: var(--ha-card-box-shadow, 0 2px 4px rgba(0,0,0,0.1)); }
  h2 { margin: 0 0 8px; font-size: 16px; font-weight: 500; }
  .muted { color: var(--secondary-text-color); margin: 0; }
  .small { font-size: 12px; margin-top: 8px; }

  .stage { position: relative; width: 100%; aspect-ratio: 1 / 0.85; max-height: 440px; margin-bottom: 8px; }
  .stage svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  .flow { stroke-width: 3; stroke-linecap: round; stroke-dasharray: 6 8; }
  .flow.idle { stroke-width: 2; stroke-dasharray: 2 6; opacity: 0.5; }
  .flow.out { animation: flow 1.2s linear infinite; }
  .flow.in { animation: flow 1.2s linear infinite reverse; }
  @keyframes flow { to { stroke-dashoffset: -28; } }
  @media (prefers-reduced-motion: reduce) { .flow.out, .flow.in { animation: none; } }
  .node { position: absolute; transform: translate(-50%, -50%); text-align: center;
    min-width: 84px; padding: 8px 10px; border-radius: 12px;
    background: var(--card-background-color, #fff);
    border: 2px solid var(--accent, var(--divider-color)); }
  .node ha-icon { color: var(--accent, var(--primary-color)); --mdc-icon-size: 26px; }
  .node.house { --accent: var(--primary-color); min-width: 96px; }
  .label { font-size: 12px; color: var(--secondary-text-color); }
  .value { font-size: 16px; font-weight: 600; }
  .sub { font-size: 11px; color: var(--secondary-text-color); }
  .situation { text-align: center; margin: 12px 0 0; }
  @media (max-width: 520px) {
    .stage { aspect-ratio: 1 / 1.15; }
    .node { min-width: 0; width: 26%; padding: 6px 4px; }
    .node.house { width: 28%; min-width: 0; }
    .node ha-icon { --mdc-icon-size: 20px; }
    .value { font-size: 14px; }
    .sub { font-size: 10px; }
    .content { padding: 12px; }
  }

  .price-head { display: flex; justify-content: space-between; align-items: baseline; }
  .price-now b { font-size: 22px; }
  .np-chart { position: relative; display: flex; align-items: flex-end; gap: 3px;
    height: 120px; padding: 8px 40px 18px 6px; margin: 2px 0 6px; border-radius: 14px;
    background: radial-gradient(60% 100% at 50% 100%,
      color-mix(in srgb, var(--pp-purple) 18%, transparent), transparent 75%); }
  .np-chart.detailed { height: 170px; }
  .np-grid { position: absolute; top: 8px; bottom: 18px; left: 6px; right: 40px; pointer-events: none; }
  .np-gridline { position: absolute; left: 0; right: 0;
    border-top: 1px dashed color-mix(in srgb, var(--primary-text-color) 18%, transparent); }
  .np-axis { position: absolute; left: calc(100% + 5px); top: -7px; font-size: 9px; font-weight: 600;
    color: var(--secondary-text-color); font-variant-numeric: tabular-nums; white-space: nowrap; }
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
  .np-bar.unknown { opacity: 0.4; }
  .np-bar.past { opacity: 0.4; }
  .np-bar.now { outline: 2px solid var(--primary-text-color); outline-offset: 1px; }
  .np-col.sel .np-bar { outline: 2px solid var(--pp-purple); outline-offset: 1px; }
  .np-col.sel .np-bar.now { outline-color: var(--primary-text-color); }
  .np-outcome { display: block; height: 4px; margin-top: 3px; border-radius: 2px; }
  .np-outcome.a-charge { background: var(--pp-purple); }
  .np-outcome.a-solar { background: var(--pp-solar); }
  .np-outcome.a-discharge { background: var(--pp-green); }
  .np-outcome.a-idle { background: color-mix(in srgb, var(--primary-text-color) 30%, transparent); }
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
  .dot.soc { height: 2px; vertical-align: 2px; background: var(--pp-soc); }
  .plan-now { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; margin: 4px 0 0;
    font-size: 14px; }
  .plan-label { color: var(--secondary-text-color); font-size: 12px; }
  .act.a-charge { color: var(--pp-purple); }
  .act.a-solar { color: var(--pp-solar); }
  .act.a-discharge { color: var(--pp-green); }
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
  h2 ha-icon { --mdc-icon-size: 20px; vertical-align: -3px; margin-right: 4px; }
  .device-row { display: flex; align-items: center; gap: 10px; width: 100%; padding: 10px 4px;
    background: none; border: none; border-bottom: 1px solid var(--divider-color, rgba(0,0,0,0.08));
    color: var(--primary-text-color); font-size: 14px; text-align: left; cursor: pointer; }
  .device-row:last-child { border-bottom: none; }
  .device-name { flex: 1; min-width: 0; }
  .device-name small { display: block; font-size: 11px; color: var(--secondary-text-color); }
  .device-state { font-size: 12px; color: var(--secondary-text-color); }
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
  .np-ev { display: block; height: 3px; margin-top: 2px; border-radius: 2px; background: #58a6ff; }
  .dot.ev { background: #58a6ff; height: 3px; vertical-align: 2px; }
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
