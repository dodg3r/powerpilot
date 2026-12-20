/*
 * PowerPilot panel part (v0.102.2): the solar panels' cards: what the
 * sun gave, its settings and the learnt forecast.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  HOUSE, PRICE, SOLAR_LEARNING,
} = await import(`./core.js${Q}`);

export class SolarPart {
  // Solar tab (v0.15.0): used at home today and the surplus ahead.
  _solarValueCard(t) {
    const house = this._hass.states[HOUSE];
    if (!house) return "";
    const h = house.attributes;
    const s = t.solarValue;
    const price = this._hass.states[PRICE];
    const unit = (price && price.attributes.unit_of_measurement) || "";
    const money = unit.split("/")[0] || "";
    const kr = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 2)}${money ? ` ${money}` : ""}` : "–");
    const kwh = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 1)} kWh` : "–");
    const today = h.solar_today || {};
    const tiles = [];
    if (h.has_grid) {
      tiles.push([s.usedToday, `${kwh(today.self_use_kwh)} · ${kr(today.self_use_value)}`]);
    }
    const sur = h.solar_surplus_today;
    if (sur && Number(sur.kwh) > 0) {
      tiles.push([s.surplus, s.surplusWorth.replace("{kwh}", this._num(Number(sur.kwh), 1))
        .replace("{sold}", kr(sur.export_value)).replace("{used}", kr(sur.self_use_value))]);
    }
    const buy = price ? Number(price.state) : NaN;
    const now = this._hasPrice(h.export_price) && Number.isFinite(buy)
      ? s.priceNow.replace("{buy}", this._priceText(buy, unit)).replace("{sell}", this._priceText(h.export_price, unit))
      : "";
    if (!tiles.length && !now) return "";
    return `
      <div class="card">
        <h2>${s.title}</h2>
        ${now ? `<p class="muted">${now}</p>` : ""}
        <div class="tiles">
          ${tiles.map(([label, value]) => `<div class="tile"><span>${label}</span><b>${value}</b></div>`).join("")}
        </div>
        <p class="muted small xp">${s.note}</p>
      </div>`;
  }

  // Solar tab (v0.99.0): the solar panels' settings in their own card,
  // last as on every device tab (the forecast correction was in the card
  // above).
  _solarSettingsCard(t) {
    if (!this._hass.states[SOLAR_LEARNING]) return "";
    const s = t.solarLearn;
    return `
      <div class="card">
        <h2>${t.hp.settingsTitle}</h2>
        ${this._group(s.group, `
        <div class="setting">
          <span class="setting-name">${s.switch}</span>
          ${this._switchButton(SOLAR_LEARNING, s.switch)}
        </div>`)}
      </div>`;
  }

  // Solar tab (v0.85.0): the forecast against what the panels produced,
  // the last 14 days, what was learnt and the switch for the correction.
  _solarLearnCard(t) {
    const house = this._hass.states[HOUSE];
    const L = house && house.attributes.solar_learning;
    if (!L) return "";
    const s = t.solarLearn;
    const kwh = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 1)} kWh` : "–");
    const days = (Array.isArray(L.recent) ? L.recent : []).slice(-14);
    let chart = "";
    if (days.length) {
      const top = Math.max(0.1, ...days.flatMap((d) => [Number(d.forecast) || 0, Number(d.actual) || 0])) * 1.1;
      const many = days.length > 7;
      const lang = (this._hass && this._hass.language) || "en";
      const dayName = (iso) => {
        const d = this._dateOf(String(iso).slice(0, 10));
        const wd = d.toLocaleDateString(lang, { weekday: "short" }).replace(/\.$/, "");
        const name = `${wd.charAt(0).toUpperCase()}${wd.slice(1)}`;
        return many ? `${name}<br>${d.getDate()}` : `${name} ${d.getDate()}`;
      };
      const cols = days.map((d) => {
        const f = Math.max(2, (Number(d.forecast) / top) * 100);
        const a = Math.max(2, (Number(d.actual) / top) * 100);
        return `
        <div class="hcol">
          <div class="hbody"><div class="hpos">
            <i class="hb slf" style="height:${f.toFixed(1)}%" title="${s.forecast} ${kwh(d.forecast)}"></i>
            <i class="hb sla" style="height:${a.toFixed(1)}%" title="${s.actual} ${kwh(d.actual)}"></i>
          </div></div>
          <span>${dayName(d.date)}</span>
        </div>`;
      }).join("");
      chart = `
        <div class="hchart${many ? " many" : ""}">${cols}</div>
        <div class="np-legend">
          <span><i class="dot slf"></i>${s.forecast}</span>
          <span><i class="dot sla"></i>${s.actual}</span>
        </div>`;
    }
    let verdict;
    if (!L.enabled) verdict = s.off;
    else if (!this._hasPrice(L.factor)) verdict = s.learning.replace("{n}", Math.max(1, Number(L.needs_days) || 1));
    else {
      const pct = Math.round((Number(L.factor) - 1) * 100);
      verdict = Math.abs(pct) < 3 ? s.right
        : pct > 0 ? s.low.replace("{pct}", this._num(pct, 0)) : s.high.replace("{pct}", this._num(-pct, 0));
    }
    // The learnt forecast only (v0.94.5, user: never the raw one).
    const tile = (label, corrected, raw) => {
      if (!this._hasPrice(raw)) return "";
      return `<div class="tile"><span>${label}</span><b>${kwh(this._hasPrice(corrected) ? corrected : raw)}</b></div>`;
    };
    const tiles = tile(s.today, L.today_corrected, L.today_raw) + tile(s.tomorrow, L.tomorrow_corrected, L.tomorrow_raw);
    return `
      <div class="card" data-part="solar-learn">
        <h2>${s.title}</h2>
        <p class="muted">${verdict}</p>
        ${chart}
        ${tiles ? `<div class="tiles">${tiles}</div>` : ""}
        <p class="muted small xp">${s.note}</p>
      </div>`;
  }
}
