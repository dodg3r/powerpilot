/*
 * PowerPilot panel part (v0.92.0): The device tabs' cards: plan against
 * outcome, settings rows, the heat pump's and the EV charger's settings and
 * plans, cars, the main fuse, the automation card and the solar cards.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  HOUSE, PRICE, DAYS, GUEST_CAR, FUSE, PLAN,
  MODE, STRATEGY, PROFILE, AUTO_MODE_KEY, COVERS_EV, DEBUG_LOG,
  NOTIFY_PREFIX, NOTIFY_EVENTS, LIVE_PREFIX, LIVE_SWITCHES, SETTINGS, DEVICE_COLORS, DEVICE_ICONS, SELECTS_OWN,
  CEILING, GREEN_LINE, SPOT_CEILING, SPOT_GREEN_LINE, VIEW_LOCK, SOLAR_LEARNING,
} = await import(`./core.js${Q}`);
const { TEXT } = await import(`./text.js${Q}`);

export class DevicesPart {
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
        ${this._group(g.planner, rows)}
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

  // One planner setting with − / + (PowerPilot's own number entity).
  _settingRow(t, def) {
    const st = this._hass.states[def.id];
    if (!st) return "";
    const off = def.offAtZero && Number(st.state) === 0;
    const value = off ? t.greenLineOff : this._hasPrice(st.state) ? this._num(Number(st.state), def.digits) : "–";
    const unit = off ? "" : st.attributes.unit_of_measurement || "";
    return `
      <div class="setting">
        <span class="setting-name">${t.setting[def.key]}</span>
        <div class="stepper">
          <button data-entity="${def.id}" data-step="-1" aria-label="−">−</button>
          <b>${value}${unit ? ` <small>${unit}</small>` : ""}</b>
          <button data-entity="${def.id}" data-step="1" aria-label="+">+</button>
        </div>
      </div>`;
  }

  // One step up or down, rounded to the step's decimals (0.01 steps add
  // float noise), kept inside min / max. Only PowerPilot's own settings.
  async _stepSetting(entityId, direction) {
    if (!this._hass || !([CEILING, GREEN_LINE, SPOT_CEILING, SPOT_GREEN_LINE].includes(entityId) || SETTINGS.some((x) => x.id === entityId) || this._isHpSetting(entityId, "number"))) return;
    const st = this._hass.states[entityId];
    if (!st) return;
    const current = Number(st.state);
    if (!Number.isFinite(current)) return;
    const step = Number(st.attributes.step || 1);
    const min = Number(st.attributes.min ?? current);
    const max = Number(st.attributes.max ?? current);
    const decimals = (String(step).split(".")[1] || "").length;
    const next = Math.min(max, Math.max(min, Number((current + direction * step).toFixed(decimals))));
    if (next === current) return;
    await this._hass.callService("number", "set_value", { entity_id: entityId, value: next });
  }

  /* ---------- heat pump schedule (v0.9.0) ---------- */

  _stepper(t, entityId, digits) {
    const st = this._hass.states[entityId];
    if (!st) return "–";
    const value = this._hasPrice(st.state) ? this._num(Number(st.state), digits) : "–";
    const unit = st.attributes.unit_of_measurement || "";
    return `
      <div class="stepper">
        <button data-entity="${entityId}" data-step="-1" aria-label="−">−</button>
        <b>${value}${unit ? ` <small>${unit}</small>` : ""}</b>
        <button data-entity="${entityId}" data-step="1" aria-label="+">+</button>
      </div>`;
  }

  _segmented(entityId, labels) {
    const st = this._hass.states[entityId];
    if (!st) return "";
    const options = (st.attributes.options || []).filter((o) => labels[o]);
    return `
      <div class="segmented">
        ${options.map((o) => `
          <button data-select-entity="${entityId}" data-option="${o}" class="${st.state === o ? "on" : ""}">${this._eco(labels[o])}</button>`).join("")}
      </div>`;
  }

  _switchButton(entityId, label, tone) {
    const st = this._hass.states[entityId];
    const on = st && st.state === "on";
    return `<button class="toggle ${on ? "on" : ""}${tone ? ` tone-${tone}` : ""}" data-toggle="${entityId}" role="switch"
      aria-checked="${on}" aria-label="${this._esc(label)}" ${st ? "" : "disabled"}><i></i></button>`;
  }

  _timeSelect(entityId, label) {
    const st = this._hass.states[entityId];
    if (!st) return "";
    return `<select class="time" data-time-entity="${entityId}" aria-label="${this._esc(label)}">
      ${(st.attributes.options || []).map((o) => `<option ${o === st.state ? "selected" : ""}>${o}</option>`).join("")}
    </select>`;
  }

  // Run hours are used only when Control turns the heat pump on / off
  // (v0.41.0); with Eco only it runs every hour.
  _hpUsesSchedule(d) {
    const ctype = this._hass.states[this._hpId(d, "select", "control_type")];
    return !ctype || ["onoff", "both"].includes(ctype.state);
  }

  // A group of settings in one box with a small heading (v0.98.0); an
  // empty group is left out.
  _group(title, body) {
    return body.trim() ? `<div class="setting-group"><h3 class="group-title">${title}</h3>${body}</div>` : "";
  }

  // v0.98.0: the settings in groups (mode and control, schedule, outdoor
  // temperature, Eco); what is not in use is left out.
  _hpSettingsCard(t, d) {
    const h = t.hp;
    const g = t.groups;
    const sched = this._hass.states[this._hpId(d, "select", "schedule_mode")];
    const manual = sched && sched.state === "manual";
    const ctype = this._hass.states[this._hpId(d, "select", "control_type")];
    const onoffOnly = ctype && ctype.state === "onoff";
    const usesSchedule = this._hpUsesSchedule(d);
    const limitSw = this._hpId(d, "switch", "outdoor_limit");
    const limitOn = (this._hass.states[limitSw] || {}).state === "on";
    const modeGroup = this._group(g.modeControl, `
        <div class="setting-block">
          <span class="setting-name">${h.mode}</span>
          ${this._segmented(this._hpId(d, "select", "mode"), t.modes)}
          <p class="muted small xp">${this._eco(h.modeNote)}</p>
        </div>
        ${this._hpControlType(t, d)}`);
    const schedGroup = usesSchedule ? this._group(g.schedule, `
        <div class="setting-block">
          <span class="setting-name">${h.schedule}</span>
          ${this._segmented(this._hpId(d, "select", "schedule_mode"), h.schedules)}
          <p class="muted small xp">${manual ? h.manualWeekNote : h.autoNote}</p>
        </div>
        ${manual ? "" : `
          <div class="setting">
            <span class="setting-name">${h.runHours}</span>
            ${this._stepper(t, this._hpId(d, "number", "run_hours"), 0)}
          </div>`}`) : "";
    const outdoorGroup = usesSchedule ? this._group(g.outdoor, `
        <div class="setting">
          <span class="setting-name">${h.outdoorLimit}</span>
          ${this._switchButton(limitSw, h.outdoorLimit)}
        </div>
        ${limitOn ? `<div class="setting">
          <span class="setting-name">${h.maxOutdoor}</span>
          ${this._stepper(t, this._hpId(d, "number", "max_outdoor_temp"), 1)}
        </div>` : ""}`) : "";
    return `
      <div class="card">
        <h2>${h.settingsTitle}</h2>
        ${modeGroup}
        ${schedGroup}
        ${outdoorGroup}
        ${usesSchedule ? "" : `<p class="muted small xp">${this._eco(h.noScheduleNote)}</p>`}
        ${onoffOnly ? "" : this._hpEcoSettings(t, d)}
      </div>`;
  }

  // What Control controls (v0.39.0): Eco only / on-off only / both.
  _hpControlType(t, d) {
    const h = t.hp;
    const id = this._hpId(d, "select", "control_type");
    const sel = this._hass.states[id];
    if (!sel) return "";
    const sched = this._hass.states[this._scheduleId(d)];
    const a = sched ? sched.attributes : {};
    const mode = this._hass.states[this._hpId(d, "select", "mode")];
    const onoff = ["onoff", "both"].includes(sel.state);
    let note = "";
    if (onoff && a.power_entity) {
      note = `<p class="muted small">${h.powerEntity.replace("{entity}", this._esc(this._entityName(a.power_entity)))}</p>`;
    } else if (onoff && mode && mode.state === "control") {
      note = `<p class="small warn-text">${h.powerEntityMissing}</p>`;
    }
    return `
        <div class="setting-block">
          <span class="setting-name">${h.controlType}</span>
          ${this._segmented(id, h.controlTypes)}
          <p class="muted small xp">${this._eco(h.controlTypeNote)}</p>
          ${note}
        </div>`;
  }

  // On / off by the schedule now (v0.39.0).
  _powerLine(t, a) {
    const h = t.hp;
    if (!["onoff", "both"].includes(a.control_type) || !a.power_want_off) return "";
    const control = { owned: h.powerSet, pending: h.powerPending, failed: h.powerFailed, by_hand: h.powerByHand };
    const who = a.mode !== "control" ? h.powerWould
      : !a.power_entity ? h.powerNoEntity
      : control[a.power_control] || h.powerTurnsOff;
    return `<div class="plan-now"><b>${h.powerOff}</b><span class="plan-label">· ${who}</span></div>`;
  }

  // Eco on the day's most expensive hours (v0.35.0, v0.41.0).
  // v0.98.0: the Eco hours' own settings only while Eco is on, and the
  // battery plan's Eco numbers in a group of their own.
  _hpEcoSettings(t, d) {
    const h = t.hp;
    const g = t.groups;
    const sched = this._hass.states[this._scheduleId(d)];
    const a = sched ? sched.attributes : {};
    const mode = this._hass.states[this._hpId(d, "select", "mode")];
    const control = mode && mode.state === "control";
    const hasBattery = this._devices().some((x) => x.type === "battery");
    const ecoSw = this._hpId(d, "switch", "eco_expensive");
    const ecoOn = (this._hass.states[ecoSw] || {}).state === "on";
    let entityNote = "";
    if (a.eco_entity) {
      entityNote = `<p class="muted small">${this._eco(h.ecoEntity.replace("{entity}", this._esc(this._entityName(a.eco_entity))))}</p>`;
    } else if (control) {
      entityNote = `<p class="small warn-text">${this._eco(h.ecoEntityMissing)}</p>`;
    }
    const eco = this._group(this._eco(g.eco), `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoTitle)}</span>
          ${this._switchButton(ecoSw, h.ecoTitle)}
        </div>
        ${ecoOn ? `<div class="setting">
          <span class="setting-name">${this._eco(h.ecoMax)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_max_hours"), 0)}
        </div>
        <p class="muted small xp">${this._eco(h.ecoNote)}</p>
        ${this._ecoColdSettings(t, d, a)}` : ""}
        ${entityNote}`);
    const load = ecoOn && hasBattery ? this._group(this._eco(g.ecoPlan), `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoDuring)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_during_kwh"), 1)}
        </div>
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoRebound)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_rebound_kwh"), 1)}
        </div>
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoReboundHours)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_rebound_hours"), 0)}
        </div>
        <p class="muted small xp">${this._eco(h.ecoLoadNote)}${control ? "" : ` ${this._eco(h.ecoLoadControlOnly)}`}</p>`) : "";
    return eco + load;
  }

  // Fewer Eco hours when it is cold (v0.85.0): the switch, the limit and
  // what the weather leaves of today's and tomorrow's Eco hours.
  _ecoColdSettings(t, d, a) {
    const h = t.hp;
    const sw = this._hpId(d, "switch", "eco_cold_limit");
    if (!this._hass.states[sw]) return "";
    const on = this._hass.states[sw].state === "on";
    const lines = [];
    if (on) {
      const max = Math.ceil(Number(a.eco_max_hours) || 0);
      const counts = a.eco_day_hours || {};
      const temps = a.day_mean_temperatures || {};
      const days = Object.keys(temps).sort();
      days.slice(0, 2).forEach((day, i) => {
        const n = counts[day] !== undefined ? counts[day] : max;
        const text = (i === 0 ? h.ecoColdToday : h.ecoColdTomorrow)
          .replace("{n}", n).replace("{max}", max).replace("{temp}", this._num(Number(temps[day]), 1));
        lines.push(this._eco(text));
      });
    }
    return `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoCold)}</span>
          ${this._switchButton(sw, h.ecoCold)}
        </div>
        ${on ? `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoMinOutdoor)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_min_outdoor"), 0)}
        </div>
        ${lines.length ? `<p class="muted small">${lines.join("<br>")}</p>` : ""}` : ""}
        <p class="muted small xp">${this._eco(h.ecoColdNote)}</p>`;
  }

  _entityName(entityId) {
    const st = this._hass.states[entityId];
    return (st && st.attributes.friendly_name) || entityId;
  }

  /* ---------- EV charging (v0.16.0) ---------- */

  /* Weekly planner (v0.29.0): EV Smart Charger's layout, the days as
     columns, an "All days" toggle, today in blue; one card per day on a
     phone. v0.99.0: one layout for the EV charger (EV target, car ready,
     ready by) and a heat pump's manual schedule (on, from, till). */
  _weeklyPlanner(t, d) {
    const e = t.ev;
    const id = (dom, key) => this._hpId(d, dom, key);
    return this._weekPlanner(t, {
      title: e.week, sub: e.weekSub, note: e.weekNote, toggleLabel: e.carReady,
      toggle: (day) => id("switch", `${day}_ready`),
      rows: [
        { label: e.weekEv, kind: "ev", cell: (day) => this._wpNumber(id("number", `${day}_target`)) },
        { toggle: true, label: e.carReady },
        { label: e.readyBy, kind: "time", cell: (day) => this._wpTime(id("select", `${day}_ready_time`)) },
      ],
    });
  }

  // A heat pump's manual schedule (v0.99.0): its start and stop per weekday
  // in the weekly planner; a day that is off is greyed.
  _hpWeekCard(t, d) {
    const h = t.hp;
    const id = (dom, key) => this._hpId(d, dom, key);
    return this._weekPlanner(t, {
      title: h.week, sub: h.weekSub, note: h.manualNote, toggleLabel: h.dayOn, dims: true,
      toggle: (day) => id("switch", day),
      rows: [
        { toggle: true, label: h.dayOn },
        { label: h.from, kind: "time", cell: (day) => this._wpTime(id("select", `${day}_start`)) },
        { label: h.till, kind: "time", cell: (day) => this._wpTime(id("select", `${day}_stop`)) },
      ],
    });
  }

  _wpNumber(ent) {
    const st = this._hass.states[ent];
    const v = st && this._hasPrice(st.state) ? this._num(Number(st.state), 0) : "–";
    return `<div class="wp-soc-row">
          <button class="wp-mini" data-entity="${ent}" data-step="-1" aria-label="−">−</button>
          <span class="wp-soc ev">${v}<small>%</small></span>
          <button class="wp-mini" data-entity="${ent}" data-step="1" aria-label="+">+</button>
        </div>`;
  }

  // A time one option (15 min) earlier or later.
  _wpTime(ent) {
    const st = this._hass.states[ent];
    const v = st ? String(st.state).slice(0, 5) : "--:--";
    return `<div class="wp-soc-row">
          <button class="wp-mini" data-time-step="${ent}" data-dir="-1" aria-label="−">−</button>
          <span class="wp-soc time">${v}</span>
          <button class="wp-mini" data-time-step="${ent}" data-dir="1" aria-label="+">+</button>
        </div>`;
  }

  // ``spec``: title, sub, note, toggle(day) → the day's switch, toggleLabel,
  // rows ({ toggle: true, label } or { label, kind, cell(day) }) and dims
  // (a day whose switch is off is greyed).
  _weekPlanner(t, spec) {
    const e = t.ev;
    const todayIdx = (new Date().getDay() + 6) % 7;
    const isOn = (day) => {
      const st = this._hass.states[spec.toggle(day)];
      return !!st && st.state === "on";
    };
    const cls = (day, i) => `wp-cell${i === todayIdx ? " today" : ""}${spec.dims && !isOn(day) ? " off" : ""}`;
    const tog = (day) => {
      const ent = spec.toggle(day);
      const st = this._hass.states[ent];
      const on = isOn(day);
      return `<button class="wp-tog${on ? " on" : ""}" data-toggle="${ent}" role="switch" aria-checked="${on}"
        aria-label="${this._esc(`${t.hp.days[day]} ${spec.toggleLabel}`)}" ${st ? "" : "disabled"}></button>`;
    };
    const ids = DAYS.map((day) => spec.toggle(day)).filter((x) => this._hass.states[x]);
    const allOn = ids.length > 0 && ids.every((x) => this._hass.states[x].state === "on");
    const allToggle = ids.length ? `
      <div class="wp-all">
        <button class="wp-tog${allOn ? " on" : ""}" data-all-ready="${this._esc(ids.join(","))}" role="switch"
          aria-checked="${allOn}" aria-label="${this._esc(`${spec.toggleLabel} · ${e.allDays}`)}"></button>
        <span class="wp-all-label">${e.allDays}</span>
      </div>` : "<div></div>";
    const headers = DAYS.map((day, i) =>
      `<div class="wp-header${i === todayIdx ? " today" : ""}">${e.dayInitials[i]}</div>`).join("");
    const grid = spec.rows.map((r) => `<div class="wp-row-label">${r.label}</div>${DAYS.map((day, i) =>
      `<div class="${cls(day, i)}">${r.toggle ? tog(day) : r.cell(day)}</div>`).join("")}`).join("");
    const cards = DAYS.map((day, i) => `
      <article class="wp-day-card${i === todayIdx ? " today" : ""}${spec.dims && !isOn(day) ? " off" : ""}">
        <header class="wp-day-head">
          <span class="wp-day-name">${t.hp.days[day]}${i === todayIdx ? ` <span class="wp-today-badge">${e.today}</span>` : ""}</span>
          <span class="wp-day-ready"><span>${spec.toggleLabel}</span>${tog(day)}</span>
        </header>
        ${spec.rows.filter((r) => !r.toggle).map((r) => `<div class="wp-day-row"><span class="wp-kind ${r.kind}">${r.label}</span>${r.cell(day)}</div>`).join("")}
      </article>`).join("");
    return `
      <div class="card weekly">
        <h2>${spec.title}</h2>
        <p class="wp-sub">${spec.sub}</p>
        <div class="wp-grid">
          ${allToggle}${headers}
          ${grid}
        </div>
        <div class="wp-mobile">
          ${ids.length ? `<div class="wp-mobile-all">${allToggle}</div>` : ""}
          ${cards}
        </div>
        <div class="wp-info xp">${spec.note}</div>
      </div>`;
  }

  // v0.98.0: Force charging with its current and target in one group; the
  // settings in Basics, Charge plan and Solar charging (only with the Solar
  // surplus profile, the only one that uses them).
  _evSettingsCard(t, d) {
    const e = t.ev;
    const g = t.groups;
    const id = (dom, key) => this._hpId(d, dom, key);
    const mode = this._hass.states[id("select", "mode")];
    const m = mode ? mode.state : "read";
    const prof = this._hass.states[id("select", "profile")];
    const solar = prof && prof.state === "solar_surplus";
    const step = (key, name, note, digits = 0) => (this._hass.states[id("number", key)] ? `
        <div class="setting">
          <span class="setting-name">${name}</span>
          ${this._stepper(t, id("number", key), digits)}
        </div>
        ${note ? `<p class="muted small xp">${note}</p>` : ""}` : "");
    return `
      <div class="card">
        <h2>${e.controls}</h2>
        <div class="setting">
          <span class="setting-name">${e.stop}</span>
          ${this._switchButton(id("switch", "stop"), e.stop, "red")}
        </div>
        ${this._group(e.boost, `
        <div class="setting">
          <span class="setting-name">${e.boost}</span>
          ${this._switchButton(id("switch", "boost"), e.boost, "amber")}
        </div>
        ${step("boost_amps", g.current)}
        ${step("boost_target", g.target)}`)}
        <p class="muted small xp">${e.controlsNote}</p>
      </div>
      ${this._weeklyPlanner(t, d)}
      <div class="card">
        <h2>${t.hp.settingsTitle}</h2>
        ${this._group(g.mode, `
        <div class="setting-block">
          <span class="setting-name">${t.hp.mode}</span>
          ${this._segmented(id("select", "mode"), t.modes)}
          <p class="muted small xp">${e.modeNotes[m] || e.modeNotes.read}</p>
        </div>`)}
        ${this._group(g.chargePlan, `
        ${this._hass.states[id("select", "car")] ? `
        <div class="setting">
          <span class="setting-name">${e.car}</span>
          ${this._carSelect(t, id("select", "car"))}
        </div>
        <p class="muted small xp">${e.carNote}</p>` : ""}
        <div class="setting-block">
          <span class="setting-name">${e.profile}</span>
          ${this._segmented(id("select", "profile"), e.profiles)}
        </div>
        ${step("night_amps", e.nightAmps)}
        <div class="setting">
          <span class="setting-name">${e.keepWeekly}</span>
          ${this._switchButton(id("switch", "keep_weekly"), e.keepWeekly)}
        </div>
        <p class="muted small xp">${e.keepWeeklyNote}</p>
        ${step("solar_skip_kwh", e.solarSkip, e.solarSkipNote)}
        ${step("battery_first", e.batteryFirst, e.batteryFirstNote)}`)}
        ${solar ? this._group(g.solar, `
        ${step("solar_start_offset", e.solarStart, e.solarStartNote, 1)}
        ${step("solar_max_amps", e.solarMax, e.solarMaxNote)}
        ${step("solar_drop_delay", e.solarDrop, e.solarDropNote)}
        ${step("spike_delay", e.spikeDelay, e.spikeDelayNote)}
        ${step("import_threshold", e.importThreshold, e.importThresholdNote)}`) : ""}
        <p class="muted small xp">${e.settingsNote}</p>
      </div>`;
  }

  // The car on a charger (v0.17.0): the guest shown in the page's language.
  _carSelect(t, entityId) {
    const st = this._hass.states[entityId];
    if (!st) return "";
    const label = (o) => (o === GUEST_CAR ? t.ev.guest : o);
    return `<select class="time" data-time-entity="${entityId}" aria-label="${this._esc(t.ev.car)}">
      ${(st.attributes.options || []).map((o) => `<option value="${this._esc(o)}" ${o === st.state ? "selected" : ""}>${this._esc(label(o))}</option>`).join("")}
    </select>`;
  }

  _carName(t, name) {
    return name === GUEST_CAR ? t.ev.guest : name;
  }

  // ``chartOnly`` (v0.80.0, the charge plan card's "Chart only"): the
  // title and the chart with its readout and legend, no lines or tiles.
  _evPlanCard(t, d, chartOnly = false) {
    const e = t.ev;
    const st = this._hass.states[this._chargePlanId(d)];
    if (!st) return "";
    const a = st.attributes;
    if (a.mode === "read") {
      const excluded = a.fuse_mode && a.fuse_mode !== "none" ? `<p class="muted small">${e.priority.excluded}</p>` : "";
      return `<div class="card"><h2>${e.title}</h2><p class="muted">${e.readNote}</p>${excluded}</div>`;
    }
    const chart = this._evChart(t, a);
    if (chartOnly) {
      return `<div class="card"><h2>${e.title}</h2>
        ${chart || `<p class="muted">${this._noPricesText(t, this._hass.states[PRICE])}</p>`}</div>`;
    }
    const control = a.mode === "control";
    const now = e.states[st.state] || e.states.idle;
    const reason = e.reasons[a.reason] || "";
    const amps = (v) => `${this._num(Number(v) || 0, 0)} A`;
    // Short (v0.78.0): "Charger off" / "Charger 10 A".
    const action = Number(a.current_a) > 0
      ? (control ? e.sets : e.wouldSet).replace("{a}", amps(a.current_a))
      : (control ? e.sets : e.wouldSet).replace("{a}", e.off);
    // v0.99.0: on the charger's tab, not what its header shows (the car,
    // its level and target, the charger's state, charged today); the
    // dashboard card has no header and keeps them.
    const card = !!this._config;
    const stats = [
      ...(card && a.car ? [[e.car, this._esc(this._carName(t, a.car))]] : []),
      ...(card ? [[e.carLevel, this._hasPrice(a.car_soc) ? `${this._num(Number(a.car_soc), 0)} %` : "–"],
        [e.target, this._hasPrice(a.target_soc) ? `${this._num(Number(a.target_soc), 0)} %` : "–"]] : []),
      [e.needed, this._hasPrice(a.needed_kwh) ? `${this._num(Number(a.needed_kwh), 1)} kWh` : "–"],
      [e.planned, `${(a.planned_hours || []).length} h · ${this._num(Number(a.planned_kwh) || 0, 1)} kWh`],
      [e.readyByShort, a.deadline ? this._untilLabel(a.deadline) : "–"],
      ...(card ? [[e.charger, a.connected === false ? e.noCar
        : a.charger_state ? this._deviceStateText(t, "ev_charger", a.charger_state)
        : this._esc(a.charger_status || (e.control[a.control] || "–"))]] : []),
      [e.wants, amps(a.want_a)],
    ];
    const tripped = ["hard_trip", "stopped", "hold", "invalid_data_stop"].includes(a.fuse_state);
    if (a.fuse_mode === "display") {
      if (a.fuse_would_a !== null && a.fuse_would_a !== undefined) {
        stats.push([e.fuseWould, tripped ? e.trip : amps(a.fuse_would_a)]);
      }
    } else if (a.fuse_mode === "adjust") {
      // v0.75.1: what the main fuse leaves this charger (its ceiling,
      // fuse_would_a), not the current it is set to: a charger that waits
      // for cheaper hours is set to 0 A while the fuse has room.
      const ceiling = a.fuse_would_a;
      const known = ceiling !== null && ceiling !== undefined;
      stats.push([e.fuseAllows, tripped && !(Number(ceiling) > 0) ? e.trip : known ? amps(ceiling) : "–"]);
    }
    const priority = this._priorityText(t, a);
    if (priority) stats.push([e.priority.title, priority]);
    const charged = this._hass.states[this._hpId(d, "sensor", "charged_today")];
    if (card && charged && this._hasPrice(charged.state)) {
      stats.push([e.chargedToday, `${this._num(Number(charged.state), 1)} kWh`]);
    }
    if (Number(a.solar_hours) > 0) stats.push([t.hp.solarHours, `${this._num(Number(a.solar_hours), 0)} h`]);
    return `
      <div class="card">
        <h2>${e.title}</h2>
        <div class="plan-now">
          <b>${now}</b>
          ${reason ? `<span class="plan-label">· ${reason}</span>` : ""}
        </div>
        ${a.reason === "no_car" && (a.planned_hours || []).length
          ? `<p class="muted small">${e.plugInPlan.replace("{at}", this._untilLabel(a.planned_hours[0]))}</p>` : ""}
        <p class="muted small">${action}</p>
        ${this._solarLine(e, a)}
        ${a.solar_skip ? `<p class="muted small">${e.reserve}</p>` : ""}
        ${a.fuse_gave_way ? `<p class="muted small">${e.priority.gaveWay}</p>` : ""}
        ${chart}
        <div class="stats">
          ${stats.map(([label, value]) => `<div><span>${label}</span><b>${value}</b></div>`).join("")}
        </div>
      </div>`;
  }

  // The charge plan as a price chart (v0.31.0), like the Overview's.
  // Planned charging filled purple (yellow on solar), the cheapest hours
  // only outlined, the sunny-day reserve striped. Since v0.33.0 it covers
  // the same 24 hours as the heat pump schedule, unpublished hours hatched.
  _evChart(t, a) {
    const e = t.ev;
    const hours = Array.isArray(a.hours) ? a.hours : [];
    const byHour = a.planned_kwh_by_hour && typeof a.planned_kwh_by_hour === "object" ? a.planned_kwh_by_hour : {};
    const kwhAt = (start) => {
      const ms = new Date(start).getTime();
      const key = Object.keys(byHour).find((k) => new Date(k).getTime() === ms);
      return key ? Number(byHour[key]) || 0 : 0;
    };
    const cols = hours.map((h) => {
      const kind = h.charge ? (Number(h.surplus_kwh) > 0 ? "solar" : "charge") : h.cheapest ? "cheap" : "";
      return {
        start: h.start, price: h.price, ev: h.charge ? kwhAt(h.start) : 0, kind, reserve: !!h.reserve,
        // v0.98.0: a cheapest hour gets no words in the readout; the
        // legend under the chart says what the colour is.
        planLabel: kind === "solar" ? e.readSolar : kind === "charge" ? e.legendCharge : "",
      };
    });
    const has = (k) => cols.some((c) => c.kind === k);
    const legend = [
      // Planned charging and the cheapest hours always (v0.98.0).
      `<span><i class="dot a-charge"></i>${e.legendCharge}</span>`,
      has("solar") ? `<span><i class="dot a-solar"></i>${t.hp.legendSolar}</span>` : "",
      `<span><i class="dot plan-cheap"></i>${e.legendCheap}</span>`,
      a.deadline ? `<span><i class="dot ready"></i>${e.chartEnds.replace("{at}", this._untilLabel(a.deadline))}</span>` : "",
      this._unknownLegend(t, cols),
    ].join("");
    // Every known hour is shown (v0.32.0, was cut at the ready time); the
    // ready time is a green line where it falls.
    const ready = a.deadline ? { at: a.deadline, label: e.readyMark.replace("{at}", this._untilLabel(a.deadline)) } : null;
    return this._planChart(t, cols, legend, ready);
  }

  // A heat pump's schedule as a price chart (v0.31.0): run hours filled
  // purple (yellow on solar), hours held back by the outdoor limit outlined.
  _hpChart(t, a, color = null) {
    const h = t.hp;
    // Control: "Will run"; Shadow: "Would run" (v0.39.0).
    const runLabel = a.mode === "control" ? h.legendWillRun : h.legendRun;
    // Eco only (v0.41.0): no run hours, only the prices and the Eco hours.
    const usesSchedule = a.schedule_used !== false;
    const cols = a.hours.map((hour) => {
      const run = usesSchedule ? Number(hour.run) || 0 : 0;
      const blocked = usesSchedule && !run && Number(hour.scheduled) > 0;
      const kind = run > 0 ? (Number(hour.surplus_kwh) > 0 ? "solar" : "charge") : blocked ? "blocked" : "";
      return {
        start: hour.start, price: hour.price, kind, eco: hour.eco === true, ecoColor: color,
        planLabel: kind === "solar" ? h.legendSolar : kind === "charge" ? runLabel : kind === "blocked" ? h.legendBlocked : "",
      };
    });
    const has = (k) => cols.some((c) => c.kind === k);
    if (cols.some((c) => c.eco)) cols.forEach((c) => { c.ecoShown = true; });
    const legend = [
      usesSchedule ? `<span><i class="dot a-charge"></i>${runLabel}</span>` : "",
      has("solar") ? `<span><i class="dot a-solar"></i>${h.legendSolar}</span>` : "",
      has("blocked") ? `<span><i class="dot plan-blocked"></i>${h.legendBlocked}</span>` : "",
      cols.some((c) => c.eco) ? `<span><i class="dot eco"${color ? ` style="background:${color}"` : ""}></i>${this._eco(h.legendEco)}</span>` : "",
      this._unknownLegend(t, cols),
    ].join("");
    return this._planChart(t, cols, legend);
  }

  // A device's plan over the prices (v0.31.0), in the Overview chart's
  // design: bar height = the hour's price, colour = what the device does,
  // tap or hover to read. ``cols``: start, price, kind (charge / solar /
  // cheap / blocked / ""), planLabel, optional ev (kWh) and reserve.
  // ``ready`` (v0.32.0): { at, label }, a green line at that time.
  // ``nowIdx`` (v0.94.2): the column of the hour now when the chart starts
  // earlier (the price card's two days); a plan starts at the hour now.
  _planChart(t, cols, legend, ready = null, { nowIdx = 0 } = {}) {
    const priceState = this._hass.states[PRICE];
    // v0.94.0: the spot price in the place of the buy price.
    cols = this._asSpot(cols, priceState);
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
    const selIdx = this._selected(cols, unit, Math.max(0, nowIdx));
    const step = cols.length > 24 ? 4 : 3;
    const kindCls = { discharge: "a-discharge", sell: "a-sell", charge: "a-charge", solar: "a-solar", cheap: "plan-cheap", blocked: "plan-blocked", low: "cheap" };
    // The ready time's column and where in that hour it falls (v0.32.0).
    let readyIdx = -1;
    let readyFrac = 0;
    if (ready) {
      const pos = (new Date(ready.at).getTime() - new Date(cols[0].start).getTime()) / 3600e3;
      if (pos >= 0 && pos <= cols.length) {
        readyIdx = Math.min(cols.length - 1, Math.floor(pos));
        readyFrac = pos - readyIdx;
      }
    }
    const tick = (c) => new Date(c.start).getHours() % step === 0;
    const bars = this._priceBars(t, cols, unit, selIdx, scale, tick, (c, idx, height, hasPrice, style) => {
      const cls = [
        "np-bar", kindCls[c.kind] || "", c.reserve ? "reserve" : "",
        hasPrice ? "" : "unknown", idx === nowIdx ? "now" : "", c.past ? "past" : "",
      ].filter(Boolean).join(" ");
      return `<div class="${cls}" style="${style}"></div>
          ${c.eco ? `<i class="np-eco"${c.ecoColor ? ` style="background:${c.ecoColor}"` : ""}></i>` : ""}
          ${idx === readyIdx ? `<div class="np-ready${readyIdx > cols.length * 0.7 ? " flip" : ""}"
            style="left:calc(${(readyFrac * 100).toFixed(1)}% - ${readyFrac === 0 ? 2.5 : readyFrac === 1 ? -0.5 : 1}px)"
            aria-hidden="true"><span>${ready.label}</span></div>` : ""}`;
    });
    return this._priceChart(t, cols, unit, selIdx, scale, { cls: " plan-chart", bars, legend });
  }

  /* ---------- the price chart's parts (v0.60.0) ---------- */
  // One price chart for the Overview (_priceCard), a past day
  // (_priceDayCard) and the device charts (_planChart): the scale, the
  // dashed max / mid / min lines, the columns with their tap target, title
  // and hour tick, and the readout. Each caller only says what a bar looks
  // like and what sits around it.

  // The charger's place when the fuse runs short (v0.28.0): "1 of 2 · high".
  _priorityText(t, a) {
    const p = t.ev.priority;
    if (!a.fuse_mode || a.fuse_mode === "none" || !a.priority_rank) return "";
    const fuse = this._hass.states[FUSE];
    const order = fuse && Array.isArray(fuse.attributes.priority_order) ? fuse.attributes.priority_order : [];
    const total = order.filter((r) => r.rank).length || a.priority_rank;
    return `${p.rank.replace("{n}", a.priority_rank).replace("{total}", total)} · ${this._priorityWhy(t, a.priority_why, a.priority_hours_left)}`;
  }

  _priorityWhy(t, why, hoursLeft) {
    const p = t.ev.priority;
    if (why === "deadline") {
      const h = Number(hoursLeft) || 0;
      return p.why.deadline.replace("{h}", h < 1 ? `${this._num(h * 60, 0)} min` : `${this._num(h, h < 10 ? 1 : 0)} h`);
    }
    return p.why[why] || "";
  }

  // A car's priority at the main fuse (v0.28.0), on the car's tab.
  _carSettingsCard(t, d) {
    const p = t.ev.priority;
    const id = this._hpId(d, "select", "priority");
    if (!this._hass.states[id]) return "";
    return `
      <div class="card">
        <h2>${t.hp.settingsTitle}</h2>
        ${this._group(p.title, `
        <div class="setting">
          <span class="setting-name">${p.label}</span>
          ${this._segmented(id, p.options)}
        </div>
        <p class="muted small xp">${p.note}</p>`)}
      </div>`;
  }

  // Solar surplus (v0.18.0, like EV Smart Charger): what there is, what a
  // start needs and what solar charging is about to do.
  _solarLine(e, a) {
    if (a.profile !== "solar_surplus" || a.spare_w === null || a.spare_w === undefined) return "";
    if (["stopped", "no_car", "boost", "planned"].includes(a.reason)) return "";
    const kw = (w) => `${this._num(Math.max(0, Number(w) || 0) / 1000, 1)} kW`;
    const parts = [];
    if (!(Number(a.solar_a) > 0)) {
      parts.push(e.solarLine.replace("{w}", kw(a.spare_w)).replace("{need}", kw(a.start_threshold_w)));
    }
    if (a.solar_pending && e.pending[a.solar_pending]) {
      parts.push(e.pending[a.solar_pending].replace("{s}", `${this._num(Number(a.solar_pending_s) || 0, 0)} s`));
    }
    if (a.hands_off) parts.push(e.handsOff);
    if (a.battery_first_active) {
      parts.push(e.batteryHolds.replace("{soc}", `${this._num(Number(a.battery_first) || 0, 0)} %`));
    }
    return parts.length ? `<p class="muted small">${parts.join(" · ")}</p>` : "";
  }

  // The main fuse under the house picture (v0.93.0, its own Overview card
  // since v0.16.0): the current per phase against the fuse and the room
  // left for the chargers. Read only. Not in the Simple view, unless a
  // house card asks for it (`always`, v0.96.0: the card's show_fuse).
  _fuseRow(t, always = false) {
    const st = this._hass.states[FUSE];
    if (!st || (this._simple() && !always)) return "";
    const f = t.fuse;
    const a = st.attributes;
    const fuse = Number(a.fuse_a) || 0;
    if (!fuse) return "";
    const phases = Array.isArray(a.phases) ? a.phases : [];
    const rows = phases.map((p) => {
      const grid = Number(p.grid_a);
      const known = p.grid_a !== null && p.grid_a !== undefined && Number.isFinite(grid);
      const pct = known ? Math.max(0, Math.min(100, (grid / fuse) * 100)) : 0;
      const ev = known ? Math.max(0, Math.min(pct, (Number(p.charger_a) / fuse) * 100)) : 0;
      const hot = known && grid > fuse;
      return `
        <div class="phase">
          <span>L${this._esc(p.phase)}</span>
          <div class="phase-bar${hot ? " hot" : ""}">
            <i style="width:${(pct - ev).toFixed(1)}%"></i><i class="ev" style="width:${ev.toFixed(1)}%"></i>
          </div>
          <b>${known ? `${this._num(grid, 1)} A` : "–"}</b>
        </div>`;
    }).join("");
    // v0.99.0: no line for what the chargers can get (the user's wish).
    return `
      <div class="fuse-row" data-part="fuse-row">
        <div class="fuse-head"><span>${f.title} <b>${this._num(fuse, 0)} A</b></span></div>
        ${a.valid ? rows : `<p class="muted small">${f.noData}</p>`}
        <div class="np-legend">
          <span><i class="dot fuse-house"></i>${f.house}</span>
          <span><i class="dot a-charge"></i>${f.chargers}</span>
        </div>
        ${a.overloaded ? `<p class="small fuse-over">${f.status}: ${f.overloaded}</p>` : ""}
        ${a.hard_trip ? `<p class="muted small">${f.hardTrip}</p>` : ""}
        ${a.battery_self_balancing ? `<p class="muted small xp">${f.battery}</p>` : ""}
        ${this._fuseOrder(t, a)}
      </div>`;
  }

  // v0.28.0: the chargers in the order they keep their current; the last
  // one is lowered first. Shown from two chargers (or one excluded).
  _fuseOrder(t, a) {
    const f = t.fuse;
    const order = Array.isArray(a.priority_order) ? a.priority_order : [];
    if (order.length < 2) return "";
    const names = Object.fromEntries(this._devices().map((d) => [d.slug, d.name]));
    const rows = order.map((r) => {
      const plan = this._hass.states[`sensor.powerpilot_${r.slug}_charge_plan`];
      const pa = plan ? plan.attributes : {};
      const car = pa.car ? ` · ${this._esc(this._carName(t, pa.car))}` : "";
      const why = r.rank ? this._priorityWhy(t, r.why, pa.priority_hours_left) : f.excluded;
      return `<div><span>${r.rank ? `${r.rank}.` : "–"} ${this._esc(names[r.slug] || r.slug)}${car}</span><b>${why}</b></div>`;
    }).join("");
    return `
        <h3 class="sub">${f.order}</h3>
        <div class="stats">${rows}</div>
        <p class="muted small xp">${f.orderNote}</p>`;
  }

  // Only a device's own selects, only options they offer.
  async _selectOption(entityId, option) {
    // Only PowerPilot's own selects (v0.65.1: the price chart's resolution
    // was missing, so 15 min only flickered).
    if (!this._hass || !(SELECTS_OWN.includes(entityId) || this._isHpSetting(entityId, "select"))) return;
    const st = this._hass.states[entityId];
    if (!st || st.state === option || !(st.attributes.options || []).includes(option)) return;
    await this._hass.callService("select", "select_option", { entity_id: entityId, option });
  }

  // A ready time one option (15 min) earlier or later (v0.29.0).
  async _stepTime(entityId, dir) {
    const st = this._hass && this._hass.states[entityId];
    if (!st) return;
    const options = st.attributes.options || [];
    const i = options.indexOf(st.state);
    if (i < 0 || !options.length) return;
    await this._selectOption(entityId, options[(i + dir + options.length) % options.length]);
  }

  // "All days": every car-ready switch on, or off when all are on (v0.29.0).
  async _toggleAll(entityIds) {
    if (!this._hass) return;
    const ids = entityIds.filter((x) => this._hass.states[x] && this._isHpSetting(x, "switch"));
    if (!ids.length) return;
    const allOn = ids.every((x) => this._hass.states[x].state === "on");
    await this._hass.callService("switch", allOn ? "turn_off" : "turn_on", { entity_id: ids });
  }

  // Only a heat pump's own switches.
  async _toggle(entityId) {
    if (!this._hass || !(entityId === COVERS_EV || entityId === DEBUG_LOG || (entityId === VIEW_LOCK && this._admin())
      || NOTIFY_EVENTS.some((e) => entityId === `${NOTIFY_PREFIX}${e}`)
      || LIVE_SWITCHES.some((k) => entityId === `${LIVE_PREFIX}${k}`) || this._isHpSetting(entityId, "switch"))) return;
    const st = this._hass.states[entityId];
    if (!st) return;
    await this._hass.callService("switch", st.state === "on" ? "turn_off" : "turn_on", { entity_id: entityId });
  }

  _scheduleCard(t, d) {
    const h = t.hp;
    const st = this._hass.states[this._scheduleId(d)];
    if (!st) return "";
    const a = st.attributes;
    if (a.mode === "read" || !Array.isArray(a.hours) || !a.hours.length) {
      return `<div class="card"><h2>${h.title}</h2><p class="muted">${h.readNote}</p></div>`;
    }
    const chart = this._hpChart(t, a, this._deviceColor(d));
    const reason = h.reasons[a.reason] || "";
    return `
      <div class="card">
        <h2>${h.title}</h2>
        ${(a.eco_now && a.eco_expensive) || a.schedule_used === false ? "" : `<div class="plan-now">
          <b>${a.mode === "control"
            ? (st.state === "run" ? h.willRun : h.willRest)
            : (st.state === "run" ? h.wouldRun : h.wouldRest)}</b>
          ${reason ? `<span class="plan-label">· ${reason}</span>` : ""}
        </div>`}
        ${this._ecoLine(t, a, ["on", "eco"].includes((this._hass.states[this._statusId(d)] || {}).state))}
        ${this._powerLine(t, a)}
        ${chart}
        ${a.schedule_used === false ? `<div class="stats">
          <div><span>${this._eco(h.ecoHoursToday)}</span><b>${(a.eco_hours || []).length} h</b></div>
          <div><span>${this._eco(h.ecoMax)}</span><b>${this._num(Number(a.eco_max_hours) || 0, 0)} h</b></div>
        </div>` : `<div class="stats">
          <div><span>${h.plannedUntil.replace("{until}", this._untilLabel(a.planned_until))}</span>
            <b>${this._num(Number(a.planned_hours) || 0, 1)} h</b></div>
          ${a.schedule_mode === "auto" ? `<div><span>${h.runHours}</span><b>${this._num(Number(a.run_hours) || 0, 0)} h</b></div>` : ""}
          ${Number(a.solar_hours) > 0 ? `<div><span>${h.solarHours}</span><b>${this._num(Number(a.solar_hours), 1)} h</b></div>` : ""}
        </div>`}
      </div>`;
  }

  /* ---------- devices ---------- */

  // A device's mode (Read / Shadow / Control) as a badge (v0.99.0: only in
  // the Overview's device list, no longer on the cards). The home battery
  // under the inverter's own AI is Shadow, learning from the AI.
  _modeBadge(t, d) {
    if (d.type === "battery" && this._inverter()) return `<span class="shadow">${t.inv.badge}</span>`;
    const entityId = this._autoModeEntity(d);
    const st = entityId && this._hass.states[entityId];
    return st && t.modes[st.state] ? `<span class="shadow">${t.modes[st.state]}</span>` : "";
  }

  // Overview: one row per device; tap to open its tab.
  // Overview: what each device does and when it is planned to run (no
  // settings); tap a row to open the device's tab.
  _devicesCard(t, devices) {
    if (!devices.length) return "";
    return `
      <div class="card">
        <h2>${t.devices}</h2>
        ${devices.map((d) => {
          const run = this._plannedRun(t, d);
          return `
          <button class="device-row" data-open-device="${this._esc(d.slug)}">
            ${this._colorDot(d)}
            <ha-icon icon="${DEVICE_ICONS[d.type] || DEVICE_ICONS.other}"
              style="color:${DEVICE_COLORS[d.type] || DEVICE_COLORS.other}"></ha-icon>
            <span class="device-name">${this._esc(d.name)} ${this._modeBadge(t, d)}
              <small>${run ? this._eco(run.text) : t.deviceTypes[d.type] || ""}</small>
              ${run && run.strip ? run.strip : ""}</span>
            <span class="device-state">${this._eco(this._deviceStateText(t, d.type, d.status, d.eco))}</span>
            <b>${this._power(d.power_w)}</b>
          </button>`;
        }).join("")}
      </div>`;
  }

  // When a device is planned to run: heat pump (shadow schedule) or EV
  // charger (charge plan). Null when it has no plan.
  _plannedRun(t, d) {
    const h = t.hp;
    if (d.type === "battery") {
      const plan = this._hass.states[PLAN];
      // With the strategy (v0.43.0).
      const strat = this._hass.states[STRATEGY];
      const name = strat && t.strategies[strat.state] ? t.strategies[strat.state] : "";
      if (plan && t.action[plan.state]) return { text: `${t.planNow}: ${this._actionName(t, plan.state, this._hourNow(plan.attributes))}${name ? ` · ${name}` : ""}` };
      // v0.69.0: the inverter's AI with the profile in use.
      const profile = this._hass.states[PROFILE];
      if (strat && strat.state === "inverter") {
        return { text: profile && profile.state && !["unknown", "unavailable"].includes(profile.state) ? `${name} · ${profile.state}` : name };
      }
      return null;
    }
    if (d.type === "solar") {
      const st = this._hass.states[this._statusId(d)];
      const v = this._solarForecast(st ? st.attributes.forecast_today_kwh : null, "today");
      return v === null ? null : { text: `${t.forecastToday}: ${this._num(v, 1)} kWh` };
    }
    if (d.type === "heat_pump") {
      const st = this._hass.states[this._scheduleId(d)];
      const a = st ? st.attributes : null;
      if (!a || a.mode === "read" || !Array.isArray(a.hours) || !a.hours.length) return null;
      // Eco hours (v0.35.0).
      const eco = a.eco_now ? h.ecoNow : this._ecoRanges(a.eco_hours);
      const ecoText = eco ? (a.eco_now ? eco : h.ecoHours.replace("{hours}", eco)) : "";
      if (a.schedule_used === false) {
        // Eco only (v0.41.0): it runs every hour; show the Eco hours.
        if (!ecoText) return null;
        return { text: ecoText, strip: this._miniStrip(a.hours.map((x) => [x.start, x.eco ? 1 : 0]), "eco", this._deviceColor(d)) };
      }
      const next = a.hours.find((x) => Number(x.run) > 0);
      const total = `${this._num(Number(a.planned_hours) || 0, 1)} h · ${h.plannedUntil
        .replace("{until}", this._untilLabel(a.planned_until))}`;
      let text = next ? `${total} · ${h.next.replace("{time}", `${this._hourLabel(next.start)}:00`)}` : h.notPlanned;
      if (ecoText) text += ` · ${ecoText}`;
      return { text, strip: this._miniStrip(a.hours.map((x) => [x.start, Number(x.run) || 0])) };
    }
    if (d.type === "ev_charger") {
      // What happens, in a few words (v0.74.0), and the planned hours.
      const own = this._hass.states[this._chargePlanId(d)];
      const planned = own && own.attributes.mode !== "read" && Array.isArray(own.attributes.planned_hours)
        ? own.attributes.planned_hours : [];
      const now = Date.now();
      const ahead = planned.filter((x) => new Date(x).getTime() + 3600e3 > now);
      const text = this._esc(this._chargerLine(t, d));
      if (!ahead.length) return { text };
      const set = new Set(ahead.map((x) => Math.floor(new Date(x).getTime() / 3600e3)));
      const start = new Date(); start.setMinutes(0, 0, 0);
      const last = Math.max(...set);
      const cells = [];
      for (let k = Math.floor(start.getTime() / 3600e3); k <= last && cells.length < 48; k++) {
        cells.push([new Date(k * 3600e3).toISOString(), set.has(k) ? 1 : 0]);
      }
      return { text, strip: this._miniStrip(cells, "ev", this._deviceColor(d)) };
    }
    if (d.type === "car") {
      // A car (v0.17.0): its level and the charger it is on.
      const st = this._hass.states[this._statusId(d)];
      const a = st ? st.attributes : {};
      const parts = [];
      if (this._hasPrice(a.level)) parts.push(`${this._num(Number(a.level), 0)} %`);
      const on = Array.isArray(a.chargers) ? a.chargers : [];
      const names = this._devices().filter((x) => on.includes(x.slug)).map((x) => this._esc(x.name));
      parts.push(names.length ? t.ev.onCharger.replace("{names}", names.join(", ")) : t.ev.carNone);
      return { text: parts.join(" · ") };
    }
    return null;
  }

  // Overview (v0.15.0): the devices PowerPilot runs on automation (Shadow
  // for now, nothing is sent), what they draw now and when they run. Read
  // only, like the rest of the Overview.
  // The mode select that puts a device on automation (v0.20.0): heat pumps
  // and chargers have their own, the home battery the battery mode.
  _autoModeEntity(d) {
    if (d.type === "heat_pump" || d.type === "ev_charger") return this._hpId(d, "select", "mode");
    if (d.type === "battery") return MODE;
    return null;
  }

  // On / off for automation (v0.20.0 on the Overview, Settings since v0.93.0; the user's
  // exception to "no controls on the Overview"): off = Read, on = the mode
  // the device had before it was turned off (Shadow by default; a charger
  // that was in Control goes back to Control). Only PowerPilot's own mode
  // selects are changed; Control itself is carried out by the hub.
  async _autoToggle(slug) {
    const d = this._devices().find((x) => x.slug === slug);
    const entityId = d && this._autoModeEntity(d);
    const st = entityId && this._hass && this._hass.states[entityId];
    if (!st) return;
    const options = st.attributes.options || [];
    const key = `${AUTO_MODE_KEY}${slug}`;
    if (st.state !== "read") {
      try { window.localStorage.setItem(key, st.state); } catch (err) { /* no storage */ }
      if (options.includes("read")) {
        await this._hass.callService("select", "select_option", { entity_id: entityId, option: "read" });
      }
      return;
    }
    let back = "shadow";
    try { back = window.localStorage.getItem(key) || "shadow"; } catch (err) { /* no storage */ }
    if (!options.includes(back)) back = "shadow";
    if (options.includes(back)) {
      await this._hass.callService("select", "select_option", { entity_id: entityId, option: back });
    }
  }

  _autoCard(t, devices) {
    if (!devices.length) return "";
    const a = t.auto;
    const modeOf = (d) => {
      const entityId = this._autoModeEntity(d);
      const st = entityId && this._hass.states[entityId];
      return st ? st.state : null;
    };
    // The inverter's own AI (v0.93.5): the battery is in Shadow and learns;
    // its on / off follows the strategy, so it has no switch of its own.
    const learnsOf = (d) => d.type === "battery" && this._inverter();
    const labelOf = (d) => {
      if (learnsOf(d)) return a.learns;
      const mode = modeOf(d);
      if (mode === "control") return a.control;
      if (mode === "shadow") return a.shadow;
      return null;
    };
    // Every device that can be on automation gets a row with its switch.
    const can = devices.filter((d) => modeOf(d) !== null);
    const rest = devices.filter((d) => modeOf(d) === null && d.type !== "solar" && d.type !== "car");
    if (!can.length) {
      return `<div class="card"><h2>${a.title}</h2><p class="muted">${a.none}</p></div>`;
    }
    const auto = can.filter((d) => labelOf(d));
    // Power drawn by the automated devices; a charging battery draws, a
    // discharging one gives (shown, not added).
    const drawn = auto.reduce((sum, d) => {
      const w = Number(d.power_w);
      if (!Number.isFinite(w) || (d.type === "battery" && d.status !== "charging")) return sum;
      return sum + Math.max(0, w);
    }, 0);
    const rows = can.map((d) => {
      const label = labelOf(d);
      const on = modeOf(d) !== "read";
      const run = label ? this._plannedRun(t, d) : null;
      // On a phone the state goes under the name (v0.74.0, CSS).
      const state = this._eco(this._deviceStateText(t, d.type, d.status, d.eco));
      let solar = "";
      const solarOf = d.type === "heat_pump" ? this._scheduleId(d) : d.type === "ev_charger" ? this._chargePlanId(d) : null;
      if (label && solarOf) {
        const st = this._hass.states[solarOf];
        const h = st ? Number(st.attributes.solar_hours) : 0;
        if (h > 0) solar = ` · ${a.onSolar.replace("{h}", this._num(h, 1))}`;
      }
      return `
        <div class="auto-row${on ? "" : " off"}">
          <button class="device-row" data-open-device="${this._esc(d.slug)}">
            ${this._colorDot(d)}
            <ha-icon icon="${DEVICE_ICONS[d.type] || DEVICE_ICONS.other}"
              style="color:${DEVICE_COLORS[d.type] || DEVICE_COLORS.other}"></ha-icon>
            <span class="device-name">${this._esc(d.name)}
              <small class="state-line">${state}</small>
              <small>${run ? this._eco(run.text) : ""}${solar}</small>
              ${run && run.strip ? run.strip : ""}</span>
            <span class="device-state">${state}</span>
            <b>${this._power(d.power_w)}</b>
          </button>
          <button class="toggle ${on ? "on" : ""}" data-auto-toggle="${this._esc(d.slug)}" role="switch"
            aria-checked="${on}" aria-label="${this._esc(a.toggle.replace("{name}", d.name))}"${learnsOf(d) ? ` disabled title="${this._esc(a.learnsNote)}"` : ""}><i></i></button>
        </div>`;
    }).join("");
    return `
      <div class="card">
        <h2>${a.title}</h2>
        <p class="muted">${auto.length
          ? a.summary.replace("{n}", auto.length).replace("{power}", this._power(drawn))
          : a.allOff}</p>
        ${rows}
        <p class="muted small xp">${a.toggleNote}</p>
        ${rest.length ? `<p class="muted small">${a.readOnly}: ${rest.map((d) => this._esc(d.name)).join(", ")}</p>` : ""}
      </div>`;
  }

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
