/*
 * PowerPilot panel part (v0.92.0): The monthly report: the month calendar,
 * the year view and the Simple view's month card.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  MONTH,
} = await import(`./core.js${Q}`);

export class MonthPart {
  // The monthly report (v0.85.0): what PowerPilot saved per device in a
  // month. This month comes from the sensor, earlier months from
  // `powerpilot/month`.
  _monthReport() {
    const st = this._hass.states[MONTH];
    // Without a month while PowerPilot starts again (unavailable).
    if (!st || !st.attributes.month) return null;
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

}
