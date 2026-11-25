/*
 * PowerPilot sidebar panel (v0.2.0).
 *
 * Read only: draws the house with its energy flows and the electricity price
 * from PowerPilot's own sensors. It never calls a service.
 */
const HOUSE = "sensor.powerpilot_house";
const PRICE = "sensor.powerpilot_price";
const HEAT_PUMP = "sensor.powerpilot_heat_pump_status";
const IDLE_W = 30;

const TEXT = {
  en: {
    title: "PowerPilot",
    readOnly: "Read only",
    house: "House",
    solar: "Solar",
    grid: "Grid",
    battery: "Battery",
    heatPump: "Heat pump",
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
    noPrices: "No prices yet. Pick a price sensor under Configure.",
    noGrid: "Pick a grid meter under Configure to see the house.",
    planSoon: "The planner's decisions will be shown here in a later version.",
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
    },
  },
  sv: {
    title: "PowerPilot",
    readOnly: "Läser bara",
    house: "Hus",
    solar: "Sol",
    grid: "Nät",
    battery: "Batteri",
    heatPump: "Värmepump",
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
    noPrices: "Inga priser än. Välj en prissensor under Konfigurera.",
    noGrid: "Välj en nätmätare under Konfigurera för att se huset.",
    planSoon: "Systemets beslut visas här i en senare version.",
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
    },
  },
};

const COLORS = {
  solar: "#f5a623",
  gridIn: "#e5534b",
  gridOut: "#3fb950",
  battery: "#a371f7",
  heatPump: "#ff7b54",
  idle: "var(--disabled-text-color, #9e9e9e)",
};

class PowerPilotPanel extends HTMLElement {
  constructor() {
    super();
    this._details = false;
    this._key = "";
    this.attachShadow({ mode: "open" });
  }

  set hass(hass) {
    this._hass = hass;
    const key = [HOUSE, PRICE, HEAT_PUMP]
      .map((id) => {
        const s = hass.states[id];
        return s ? `${s.state}|${s.last_updated}` : "-";
      })
      .join("#") + `#${hass.language}#${this._details}`;
    if (key === this._key) return;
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
    const hp = this._hass.states[HEAT_PUMP];
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <div class="toolbar">
        <span class="menu"></span>
        <div class="title">${t.title}</div>
        <span class="badge">${t.readOnly}</span>
      </div>
      <div class="content">
        ${this._houseCard(t, house)}
        ${this._priceCard(t, price)}
        ${hp ? this._heatPumpCard(t, hp) : ""}
      </div>`;
    this._mountMenu();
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

  _houseCard(t, house) {
    if (!house) return `<div class="card"><p class="muted">${t.noGrid}</p></div>`;
    const a = house.attributes;
    if (!a.has_grid) return `<div class="card"><p class="muted">${t.noGrid}</p></div>`;
    const grid = Number(a.grid_w);
    const solar = Number(a.solar_w);
    const battery = Number(a.battery_w);
    const hpW = Number(a.heat_pump_w);

    // Each node: where it sits (percent of the stage), its line to the house.
    const nodes = [];
    if (a.has_solar) {
      nodes.push(this._node("solar", 50, 13, "mdi:solar-power-variant", t.solar,
        this._power(solar), "", COLORS.solar, solar > IDLE_W ? -1 : 0));
    }
    nodes.push(this._node("grid", 16, 50, "mdi:transmission-tower", t.grid,
      this._power(grid),
      grid > IDLE_W ? t.import : grid < -IDLE_W ? t.export : t.idle,
      grid < 0 ? COLORS.gridOut : COLORS.gridIn,
      grid > IDLE_W ? -1 : grid < -IDLE_W ? 1 : 0));
    if (a.has_battery) {
      const soc = a.battery_soc === null || a.battery_soc === undefined
        ? "" : ` · ${this._num(Number(a.battery_soc), 0)} %`;
      nodes.push(this._node("battery", 84, 50, "mdi:home-battery", t.battery,
        this._power(battery),
        (battery > IDLE_W ? t.charging : battery < -IDLE_W ? t.discharging : t.idle) + soc,
        COLORS.battery, battery > IDLE_W ? 1 : battery < -IDLE_W ? -1 : 0));
    }
    if (a.has_heat_pump) {
      nodes.push(this._node("heat_pump", 50, 87, "mdi:heat-pump", t.heatPump,
        this._power(hpW), t[a.heat_pump_status] || "", COLORS.heatPump,
        hpW > IDLE_W ? 1 : 0));
    }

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

  /* ---------- price ---------- */

  _priceCard(t, price) {
    if (!price) return `<div class="card"><h2>${t.price}</h2><p class="muted">${t.noPrices}</p></div>`;
    const a = price.attributes;
    const hours = Array.isArray(a.hours) ? a.hours : [];
    if (!hours.length) {
      return `<div class="card"><h2>${t.price}</h2><p class="muted">${t.noPrices}</p></div>`;
    }
    const unit = a.unit_of_measurement || "";
    const values = hours.map((h) => Number(h.price));
    const max = Math.max(...values);
    const low = Math.min(0, ...values);
    const span = max - low || 1;
    const bars = hours.map((h, i) => {
      const date = new Date(h.start);
      const hour = date.getHours();
      const height = Math.max(4, ((Number(h.price) - low) / span) * 100);
      const label = i === 0 ? t.now : hour % 3 === 0 ? String(hour).padStart(2, "0") : "";
      const title = `${String(hour).padStart(2, "0")}:00 · ${this._num(Number(h.price), 2)} ${unit}`;
      return `
        <div class="bar-col${i === 0 ? " current" : ""}" title="${title}">
          ${this._details ? `<div class="bar-value">${this._num(Number(h.price), 2)}</div>` : ""}
          <div class="bar ${h.level}" style="height:${height}%"></div>
          <div class="bar-label">${label}</div>
        </div>`;
    }).join("");

    const current = price.state === "unknown" || price.state === "unavailable"
      ? "–" : this._num(Number(price.state), 2);
    const details = this._details ? `
      <div class="stats">
        <div><span>${t.min}</span><b>${this._num(Number(a.min), 2)}</b></div>
        <div><span>${t.avg}</span><b>${this._num(Number(a.average), 2)}</b></div>
        <div><span>${t.max}</span><b>${this._num(Number(a.max), 2)}</b></div>
      </div>
      <p class="muted small">${t.planSoon}</p>` : "";

    return `
      <div class="card">
        <div class="price-head">
          <h2>${t.price}</h2>
          <div class="price-now"><b>${current}</b> ${unit}</div>
        </div>
        <div class="chart${this._details ? " detailed" : ""}">${bars}</div>
        ${details}
        <button class="link" data-details>${this._details ? t.hideDetails : t.details}</button>
      </div>`;
  }

  /* ---------- heat pump ---------- */

  _heatPumpCard(t, hp) {
    const a = hp.attributes;
    const temp = (v) => (v === null || v === undefined ? "–" : `${this._num(Number(v), 1)} °C`);
    return `
      <div class="card">
        <h2>${t.heatPump}</h2>
        <div class="tiles">
          <div class="tile"><span>${t.heatPump}</span><b>${t[hp.state] || hp.state}</b></div>
          <div class="tile"><span>${t.power}</span><b>${this._power(a.power_w)}</b></div>
          <div class="tile"><span>${t.indoor}</span><b>${temp(a.indoor_temperature)}</b></div>
          <div class="tile"><span>${t.outdoor}</span><b>${temp(a.outdoor_temperature)}</b></div>
        </div>
      </div>`;
  }
}

const STYLE = `
  :host { display: block; min-height: 100vh; background: var(--primary-background-color);
    color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, inherit); }
  .toolbar { display: flex; align-items: center; gap: 8px; height: 56px; padding: 0 16px;
    background: var(--app-header-background-color, var(--primary-color));
    color: var(--app-header-text-color, #fff); }
  .title { font-size: 20px; flex: 1; }
  .badge { font-size: 12px; padding: 2px 10px; border-radius: 12px;
    background: rgba(255,255,255,0.18); }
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
  .chart { display: flex; align-items: flex-end; gap: 2px; height: 140px; margin-top: 8px; }
  .chart.detailed { height: 180px; }
  .bar-col { flex: 1; height: 100%; display: flex; flex-direction: column;
    justify-content: flex-end; align-items: stretch; min-width: 0; }
  .bar { border-radius: 3px 3px 0 0; background: var(--secondary-text-color); opacity: 0.55; }
  .bar.low { background: #3fb950; opacity: 0.8; }
  .bar.high { background: #e5534b; opacity: 0.8; }
  .bar-col.current .bar { opacity: 1; outline: 2px solid var(--primary-text-color); }
  .bar-label { font-size: 10px; text-align: center; height: 14px; margin-top: 2px;
    color: var(--secondary-text-color); white-space: nowrap; }
  .bar-value { font-size: 8px; text-align: center; color: var(--secondary-text-color);
    writing-mode: vertical-rl; transform: rotate(180deg); margin: 0 auto 2px; }
  .stats { display: flex; justify-content: space-around; margin-top: 12px; }
  .stats div { display: flex; flex-direction: column; align-items: center; }
  .stats span, .tile span { font-size: 12px; color: var(--secondary-text-color); }
  .link { margin-top: 8px; background: none; border: none; padding: 4px 0; cursor: pointer;
    color: var(--primary-color); font-size: 14px; }

  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; }
  .tile { display: flex; flex-direction: column; padding: 10px; border-radius: 8px;
    background: var(--secondary-background-color); }
  .tile b { font-size: 16px; }
`;

if (!customElements.get("powerpilot-panel")) {
  customElements.define("powerpilot-panel", PowerPilotPanel);
}
