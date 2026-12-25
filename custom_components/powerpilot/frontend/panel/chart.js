/*
 * PowerPilot panel part (v0.102.2): the price chart every card draws:
 * the scale and price lines, the columns, the readout, the legend, the
 * device rows and the plan chart the device tabs use.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  PRICE, BOTH_MIN_KWH, STRATEGY, NP_TOP_PX, NP_LANE_PX, CEILING,
  DEFAULT_CEILING, GREEN_LINE, SPOT_CEILING, DEFAULT_SPOT_CEILING,
  SPOT_GREEN_LINE, chartScale,
} = await import(`./core.js${Q}`);
const { TEXT } = await import(`./text.js${Q}`);

export class ChartPart {
    // One price chart (v0.60.0) for the Overview (_priceCard), a past day
  // (_priceDayCard) and the device charts (_planChart): the scale, the
  // dashed max / mid / min lines, the columns with their tap target, title
  // and hour tick, and the readout. Each caller only says what a bar looks
  // like and what sits around it.

  // A device's plan over the prices (v0.31.0), in the Overview chart's
  // design: bar height = the hour's price, colour = what the device does,
  // tap or hover to read. ``cols``: start, price, kind (charge / solar /
  // cheap / blocked / price / ""), planLabel, optional ev (kWh) and reserve.
  // ``ready`` (v0.32.0): { at, label }, a green line at that time.
  // ``quarters`` (v0.128.0, ``_quarterFrame``): the columns are quarters, drawn
  // as in the price card's 15 min view.
  // ``nowIdx`` (v0.94.2): the column of the hour now when the chart starts
  // earlier (the price card's two days); a plan starts at the hour now.
  _planChart(t, cols, legend, ready = null, { nowIdx = 0, quarters = false } = {}) {
    const priceState = this._hass.states[PRICE];
    // v0.94.0: the spot price in the place of the buy price.
    if (!quarters) cols = this._asSpot(cols, priceState);
    // One scale over every day the plan has (v0.88.0), also when cut.
    const all = cols;
    // A dashboard card set to today only (v0.53.0): the hours left today.
    if (this._range === "today") {
      const today = this._isoDay(new Date());
      cols = cols.filter((c) => this._isoDay(new Date(c.start)) === today);
    }
    if (!cols.length) return "";
    const unit = (priceState && priceState.attributes.unit_of_measurement) || "";
    const scale = this._priceScale(cols, all);
    const nowQ = this._quarterStart(new Date());
    if (quarters) nowIdx = cols.findIndex((c) => new Date(c.start).getTime() === nowQ);
    const selIdx = this._selected(cols, unit, Math.max(0, nowIdx));
    const kindCls = { discharge: "a-discharge", sell: "a-sell", charge: "a-charge", solar: "a-solar", cheap: "plan-cheap", blocked: "plan-blocked", price: "plan-price", low: "cheap" };
    // The ready time's column and where in it it falls (v0.32.0).
    let readyIdx = -1;
    let readyFrac = 0;
    if (ready) {
      const pos = (new Date(ready.at).getTime() - new Date(cols[0].start).getTime()) / (quarters ? 900e3 : 3600e3);
      if (pos >= 0 && pos <= cols.length) {
        readyIdx = Math.min(cols.length - 1, Math.floor(pos));
        readyFrac = pos - readyIdx;
      }
    }
    const readyMark = (idx) => (idx === readyIdx ? `<div class="np-ready${readyIdx > cols.length * 0.7 ? " flip" : ""}"
            style="left:calc(${(readyFrac * 100).toFixed(1)}% - ${readyFrac === 0 ? 2.5 : readyFrac === 1 ? -0.5 : 1}px)"
            aria-hidden="true"><span>${ready.label}</span></div>` : "");
    const tick = this._tick(cols.length > (quarters ? 96 : 24) ? 4 : 3);
    if (quarters) {
      const marks = this._priceBars(t, cols, unit, selIdx, scale, tick, (c, idx, height, hasPrice) =>
        `<div class="np-barbox">${hasPrice ? "" : `<div class="np-bar unknown" style="height:100%"></div>`}</div>
          <i class="np-qstrip${["charge", "solar"].includes(c.kind) ? ` a-${c.kind}` : ""}"></i>${readyMark(idx)}`);
      return this._priceChart(t, cols, unit, selIdx, scale, {
        cls: " plan-chart quarters", grid: this._gridInset(false, 1), bars: marks, legend,
        extra: this._quarterLine(cols, scale, nowIdx, (c) => c.kind),
      });
    }
    const bars = this._priceBars(t, cols, unit, selIdx, scale, tick, (c, idx, height, hasPrice, style) => {
      const cls = [
        "np-bar", kindCls[c.kind] || "", c.reserve ? "reserve" : "",
        hasPrice ? "" : "unknown", idx === nowIdx ? "now" : "", c.past ? "past" : "",
      ].filter(Boolean).join(" ");
      return `<div class="${cls}" style="${style}"></div>
          ${c.eco ? `<i class="np-eco"${c.ecoColor ? ` style="background:${c.ecoColor}"` : ""}></i>` : ""}
          ${readyMark(idx)}`;
    });
    return this._priceChart(t, cols, unit, selIdx, scale, { cls: " plan-chart", bars, legend });
  }

  // A small toggle above a chart: ``options`` [key, label, on];
  // ``off`` greys it out with ``title`` saying why.
  _chartToggle(options, attr, off = false, title = "") {
    return `<div class="segmented res${off ? " off" : ""}"${title ? ` title="${title}"` : ""}>${options.map(([key, label, on]) =>
      `<button ${attr(key)} class="${on ? "on" : ""}"${off ? " disabled" : ""}>${label}</button>`).join("")}</div>`;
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
  // A row's third item (v0.112.0): `_gotoAttr` for a value that is a
  // setting.
  _stats(rows) {
    return `<div class="stats">${rows.filter(Boolean).map(([label, value, go]) => `<div${go || ""}><span>${label}</span><b>${value}</b></div>`).join("")}</div>`;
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
        lanes.push({ slug: d.slug, name: d.name, color: this._deviceColor(d), kind: "ev", hours, quarters: this._planQuarters(st.attributes) });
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

  // The quarters a charge plan per quarter hour (v0.128.0) charges in (ms);
  // null for a plan per hour.
  _planQuarters(a) {
    if (Number(a.planned_step_min) !== 15 || !Array.isArray(a.planned_quarters)) return null;
    return new Set(a.planned_quarters.map((x) => new Date(x).getTime()));
  }

  // A column's lane marks: one row per lane, empty where it has none. A
  // quarter's column takes its hour's mark, or its own from a plan per
  // quarter.
  _laneMarks(lanes, c) {
    if (!lanes.length) return "";
    const own = new Date(c.start).getTime();
    const ms = c.quarter ? new Date(own).setMinutes(0, 0, 0) : own;
    return `<span class="np-lanes">${lanes.map((l) => ((c.quarter && l.quarters ? l.quarters.has(own) : l.hours.get(ms) > 0)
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
}
