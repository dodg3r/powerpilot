/*
 * PowerPilot dashboard cards (v0.53.0).
 *
 * Loaded on every page of Home Assistant's frontend by the integration
 * (frontend.add_extra_js_url), so the cards show up under "Add card" as
 * "PowerPilot …" without a dashboard resource added by hand.
 *
 * The cards are the PowerPilot page's own cards, drawn by the page's own
 * methods and styles (the panel module is imported with its own query, so
 * the page and the cards share one copy): they look exactly like the page.
 *
 * - powerpilot-heat-pump-card: a heat pump's schedule with its price chart
 * - powerpilot-charge-plan-card: an EV charger's charge plan with its chart
 *   (chart_only, v0.80.0: the chart alone, its readout and legend)
 * - powerpilot-energy-card: the energy statistics (where the energy went)
 * - powerpilot-price-card: the price chart only (v0.65.1), with the battery
 *   plan or prices alone, 60 / 15 min (the card's own choice: a tap does
 *   not change the page's), today and tomorrow
 * - powerpilot-house-card: the Overview's house picture with its flows
 *   (v0.78.0), live like the page; the house style the page's or its own;
 *   show_fuse (v0.96.0) adds the main fuse row under the picture
 * - powerpilot-device-card (v0.103.0): any device's header from its tab
 *   (the circle, name, status line and tiles); a tap opens the device's
 *   tab. `below` adds the device's own cards under it: its plan, its
 *   weekly planner, what it gave (`DEVICE_SECTIONS`, the panel's
 *   `_deviceSection`). `whole` (v0.121.0) shows the device's whole tab
 *   instead, drawn by the page's own `_deviceWhole`.
 *
 * v0.66.0: each card follows the user's Simple / Advanced view (the page's
 * Settings), or is set to one in its editor (view: simple / advanced).
 * Simple: no explanations, no details, no 15 min, no past days.
 *
 * Display only: the cards never call a service themselves. Settings and
 * controls stay on the PowerPilot page (the page's layout rule); the one
 * exception is the device card, whose controls (its schedule, Force
 * charging, weekly planner or, with `whole`, all of the tab's) set only
 * PowerPilot's own settings through the page's own controls, as on the
 * device's tab. Each card has a visual editor (which device, today or
 * today and tomorrow, title).
 */
const PANEL_URL = (() => {
  const base = new URL("./powerpilot-panel.js", import.meta.url);
  const own = new URL(import.meta.url).searchParams;
  // The same query the sidebar page is loaded with (?v=…&h=…), in order.
  ["v", "h"].forEach((key) => { if (own.get(key)) base.searchParams.set(key, own.get(key)); });
  return base.href;
})();

const { PowerPilotPanel, STYLE, DEVICE_SECTIONS, GOTO_KEY } = await import(PANEL_URL);

const HOUSE = "sensor.powerpilot_house";
const FUSE = "sensor.powerpilot_main_fuse";
const PRICE = "sensor.powerpilot_price";
const PLAN = "sensor.powerpilot_battery_plan";
const RESOLUTION = "select.powerpilot_price_resolution";
// The price charts' ceiling (v0.88.0): a change redraws the chart cards.
const CEILING = "number.powerpilot_price_chart_ceiling";
// The price charts' green line (v0.90.0): a change redraws the chart cards.
const GREEN_LINE = "number.powerpilot_price_chart_green_line";
// Buy or spot price in the price charts (v0.94.0), with the spot charts' own
// ceiling and green line: a change redraws the chart cards.
const PRICE_BASIS = "select.powerpilot_price_chart_basis";
const SPOT_CEILING = "number.powerpilot_price_chart_spot_ceiling";
const SPOT_GREEN_LINE = "number.powerpilot_price_chart_spot_green_line";
const CHART_IDS = [CEILING, GREEN_LINE, PRICE_BASIS, SPOT_CEILING, SPOT_GREEN_LINE];
const HOUSE_STYLES = ["neon", "iso"];

const CARD_TEXT = {
  en: {
    heatPump: { name: "PowerPilot heat pump schedule", description: "A heat pump's schedule and Eco hours over the electricity price, as on the PowerPilot page." },
    chargePlan: { name: "PowerPilot charge plan", description: "An EV charger's charge plan over the electricity price, as on the PowerPilot page." },
    energy: { name: "PowerPilot energy statistics", description: "Where the day's energy came from and went (solar, battery, grid), as on the PowerPilot page." },
    price: { name: "PowerPilot price chart", description: "The electricity price per hour or quarter hour, today and tomorrow, as on the PowerPilot page." },
    house: { name: "PowerPilot house", description: "The house with its energy flows live (solar, battery, grid, heat pump, EV charger), as on the PowerPilot page's Overview." },
    device: { name: "PowerPilot device", description: "A device's picture from its tab on the PowerPilot page (level or power, status and figures), optionally with its plan or weekly planner under it, or the whole device as on its tab." },
    fuse: { name: "PowerPilot load balancing", description: "The main fuse like a device's picture: the most loaded phase against the fuse, each phase's current and the load per phase (house and EV chargers)." },
    noFuse: "No main fuse set in PowerPilot (Configure → Main fuse).",
    whole: "Show the whole device",
    wholeHelp: "Everything on the device's tab, in the same order and with the same controls (Advanced view; Simple shows no settings).",
    below: "Show under the picture",
    belowNone: "This device has nothing more to show here.",
    sections: { schedule: "Schedule Auto / Manual (can be changed here, Advanced view)", plan: "Its plan with the price chart", force: "Controls (Stop charging, Force charging with current and target)", week: "Weekly planner (can be changed here, Advanced view)", value: "What it gave" },
    houseStyle: "House picture",
    houseStylePage: "As on the PowerPilot page",
    houseStyles: { neon: "Neon glass", iso: "3D house" },
    showFuse: "Show the main fuse under the picture",
    showPlan: "Show the battery plan in the chart",
    chartOnly: "Chart only (no details under it)",
    resolution: "Prices shown at first",
    resolutionPage: "As on the PowerPilot page",
    resolutionHour: "60 min",
    resolutionQuarter: "15 min",
    basis: "Price shown",
    basisPage: "As on the PowerPilot page",
    basisBuy: "Buy price",
    basisSpot: "Spot price (without VAT)",
    twoDays: "Today and tomorrow in one chart (like the charge plan)",
    cheapestHours: "Cheapest hours marked (over all hours shown)",
    noPowerPilot: "PowerPilot is not set up, or its house sensor is missing.",
    noDevice: { heat_pump: "No heat pump in PowerPilot.", ev_charger: "No EV charger in PowerPilot.", any: "No devices in PowerPilot." },
    pickDevice: "The device of this card is gone. Pick one in the card's settings.",
    device: "Device",
    range: "Hours shown",
    rangeAll: "Today and tomorrow",
    rangeToday: "Today only",
    title: "Title (optional)",
    titleHelp: "Empty: the device's name and the card's title.",
    dayNav: "Day arrows (browse back day by day)",
    appearance: "Appearance",
    appearanceTheme: "Home Assistant theme",
    appearancePowerPilot: "PowerPilot design",
    view: "View",
    viewUser: "Follow the user (Simple / Advanced on the PowerPilot page)",
    viewSimple: "Simple",
    viewAdvanced: "Advanced",
    displayOnly: "Display only. Settings and controls are on the PowerPilot page.",
  },
  sv: {
    heatPump: { name: "PowerPilot värmepumpens schema", description: "Värmepumpens schema och Eco-timmar över elpriset, som på PowerPilot-sidan." },
    chargePlan: { name: "PowerPilot laddplan", description: "Elbilsladdarens laddplan över elpriset, som på PowerPilot-sidan." },
    energy: { name: "PowerPilot energistatistik", description: "Var dagens energi kom ifrån och tog vägen (sol, batteri, nät), som på PowerPilot-sidan." },
    price: { name: "PowerPilot prisgraf", description: "Elpriset per timme eller kvart, i dag och i morgon, som på PowerPilot-sidan." },
    house: { name: "PowerPilot huset", description: "Huset med energiflödena live (sol, batteri, nät, värmepump, elbilsladdare), som på PowerPilot-sidans Översikt." },
    device: { name: "PowerPilot enhet", description: "En enhets bild från dess flik på PowerPilot-sidan (nivå eller effekt, status och siffror), om du vill med dess plan eller veckoplan under, eller hela enheten som på fliken." },
    fuse: { name: "PowerPilot lastbalansering", description: "Huvudsäkringen som en enhets bild: den mest belastade fasen mot säkringen, varje fas ström och belastningen per fas (hus och elbilsladdare)." },
    noFuse: "Ingen huvudsäkring inställd i PowerPilot (Konfigurera → Huvudsäkring).",
    whole: "Visa hela enheten",
    wholeHelp: "Allt på enhetens flik, i samma ordning och med samma reglage (Avancerad visning; Enkel visar inga inställningar).",
    below: "Visa under bilden",
    belowNone: "Den här enheten har inget mer att visa här.",
    sections: { schedule: "Schema Auto / Manuellt (kan ändras här, Avancerad visning)", plan: "Planen med prisgrafen", force: "Styrning (Stoppa laddning, Tvinga laddning med ström och mål)", week: "Veckoplanen (kan ändras här, Avancerad visning)", value: "Vad den gav" },
    houseStyle: "Husbild",
    houseStylePage: "Som på PowerPilot-sidan",
    houseStyles: { neon: "Neonglas", iso: "3D-hus" },
    showFuse: "Visa huvudsäkringen under bilden",
    showPlan: "Visa batteriets plan i grafen",
    chartOnly: "Bara grafen (inga detaljer under)",
    resolution: "Priser som visas först",
    resolutionPage: "Som på PowerPilot-sidan",
    resolutionHour: "60 min",
    resolutionQuarter: "15 min",
    basis: "Pris som visas",
    basisPage: "Som på PowerPilot-sidan",
    basisBuy: "Köppris",
    basisSpot: "Spotpris (utan moms)",
    twoDays: "I dag och i morgon i en graf (som laddplanen)",
    cheapestHours: "Billigaste timmar som markeras (över alla timmar som visas)",
    noPowerPilot: "PowerPilot är inte installerat, eller så saknas dess hussensor.",
    noDevice: { heat_pump: "Ingen värmepump i PowerPilot.", ev_charger: "Ingen elbilsladdare i PowerPilot.", any: "Inga enheter i PowerPilot." },
    pickDevice: "Kortets enhet finns inte längre. Välj en i kortets inställningar.",
    device: "Enhet",
    range: "Timmar som visas",
    rangeAll: "I dag och i morgon",
    rangeToday: "Bara i dag",
    title: "Rubrik (valfri)",
    titleHelp: "Tom: enhetens namn och kortets rubrik.",
    dayNav: "Dagpilar (bläddra bakåt dag för dag)",
    appearance: "Utseende",
    appearanceTheme: "Home Assistants tema",
    appearancePowerPilot: "PowerPilot-design",
    view: "Visning",
    viewUser: "Följ användaren (Enkel / Avancerad på PowerPilot-sidan)",
    viewSimple: "Enkel",
    viewAdvanced: "Avancerad",
    displayOnly: "Bara visning. Inställningar och reglage finns på PowerPilot-sidan.",
  },
};

function cardText(hass) {
  const lang = (hass && hass.language)
    || (document.querySelector("home-assistant") && document.querySelector("home-assistant").hass
      && document.querySelector("home-assistant").hass.language)
    || navigator.language || "en";
  return String(lang).startsWith("sv") ? CARD_TEXT.sv : CARD_TEXT.en;
}

function devicesOf(hass, type) {
  const house = hass && hass.states[HOUSE];
  const list = house && Array.isArray(house.attributes.devices) ? house.attributes.devices : [];
  return list.filter((d) => d && typeof d.slug === "string" && (!type || d.type === type));
}

// The card sits on a dashboard: no full-height page, one rounded block with
// the page's background behind the page's glass card.
const CARD_STYLE = `
  :host { display: block; min-height: 0; overflow: visible; }
  .shell.embed { min-height: 0; border-radius: var(--ha-card-border-radius, 28px); overflow: hidden; overflow: clip;
    isolation: isolate; }
  .shell.embed > .card { border: none; box-shadow: none; border-radius: inherit; }
  .shell.embed > .card > .muted:only-child { margin: 0; }
  .card-dev { color: var(--evsc-fg-mid); font-weight: 600; }
  /* v0.65.2: the card follows the Home Assistant theme (the default; the
     setting appearance: powerpilot keeps the page's design). The theme's
     colours are taken on the host, before the shell sets its own. Card,
     text, lines, corners, shadow, border, font and the accent follow the
     theme; the data colours (charge, solar, sell, devices) stay. */
  :host {
    --ppx-fg: var(--primary-text-color, #1c1c1e);
    --ppx-fg2: var(--secondary-text-color, #6b6b70);
    --ppx-bg: var(--ha-card-background, var(--card-background-color, #fff));
    --ppx-bg2: var(--secondary-background-color, rgba(127, 127, 127, 0.08));
    --ppx-line: var(--divider-color, rgba(127, 127, 127, 0.2));
    --ppx-accent: var(--primary-color, #03a9f4);
    --ppx-radius: var(--ha-card-border-radius, 12px);
    --ppx-shadow: var(--ha-card-box-shadow, none);
    --ppx-border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, rgba(127, 127, 127, 0.2)));
    --ppx-font: var(--ha-font-family-body, var(--paper-font-body1_-_font-family, var(--mdc-typography-font-family, Roboto, Noto, sans-serif)));
  }
  .shell.embed.ha {
    --evsc-fg: var(--ppx-fg); --evsc-fg-mid: var(--ppx-fg2);
    --evsc-fg-low: color-mix(in srgb, var(--ppx-fg2) 75%, transparent);
    --evsc-solid: var(--ppx-bg); --evsc-surface: var(--ppx-bg2); --evsc-surface-strong: var(--ppx-bg2);
    --evsc-stroke: var(--ppx-line); --evsc-stroke-strong: var(--ppx-line);
    --evsc-font: var(--ppx-font);
    background: var(--ppx-bg); color: var(--ppx-fg); font-family: var(--ppx-font); letter-spacing: normal;
    border-radius: var(--ppx-radius); box-shadow: var(--ppx-shadow); border: var(--ppx-border);
  }
  .shell.embed.ha > .card { background: transparent; backdrop-filter: none; -webkit-backdrop-filter: none; }
  .shell.embed.ha .segmented button.on, .shell.embed.ha .card.xp-open .xp-btn {
    background: var(--ppx-accent); border-color: var(--ppx-accent); color: var(--text-primary-color, #fff);
    box-shadow: none; }
  .shell.embed.ha .link, .shell.embed.ha .link-btn { color: var(--ppx-accent); }
  /* The device card (v0.103.0): the header and the cards under it as one
     block; a narrow card (half a column, a phone) puts the circle on top
     and the tiles in one row, by the card's own width. */
  .shell.embed.device-card { container-type: inline-size; }
  .shell.embed.device-card > .hero { border: none; box-shadow: none; border-radius: 0; margin: 0; cursor: pointer; }
  .shell.embed.device-card.ha > .hero { background: transparent; }
  .shell.embed.fuse-shell > .hero { cursor: default; }
  .fuse-card .fuse-row { margin: 0; padding: 0; border: none; }
  .shell.embed.device-card > .card { margin: 0; border: none; border-top: 1px solid var(--evsc-stroke);
    border-radius: 0; box-shadow: none; }
  /* The whole device (v0.121.0): the link to its settings last, and a
     group that glows inside the card, which cuts what is outside it. */
  .shell.embed.device-card > .setup-link { padding: 12px 16px; border-top: 1px solid var(--evsc-stroke); }
  .shell.embed.device-card .goto-flash { animation-name: goto-flash-in; }
  @keyframes goto-flash-in {
    0%, 50% { box-shadow: inset 0 0 0 3px var(--evsc-sys-blue); }
    100% { box-shadow: inset 0 0 0 3px transparent; }
  }
  @container (max-width: 560px) {
    .device-card .hero-body { grid-template-columns: minmax(0, 1fr); justify-items: center; text-align: center;
      gap: 14px; padding: 20px; }
    .device-card .hero-main { width: 100%; }
    .device-card .hero-main h1 { justify-content: center; }
    .device-card .hero-ring { width: 150px; height: 150px; }
    .device-card .hero-ring-legend { margin-top: 6px; }
    .device-card .hero-main .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(0, 1fr)); gap: 8px; }
    .device-card .hero-main .tiles .tile { padding: 10px 6px; min-width: 0; }
    .device-card .hero-main .tiles .tile span { font-size: 9px; letter-spacing: 0.06em; }
    .device-card .hero-main .tiles .tile b { font-size: 15px; }
  }
  /* v0.107.0: the weekly planner as one card per day, as on a phone, while
     the card is too narrow for seven columns (a section of a dashboard). */
  @container (max-width: 520px) {
    .device-card .ctl-steps { grid-template-columns: 1fr; }
    .device-card .card .stats.hstats { gap: 6px; }
    .device-card .card .stats.hstats > div { padding-left: 6px; padding-right: 6px; }
    .device-card .card .stats.hstats span { letter-spacing: 0.04em; font-size: 0.6rem; }
    .device-card .card .stats.hstats b { font-size: 0.95rem; white-space: nowrap; }
  }
  @container (max-width: 768px) {
    .device-card .wp-grid { display: none; }
    .device-card .wp-mobile { display: flex; flex-direction: column; gap: 10px; }
    .device-card .wp-day-card .wp-soc-row { justify-content: flex-end; gap: 6px; }
    .device-card .card .wp-day-card .wp-mini { width: 30px; height: 30px; font-size: 17px; border-radius: 9px; font-weight: 500;
      background: color-mix(in srgb, var(--evsc-fg) 6%, transparent); }
    .device-card .wp-day-card .wp-soc { font-size: 16px; min-width: 42px; text-align: center; }
    .device-card .card .wp-day-card input.wp-type { width: 52px; }
  }
`;

class PowerPilotCardBase extends PowerPilotPanel {
  constructor() {
    super();
    // Explanations behind the (i) are remembered per card title, apart from
    // the page's tabs.
    this._tab = "card";
    this._config = {};
    this._range = "all";
  }

  // The device type the card shows, or null.
  static get deviceType() { return null; }

  // A card for one device of any type (the device card).
  static get anyDevice() { return false; }

  // Extra classes on the card's shell.
  _shellClass() { return ""; }

  // Simple / Advanced (v0.66.0): the card's own, else the user's.
  _simple() {
    if (this._config && this._config.view === "simple") return true;
    if (this._config && this._config.view === "advanced") return false;
    return super._simple();
  }

  // Buy or spot price (v0.94.0): the card's own, else the page's.
  _priceBasis() {
    if (this._config && (this._config.price_basis === "buy" || this._config.price_basis === "spot")) return this._config.price_basis;
    return super._priceBasis();
  }

  // The cards show no live powers (v0.57.0): no live subscription.
  _wantsLive() { return false; }

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Invalid configuration");
    this._config = { ...config };
    this._range = config.range === "today" ? "today" : "all";
    this._key = "";
    if (this._hass) this._render();
  }

  getCardSize() { return 7; }

  // Sections dashboards: full width by default, at least half.
  getGridOptions() { return { columns: 12, min_columns: 6 }; }

  static getConfigElement() {
    return document.createElement(`${this.cardType}-editor`);
  }

  static getStubConfig(hass) {
    const type = this.deviceType;
    if (!type && !this.anyDevice) return {};
    const first = devicesOf(hass, type)[0];
    return { device: first ? first.slug : "", range: "all" };
  }

  _cardDevice(devices) {
    const type = this.constructor.deviceType;
    const ofType = devices.filter((d) => !type || d.type === type);
    if (this._config.device) return ofType.find((d) => d.slug === this._config.device) || null;
    return ofType[0] || null;
  }

  // The card's own content; "" when there is nothing to show.
  _cardBody() { return ""; }

  // The live values the card shows (v0.56.0): a card draws again only
  // when they change (at most every few seconds) or a setting changes, not
  // on every reading of the whole house.
  _cardLiveIds() { return [HOUSE, PRICE]; }

  _liveIds(hass, devices) {
    const type = this.constructor.deviceType || this.constructor.anyDevice;
    const device = type ? this._cardDevice(devices) : null;
    if (type && !device) return [HOUSE];
    return this._cardLiveIds(device);
  }

  _message(text) {
    return `<div class="card"><p class="muted">${this._esc(text)}</p></div>`;
  }

  _render() {
    if (!this._hass) return;
    const t = this._t();
    const c = cardText(this._hass);
    const devices = this._devices();
    let body = "";
    let device = null;
    if (!this._hass.states[HOUSE]) {
      body = this._message(c.noPowerPilot);
    } else {
      const type = this.constructor.deviceType;
      if (type || this.constructor.anyDevice) {
        device = this._cardDevice(devices);
        if (!device) {
          body = this._message(this._config.device && devices.some((d) => !type || d.type === type)
            ? c.pickDevice : c.noDevice[type || "any"]);
        }
      }
      if (!body) {
        try {
          body = this._cardBody(t, device) || "";
        } catch (err) {
          // eslint-disable-next-line no-console
          console.error("PowerPilot card", err);
          body = "";
        }
        if (!body) body = this._message(c.noPowerPilot);
      }
    }
    this._drawnAt = Date.now();
    this._swap(`
      <style>${STYLE}${CARD_STYLE}</style>
      <div class="shell embed${this._shellClass()}${this._dark() ? " dark" : ""}${this._config.appearance === "powerpilot" ? "" : " ha"}">${body}</div>`, () => {
      this._title(device);
      this._mountExplain(t);
      this._wire(devices);
    });
  }

  // A device on a card (the house card's picture, the device card's
  // header) opens its tab on the PowerPilot page.
  _openDevice(slug, devices) {
    this._openPage(slug, devices.length > 3 ? "devices" : `device:${slug}`);
  }

  _openPage(slug, tab) {
    this._device = slug;
    this._tab = tab;
    this._remember();
    this._tab = "card";
    window.history.pushState(null, "", "/powerpilot");
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  // A header card's title (v0.103.0): the one set in its settings takes
  // the name's place.
  _heroTitle() {
    const head = this.shadowRoot.querySelector(".hero-main h1");
    const title = typeof this._config.title === "string" ? this._config.title.trim() : "";
    if (!head || !title) return;
    const icon = head.querySelector("ha-icon");
    head.textContent = title;
    if (icon) head.prepend(icon);
  }

  // v0.112.0: a value that is a setting opens the PowerPilot page at the
  // device's tab (v0.114.0: the Settings tab for what is set once), which
  // shows the setting's group.
  _goSetting(slug, anchor, devices) {
    try {
      window.localStorage.setItem(GOTO_KEY, anchor);
    } catch (err) {
      // No storage: the tab opens at its top.
    }
    if (this._isSetupAnchor(anchor)) this._openPage(slug, "settings");
    else this._openDevice(slug, devices);
  }

  // The card's title: the one set in its settings, else the device's name
  // before the page's title (several heat pumps on one dashboard).
  _title(device) {
    const head = this.shadowRoot.querySelector(".shell > .card h2");
    if (!head) return;
    const title = typeof this._config.title === "string" ? this._config.title.trim() : "";
    if (title) {
      const extra = head.querySelector(".shadow");
      head.textContent = `${title} `;
      if (extra) head.appendChild(extra);
    } else if (device && device.name) {
      const span = document.createElement("span");
      span.className = "card-dev";
      span.textContent = `${device.name} · `;
      head.prepend(span);
    }
  }
}

class PowerPilotHeatPumpCard extends PowerPilotCardBase {
  static get cardType() { return "powerpilot-heat-pump-card"; }
  static get deviceType() { return "heat_pump"; }
  _cardBody(t, device) { return this._scheduleCard(t, device); }
  _cardLiveIds(d) { return [this._scheduleId(d), this._statusId(d), PRICE, ...CHART_IDS]; }
}

class PowerPilotChargePlanCard extends PowerPilotCardBase {
  static get cardType() { return "powerpilot-charge-plan-card"; }
  static get deviceType() { return "ev_charger"; }
  // chart_only (v0.80.0): the chart alone, like the price card.
  _cardBody(t, device) { return this._evPlanCard(t, device, this._config.chart_only === true); }
  _cardLiveIds(d) { return [this._chargePlanId(d), this._hpId(d, "sensor", "charged_today"), PRICE, ...CHART_IDS]; }
}

class PowerPilotEnergyCard extends PowerPilotCardBase {
  static get cardType() { return "powerpilot-energy-card"; }
  static getStubConfig() { return { day_nav: true }; }
  getCardSize() { return 6; }
  _cardBody(t) { return this._flowCard(t, this._config.day_nav !== false && !this._simple()); }
  _cardLiveIds() { return [HOUSE]; }
}

class PowerPilotPriceCard extends PowerPilotCardBase {
  static get cardType() { return "powerpilot-price-card"; }
  static getStubConfig() { return { show_plan: true }; }
  getCardSize() { return 5; }

  setConfig(config) {
    super.setConfig(config);
    this._res = null;
    this._basis = null;
  }

  // Buy / Spot (v0.94.1): the card's own, a tap here does not change the
  // page's; it starts from the card's option, else the page's.
  _priceBasis() {
    return this._basis || super._priceBasis();
  }

  _basisToggle(t) {
    // v0.97.1: not in the Simple view (the card's option decides there).
    if (this._simple()) return "";
    return this._basisButtons(t, (k) => `data-card-basis="${k}"`);
  }

  // 60 / 15 min: the card's own (a tap here does not change the page's).
  _resolution() {
    if (this._res) return this._res;
    if (this._config.resolution === "hour" || this._config.resolution === "quarter") return this._config.resolution;
    return super._resolution();
  }

  _resolutionToggle(t, price) {
    return this._resolutionButtons(t, price, (k) => `data-card-res="${k}"`);
  }

  _cardBody(t) {
    // Two days in one chart (v0.94.2) with the n cheapest hours.
    if (this._config.two_days === true) {
      const n = Math.round(Number(this._config.cheapest_hours));
      return this._twoDayCard(t, this._hass.states[PRICE], Number.isFinite(n) && n >= 1 && n <= 48 ? n : 5);
    }
    if (this._day && !this._simple()) return this._priceDayCard(t);
    const plan = this._config.show_plan === false ? null : this._hass.states[PLAN];
    return this._priceCard(t, this._hass.states[PRICE], plan);
  }

  _cardLiveIds() { return [PRICE, PLAN, RESOLUTION, ...CHART_IDS]; }

  _render() {
    super._render();
    if (!this.shadowRoot) return;
    this.shadowRoot.querySelectorAll("[data-card-res]").forEach((node) => {
      node.addEventListener("click", () => {
        this._res = node.dataset.cardRes;
        this._sel = null;
        this._render();
      });
    });
    this.shadowRoot.querySelectorAll("[data-card-basis]").forEach((node) => {
      node.addEventListener("click", () => {
        this._basis = node.dataset.cardBasis;
        this._render();
      });
    });
  }
}

// The Overview's house picture (v0.78.0). Live like the page: it follows
// `powerpilot/live`, and only the changed parts are swapped, so the flow
// dots keep running. A tap on a device opens it on the PowerPilot page.
class PowerPilotHouseCard extends PowerPilotCardBase {
  static get cardType() { return "powerpilot-house-card"; }
  static getStubConfig() { return {}; }
  getCardSize() { return 6; }

  _wantsLive() { return true; }

  _houseStyle() {
    const own = this._config && this._config.style;
    return HOUSE_STYLES.includes(own) ? own : super._houseStyle();
  }

  // The heading's price (v0.127.0): the card's own, else the page's choice
  // for the house picture (not the price charts').
  _housePriceBasis() {
    const own = this._config && this._config.price_basis;
    return own === "buy" || own === "spot" ? own : super._housePriceBasis();
  }

  // The house, the price and each device's sensors that the picture reads
  // (a heat pump's Eco, a charger's session, the solar forecast, the
  // battery's level).
  _liveIds(hass, devices) {
    return [HOUSE, PRICE, ...(this._showFuse() ? [FUSE] : []), ...devices.flatMap((d) => [
      this._statusId(d), ...(d.type === "ev_charger" ? [this._chargePlanId(d), this._hpId(d, "sensor", "charged_today")] : []),
    ])];
  }

  _cardBody(t) { return this._houseCard(t, this._hass.states[HOUSE], this._devices()); }

  // The main fuse row under the picture (v0.93.0) only when the card asks
  // for it (show_fuse, v0.96.0; off by default), then also in Simple.
  _showFuse() { return !!(this._config && this._config.show_fuse === true); }

  _fuseRow(t) { return this._showFuse() ? super._fuseRow(t, true) : ""; }

}

// A device's header from its tab (v0.103.0), for every device type: the
// circle, the name, the status line and the tiles, as on the page (the
// device tabs share one header by rule). `below` adds the device's own
// cards under it in the tab's order: its plan, its weekly planner (a heat
// pump's only with a manual schedule; Advanced only: it sets PowerPilot's
// own settings) and what it gave. `whole` (v0.121.0) shows everything on the
// device's tab instead. A tap on the header opens the tab.
class PowerPilotDeviceCard extends PowerPilotCardBase {
  static get cardType() { return "powerpilot-device-card"; }
  static get anyDevice() { return true; }
  getCardSize() { return this._whole() ? 20 : 4; }

  _whole() { return this._config.whole === true; }

  // The charge plan card keeps the car, level and target only without a
  // header (ev.js).
  get _withHero() { return true; }

  _shellClass() { return " device-card"; }

  _cardLiveIds(d) {
    const ids = this._whole() ? this._deviceTabIds(d, this._devices()) : [HOUSE, PRICE, PLAN, ...this._deviceLiveIds(d)];
    return [...ids, ...CHART_IDS];
  }

  // With the whole device a value goes to its setting in the card itself,
  // as on the tab; what is set once is on the PowerPilot page.
  _goSetting(slug, anchor, devices) {
    if (this._whole() && !this._isSetupAnchor(anchor) && this.shadowRoot.querySelector(`[data-anchor="${anchor}"]`)) {
      this._goto = { anchor, until: Date.now() + 1000 };
      this._showGoto();
      return;
    }
    super._goSetting(slug, anchor, devices);
  }

  _sections(device) {
    const asked = Array.isArray(this._config.below) ? this._config.below : [];
    return (DEVICE_SECTIONS[device.type] || []).filter((key) => asked.includes(key));
  }

  _cardBody(t, device) {
    const body = this._whole() ? this._deviceWhole(t, device)
      : this._deviceCard(t, device) + this._sections(device).map((key) => this._deviceSection(t, device, key)).join("");
    return body.replace('<div class="hero', `<div data-open-device="${this._esc(device.slug)}" class="hero`);
  }

  _title() { this._heroTitle(); }
}

// The load balancing card (v0.111.0): the main fuse drawn like a device's
// header (`_loadBalanceCard`), so it stacks with the device cards; the phase bars
// under it. Read only, also in Simple.
class PowerPilotFuseCard extends PowerPilotCardBase {
  static get cardType() { return "powerpilot-fuse-card"; }
  getCardSize() { return 4; }
  _shellClass() { return " device-card fuse-shell"; }
  _cardLiveIds() { return [HOUSE, FUSE]; }
  _cardBody(t) { return this._loadBalanceCard(t) || this._message(cardText(this._hass).noFuse); }
  _title() { this._heroTitle(); }
}

/* ---------- the visual editor ---------- */

const EDITOR_STYLE = `
  :host { display: block; }
  .form { display: grid; gap: 14px; padding: 4px 0; font-family: var(--paper-font-body1_-_font-family, inherit); }
  label { display: grid; gap: 6px; font-size: 14px; color: var(--primary-text-color); }
  label.check { display: flex; align-items: center; gap: 10px; }
  select, input[type="text"], input[type="number"] { font: inherit; font-size: 15px; padding: 10px 12px; border-radius: 8px;
    border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.2)); color: var(--primary-text-color);
    background: var(--card-background-color, #fff); }
  input[type="checkbox"] { width: 18px; height: 18px; }
  small { color: var(--secondary-text-color); font-size: 12px; }
  .group { display: grid; gap: 8px; font-size: 14px; color: var(--primary-text-color); }
`;

class PowerPilotCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
  }

  // The card class this editor belongs to (set by the subclasses).
  get card() { return null; }

  setConfig(config) {
    this._config = { ...(config || {}) };
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    // Only the device list needs hass; draw again when it first arrives or
    // the devices change, never while the user is typing.
    const key = devicesOf(hass, this.card.deviceType).map((d) => `${d.slug}:${d.name}`).join("|");
    if (first || key !== this._devKey) {
      this._devKey = key;
      if (!this.shadowRoot.activeElement) this._render();
    }
  }

  _changed(patch) {
    const config = { ...this._config, ...patch };
    Object.keys(config).forEach((k) => { if (config[k] === "" || config[k] === undefined) delete config[k]; });
    this._config = config;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
  }

  _esc(text) {
    return String(text).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
  }

  _render() {
    const c = cardText(this._hass);
    const type = this.card.deviceType;
    const cfg = this._config;
    const devices = devicesOf(this._hass, type);
    const fields = [];
    if (type || this.card.anyDevice) {
      const current = cfg.device || (devices[0] && devices[0].slug) || "";
      const options = devices.map((d) => `<option value="${this._esc(d.slug)}"${d.slug === current ? " selected" : ""}>${this._esc(d.name || d.slug)}</option>`);
      if (cfg.device && !devices.some((d) => d.slug === cfg.device)) {
        options.unshift(`<option value="${this._esc(cfg.device)}" selected>${this._esc(cfg.device)}</option>`);
      }
      fields.push(`<label>${c.device}<select data-key="device">${options.join("")}</select></label>`);
      fields.push(`<label>${c.range}<select data-key="range">
        <option value="all"${cfg.range !== "today" ? " selected" : ""}>${c.rangeAll}</option>
        <option value="today"${cfg.range === "today" ? " selected" : ""}>${c.rangeToday}</option>
      </select></label>`);
      if (this.card.cardType === "powerpilot-charge-plan-card") {
        fields.push(`<label class="check"><input type="checkbox" data-key="chart_only"${cfg.chart_only === true ? " checked" : ""}>${c.chartOnly}</label>`);
      }
      if (this.card.anyDevice) {
        // v0.121.0: the device's whole tab; else what it can show under
        // its header (v0.103.0).
        fields.push(`<label class="check"><input type="checkbox" data-key="whole"${cfg.whole === true ? " checked" : ""}>${c.whole}</label><small>${c.wholeHelp}</small>`);
      }
      if (this.card.anyDevice && cfg.whole !== true) {
        const chosen = devices.find((d) => d.slug === current);
        const keys = chosen ? DEVICE_SECTIONS[chosen.type] || [] : [];
        const below = Array.isArray(cfg.below) ? cfg.below : [];
        fields.push(`<div class="group"><span>${c.below}</span>${keys.length
          ? keys.map((k) => `<label class="check"><input type="checkbox" data-below="${k}"${below.includes(k) ? " checked" : ""}>${c.sections[k]}</label>`).join("")
          : `<small>${c.belowNone}</small>`}</div>`);
      }
    } else if (this.card.cardType === "powerpilot-price-card") {
      // v0.94.2: today and tomorrow in one chart, the n cheapest in purple.
      fields.push(`<label class="check"><input type="checkbox" data-key="two_days"${cfg.two_days === true ? " checked" : ""}>${c.twoDays}</label>`);
      if (cfg.two_days === true) {
        fields.push(`<label>${c.cheapestHours}<input type="number" min="1" max="48" step="1" data-key="cheapest_hours" value="${this._esc(cfg.cheapest_hours ?? 5)}"></label>`);
      }
      fields.push(`<label class="check"><input type="checkbox" data-key="show_plan"${cfg.show_plan !== false ? " checked" : ""}>${c.showPlan}</label>`);
      const res = cfg.resolution || "";
      fields.push(`<label>${c.resolution}<select data-key="resolution">
        <option value=""${!res ? " selected" : ""}>${c.resolutionPage}</option>
        <option value="hour"${res === "hour" ? " selected" : ""}>${c.resolutionHour}</option>
        <option value="quarter"${res === "quarter" ? " selected" : ""}>${c.resolutionQuarter}</option>
      </select></label>`);
    } else if (this.card.cardType === "powerpilot-house-card") {
      const style = HOUSE_STYLES.includes(cfg.style) ? cfg.style : "";
      fields.push(`<label>${c.houseStyle}<select data-key="style">
        <option value=""${!style ? " selected" : ""}>${c.houseStylePage}</option>
        ${HOUSE_STYLES.map((k) => `<option value="${k}"${style === k ? " selected" : ""}>${c.houseStyles[k]}</option>`).join("")}
      </select></label>`);
      fields.push(`<label class="check"><input type="checkbox" data-key="show_fuse"${cfg.show_fuse === true ? " checked" : ""}>${c.showFuse}</label>`);
    } else if (this.card.cardType === "powerpilot-energy-card") {
      fields.push(`<label class="check"><input type="checkbox" data-key="day_nav"${cfg.day_nav !== false ? " checked" : ""}>${c.dayNav}</label>`);
    }
    if (type || this.card.anyDevice || ["powerpilot-price-card", "powerpilot-house-card"].includes(this.card.cardType)) {
      const basis = cfg.price_basis === "buy" || cfg.price_basis === "spot" ? cfg.price_basis : "";
      fields.push(`<label>${c.basis}<select data-key="price_basis">
        <option value=""${!basis ? " selected" : ""}>${c.basisPage}</option>
        <option value="buy"${basis === "buy" ? " selected" : ""}>${c.basisBuy}</option>
        <option value="spot"${basis === "spot" ? " selected" : ""}>${c.basisSpot}</option>
      </select></label>`);
    }
    const view = cfg.view === "simple" || cfg.view === "advanced" ? cfg.view : "";
    fields.push(`<label>${c.view}<select data-key="view">
      <option value=""${!view ? " selected" : ""}>${c.viewUser}</option>
      <option value="simple"${view === "simple" ? " selected" : ""}>${c.viewSimple}</option>
      <option value="advanced"${view === "advanced" ? " selected" : ""}>${c.viewAdvanced}</option>
    </select></label>`);
    fields.push(`<label>${c.appearance}<select data-key="appearance">
      <option value=""${cfg.appearance !== "powerpilot" ? " selected" : ""}>${c.appearanceTheme}</option>
      <option value="powerpilot"${cfg.appearance === "powerpilot" ? " selected" : ""}>${c.appearancePowerPilot}</option>
    </select></label>`);
    fields.push(`<label>${c.title}<input type="text" data-key="title" value="${this._esc(cfg.title || "")}"><small>${c.titleHelp}</small></label>`);
    this.shadowRoot.innerHTML = `<style>${EDITOR_STYLE}</style>
      <div class="form">${fields.join("")}${this.card.anyDevice ? "" : `<small>${c.displayOnly}</small>`}</div>`;
    this.shadowRoot.querySelectorAll("select[data-key]").forEach((node) => {
      node.addEventListener("change", () => this._changed({ [node.dataset.key]: node.value }));
    });
    this.shadowRoot.querySelectorAll("input[type=checkbox][data-key]").forEach((node) => {
      node.addEventListener("change", () => this._changed({ [node.dataset.key]: node.checked }));
    });
    this.shadowRoot.querySelectorAll("input[type=checkbox][data-below]").forEach((node) => {
      node.addEventListener("change", () => {
        const on = Array.from(this.shadowRoot.querySelectorAll("input[data-below]:checked")).map((x) => x.dataset.below);
        this._changed({ below: on.length ? on : "" });
      });
    });
    this.shadowRoot.querySelectorAll("input[type=number][data-key]").forEach((node) => {
      node.addEventListener("change", () => this._changed({ [node.dataset.key]: node.value === "" ? "" : Number(node.value) }));
    });
    this.shadowRoot.querySelectorAll("input[type=text][data-key]").forEach((node) => {
      node.addEventListener("input", () => this._changed({ [node.dataset.key]: node.value }));
    });
  }
}

/* ---------- registration ---------- */

const CARDS = [
  [PowerPilotHeatPumpCard, "heatPump"],
  [PowerPilotChargePlanCard, "chargePlan"],
  [PowerPilotEnergyCard, "energy"],
  [PowerPilotPriceCard, "price"],
  [PowerPilotHouseCard, "house"],
  [PowerPilotDeviceCard, "device"],
  [PowerPilotFuseCard, "fuse"],
];
const TAGS = {
  "powerpilot-heat-pump-card": "powerpilot-heat-pump-card-editor",
  "powerpilot-charge-plan-card": "powerpilot-charge-plan-card-editor",
  "powerpilot-energy-card": "powerpilot-energy-card-editor",
  "powerpilot-price-card": "powerpilot-price-card-editor",
  "powerpilot-house-card": "powerpilot-house-card-editor",
  "powerpilot-device-card": "powerpilot-device-card-editor",
  "powerpilot-fuse-card": "powerpilot-fuse-card-editor",
};

const texts = cardText(null);
window.customCards = window.customCards || [];
CARDS.forEach(([Card, key]) => {
  const tag = Card.cardType;
  // A newer cards file after an update defines nothing twice; the old one
  // stays until the page is reloaded.
  if (!customElements.get(tag)) customElements.define(tag, class extends Card {});
  const editorTag = TAGS[tag];
  if (!customElements.get(editorTag)) {
    customElements.define(editorTag, class extends PowerPilotCardEditor {
      get card() { return Card; }
    });
  }
  if (!window.customCards.some((c) => c.type === tag)) {
    window.customCards.push({
      type: tag,
      name: texts[key].name,
      description: texts[key].description,
      preview: true,
      documentationURL: "https://github.com/dodg3r/powerpilot#dashboard-cards",
    });
  }
});
