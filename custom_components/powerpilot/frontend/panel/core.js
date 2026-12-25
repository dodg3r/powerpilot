/*
 * PowerPilot panel constants and pure helpers (v0.92.0, were at the top of
 * powerpilot-panel.js).
 */
const HOUSE = "sensor.powerpilot_house";
const PRICE = "sensor.powerpilot_price";
const DEVICE_KEY = "powerpilot-device";
const MAX_DEVICE_TABS = 3;
const DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
// A heat pump's own settings (v0.9.0): [domain, entity key].
const HP_SETTINGS = [
  ["select", "mode"], ["select", "schedule_mode"], ["select", "control_type"], ["number", "run_hours"],
  ["switch", "price_limit"], ["number", "max_price"],
  ["switch", "outdoor_limit"], ["number", "max_outdoor_temp"],
  ["switch", "eco_expensive"], ["number", "eco_max_hours"],
  ["number", "eco_during_kwh"], ["number", "eco_rebound_kwh"], ["number", "eco_rebound_hours"],
  ["switch", "eco_learn"], ["switch", "eco_cold_limit"], ["number", "eco_min_outdoor"],
  ...DAYS.flatMap((d) => [["switch", d], ["select", `${d}_start`], ["select", `${d}_stop`]]),
];
// An EV charger's own settings (v0.16.0 / v0.17.0): [domain, entity key].
const EV_SETTINGS = [
  ["select", "mode"], ["select", "profile"], ["select", "plan_step"], ["select", "car"],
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
// A touch on a price chart shorter (ms) and stiller (px) than this is a tap
// that picks its column; any other goes back to now when lifted (v0.105.0).
const TAP_MS = 400;
const TAP_MOVE_PX = 10;
// v0.91.0: the least kWh to the house and to the grid for an hour to be
// named "Covers the house + sells".
const BOTH_MIN_KWH = 0.1;
// Longest a render is held while a dropdown (select) is open (ms, v0.19.1).
const SELECT_HOLD_MS = 30000;
// The − / + by a time (v0.120.0): held this long (ms) it steps an hour at a
// time, one step every TIME_REPEAT_MS until released. A time just set is
// shown this long while Home Assistant has not answered.
const TIME_HOLD_MS = 500;
const TIME_REPEAT_MS = 350;
const TIME_SET_MS = 3000;
// What was typed or picked as one of the 15-minute options ("14", "930",
// "14.05"), the nearest one of that day; "" when it is no time.
const quarterTime = (text) => {
  const m = /^(\d{1,2})(?:[:.\s]?(\d{2}))?(?::\d{2}.*)?$/.exec(String(text).trim());
  if (!m || Number(m[1]) > 23 || Number(m[2] || 0) > 59) return "";
  const q = Math.min(95, Math.round((Number(m[1]) * 60 + Number(m[2] || 0)) / 15));
  return `${String(Math.floor(q / 4)).padStart(2, "0")}:${String((q % 4) * 15).padStart(2, "0")}`;
};
// Where a run from `start` ends when it passes midnight: "midnight" or
// "next" (the next day), else "". A stop at or before the start is the next
// day's, as in heat_pump_schedule.manual_fraction.
const passesMidnight = (start, stop) => (stop > start ? "" : stop === "00:00" ? "midnight" : "next");
// History per day (v0.24.0): how far back the arrows go (the day log keeps
// 365 days) and when a fetched day is asked for again.
const DAYS_BACK = 364;
const DAY_REFRESH_MS = 10 * 60 * 1000;
const PLAN = "sensor.powerpilot_battery_plan";
const MODE = "select.powerpilot_battery_mode";
// The battery strategy (v0.43.0): Self-use First / Balanced Energy / Profit Max.
const STRATEGY = "select.powerpilot_battery_strategy";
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
// A setting a card asked the page to show (v0.112.0): the anchor of its
// group, read once by the page.
const GOTO_KEY = "powerpilot-goto";
// The groups on the Settings tab (v0.114.0, device-settings.js); the other
// anchors are on the device's tab.
const SETUP_ANCHORS = ["devices", "planner", "priority"];
// How long the page keeps looking for that group, and how long it glows.
const GOTO_WAIT_MS = 5000;
const GOTO_FLASH_MS = 2000;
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
// Live activities on the phones' lock screens (v0.101.0).
const LIVE_PREFIX = "switch.powerpilot_";
const LIVE_SWITCHES = ["live_charging", "live_charging_waiting", "live_battery", "live_heat_pump_eco", "live_only_home"];
// Quiet nights (v0.118.0): on / off, the main fuse's exception, the times.
const QUIET = "switch.powerpilot_quiet_nights";
const QUIET_FUSE = "switch.powerpilot_quiet_fuse_sound";
const QUIET_START = "select.powerpilot_quiet_start";
const QUIET_END = "select.powerpilot_quiet_end";
const NOTICES_REFRESH_MS = 30000;
const NOTIFY_EVENTS = ["charging", "target_reached", "target_risk", "plug_in", "hard_trip", "prices_missing", "battery_plan", "battery_mismatch", "battery_state", "heat_pump_eco", "heat_pump_power", "charger_no_response", "fuse_overload", "monthly_report", "health"];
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
// What the price charts show (v0.94.0): "buy" (the buy price with its
// parts) or "spot" (the price sensor's plain spot price).
const PRICE_BASIS = "select.powerpilot_price_chart_basis";
// What the house picture's heading shows (v0.127.0): the same two, its own
// choice.
const HOUSE_PRICE_BASIS = "select.powerpilot_house_price_basis";
// PowerPilot's own selects the page may set (besides each device's).
const SELECTS_OWN = [HOUSE_STYLE, HOUSE_PRICE_BASIS, RESOLUTION, PRICE_BASIS, STRATEGY, PROFILE, QUIET_START, QUIET_END];
// The price charts' ceiling (v0.88.0): every price chart is drawn from 0 to
// this price (the price sensor's unit), so a bar's height means the same
// every day. Only the page reads it.
const CEILING = "number.powerpilot_price_chart_ceiling";
const DEFAULT_CEILING = 3;
// A green line across every price chart at this price (v0.90.0; 0 = none),
// so the family sees at a glance whether the price is under it.
const GREEN_LINE = "number.powerpilot_price_chart_green_line";
// The ceiling and green line of the spot price charts (v0.94.0).
const SPOT_CEILING = "number.powerpilot_price_chart_spot_ceiling";
const DEFAULT_SPOT_CEILING = 1.5;
const SPOT_GREEN_LINE = "number.powerpilot_price_chart_spot_green_line";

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
// The hour's buy price as the charts have it (v0.121.0): the hour's own row
// (four decimals). The price sensor's state is rounded to three, and
// rounded once more to two it could be one öre off the chart. The state
// where the sensor has no row for the hour; null without a price.
function buyPriceAt(price, hourMs) {
  if (!price) return null;
  const rows = price.attributes && Array.isArray(price.attributes.hours) ? price.attributes.hours : [];
  const row = rows.find((h) => new Date(h.start).getTime() === hourMs);
  const v = row && row.price !== null && row.price !== undefined ? row.price : price.state;
  return v === null || v === undefined || v === "" || !Number.isFinite(Number(v)) ? null : Number(v);
}
// What a device's card can show under its header, per device type and in
// the order of the device's tab (v0.103.0: the dashboard device card;
// v0.104.0: also a device card on the user's own Overview; v0.107.0: a
// heat pump's Auto / Manual schedule choice, first; v0.108.0: a charger's
// Force charging box, after its plan as on its tab).
const DEVICE_SECTIONS = {
  heat_pump: ["schedule", "plan", "week"],
  ev_charger: ["plan", "force", "week"],
  battery: ["plan", "value"],
  solar: ["value"],
};
// The user's own Overview (v0.104.0): which cards, in which order, kept per
// Home Assistant user in the frontend's user data like the view, with a
// copy per user in the browser. No saved layout: the standard Overview.
const OVERVIEW_DATA_KEY = "powerpilot_overview";
const OVERVIEW_KEY = "powerpilot-overview-";
const OVERVIEW_STATE = { user: undefined, value: null, loading: null };
// The Overview's own cards, apart from one per charger and per device.
const OVERVIEW_CARDS = ["house", "energy", "outcome", "price", "devices", "month"];
// The standard Overview: the house, each charger's card, energy
// statistics, plan against outcome, the price and the devices.
function overviewDefault(devices) {
  return ["house", ...devices.filter((d) => d.type === "ev_charger").map((d) => `charger:${d.slug}`),
    "energy", "outcome", "price", "devices"].map((id) => ({ id }));
}
// Every card the Overview can hold for these devices: its own cards, one
// per EV charger (its card with Force charging) and one per device (the
// header of its tab, with what it can show under it).
function overviewCatalog(devices) {
  return [
    ...OVERVIEW_CARDS.map((id) => ({ id, kind: id })),
    ...devices.filter((d) => d.type === "ev_charger").map((d) => ({ id: `charger:${d.slug}`, kind: "charger", device: d })),
    ...devices.map((d) => ({ id: `device:${d.slug}`, kind: "device", device: d, sections: DEVICE_SECTIONS[d.type] || [] })),
  ];
}
// A saved layout made safe for these devices: only cards that exist, each
// once, a device card's parts only those its type has, in their tab's
// order. Not a list: the standard Overview. A card that is not in the
// layout (a new device, a card of a newer version) is offered under Add,
// never put in by itself.
function overviewLayout(saved, devices) {
  if (!Array.isArray(saved)) return overviewDefault(devices);
  const known = new Map(overviewCatalog(devices).map((c) => [c.id, c]));
  const seen = new Set();
  const out = [];
  for (const item of saved) {
    const id = item && typeof item.id === "string" ? item.id : null;
    if (!id || seen.has(id) || !known.has(id)) continue;
    seen.add(id);
    const sections = known.get(id).sections;
    if (sections) {
      const below = Array.isArray(item.below) ? item.below : [];
      out.push({ id, below: sections.filter((key) => below.includes(key)) });
    } else {
      out.push({ id });
    }
  }
  return out;
}
// One card moved one step up (-1) or down (+1), or to `to` (a drag).
function overviewMove(layout, from, to) {
  if (from < 0 || from >= layout.length || to < 0 || to >= layout.length || from === to) return layout;
  const out = layout.slice();
  const [item] = out.splice(from, 1);
  out.splice(to, 0, item);
  return out;
}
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


export {
  HOUSE, PRICE, DEVICE_KEY, MAX_DEVICE_TABS, DAYS, HP_SETTINGS,
  EV_SETTINGS, CAR_SETTINGS, GUEST_CAR, FUSE, LIVE_MS, LIVE_STALE_MS,
  HOLD_MS, DRAG_HOLD_MS, TAP_MS, TAP_MOVE_PX, BOTH_MIN_KWH, SELECT_HOLD_MS,
  TIME_HOLD_MS, TIME_REPEAT_MS, TIME_SET_MS, quarterTime, passesMidnight, DAYS_BACK, DAY_REFRESH_MS,
  PLAN, MODE, STRATEGY, PROFILE, PROFILE_STRATEGIES, LEARN_SETTINGS,
  TAB_KEY, GOTO_KEY, SETUP_ANCHORS, GOTO_WAIT_MS, GOTO_FLASH_MS, EXPLAIN_KEY, AUTO_MODE_KEY, COVERS_EV, DEBUG_LOG, WIPE_CATEGORIES,
  NOTIFY_PREFIX, NOTICES_REFRESH_MS, NOTIFY_EVENTS, LIVE_PREFIX, LIVE_SWITCHES,
  QUIET, QUIET_FUSE, QUIET_START, QUIET_END, SETTINGS, IDLE_W, GRID_IDLE_W,
  COLORS, DEVICE_COLORS, DEVICE_PALETTE, COLOR_TYPES, NP_TOP_PX, NP_LANE_PX,
  DEVICE_ICONS, HOUSE_NODE_TYPES, HOUSE_STYLE, HOUSE_PRICE_BASIS, RESOLUTION, SELECTS_OWN, CEILING,
  DEFAULT_CEILING, GREEN_LINE, PRICE_BASIS, SPOT_CEILING, DEFAULT_SPOT_CEILING,
  SPOT_GREEN_LINE, chartScale, VIEW_LOCK, SOLAR_LEARNING, MONTH,
  VIEW_DATA_KEY, VIEW_KEY, VIEW_EVENT, VIEWS, VIEW_STATE, DEVICE_SECTIONS, buyPriceAt,
  OVERVIEW_DATA_KEY, OVERVIEW_KEY, OVERVIEW_STATE, OVERVIEW_CARDS, overviewDefault,
  overviewCatalog, overviewLayout, overviewMove, HOUSE_LAYOUTS,
  HOUSE_STYLE_KEYS, ISO, isoPt, isoPath, LEVEL_LOW, levelColor,
  levelGauge, ISO_PYLON, NEON_HUB, CHARGER_TONES,
};
