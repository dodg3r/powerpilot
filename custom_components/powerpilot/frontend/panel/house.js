/*
 * PowerPilot panel part (v0.92.0): The Overview's house picture: the 3D and
 * neon glass houses, their flows, the solar row and the EV charger cards
 * under the house.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  HOUSE, PRICE, IDLE_W, GRID_IDLE_W, COLORS, DEVICE_COLORS,
  DEVICE_ICONS, HOUSE_NODE_TYPES, HOUSE_STYLE, HOUSE_PRICE_BASIS, HOUSE_LAYOUTS, HOUSE_STYLE_KEYS, ISO,
  isoPt, levelColor, levelGauge, ISO_PYLON, NEON_HUB, CHARGER_TONES,
} = await import(`./core.js${Q}`);
const { TEXT } = await import(`./text.js${Q}`);

export class HousePart {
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
      const hp = this._hpParts(pump.status, this._ecoShown(pump));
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
        ${this._fuseRow(t)}
      </div>`;
  }

  // The price in the house picture's heading (v0.127.0): "buy" or "spot",
  // the page's own select for it (a dashboard card may pick its own).
  _housePriceBasis() {
    const st = this._hass.states[HOUSE_PRICE_BASIS];
    return st && st.state === "spot" ? "spot" : "buy";
  }

  // The 3D house's heading (v0.73.0): the buy price now and the sell
  // price under it, or the spot price alone (v0.127.0); no cheap / expensive word (it is relative to the day).
  _isoPrice(t) {
    const price = this._hass.states[PRICE];
    const spot = this._housePriceBasis() === "spot";
    const now = spot ? this._spotNow(price) : this._buyNow(price);
    if (now === null) return "";
    const unit = this._esc(price.attributes.unit_of_measurement || "");
    const house = this._hass.states[HOUSE];
    const sell = spot || !house ? null : house.attributes.export_price;
    // Green when cheap, red when expensive (v0.74.1).
    const tone = this._priceTone(price, false, spot);
    // The outdoor temperature now (v0.85.0), where there is one.
    const out = house && house.attributes.outdoor_now;
    return `<span>${spot ? t.spotPrice : t.price} <b${tone ? ` class="${tone}"` : ""}>${this._num(now, 2)}</b> ${unit}</span>${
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
    // The learnt forecasts only (v0.94.5, user: never the raw one).
    const today = this._solarForecast(sum("forecast_today_kwh"), "today");
    const tomorrow = this._solarForecast(sum("forecast_tomorrow_kwh"), "tomorrow");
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
      tiles.push(`<div class="sol-tile"><span class="sol-label">${s.forecastTomorrow}</span>
          <span class="sol-value">${kwh(tomorrow, 1)}</span></div>`);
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
    const next = this._nextCharge(t, pa);
    const tone = status === "charging" ? "charging" : status === "complete" || this._levelText(t, d) ? "complete"
      : status === "connected" && next ? "waiting" : "";
    const word = tone === "waiting" ? t.iso.waiting
      : this._levelText(t, d, true) || this._deviceStateText(t, "ev_charger", status);
    const num = (v) => (this._hasPrice(v) ? Number(v) : null);
    const raw = ((today && today.attributes.unit) || "").split("/")[0];
    return {
      status, tone, word, next,
      power_w: d.power_w,
      car: ["charging", "connected", "complete"].includes(status),
      soc: num(pa.car_soc),
      remembered: pa.level_remembered === true,
      target: num(pa.target_soc),
      deadline: pa.deadline ? new Date(pa.deadline) : null,
      carName: pa.car && !pa.car_guest ? pa.car : null,
      kwh: today ? num(today.state) : null,
      cost: today ? num(today.attributes.cost) : null,
      money: raw === "SEK" && t === TEXT.sv ? "kr" : raw,
      plannedKwh: num(pa.planned_kwh),
    };
  }

  // The next planned charge of a charge plan's attributes: "01–04", or
  // "now–04" while it runs; per quarter hour (v0.128.0) "01:15–04:30".
  _nextCharge(t, a) {
    const quarters = this._planQuarters(a);
    const hours = quarters ? [...quarters] : a.planned_hours;
    if (!Array.isArray(hours) || !hours.length) return null;
    const starts = [...new Set(hours.map((h) => new Date(h).getTime()).filter((v) => Number.isFinite(v)))].sort((x, y) => x - y);
    const now = Date.now();
    const HOUR = quarters ? 900000 : 3600000;
    let i = 0;
    while (i < starts.length) {
      const first = starts[i];
      let end = first + HOUR;
      i += 1;
      while (i < starts.length && starts[i] === end) { end += HOUR; i += 1; }
      if (end > now) {
        const whole = [first, end].every((ms) => new Date(ms).getMinutes() === 0);
        const hh = (ms) => (whole ? String(new Date(ms).getHours()).padStart(2, "0") : this._clock(new Date(ms)));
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
    const info = this._chargerInfo(t, this._liveDevice(d));
    const color = this._deviceColor(d) || DEVICE_COLORS.ev_charger;
    const tone = CHARGER_TONES[info.tone];
    const soc = info.soc === null ? "" : `
      <div class="cc-car"><span class="muted">${this._esc(info.carName || "")}</span>
        <span><b>${info.remembered ? "≈ " : ""}${this._num(info.soc, 0)} %</b>${info.target === null ? "" : ` <span class="muted">→ ${this._esc(t.iso.target.replace("{target}", this._num(info.target, 0)))}${info.deadline ? ` ${this._esc(t.iso.by.replace("{time}", this._clock(info.deadline)))}` : ""}</span>`}</span></div>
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
        ${this._forceBox(t, d)}
      </div>`;
  }

  // Force charging with its current and target (the charger's own switch
  // and numbers, PowerPilot's settings) on the charger's card; v0.109.0: a
  // toggle like the charger's Controls, no Start / Stop button. Empty
  // without the switch.
  _forceBox(t, d) {
    const e = t.ev;
    const color = this._deviceColor(d) || DEVICE_COLORS.ev_charger;
    const id = (dom, key) => this._hpId(d, dom, key);
    const force = this._hass.states[id("switch", "boost")];
    if (!force) return "";
    const on = force.state === "on";
    const mode = this._hass.states[id("select", "mode")];
    return `
          <div class="cc-force${on ? " on" : ""}" style="--cc:${color}">
            <div class="cc-force-head">
              <ha-icon icon="mdi:flash"></ha-icon>
              <div><b>${e.boost}</b><small>${t.iso.forceSub}</small></div>
              ${this._switchButton(id("switch", "boost"), e.boost, "amber")}
            </div>
            <div class="cc-steps">
              <div><span>${t.iso.current}</span>${this._stepper(t, id("number", "boost_amps"), 0)}</div>
              <div><span>${t.iso.targetLabel}</span>${this._stepper(t, id("number", "boost_target"), 0)}</div>
            </div>
            ${mode && mode.state !== "control" ? `<p class="muted small">${t.iso.needsControl}</p>` : ""}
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

}
