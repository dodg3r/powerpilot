/*
 * PowerPilot panel part (v0.102.2): the home battery's cards: plan
 * against outcome, its settings and mode, the inverter's own AI and what
 * PowerPilot learnt from it.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  PLAN, MODE, STRATEGY, PROFILE, PROFILE_STRATEGIES, LEARN_SETTINGS,
  SETTINGS,
} = await import(`./core.js${Q}`);
const { TEXT } = await import(`./text.js${Q}`);

export class BatteryPart {
  // ``onlyActual`` (v0.69.0, the inverter's own AI): what the battery
  // earned, without PowerPilot's plan.
  _historyCard(t, plan, onlyActual = false) {
    // Energy left in the battery at the end of a day counts at what it cost
    // to charge (v0.49.0; since v0.58.0 a running average across days,
    // ``stored_value`` / ``stored_value_plan``);
    // days from before v0.49.0 have neither and show their bare sums.
    const carry = (v, extra) => (this._hasPrice(v) && this._hasPrice(extra) ? Number(v) + Number(extra) : v);
    const days = (Array.isArray(plan.attributes.days) ? plan.attributes.days : []).slice(-14)
      .map((d) => ({ ...d, planned: onlyActual ? null : carry(d.planned, d.stored_value_plan), actual: carry(d.actual, d.stored_value) }));
    const h = t.hist;
    const title = onlyActual ? t.inv.historyTitle : t.history;
    if (!days.length) {
      return `<div class="card"><h2>${title}</h2><p class="muted">${t.historyEmpty}</p></div>`;
    }
    // Money: "kr" in Swedish for SEK (v0.45.0, the maintainer's wish).
    const raw = (plan.attributes.unit || "").split("/")[0];
    const money = raw === "SEK" && t === TEXT.sv ? "kr" : raw;
    const has = (v) => this._hasPrice(v);
    const values = days.flatMap((d) => [d.planned, d.actual]).filter(has).map(Number);
    const posTop = Math.max(0, ...values);
    const negTop = Math.max(0, ...values.map((v) => -v));
    // Positive savings grow up from the zero line, days that cost more
    // than they saved grow down from it; the space follows the largest of
    // each.
    const span = Math.max(0.01, posTop + negTop);
    const posShare = negTop > 0 ? Math.max(0.2, Math.min(0.8, posTop / span)) : 1;
    const many = days.length > 7;
    const digits = many ? 1 : 2;
    const amount = (v) => `${v < 0 ? "−" : ""}${this._num(Math.abs(v), digits)}`;
    const bar = (v, cls, side) => {
      if (!has(v)) return `<i class="hb ${cls} none"></i>`;
      const n = Number(v);
      if ((side === "pos") !== (n >= 0)) return `<i class="hb ${cls} none"></i>`;
      const top = side === "pos" ? posTop : negTop;
      const pct = top > 0 ? Math.max(2, (Math.abs(n) / top) * 100) : 2;
      const label = many && cls === "plan" ? "" : `<em>${amount(n)}</em>`;
      return `<i class="hb ${cls}${n < 0 ? " neg" : ""}" style="height:${pct.toFixed(1)}%"
        title="${cls === "plan" ? t.planned : t.actualSaving}: ${amount(n)} ${money}">${label}</i>`;
    };
    const lang = (this._hass && this._hass.language) || "en";
    const dayName = (iso) => {
      const d = this._dateOf(String(iso).slice(0, 10));
      const wd = d.toLocaleDateString(lang, { weekday: "short" }).replace(/\.$/, "");
      const name = `${wd.charAt(0).toUpperCase()}${wd.slice(1)}`;
      return many ? `${name}<br>${d.getDate()}` : `${name} ${d.getDate()}`;
    };
    // Today is not over yet (v0.57.0): its bars grow until midnight.
    const now = new Date();
    const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const cols = days.map((d) => `
      <div class="hcol${String(d.date).slice(0, 10) === todayIso ? " today" : ""}">
        <div class="hbody"><div class="hpos" style="height:${(posShare * 100).toFixed(1)}%">${bar(d.planned, "plan", "pos")}${bar(d.actual, "out", "pos")}</div>
        ${negTop > 0 ? `<div class="hneg" style="height:${((1 - posShare) * 100).toFixed(1)}%">${bar(d.planned, "plan", "neg")}${bar(d.actual, "out", "neg")}</div>` : ""}</div>
        <span>${dayName(d.date)}${String(d.date).slice(0, 10) === todayIso ? `<small class="hnow">${h.inProgress}</small>` : ""}</span>
      </div>`).join("");
    const sum = (k) => days.reduce((acc, d) => acc + (has(d[k]) ? Number(d[k]) : 0), 0);
    const anyOf = (k) => days.some((d) => has(d[k]));
    const total = (k) => {
      if (!anyOf(k)) return "<b>–</b>";
      const v = sum(k);
      if (Math.abs(v) < 0.005) return `<b>${this._num(0, 2)} ${money}</b>`;
      return v > 0
        ? `<b><small>${h.saved}</small>${this._num(v, 2)} ${money}</b>`
        : `<b class="loss"><small>${h.cost}</small>${this._num(-v, 2)} ${money}</b>`;
    };
    // Outcome against plan: a share when the plan expected a saving and the
    // outcome saved too, how much better or worse when both cost. Since
    // v0.57.0 a plan near zero or an outcome on the other side of the line
    // shows "–": a share of those means nothing (-278 % on 1 December 2026).
    const planned = sum("planned");
    const actual = sum("actual");
    let versus = "<b>–</b>";
    const opposite = (planned > 0 && actual < -0.005) || (planned < 0 && actual > 0.005);
    if (anyOf("planned") && anyOf("actual") && Math.abs(planned) >= 0.05 && !opposite) {
      if (planned >= 0.05) {
        const pct = Math.round((actual / planned) * 100);
        versus = `<b${pct < 0 ? ' class="loss"' : ""}><small>${h.share}</small>${this._num(pct, 0)} %</b>`;
      } else {
        const diff = actual - planned;
        versus = Math.abs(diff) < 0.005
          ? `<b>${h.same}</b>`
          : `<b${diff < 0 ? ' class="loss"' : ""}><small>${diff > 0 ? h.better : h.worse}</small>${this._num(Math.abs(diff), 2)} ${money}</b>`;
      }
    }
    const period = h.days.replace("{n}", days.length);
    return `
      <div class="card">
        <h2>${title}</h2>
        <div class="hchart${many ? " many" : ""}${negTop > 0 ? " split" : ""}">${cols}</div>
        <div class="np-legend">
          ${onlyActual ? "" : `<span><i class="dot hplan"></i>${t.planned}</span>`}
          <span><i class="dot hout"></i>${t.actualSaving}</span>
          ${negTop > 0 ? `<span><i class="dot hneg-dot"></i>${h.below}</span>` : ""}
        </div>
        <div class="stats hstats">
          ${onlyActual ? "" : `<div><span>${t.planned} · ${period}</span>${total("planned")}</div>`}
          <div><span>${t.actualSaving} · ${period}</span>${total("actual")}</div>
          ${onlyActual ? "" : `<div><span>${h.versus}</span>${versus}</div>`}
        </div>
        <p class="muted small xp">${onlyActual ? t.inv.historyNote : t.historyNote}</p>
      </div>`;
  }

  /* ---------- planner settings ---------- */

  // The battery's settings in one card (v0.98.0, were three): its mode,
  // the strategy and its own numbers, and the planner's. v0.99.0: the
  // strategy is picked here (was on the Settings tab) and the wear cost
  // sits with the planner, shown while the strategy in use sells (under
  // the inverter's own AI: the profile's compared strategy). The inverter's
  // own AI keeps its own card.
  _settingsCard(t) {
    const g = t.groups;
    const st = this._hass.states[MODE];
    const strat = this._hass.states[STRATEGY];
    const options = st ? (st.attributes.options || []).filter((o) => t.modes[o]) : [];
    const used = this._plannedStrategy();
    const rows = SETTINGS.filter((def) => !def.strategies || (def.key === "wearCost" && def.strategies.includes(used)))
      .map((def) => this._settingRow(t, def)).join("");
    const srows = strat ? SETTINGS.filter((def) => def.strategies && def.key !== "wearCost" && def.strategies.includes(strat.state))
      .map((def) => this._settingRow(t, def)).join("") : "";
    const picks = strat ? (strat.attributes.options || []).filter((o) => t.strategies[o]) : [];
    return `
      <div class="card">
        <h2>${t.hp.settingsTitle}</h2>
        ${this._inverter() || !st ? "" : this._group(g.mode, `<div class="setting-block">
          <div class="segmented">
          ${options.map((o) => `<button data-mode="${o}" class="${st.state === o ? "on" : ""}">${t.modes[o]}</button>`).join("")}
          </div>
          <p class="muted small xp">${t.modeNote}</p></div>`)}
        ${strat ? this._group(g.strategy, `<div class="setting-block">
          <div class="segmented">
          ${picks.map((o) => `<button data-select-entity="${STRATEGY}" data-option="${o}" class="${strat.state === o ? "on" : ""}">${t.strategies[o]}</button>`).join("")}
          </div>
          <p class="muted small xp">${t.aiNote}</p>
          <p class="muted small xp">${t.strategyNotes[strat.state] || t.strategyNotes.self_use}</p>
        </div>${srows}
        <p class="muted small xp">${t.strategyRead}</p>`) : ""}
        ${this._group(g.planner, rows, "planner")}
        <p class="muted small xp">${t.settingsNote}</p>
      </div>`;
  }

  // The strategy the battery is planned with: the picked one, or under the
  // inverter's own AI the strategy its profile is compared with (v0.99.0).
  _plannedStrategy() {
    const strat = this._hass.states[STRATEGY];
    if (!strat) return null;
    if (strat.state !== "inverter") return strat.state;
    const l = this._learning();
    const profiles = l && Array.isArray(l.profiles) ? l.profiles : [];
    const current = profiles.find((p) => p.id === (l && l.profile));
    return current ? current.strategy : null;
  }

  _modeCard(t) {
    const st = this._hass.states[MODE];
    if (!st) return "";
    // The inverter's own AI (v0.69.0): Read, with the user's profiles.
    if (this._inverter()) return this._inverterCard(t);
    const options = (st.attributes.options || []).filter((o) => t.modes[o]);
    return `
      <div class="card">
        <h2>${t.modeTitle}</h2>
        <div class="segmented">
          ${options.map((o) => `
            <button data-mode="${o}" class="${st.state === o ? "on" : ""}">${t.modes[o]}</button>`).join("")}
        </div>
        <p class="muted small xp">${t.modeNote}</p>
      </div>`;
  }

  // The inverter's own AI runs the battery (v0.69.0, was Shadow since
  // v0.44.0)?
  _inverter() {
    const strat = this._hass && this._hass.states[STRATEGY];
    return !!strat && strat.state === "inverter";
  }

  _learning() {
    const plan = this._hass && this._hass.states[PLAN];
    const l = plan && plan.attributes.inverter_learning;
    return l && typeof l === "object" ? l : null;
  }

  // Money: "kr" in Swedish for SEK, as plan against outcome.
  _money(t) {
    const plan = this._hass.states[PLAN];
    const raw = ((plan && plan.attributes.unit) || "").split("/")[0];
    return raw === "SEK" && t === TEXT.sv ? "kr" : raw;
  }

  // The inverter's own AI (v0.69.0): PowerPilot only reads the battery.
  // The user's profiles name the inverter's modes (inverters name them
  // differently) and pick the strategy each is compared with; the
  // profile in use is a select entity, the rest goes over the websocket
  // (PowerPilot's own settings). The form's state lives in
  // this._profileEdit, and while it is open nothing redraws the page.
  _inverterCard(t) {
    const v = t.inv;
    const l = this._learning();
    const profiles = l && Array.isArray(l.profiles) ? l.profiles : [];
    const current = profiles.find((p) => p.id === (l && l.profile));
    const ed = this._profileEdit;
    let tools = `
        <div class="wipe-actions start">
          ${current ? `<button class="link-btn" data-prof="edit">${v.edit}</button>` : ""}
          <button class="link-btn" data-prof="new">${v.add}</button>
        </div>`;
    if (ed) {
      const off = ed.busy ? " disabled" : "";
      tools = `
        <div class="prof-edit">
          <h3>${ed.id ? v.editTitle : v.addTitle}</h3>
          <label class="wipe-field">
            <span>${v.name}</span>
            <input type="text" data-prof-name maxlength="40" autocomplete="off" value="${this._esc(ed.name)}" placeholder="${this._esc(v.namePlaceholder)}"${off}>
          </label>
          <p class="muted small">${v.nameNote}</p>
          <span class="setting-name block">${v.compareWith}</span>
          <div class="segmented">
            ${PROFILE_STRATEGIES.map((o) => `
              <button data-prof-strategy="${o}" class="${ed.strategy === o ? "on" : ""}"${off}>${t.strategies[o]}</button>`).join("")}
          </div>
          ${ed.error ? `<p class="wipe-result err">${this._esc(ed.error)}</p>` : ""}
          <div class="wipe-actions">
            ${ed.id && profiles.length > 1 ? `<button class="wipe-cancel" data-prof="remove"${off}>${ed.sure ? v.removeSure : v.remove}</button>` : ""}
            <button class="wipe-cancel" data-prof="cancel"${off}>${v.cancel}</button>
            <button class="wipe-btn primary" data-prof="save"${off}>${v.save}</button>
          </div>
          ${ed.id && profiles.length > 1 ? `<p class="muted small">${v.removeNote}</p>` : ""}
        </div>`;
    }
    // The settings the compared strategy uses (the reserve; v0.99.0: the
    // wear cost is in the planner settings).
    const rows = current
      ? SETTINGS.filter((def) => def.strategies && def.key !== "wearCost" && def.strategies.includes(current.strategy))
        .map((def) => this._settingRow(t, def)).join("")
      : "";
    return `
      <div class="card">
        <h2>${v.title}</h2>
        <p class="muted small">${v.intro}</p>
        <span class="setting-name block">${v.profile}</span>
        <div class="segmented">
          ${profiles.map((p) => `
            <button data-select-entity="${PROFILE}" data-option="${this._esc(p.name)}" class="${p.id === (l && l.profile) ? "on" : ""}">${this._esc(p.name)}</button>`).join("")}
        </div>
        ${current ? `<p class="muted small">${v.comparedWith.replace("{strategy}", `<b>${t.strategies[current.strategy] || current.strategy}</b>`)}</p>` : ""}
        ${tools}
        <p class="muted small">${v.note}</p>
        ${rows}
      </div>`;
  }

  _wireProfiles() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-prof]").forEach((node) => {
      node.addEventListener("click", () => this._profileAction(node.dataset.prof));
    });
    root.querySelectorAll("[data-prof-strategy]").forEach((node) => {
      node.addEventListener("click", () => {
        if (!this._profileEdit) return;
        this._profileEdit.strategy = node.dataset.profStrategy;
        root.querySelectorAll("[data-prof-strategy]").forEach((b) => b.classList.toggle("on", b === node));
      });
    });
    const name = root.querySelector("[data-prof-name]");
    if (name) name.addEventListener("input", () => { if (this._profileEdit) this._profileEdit.name = name.value; });
  }

  async _profileAction(action) {
    const t = this._t();
    const v = t.inv;
    const l = this._learning();
    const profiles = l && Array.isArray(l.profiles) ? l.profiles : [];
    const current = profiles.find((p) => p.id === (l && l.profile));
    const redraw = () => { this._key = ""; this._render(); };
    if (action === "new") {
      this._profileEdit = { id: null, name: "", strategy: "profit", busy: false, error: "" };
      return redraw();
    }
    if (action === "edit" && current) {
      this._profileEdit = { id: current.id, name: current.name, strategy: current.strategy, busy: false, error: "" };
      return redraw();
    }
    if (action === "cancel") {
      this._profileEdit = null;
      return redraw();
    }
    const ed = this._profileEdit;
    if (!ed) return;
    let msg;
    if (action === "remove") {
      if (!ed.sure) {
        ed.sure = true;
        return redraw();
      }
      msg = { action: "remove", profile: ed.id };
    } else if (action === "save") {
      if (!ed.name.trim()) {
        ed.error = v.errors.name;
        return redraw();
      }
      msg = ed.id
        ? { action: "update", profile: ed.id, name: ed.name, strategy: ed.strategy }
        : { action: "add", name: ed.name, strategy: ed.strategy };
    } else {
      return;
    }
    ed.busy = true;
    ed.error = "";
    redraw();
    try {
      const res = await this._hass.callWS({ type: "powerpilot/inverter_profiles", ...msg });
      // A new profile is the one in use: it was made for the mode the
      // inverter runs now.
      if (msg.action === "add" && res && res.profile) {
        await this._hass.callWS({ type: "powerpilot/inverter_profiles", action: "select", profile: res.profile.id });
      }
      this._profileEdit = null;
    } catch (err) {
      ed.busy = false;
      ed.error = v.errors[err && err.message] || v.errors.failed;
    }
    redraw();
  }

  // What PowerPilot learnt from the inverter's AI (v0.69.0): per hour what
  // it did against PowerPilot's own decision, in money, and suggested
  // settings once there are enough hours. Also shown with PowerPilot's own
  // strategy, from the lessons kept.
  _learningCard(t) {
    const l = this._learning();
    const inverter = this._inverter();
    if (!l || (!inverter && !l.hours)) return "";
    const v = t.inv;
    const money = this._money(t);
    const amount = (n) => `${this._num(Math.abs(Number(n) || 0), 2)} ${money}`;
    const signed = (n) => `${Number(n) < 0 ? "−" : "+"}${amount(n)}`;
    const lines = [];
    if (!l.hours) {
      lines.push(`<p class="muted">${v.noLessons}</p>`);
    } else {
      if (l.today_hours) {
        const key = l.today_gain_kr >= 0.005 ? "todayBetter" : (l.today_gain_kr <= -0.005 ? "todayWorse" : "todaySame");
        lines.push(`<p>${v[key].replace("{amount}", `<b>${amount(l.today_gain_kr)}</b>`).replace("{hours}", l.today_hours)}</p>`);
      }
      const key = l.gain_kr >= 0.005 ? "totalBetter" : (l.gain_kr <= -0.005 ? "totalWorse" : "totalSame");
      lines.push(`<p>${v[key].replace("{amount}", `<b>${amount(l.gain_kr)}</b>`)
        .replace("{days}", l.days).replace("{hours}", l.hours)}</p>`);
      if (l.same_share !== null && l.same_share !== undefined) {
        lines.push(`<p class="muted small">${v.same.replace("{share}", this._num(Math.round(l.same_share * 100), 0))}</p>`);
      }
    }
    const clock = (hours) => (hours || []).map((h) => String(h).padStart(2, "0")).join(", ");
    const patterns = (l.patterns || []).slice(0, 5).map((p) => `
        <div class="learn-row">
          <div>
            <b>${v.patterns[p.pattern] || p.pattern}</b>
            <small>${v.patternHours.replace("{hours}", p.hours).replace("{clock}", clock(p.clock_hours))}${p.quarter_hours ? ` · ${v.quarterHours.replace("{n}", p.quarter_hours)}` : ""}</small>
          </div>
          <b class="${p.kr < 0 ? "loss" : "gain"}">${signed(p.kr)}</b>
        </div>`).join("");
    let state = "";
    if (l.state !== "ready" && l.hours) {
      state = `<p class="muted small">${v.needData.replace("{hours}", l.current_hours).replace("{need}", l.need_hours)
        .replace("{days}", l.current_days).replace("{needDays}", l.need_days)}</p>`;
    } else if (l.state === "ready" && !(l.suggestions || []).length) {
      state = `<p class="muted small">${v.noSuggestions}</p>`;
    }
    const value = (s, x) => (s.setting === "strategy" ? (t.strategies[x] || x) : this._num(Number(x), s.setting === "max_cycles" ? 1 : 2));
    const suggestions = (l.suggestions || []).map((s, i) => `
        <div class="learn-row suggest">
          <div>
            <b>${v.suggest[s.setting] || s.setting}: ${value(s, s.current)} → ${value(s, s.value)}</b>
            <small>${(v.why[s.pattern] || "").replace("{amount}", amount(s.kr)).replace("{hours}", s.hours)}</small>
          </div>
          <button class="wipe-btn primary" data-learn-apply="${i}">${v.apply}</button>
        </div>`).join("");
    return `
      <div class="card">
        <h2>${v.learnTitle}</h2>
        ${!inverter && l.profile_name ? `<p class="muted small">${v.fromProfile.replace("{name}", `<b>${this._esc(l.profile_name)}</b>`)}</p>` : ""}
        ${lines.join("")}
        ${patterns ? `<div class="learn-list">${patterns}</div>` : ""}
        ${suggestions ? `<h3>${v.suggestTitle}</h3><div class="learn-list">${suggestions}</div>` : ""}
        ${state}
        <p class="muted small xp">${v.learnNote}</p>
      </div>`;
  }

  // A suggestion is applied only when the user taps it (v0.69.0): one of
  // PowerPilot's own settings, never the battery.
  async _applySuggestion(index) {
    const l = this._learning();
    const s = l && (l.suggestions || [])[index];
    if (!s || !this._hass) return;
    if (s.setting === "strategy") {
      if (this._inverter() && l.profile) {
        await this._hass.callWS({ type: "powerpilot/inverter_profiles", action: "update", profile: l.profile, strategy: s.value });
      } else {
        await this._selectOption(STRATEGY, s.value);
      }
      return;
    }
    const entityId = LEARN_SETTINGS[s.setting];
    if (!entityId || !this._hass.states[entityId]) return;
    await this._hass.callService("number", "set_value", { entity_id: entityId, value: s.value });
  }

  // Only PowerPilot's own mode entity, only the modes it offers.
  async _setMode(option) {
    const st = this._hass && this._hass.states[MODE];
    if (!st || st.state === option || !(st.attributes.options || []).includes(option)) return;
    await this._hass.callService("select", "select_option", { entity_id: MODE, option });
  }

  /* ---------- plan against outcome ---------- */
}
