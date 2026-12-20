/*
 * PowerPilot panel part (v0.102.2): picking a day (Today, Tomorrow, a
 * past day) and the price chart of a past day.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  DAYS_BACK, DAY_REFRESH_MS,
} = await import(`./core.js${Q}`);

export class DayPart {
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
}
