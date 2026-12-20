/*
 * PowerPilot panel part (v0.92.0): The price charts: the Overview's price
 * card, the 15 min view, a past day, the energy statistics and the chart
 * drawer every price chart shares (`_priceScale`, `_priceBars`,
 * `_priceChart`).
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  HOUSE, PRICE, BOTH_MIN_KWH, DAYS_BACK, DAY_REFRESH_MS, PLAN,
  STRATEGY, NP_TOP_PX, NP_LANE_PX, RESOLUTION, CEILING, DEFAULT_CEILING,
  GREEN_LINE, PRICE_BASIS, SPOT_CEILING, DEFAULT_SPOT_CEILING, SPOT_GREEN_LINE,
  chartScale,
} = await import(`./core.js${Q}`);
const { TEXT } = await import(`./text.js${Q}`);

export class PricesPart {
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

  // Spot price charts (v0.94.0): what the price charts show, "buy" (the buy
  // price with its parts) or "spot" (the price sensor's plain spot price,
  // Nord Pool without VAT). A dashboard card may pick its own.
  _priceBasis() {
    const st = this._hass && this._hass.states[PRICE_BASIS];
    return st && st.state === "spot" ? "spot" : "buy";
  }

  _spotMode() {
    return this._priceBasis() === "spot";
  }

  // Buy / Spot above the price chart (v0.94.1): sets the page's select
  // (Advanced only: it changes the page for everyone); a dashboard card
  // keeps its own choice, also in the Simple view.
  _basisToggle(t) {
    if (this._simple() || !this._hass || !this._hass.states[PRICE_BASIS]) return "";
    return this._basisButtons(t, (k) => `data-select-entity="${PRICE_BASIS}" data-option="${k}"`);
  }

  // Buy / Spot buttons; ``attr(key)`` is what a tap acts on (the page's
  // select, or a dashboard card's own choice).
  _basisButtons(t, attr) {
    const spot = this._spotMode();
    return this._chartToggle([["buy", t.basisShort.buy, !spot], ["spot", t.basisShort.spot, spot]], attr);
  }

  // A small toggle above a chart: ``options`` [key, label, on];
  // ``off`` greys it out with ``title`` saying why.
  _chartToggle(options, attr, off = false, title = "") {
    return `<div class="segmented res${off ? " off" : ""}"${title ? ` title="${title}"` : ""}>${options.map(([key, label, on]) =>
      `<button ${attr(key)} class="${on ? "on" : ""}"${off ? " disabled" : ""}>${label}</button>`).join("")}</div>`;
  }

  // Two days in one chart (v0.94.2, the price card's ``two_days``): from
  // the hour now (v0.94.4, was today 00) to the end of the last day with
  // prices, like the charge plan, and the ``n`` cheapest of all the hours
  // read since today 00 (past ones too, not shown) in purple, so they stay
  // put until new prices come.
  _twoDayCard(t, price, n = 5) {
    const a = price && price.attributes ? price.attributes : {};
    const unit = a.unit_of_measurement || "";
    const start = new Date();
    start.setHours(0, 0, 0, 0);
    const byMs = new Map();
    for (const h of [].concat(Array.isArray(a.earlier) ? a.earlier : [], Array.isArray(a.hours) ? a.hours : [])) {
      const ms = new Date(h.start).getTime();
      if (ms >= start.getTime()) byMs.set(ms, h);
    }
    const title = `<h2>${this._priceTitle(t)}</h2>`;
    if (!byMs.size) return `<div class="card">${title}<div class="muted">${this._noPricesText(t, price)}</div></div>`;
    const end = new Date(Math.max(...byMs.keys()));
    end.setHours(24, 0, 0, 0);
    const nowMs = this._hourStart();
    let cols = [];
    // Hour by hour in real time, so a DST day gets its 23 or 25 hours.
    for (let ms = start.getTime(); ms < end.getTime(); ms += 3600000) {
      const h = byMs.get(ms);
      cols.push({ start: new Date(ms).toISOString(), price: h ? h.price : null, sell: h ? h.sell : undefined, past: ms < nowMs });
    }
    cols = this._asSpot(cols, price);
    cols.map((c, i) => [i, c]).filter(([, c]) => this._hasPrice(c.price))
      .sort(([i, x], [j, y]) => Number(x.price) - Number(y.price) || i - j)
      .slice(0, n)
      .forEach(([i]) => { cols[i] = { ...cols[i], kind: "low" }; });
    // Shown from the hour now on (v0.94.4).
    const first = cols.findIndex((c) => new Date(c.start).getTime() === nowMs);
    if (first > 0) cols = cols.slice(first);
    const nowIdx = first >= 0 ? 0 : -1;
    const now = nowIdx >= 0 ? cols[nowIdx] : null;
    // v0.97.1: no words in the readout (not every one of the n shows once
    // they pass); the legend under the chart says what purple is, always
    // shown. Buy / Spot sits in the heading row, so the card stays low.
    const legend = `<span><i class="dot cheap"></i>${t.cheapestLegend}</span>${this._unknownLegend(t, cols)}`;
    const toggle = this._basisToggle(t);
    return `
      <div class="card two-day">
        <div class="price-head">
          ${title}
          <div class="head-right">${toggle}<div class="price-now"><b>${now && this._hasPrice(now.price) ? this._num(Number(now.price), 2) : "–"}</b> ${unit}</div></div>
        </div>
        ${this._planChart(t, cols, legend, null, { nowIdx })}
      </div>`;
  }

  // The chart's title: "Spot price" when the charts show it.
  _priceTitle(t) {
    return this._spotMode() ? t.spotPrice : t.price;
  }

  // Each known hour's spot price (ms -> price) from the price sensor.
  _spotMap(price) {
    const a = price && price.attributes ? price.attributes : {};
    const out = new Map();
    for (const h of [].concat(Array.isArray(a.earlier) ? a.earlier : [], Array.isArray(a.hours) ? a.hours : [])) {
      if (this._hasPrice(h.spot)) out.set(new Date(h.start).getTime(), Number(h.spot));
    }
    return out;
  }

  // The columns with the spot price in the place of the buy price when the
  // charts show spot (else as they are). No sell price then; "low" again
  // for the cheapest third of the spot prices from the hour now on.
  _asSpot(cols, price) {
    if (!this._spotMode()) return cols;
    const spot = this._spotMap(price);
    const shown = cols.map((c) => {
      const v = spot.get(new Date(c.start).getTime());
      return { ...c, price: v === undefined ? null : v, sell: undefined, level: undefined };
    });
    const nowMs = this._hourStart();
    const ahead = (c) => new Date(c.start).getTime() >= nowMs && this._hasPrice(c.price);
    const lowMax = this._lowMax(shown.filter(ahead).map((c) => Number(c.price)));
    if (lowMax !== null) shown.forEach((c) => { if (ahead(c) && Number(c.price) <= lowMax) c.level = "low"; });
    return shown;
  }

  // The highest price of the cheapest third (price.price_level), null with
  // fewer than three prices.
  _lowMax(values) {
    const sorted = values.slice().sort((x, y) => x - y);
    const third = Math.floor(sorted.length / 3);
    return sorted.length >= 3 && third > 0 ? sorted[third - 1] : null;
  }

  // The spot price now (v0.94.3): the quarter's when ``quarter`` and the
  // sensor has quarter spot prices, else the hour's; null when unknown.
  _spotNow(price, quarter = false) {
    const q = price && price.attributes ? price.attributes.quarters : null;
    if (quarter && q && Array.isArray(q.spot)) {
      const i = Math.round((this._quarterStart(new Date()) - new Date(q.start).getTime()) / 900000);
      const v = i >= 0 && i < q.spot.length ? q.spot[i] : null;
      if (this._hasPrice(v)) return Number(v);
    }
    const nowMs = this._hourStart();
    const v = this._spotMap(price).get(nowMs);
    return v === undefined ? null : v;
  }

  // The quarter series the charts show: the quarters' spot prices when the
  // charts show spot and the sensor has them, else the buy prices.
  _quarterSeries(q) {
    return this._spotMode() && Array.isArray(q.spot) ? q.spot : q.buy;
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
    const now = this._hourStart();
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
    if (!col) return "";
    const d = new Date(col.start);
    const nowMs = this._hourStart();
    const lang = (this._hass && this._hass.language) || "en";
    let when = `${this._hourLabel(col.start)}:00`;
    if (col.quarter) {
      // A quarter hour (v0.65.0): 21:00–21:15.
      const end = new Date(d.getTime() + 900000);
      when = `${this._clock(d)}–${this._clock(end)}`;
      const nowQ = this._quarterStart(new Date());
      if (d.getTime() === nowQ) when = `${t.now} ${when}`;
    } else if (d.getTime() === nowMs) when = `${t.now} ${when}`;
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
    const nowMs = this._hourStart();
    const cols = [];
    // Hour by hour in real time, so a DST day gets its 23 or 25 hours.
    for (let ms = start.getTime(); ms < end.getTime(); ms += 3600000) {
      const known = byMs.get(ms);
      if (known) { cols.push(known); continue; }
      const e = earlier.get(ms);
      const iso = new Date(ms).toISOString();
      cols.push(e
        ? (this._spotMode()
          ? { start: e.start, price: this._hasPrice(e.spot) ? e.spot : null, past: true }
          : { start: e.start, price: e.price, sell: e.sell, past: true })
        : { start: iso, price: null, past: ms < nowMs });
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

  // The start of the hour ``d`` is in (now when left out), in ms.
  _hourStart(d = new Date()) {
    return new Date(d).setMinutes(0, 0, 0);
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
    // v0.94.0: the spot prices when the charts show spot.
    const series = this._quarterSeries(q);
    const spot = series !== q.buy;
    const lowMax = this._lowMax(series.filter((v, i) => qStart + i * 900000 >= nowQ && this._hasPrice(v)).map(Number));
    const cols = [];
    for (let ms = start; ms < end; ms += 900000) {
      const at = new Date(ms);
      const hourMs = new Date(ms).setMinutes(0, 0, 0);
      const hour = byHour.get(hourMs) || { start: new Date(hourMs).toISOString() };
      const i = Math.round((ms - qStart) / 900000);
      const buy = i >= 0 && i < series.length ? series[i] : null;
      const sell = !spot && Array.isArray(q.sell) && i >= 0 && i < q.sell.length ? q.sell[i] : null;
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
    if (!this._hass || !this._hass.states[RESOLUTION]) return "";
    return this._resolutionButtons(t, price, (k) => `data-select-entity="${RESOLUTION}" data-option="${k}"`);
  }

  _resolutionButtons(t, price, attr) {
    const quarter = this._quarterMode(price);
    const off = !this._hasQuarters(price);
    return this._chartToggle([["hour", t.resolution.hour, !quarter], ["quarter", t.resolution.quarter, quarter]],
      attr, off, off ? t.noQuarters : "");
  }

  _priceCard(t, price, plan) {
    // The Simple view (v0.66.0): no details, no 15 min, no past days; cheap
    // or expensive now in words.
    const simple = this._simple();
    const detailed = this._details && !simple;
    const live = this._columns(price, plan);
    // v0.94.0: the spot price in the place of the buy price.
    live.cols = this._asSpot(live.cols, price);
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
      return `<div class="card"><h2>${this._priceTitle(t)}</h2>${simple ? "" : this._dayNav(t, true)}<div class="muted">${this._noPricesText(t, price)}</div></div>`;
    }

    const nowMs = quarters ? this._quarterStart(new Date()) : this._hourStart();
    const nowIdx = cols.findIndex((c) => new Date(c.start).getTime() === nowMs);
    const selIdx = this._selected(cols, unit, nowIdx >= 0 ? nowIdx : 0);

    // Followed above the bars, controlled below (v0.50.0): the outcome
    // strip (Details) has a row on top, each device a row underneath.
    const lanes = this._chartLanes(t, hourCols);
    const top = detailed && planned;
    const tick = this._tick(quarters ? 3 : cols.length > 24 ? 4 : 3);
    const bars = quarters ? this._priceBars(t, cols, unit, selIdx, scale, tick, (c, idx) => {
      // The quarter view (v0.65.0): the line is drawn over the columns; each
      // column keeps its tap target, the plan's strip and the device rows.
      const cls = ["np-qstrip", planned && c.action ? `a-${c.action}` : "", c.past ? "past" : ""]
        .filter(Boolean).join(" ");
      return `${top ? `<span class="np-top">${c.past ? this._outcomeStrip(t, { actual: c.actual, followed: c.followed }) : ""}</span>` : ""}
          <div class="np-barbox"></div>
          ${planned ? `<i class="${cls}"></i>` : ""}
          ${this._laneMarks(lanes, c.hour)}`;
    }) : this._priceBars(t, cols, unit, selIdx, scale, tick, (c, idx, h, has, style) =>
      this._batteryCol(t, c, has, style, { planned, top, extra: [c.past ? "past" : "", idx === nowIdx ? "now" : ""] })
      + this._laneMarks(lanes, c));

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
      ? (live.suggested ? this._suggestKey(t) : "")
        + this._actionLegend(t, cols)
        + this._laneLegend(t, lanes)
        + (detailed ? `<span><i class="dot soc"></i>${t.socLine}</span>` : "")
        + (detailed && price && (price.attributes.temps || []).length ? `<span><i class="dot temp"></i>${t.weather.line}</span>` : "")
        + (detailed ? (quarters ? `<span><i class="dot qstrip"></i>${t.quarterStrip}</span>` : this._stripLegend(t)) : "")
        + this._unknownLegend(t, cols)
      : `<span><i class="dot cheap"></i>${t.cheap}</span>`
        + this._laneLegend(t, lanes)
        + this._unknownLegend(t, cols);

    // v0.99.0: no "Battery now" line under the inverter's own AI (the
    // readout and the legend say it) and no mode badge (only the Overview's
    // device list has them).
    let summary = "";
    if (plan && a.strategy !== "inverter") {
      const action = plan.state && t.action[plan.state] && this._actionName(t, plan.state, this._hourNow(a));
      const reason = a.reason && t.reason[a.reason];
      summary = `
        <div class="plan-now">
          <span class="plan-label">${t.batteryNow}</span>
          ${action ? `<b class="act a-${plan.state}">${action}</b>` : ""}
          ${reason && !simple ? `<span class="muted">${action ? "· " : ""}${reason}</span>` : ""}
        </div>`;
    }

    let current = price && !["unknown", "unavailable"].includes(price.state)
      ? this._num(Number(price.state), 2) : "–";
    // The quarter's own price in the quarter view (v0.65.0).
    if (quarters && this._hasPrice(price.attributes.quarter_price)) {
      current = this._num(Number(price.attributes.quarter_price), 2);
    }
    // The spot price now (v0.94.0): the quarter's in the 15 min view.
    // v0.94.3: from the price sensor, not the day shown (Tomorrow has no
    // column for now, so the heading showed "–").
    if (this._spotMode()) {
      const spot = this._spotNow(price, quarters);
      current = spot === null ? "–" : this._num(spot, 2);
    }
    const basisToggle = this._basisToggle(t);
    const details = detailed ? `
      ${this._stats([
        ...this._priceStats(t, min, known.reduce((x, y) => x + y, 0) / known.length, max),
        plan && this._hasPrice(a.saving) && [t.saving, this._priceText(a.saving, unit.split("/")[0])],
        plan && this._hasPrice(a.load_kw) && [t.load, `${this._num(Number(a.load_kw), 1)} kW`],
        plan && this._hasPrice(a.solar_kwh) && [t.solarForecast, `${this._num(Number(a.solar_kwh), 1)} kWh`],
      ])}
      ${!plan ? `<p class="muted small">${t.planHint}</p>`
        : a.strategy === "inverter" ? `<p class="muted small xp">${t.suggestionNote}</p>`
        : a.mode === "shadow" ? `<p class="muted small xp">${t.shadowNote}</p>` : ""}` : "";

    return `
      <div class="card">
        <div class="price-head">
          <h2>${this._priceTitle(t)}</h2>
          <div class="price-now"><b class="${this._priceTone(price, !!quarters && this._hasPrice(price.attributes.quarter_price))}">${current}</b> ${unit}</div>
        </div>
        ${simple
          ? `${this._tomorrowOk || basisToggle ? `<div class="price-tools">${this._tomorrowOk ? this._simpleDayNav(t) : "<span></span>"}${basisToggle}</div>` : ""}`
          : `<div class="price-tools">${this._dayNav(t, true)}<div class="tool-group">${this._resolutionToggle(t, price)}${basisToggle}</div></div>`}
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
    // v0.99.0: a "Now" button back to today, only when another day shows.
    const now = (attr) => `<button class="day-now" ${attr} title="${t.day.backToday}">${t.day.now}</button>`;
    if (price && !this._day && this._priceTomorrow) {
      return `
      <div class="day-nav">
        <button class="day-step" data-tomorrow="0" aria-label="${t.day.prev}" title="${t.day.prev}">‹</button>
        <button class="day-label" data-tomorrow="0" title="${t.day.backToday}">${t.day.tomorrow}</button>
        <button class="day-step" aria-label="${t.day.next}" title="${t.day.next}" disabled>›</button>
        ${now('data-tomorrow="0"')}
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
        ${this._day ? now("data-day-today") : ""}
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
    const head = `<div class="price-head"><h2>${this._priceTitle(t)}</h2></div><div class="price-tools">${this._dayNav(t)}</div>`;
    if (msg) return `<div class="card">${head}<p class="muted">${msg}</p></div>`;
    const unit = data.unit || "";
    // v0.94.0: the hour's spot price (worked back from its buy price).
    const spot = this._spotMode();
    const cols = (data.hours || []).map((h) => ({
      start: h.start, price: spot ? h.spot_price : h.price, level: h.level, past: true, day: true,
      action: h.planned, actual: h.actual, followed: h.followed, lasted: h.lasted_longer, soc: h.soc,
      actualQ: Array.isArray(h.actual_q) ? h.actual_q : null, also: h.also || null,
      imp: h.import_kwh, exp: h.export_kwh, sell: spot ? undefined : h.sell,
      batHouse: h.plan_house_kwh, batSold: h.plan_sold_kwh,
    }));
    const scale = this._priceScale(cols);
    if (!scale.known.length) return `<div class="card">${head}<p class="muted">${t.day.empty}</p></div>`;
    const tot = data.totals || {};
    // The spot prices' own lowest / average / highest.
    const lo = spot ? scale.min : tot.price_min;
    const avg = spot ? scale.known.reduce((x, y) => x + y, 0) / scale.known.length : tot.price_avg;
    const hi = spot ? scale.max : tot.price_max;
    const selIdx = this._selected(cols, unit, Math.max(0, cols.findIndex((c) => this._hasPrice(c.price))));
    const planned = cols.some((c) => c.action || c.actual);
    const bars = this._priceBars(t, cols, unit, selIdx, scale, this._tick(3), (c, idx, h, has, style) =>
      this._batteryCol(t, c, has, style, { planned, top: planned }));
    const legend = planned
      ? this._actionLegend(t, cols) + this._stripLegend(t) + this._unknownLegend(t, cols)
      : `<span><i class="dot cheap"></i>${t.cheap}</span>` + this._unknownLegend(t, cols);
    const kwh = (v) => `${this._num(Number(v), 1)} kWh`;
    return `
      <div class="card">
        <div class="price-head">
          <h2>${this._priceTitle(t)}</h2>
          <div class="price-now"><b>${this._priceText(avg, "")}</b> ${unit}</div>
        </div>
        <div class="price-tools">${this._dayNav(t)}</div>
        ${this._priceChart(t, cols, unit, selIdx, scale, {
          cls: " detailed", grid: this._gridInset(planned, 0), bars, legend,
        })}
        ${this._stats([
          ...this._priceStats(t, lo, avg, hi),
          this._hasPrice(tot.house_kwh) && [t.day.house, kwh(tot.house_kwh)],
          Number(tot.solar_kwh) > 0 && [t.day.solar, kwh(tot.solar_kwh)],
        ])}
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

  // The bars' scale: the known prices, their range and a bar's height (%).
  // v0.88.0: a fixed axis from 0 to the ceiling (``CEILING``), raised in
  // whole steps only by a higher price in ``scaleCols`` (the columns shown
  // and the other day, so Today and Tomorrow share one scale); the raised
  // top line is orange with an arrow. Before, the axis ran from the day's
  // lowest to its highest price, so a cheap day looked as tall as a dear one.
  // A column of the battery's plan (the Overview's price card and a past
  // day): the bar shows what the plan wanted when the hour began; for a
  // past hour the strip on top (``top``) shows what the battery really
  // did, red-edged when that did not follow the plan. ``extra``: more
  // classes on the bar.
  _batteryCol(t, c, has, style, { planned, top, extra = [] }) {
    const shown = c.past ? c.action || c.actual : c.action;
    const both = planned && c.action === shown ? this._bothBar(shown, c) : null;
    if (both) style = `${style};${both.style}`;
    const cls = [
      "np-bar",
      planned && shown ? `a-${shown}` : "",
      both ? both.cls : "",
      !planned && c.level === "low" ? "cheap" : "",
      has ? "" : "unknown",
      ...extra,
    ].filter(Boolean).join(" ");
    return `${top ? `<span class="np-top">${c.past ? this._outcomeStrip(t, c) : ""}</span>` : ""}
          <div class="np-barbox"><div class="${cls}" style="${style}"></div></div>`;
  }

  // "PowerPilot's suggestion:" ahead of the legend under the inverter's AI.
  _suggestKey(t) {
    return `<span class="suggest-key" title="${t.suggestionNote}"><b>${t.suggestion}:</b></span>`;
  }

  // The legend's battery actions, those the columns have.
  _actionLegend(t, cols) {
    return this._actionKeys(cols).map((k) => `<span><i class="dot a-${k}"></i>${t.action[k]}</span>`).join("");
  }

  // Which columns show their hour under the chart: every ``hours``-th
  // clock hour, so a chart that starts at any hour, a DST day and the
  // 15 min view label alike.
  _tick(hours) {
    return (c) => {
      const d = new Date(c.start);
      return d.getMinutes() === 0 && d.getHours() % hours === 0;
    };
  }

  // Lowest, average and highest price as stat rows.
  _priceStats(t, lo, avg, hi) {
    return [[t.min, this._priceText(lo, "")], [t.avg, this._priceText(avg, "")], [t.max, this._priceText(hi, "")]];
  }

  // A row of stat tiles from [label, value] pairs; a falsy entry is left out.
  _stats(rows) {
    return `<div class="stats">${rows.filter(Boolean).map(([label, value]) => `<div><span>${label}</span><b>${value}</b></div>`).join("")}</div>`;
  }

  _priceScale(cols, scaleCols = cols) {
    const prices = (list) => list.map((c) => c.price).filter((v) => this._hasPrice(v)).map(Number);
    const known = prices(cols);
    const min = known.length ? Math.min(...known) : 0;
    const max = known.length ? Math.max(...known) : 0;
    // v0.94.0: the spot price charts have their own ceiling.
    const spot = this._spotMode();
    const st = this._hass && this._hass.states[spot ? SPOT_CEILING : CEILING];
    const green = this._greenLine();
    // v0.90.0: the green line always fits: a line above the ceiling lifts it.
    const cap = st ? Number(st.state) : NaN;
    const base = Number.isFinite(cap) && cap > 0 ? cap : spot ? DEFAULT_SPOT_CEILING : DEFAULT_CEILING;
    const scale = chartScale(known.concat(prices(scaleCols)), Math.max(base, green));
    const t = this._t ? this._t() : TEXT.en;
    const digits = (v) => (Number.isInteger(v) ? 0 : Number.isInteger(Math.round(v * 1e6) / 1e5) ? 1 : 2);
    // v0.94.0: also a line so close that the labels would overlap (0,5
    // under a green line at 0,6 on a spot chart).
    const near = (v) => green > 0 && Math.abs(v - green) < Math.max(1e-6, (scale.top - scale.floor) * 0.1);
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

  // The green line's price (v0.90.0), 0 when none is set; the spot price
  // charts' own (v0.94.0).
  _greenLine() {
    const st = this._hass && this._hass.states[this._spotMode() ? SPOT_GREEN_LINE : GREEN_LINE];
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
      <div class="np-legend">${legend}</div>`;
  }

}
