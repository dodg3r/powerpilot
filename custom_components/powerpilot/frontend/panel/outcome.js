/*
 * PowerPilot panel part (v0.92.0): plan against outcome for the whole house
 * per day (the Overview's `_outcomeCard`, `powerpilot/outcome`) and the
 * Settings tab's health card (`_healthCard`, `powerpilot/health`).
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const { DAY_REFRESH_MS } = await import(`./core.js${Q}`);

// The health is asked again every minute while Settings or the Overview is
// open.
const HEALTH_REFRESH_MS = 60000;

export class OutcomePart {
  // ---------- Plan against outcome (v0.92.0) ----------

  // The day picked in Energy statistics (today when none), from
  // `powerpilot/outcome`: the day log's finished hours.
  _outcomeCard(t) {
    const o = t.dayOutcome;
    const day = this._day || this._isoDay(new Date());
    this._loadOutcome(day);
    const entry = (this._outcomes || {})[day];
    const label = this._day ? this._dayLabel(t) : o.today;
    const head = `<div class="price-head"><h2>${o.title}</h2><span class="muted small">${this._esc(label)}</span></div>`;
    if (!entry || (entry.loading && !entry.data)) return `<div class="card">${head}<p class="muted">${o.loading}</p></div>`;
    if (entry.error) return `<div class="card">${head}<p class="muted">${o.failed}</p></div>`;
    const data = entry.data || {};
    if (!data.hours) {
      return `<div class="card">${head}<p class="muted">${o.none}</p><p class="muted small xp">${o.note}</p></div>`;
    }
    const kr = this._money(t);
    const money = (v) => `${this._num(v, 2)} ${kr}`;
    const kwh = (v) => `${this._num(v, 1)} kWh`;
    // A charger: its kWh, the cost under it.
    const both = (e, m) => `${this._esc(kwh(e))}<span class="oc-sub">${this._esc(money(m))}</span>`;
    const rows = [];
    if (data.battery) rows.push([o.battery, money(data.battery.planned), money(data.battery.actual), data.battery.actual - data.battery.planned]);
    if (data.solar) rows.push([o.solar, kwh(data.solar.planned), kwh(data.solar.actual), null]);
    if (data.house) rows.push([o.house, kwh(data.house.planned), kwh(data.house.actual), null]);
    (data.devices || []).forEach((d) => {
      if (d.kind === "ev_charger") {
        const planned = d.plan_unknown ? this._esc(o.needUnknown) : d.planned_kwh === null || d.planned_kwh === undefined
          ? this._esc(o.noPlan) : both(d.planned_kwh, d.planned_cost);
        rows.push([d.name, planned, both(d.kwh, d.cost), null, true]);
      } else if (d.kind === "heat_pump" && (d.eco_planned || d.eco_held)) {
        rows.push([d.name, o.eco.replace("{n}", d.eco_planned),
          d.eco_known ? o.ecoHeld.replace("{n}", d.eco_held) : o.ecoUnknown, null]);
      }
    });
    const table = rows.length ? `
      <div class="oc-table">
        <span></span><span class="oc-col">${o.col.planned}</span><span class="oc-col">${o.col.actual}</span>
        ${rows.map(([name, planned, actual, diff, html]) => `
          <span class="oc-name">${this._esc(name)}</span>
          <span class="oc-val">${html ? planned : this._esc(planned)}</span>
          <span class="oc-val${diff === null ? "" : diff >= 0 ? " oc-plus" : " oc-minus"}">${html ? actual : this._esc(actual)}</span>`).join("")}
      </div>` : "";
    const reasons = (data.reasons || []).map((r) => {
      const key = r.hours === 1 && o.reasons[`${r.code}_one`] ? `${r.code}_one` : r.code;
      const text = (o.reasons[key] || r.code)
        .replace("{kwh}", r.kwh === undefined ? "" : this._num(r.kwh, 1))
        .replace("{hours}", r.hours === undefined ? "" : r.hours)
        .replace("{name}", r.name || "");
      const value = typeof r.money === "number" && Math.abs(r.money) >= 0.005
        ? `<span class="oc-money ${r.money >= 0 ? "oc-plus" : "oc-minus"}">${r.money >= 0 ? "+" : "−"}${this._num(Math.abs(r.money), 2)} ${kr}</span>`
        : "";
      return `<div class="oc-reason"><span>${this._esc(text)}</span>${value}</div>`;
    }).join("");
    return `
      <div class="card">
        ${head}
        ${table}
        <h3 class="oc-why">${o.why}</h3>
        ${reasons ? `<div class="oc-reasons">${reasons}</div>` : `<p class="muted">${o.followed}</p>`}
        <p class="muted small xp">${o.note}</p>
      </div>`;
  }

  async _loadOutcome(day) {
    this._outcomes = this._outcomes || {};
    const known = this._outcomes[day];
    if (known && (known.loading || Date.now() - known.at < DAY_REFRESH_MS)) return;
    this._outcomes[day] = { ...(known || {}), loading: true, at: Date.now() };
    let entry;
    try {
      const data = await this._hass.callWS({ type: "powerpilot/outcome", date: day });
      entry = { data, at: Date.now() };
    } catch (err) {
      entry = { error: true, at: Date.now() };
    }
    this._outcomes[day] = entry;
    if (this._tab === "overview") {
      this._key = "";
      this._render();
    }
  }

  // ---------- Health (v0.92.0) ----------

  // What is wrong now (`powerpilot/health`): picked entities missing or
  // unavailable, prices, the weather forecast, phones, stalled meters and
  // parts of PowerPilot that keep failing.
  _healthCard(t) {
    const h = t.health;
    this._loadHealth();
    const state = this._health;
    let body;
    if (!state || (state.loading && !state.findings)) body = `<p class="muted">${h.loading}</p>`;
    else if (state.error) body = `<p class="muted">${h.failed}</p>`;
    else if (!state.findings.length) body = `<p class="health-ok"><span class="dot" style="background:var(--evsc-sys-green)"></span>${h.ok}</p>`;
    else body = `<div class="health-list">${state.findings.map((f) => this._healthRow(t, f)).join("")}</div>`;
    return `
      <div class="card">
        <h2>${h.title}</h2>
        ${body}
        <p class="muted small xp">${h.note}</p>
      </div>`;
  }

  // One line on top of the Overview while something is wrong (v0.118.0),
  // nothing at all else; a tap opens the health card.
  _healthLine(t) {
    this._loadHealth();
    const findings = (this._health && this._health.findings) || [];
    if (!findings.length) return "";
    const h = t.health;
    const red = findings.some((f) => f.level === "error");
    const text = findings.length === 1 ? h.lineOne : h.line.replace("{n}", findings.length);
    return `
      <button class="health-line" data-health-line>
        <span class="dot" style="background:var(--evsc-sys-${red ? "red" : "orange"})"></span>
        <span>${text}</span><span class="health-go" aria-hidden="true">›</span>
      </button>`;
  }

  _wireHealthLine() {
    const line = this.shadowRoot.querySelector("[data-health-line]");
    if (!line) return;
    line.addEventListener("click", () => {
      this._tab = "settings";
      this._setupGroup = "maintenance";
      this._remember();
      this._key = "";
      this._render();
    });
  }

  _healthRow(t, f) {
    const h = t.health;
    const lang = (this._hass && this._hass.language) || "en";
    const devices = Object.fromEntries(this._devices().map((d) => [d.slug, d.name]));
    const nameOf = (id) => {
      const st = id && this._hass.states[id];
      return (st && st.attributes.friendly_name) || id || "";
    };
    const when = (iso) => {
      const d = new Date(iso);
      if (isNaN(d)) return "";
      const time = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
      if (this._isoDay(d) === this._isoDay(new Date())) return time;
      return `${d.toLocaleDateString(lang, { day: "numeric", month: "short" })} ${time}`;
    };
    const device = f.device && devices[f.device] ? h.onDevice.replace("{device}", devices[f.device]) : "";
    let area = "";
    if (f.code === "failing") {
      const [key, rest] = String(f.area).split(":");
      area = (h.areas[key] || f.area)
        .replace("{device}", devices[rest] || rest || "")
        .replace("{service}", rest ? `notify.${rest}` : "");
    }
    const code = f.code === "entity_unavailable" && f.state === "unknown" ? "entity_unknown" : f.code;
    const [title, detail] = h[code] || [f.code, ""];
    const fill = (s) => s
      .replace("{name}", this._esc(nameOf(f.entity)))
      .replace("{entity}", this._esc(f.entity || ""))
      .replace("{device}", this._esc(device))
      .replace("{since}", when(f.since))
      .replace("{service}", this._esc(f.service || ""))
      .replace("{part}", this._esc((h.parts || {})[f.part] || f.part || ""))
      .replace("{entities}", this._esc((f.entities || []).join(", ")))
      .replace("{phases}", this._esc((f.phases || []).join(", ")))
      .replace("{unit}", this._esc(f.unit || ""))
      .replace("{needs}", this._esc(f.needs || ""))
      .replace("{kwh}", typeof f.kwh === "number" ? this._num(f.kwh, 1) : "")
      .replace("{area}", this._esc(area.charAt(0).toUpperCase() + area.slice(1)))
      .replace("{count}", f.count || "")
      .replace("{error}", this._esc(f.error || ""));
    const color = f.level === "error" ? "var(--evsc-sys-red)" : "var(--evsc-sys-orange)";
    return `
      <div class="health-row">
        <span class="dot" style="background:${color}"></span>
        <div>
          <div class="health-title">${fill(title)}</div>
          <div class="muted small">${fill(detail)}</div>
        </div>
      </div>`;
  }

  async _loadHealth() {
    const known = this._health;
    if (known && (known.loading || Date.now() - known.at < HEALTH_REFRESH_MS)) return;
    this._health = { ...(known || {}), loading: true, at: Date.now() };
    let next;
    try {
      const data = await this._hass.callWS({ type: "powerpilot/health" });
      next = { findings: data.findings || [], at: Date.now() };
    } catch (err) {
      next = { error: true, at: Date.now() };
    }
    const changed = JSON.stringify(next.findings || next.error) !== JSON.stringify(known && (known.findings || known.error));
    this._health = next;
    if (["settings", "overview"].includes(this._tab) && changed) {
      this._key = "";
      // Not under a finger on a chart or an open dropdown.
      if (this._held()) this._pending = true;
      else this._render();
    }
  }
}
