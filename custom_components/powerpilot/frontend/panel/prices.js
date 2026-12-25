/*
 * PowerPilot panel part (v0.92.0): the Overview's price card: its columns
 * from the prices and the battery plan, Buy / Spot, the 15 min view and
 * the two-day price card (v0.102.2: the chart drawer is in chart.js, a
 * past day in day.js, energy statistics in energy.js).
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  PRICE, RESOLUTION, PRICE_BASIS, buyPriceAt,
} = await import(`./core.js${Q}`);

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

  // The price now as the charts show it, or null: buy or spot, the
  // quarter's own in the 15 min view (v0.65.0). From the price sensor, not
  // the day shown (v0.94.3: Tomorrow has no column for now).
  _nowPrice(price, quarter = false) {
    if (this._spotMode()) return this._spotNow(price, quarter);
    if (!price) return null;
    const q = price.attributes.quarter_price;
    if (quarter && this._hasPrice(q)) return Number(q);
    return this._buyNow(price);
  }

  // The hour's buy price now, the same figure as in the charts (v0.121.0).
  _buyNow(price) {
    return buyPriceAt(price, this._hourStart());
  }

  // The price now, large at a chart card's top right.
  _nowPriceTag(price, unit, quarter = false) {
    const now = this._nowPrice(price, quarter);
    const tone = this._priceTone(price, !!quarter && this._hasPrice(price.attributes.quarter_price), this._spotMode());
    return `<div class="price-now"><b class="${tone}">${now === null ? "–" : this._num(now, 2)}</b> ${unit}</div>`;
  }

  // A device's plan card's heading (v0.119.0): its title and the price now
  // as on the price card. The plan charts are per hour, so the hour's;
  // ``quarter``: a charge plan per quarter hour (v0.128.0).
  _planHead(title, quarter = false) {
    const price = this._hass.states[PRICE];
    const unit = (price && price.attributes.unit_of_measurement) || "";
    return `<div class="price-head"><h2>${title}</h2>${price ? this._nowPriceTag(price, unit, quarter) : ""}</div>`;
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
          ${this._laneMarks(lanes, c)}`;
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
          ${this._nowPriceTag(price, unit, quarters)}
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

}
