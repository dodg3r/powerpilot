/*
 * PowerPilot panel part (v0.102.2): a heat pump's cards: its schedule
 * and chart, its settings (control type, Eco, outdoor limit) and its manual
 * weekly schedule.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const { DAYS, passesMidnight } = await import(`./core.js${Q}`);

export class HeatPumpPart {
  // Run hours are used only when Control turns the heat pump on / off
  // (v0.41.0); with Eco only it runs every hour.
  _hpUsesSchedule(d) {
    const ctype = this._hass.states[this._hpId(d, "select", "control_type")];
    return !ctype || ["onoff", "both"].includes(ctype.state);
  }

  // v0.98.0: the settings in groups; what is not in use is left out.
  // v0.106.0: on / off settings and Eco settings, each only when the control
  // type uses it. v0.114.0: only what is changed in daily use; the rest is
  // in `_hpSetup`.
  _hpSettingsCard(t, d) {
    const h = t.hp;
    const g = t.groups;
    const sched = this._hass.states[this._hpId(d, "select", "schedule_mode")];
    const manual = sched && sched.state === "manual";
    const usesSchedule = this._hpUsesSchedule(d);
    const limitSw = this._hpId(d, "switch", "outdoor_limit");
    const limitOn = (this._hass.states[limitSw] || {}).state === "on";
    const onoffGroup = usesSchedule ? this._groupCard(g.onoff, `
        <div class="setting-block">
          <span class="setting-name">${h.schedule}</span>
          ${this._segmented(this._hpId(d, "select", "schedule_mode"), h.schedules)}
          <p class="muted small xp">${manual ? h.manualWeekNote : h.autoNote}</p>
        </div>
        ${manual ? "" : `
          <div class="setting">
            <span class="setting-name">${h.runHours}</span>
            ${this._stepper(t, this._hpId(d, "number", "run_hours"), 0)}
          </div>
          ${this._hpPriceLimit(t, d)}`}
        <div class="setting">
          <span class="setting-name">${h.outdoorLimit}</span>
          ${this._switchButton(limitSw, h.outdoorLimit)}
        </div>
        ${limitOn ? `<div class="setting">
          <span class="setting-name">${h.maxOutdoor}</span>
          ${this._stepper(t, this._hpId(d, "number", "max_outdoor_temp"), 1)}
        </div>` : ""}
        ${this._hpPowerNote(t, d)}`, "onoff") : "";
    return `${onoffGroup}${this._hpUsesEco(d) ? this._hpEcoSettings(t, d) : ""}`;
  }

  _hpUsesEco(d) {
    const ctype = this._hass.states[this._hpId(d, "select", "control_type")];
    return !ctype || ctype.state !== "onoff";
  }

  // A heat pump's Eco reading for the page (v0.117.0): "hidden" while the
  // control type is On / off only, so no "Eco off" shows where Eco is not
  // used (`_hpParts`). Other devices have none.
  _ecoShown(d, eco = d.eco) {
    return d.type === "heat_pump" && !this._hpUsesEco(d) ? "hidden" : eco;
  }

  // Set once (v0.114.0, the Settings tab): the mode and what Control
  // controls, and, while Eco is used, fewer Eco hours in the cold and Eco's
  // numbers in the battery plan.
  _hpSetup(t, d) {
    const h = t.hp;
    const g = t.groups;
    const eco = this._hpUsesEco(d) && (this._hass.states[this._hpId(d, "switch", "eco_expensive")] || {}).state === "on";
    return `${this._group(g.modeControl, `
        <div class="setting-block">
          <span class="setting-name">${h.mode}</span>
          ${this._segmented(this._hpId(d, "select", "mode"), t.modes)}
          <p class="muted small xp">${this._eco(h.modeNote)}</p>
        </div>
        ${this._hpControlType(t, d)}`)}
        ${eco ? this._group(this._eco(g.eco), `${this._ecoColdSettings(t, d)}${this._ecoLoadSettings(t, d)}`) : ""}`;
  }

  // Auto's price limit (v0.105.0): the run hours are then the most it runs.
  _hpPriceLimit(t, d) {
    const h = t.hp;
    const sw = this._hpId(d, "switch", "price_limit");
    const st = this._hass.states[sw];
    if (!st) return "";
    return `
          <div class="setting">
            <span class="setting-name">${h.priceLimit}</span>
            ${this._switchButton(sw, h.priceLimit)}
          </div>
          ${st.state === "on" ? `<div class="setting">
            <span class="setting-name">${h.maxPrice}</span>
            ${this._stepper(t, this._hpId(d, "number", "max_price"), 2)}
          </div>` : ""}
          <p class="muted small xp">${h.priceLimitNote}</p>`;
  }

  // What Control controls (v0.39.0): Eco only / on-off only / both.
  _hpControlType(t, d) {
    const h = t.hp;
    const id = this._hpId(d, "select", "control_type");
    const sel = this._hass.states[id];
    if (!sel) return "";
    return `
        <div class="setting-block">
          <span class="setting-name">${h.controlType}</span>
          ${this._segmented(id, h.controlTypes)}
          <p class="muted small xp">${this._eco(h.controlTypeNote)}</p>
          ${this._hpUsesSchedule(d) ? "" : `<p class="muted small xp">${this._eco(h.noScheduleNote)}</p>`}
        </div>`;
  }

  // The entity on / off switches, or that none is picked: behind the "i"
  // (v0.115.0); a missing one also shows in the health card.
  _hpPowerNote(t, d) {
    const h = t.hp;
    const sel = this._hass.states[this._hpId(d, "select", "control_type")];
    if (!sel) return "";
    const sched = this._hass.states[this._scheduleId(d)];
    const entity = sched && sched.attributes.power_entity;
    const mode = this._hass.states[this._hpId(d, "select", "mode")];
    if (entity) return `<p class="muted small xp">${h.powerEntity.replace("{entity}", this._esc(this._entityName(entity)))}</p>`;
    return mode && mode.state === "control" ? `<p class="small warn-text xp">${h.powerEntityMissing}</p>` : "";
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
  // v0.98.0: the Eco hours' own settings only while Eco is on.
  _hpEcoSettings(t, d) {
    const h = t.hp;
    const g = t.groups;
    const sched = this._hass.states[this._scheduleId(d)];
    const a = sched ? sched.attributes : {};
    const mode = this._hass.states[this._hpId(d, "select", "mode")];
    const control = mode && mode.state === "control";
    const ecoSw = this._hpId(d, "switch", "eco_expensive");
    const ecoOn = (this._hass.states[ecoSw] || {}).state === "on";
    let entityNote = "";
    if (a.eco_entity) {
      entityNote = `<p class="muted small xp">${this._eco(h.ecoEntity.replace("{entity}", this._esc(this._entityName(a.eco_entity))))}</p>`;
    } else if (control) {
      entityNote = `<p class="small warn-text xp">${this._eco(h.ecoEntityMissing)}</p>`;
    }
    return this._groupCard(this._eco(g.eco), `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoTitle)}</span>
          ${this._switchButton(ecoSw, h.ecoTitle)}
        </div>
        ${ecoOn ? `<div class="setting">
          <span class="setting-name">${this._eco(h.ecoMax)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_max_hours"), 0)}
        </div>
        <p class="muted small xp">${this._eco(h.ecoNote)}</p>
        ${this._ecoColdLines(t, d, a)}` : ""}
        ${entityNote}`, "eco");
  }

  // Eco's numbers in the battery plan, under a heading of their own
  // (v0.98.0); only with a home battery.
  _ecoLoadSettings(t, d) {
    if (!this._devices().some((x) => x.type === "battery")) return "";
    const h = t.hp;
    const mode = this._hass.states[this._hpId(d, "select", "mode")];
    const control = mode && mode.state === "control";
    const row = (key, name, digits) => `
        <div class="setting">
          <span class="setting-name">${this._eco(name)}</span>
          ${this._stepper(t, this._hpId(d, "number", key), digits)}
        </div>`;
    // v0.118.0: learnt from the heat pump's own use; the numbers only when
    // that is off.
    const learnId = this._hpId(d, "switch", "eco_learn");
    const learn = (this._hass.states[learnId] || {}).state === "on";
    return `
        <h4 class="group-sub">${this._eco(t.groups.ecoPlan)}</h4>
        ${this._hass.states[learnId] ? `
        <div class="setting">
          <span class="setting-name">${h.ecoLearn}</span>
          ${this._switchButton(learnId, h.ecoLearn)}
        </div>` : ""}
        ${learn ? this._ecoLearnt(t, d) : `
        ${row("eco_during_kwh", h.ecoDuring, 1)}
        ${row("eco_rebound_kwh", h.ecoRebound, 1)}
        ${row("eco_rebound_hours", h.ecoReboundHours, 0)}`}
        <p class="muted small xp">${this._eco(h.ecoLoadNote)}${control ? "" : ` ${this._eco(h.ecoLoadControlOnly)}`}</p>`;
  }

  // What was learnt of Eco (v0.118.0), or what it waits for and what
  // counts until then.
  _ecoLearnt(t, d) {
    const h = t.hp;
    const sched = this._hass.states[this._scheduleId(d)];
    const l = sched && sched.attributes.eco_learning;
    if (!l) return "";
    const kwh = (v) => this._num(Number(v), 1);
    const fill = (text) => this._eco(text
      .replace("{during}", kwh(l.during_kwh)).replace("{rebound}", kwh(l.rebound_kwh))
      .replace("{hours}", l.rebound_hours).replace("{days}", l.days).replace("{eco}", l.eco_hours));
    if (l.ready) {
      const none = Number(l.rebound_kwh) < 0.05;
      return `<p class="small">${fill(none ? h.ecoLearntNone : h.ecoLearnt)}</p>
        <p class="muted small xp">${this._eco(h.ecoLearnNote)}</p>`;
    }
    return `<p class="small">${this._eco(h.ecoLearning)} ${fill(h.ecoWaits[l.waits] || "")}</p>
        <p class="muted small">${fill(h.ecoUntil)}</p>
        <p class="muted small xp">${this._eco(h.ecoLearnNote)}</p>`;
  }

  // Fewer Eco hours when it is cold (v0.85.0): the switch and the limit.
  _ecoColdSettings(t, d) {
    const h = t.hp;
    const sw = this._hpId(d, "switch", "eco_cold_limit");
    const st = this._hass.states[sw];
    if (!st) return "";
    return `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoCold)}</span>
          ${this._switchButton(sw, h.ecoCold)}
        </div>
        ${st.state === "on" ? `
        <div class="setting">
          <span class="setting-name">${this._eco(h.ecoMinOutdoor)}</span>
          ${this._stepper(t, this._hpId(d, "number", "eco_min_outdoor"), 0)}
        </div>` : ""}
        <p class="muted small xp">${this._eco(h.ecoColdNote)}</p>`;
  }

  // What the weather leaves of today's and tomorrow's Eco hours.
  _ecoColdLines(t, d, a) {
    const st = this._hass.states[this._hpId(d, "switch", "eco_cold_limit")];
    if (!st || st.state !== "on") return "";
    const h = t.hp;
    const max = Math.ceil(Number(a.eco_max_hours) || 0);
    const counts = a.eco_day_hours || {};
    const temps = a.day_mean_temperatures || {};
    const lines = Object.keys(temps).sort().slice(0, 2).map((day, i) => {
      const n = counts[day] !== undefined ? counts[day] : max;
      const text = (i === 0 ? h.ecoColdToday : h.ecoColdTomorrow)
        .replace("{n}", n).replace("{max}", max).replace("{temp}", this._num(Number(temps[day]), 1));
      return this._eco(text);
    });
    return lines.length ? `<p class="muted small">${lines.join("<br>")}</p>` : "";
  }

  // A heat pump's manual schedule (v0.99.0): its start and stop per weekday
  // in the weekly planner; a day that is off is greyed.
  _hpWeekCard(t, d) {
    const h = t.hp;
    const id = (dom, key) => this._hpId(d, dom, key);
    // v0.120.0: a run that passes midnight says so under its stop time.
    const next = (day) => {
      const from = this._timeOf(id("select", `${day}_start`));
      const till = this._timeOf(id("select", `${day}_stop`));
      const to = from && till ? passesMidnight(from, till) : "";
      return to === "midnight" ? h.midnight : to ? h.nextDays[DAYS[(DAYS.indexOf(day) + 1) % 7]] : "";
    };
    return this._weekPlanner(t, {
      title: h.week, note: h.manualNote, toggleLabel: h.dayOn, dims: true,
      toggle: (day) => id("switch", day),
      rows: [
        { toggle: true, label: h.dayOn },
        { label: h.from, kind: "time", cell: (day) => this._wpTime(id("select", `${day}_start`), `${h.days[day]} ${h.from}`) },
        { label: h.till, kind: "time", cell: (day) => this._wpTime(id("select", `${day}_stop`), `${h.days[day]} ${h.till}`, next(day)) },
      ],
    });
  }

  // A heat pump's schedule as a price chart (v0.31.0): run hours filled
  // purple (yellow on solar), hours held back by the outdoor limit outlined,
  // and in another colour those only the price limit stops (v0.122.0).
  _hpChart(t, a, color = null) {
    const h = t.hp;
    // Control: "Will run"; Shadow: "Would run" (v0.39.0).
    const runLabel = a.mode === "control" ? h.legendWillRun : h.legendRun;
    // Eco only (v0.41.0): no run hours, only the prices and the Eco hours.
    const usesSchedule = a.schedule_used !== false;
    const cols = a.hours.map((hour) => {
      const run = usesSchedule ? Number(hour.run) || 0 : 0;
      const blocked = usesSchedule && !run && Number(hour.scheduled) > 0;
      const kind = run > 0 ? (Number(hour.surplus_kwh) > 0 ? "solar" : "charge") : blocked ? "blocked"
        : usesSchedule && hour.price_stopped === true ? "price" : "";
      return {
        start: hour.start, price: hour.price, kind, eco: hour.eco === true, ecoColor: color,
        planLabel: kind === "solar" ? h.legendSolar : kind === "charge" ? runLabel : kind === "blocked" ? h.legendBlocked
          : kind === "price" ? h.legendPrice : "",
      };
    });
    const has = (k) => cols.some((c) => c.kind === k);
    if (cols.some((c) => c.eco)) cols.forEach((c) => { c.ecoShown = true; });
    const legend = [
      usesSchedule ? `<span><i class="dot a-charge"></i>${runLabel}</span>` : "",
      has("solar") ? `<span><i class="dot a-solar"></i>${h.legendSolar}</span>` : "",
      has("blocked") ? `<span><i class="dot plan-blocked"></i>${h.legendBlocked}</span>` : "",
      has("price") ? `<span><i class="dot plan-price"></i>${h.legendPrice}</span>` : "",
      cols.some((c) => c.eco) ? `<span><i class="dot eco"${color ? ` style="background:${color}"` : ""}></i>${this._eco(h.legendEco)}</span>` : "",
      this._unknownLegend(t, cols),
    ].join("");
    return this._planChart(t, cols, legend);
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
    const limitUnit = ((this._hass.states[this._hpId(d, "number", "max_price")] || {}).attributes || {}).unit_of_measurement || "";
    return `
      <div class="card">
        ${this._planHead(h.title)}
        ${(a.eco_now && a.eco_expensive) || a.schedule_used === false ? "" : `<div class="plan-now">
          <b>${a.mode === "control"
            ? (st.state === "run" ? h.willRun : h.willRest)
            : (st.state === "run" ? h.wouldRun : h.wouldRest)}</b>
          ${reason ? `<span class="plan-label">· ${reason}</span>` : ""}
        </div>`}
        ${this._ecoLine(t, a, ["on", "eco"].includes((this._hass.states[this._statusId(d)] || {}).state))}
        ${this._powerLine(t, a)}
        ${chart}
        ${this._stats(a.schedule_used === false ? [
          [this._eco(h.ecoHoursToday), `${(a.eco_hours || []).length} h`],
          [this._eco(h.ecoMax), `${this._num(Number(a.eco_max_hours) || 0, 0)} h`, this._gotoAttr(d.slug, "eco")],
        ] : [
          [h.plannedUntil.replace("{until}", this._untilLabel(a.planned_until)), `${this._num(Number(a.planned_hours) || 0, 1)} h`],
          a.schedule_mode === "auto" && [a.price_limit ? h.runHoursMax : h.runHours, `${this._num(Number(a.run_hours) || 0, 0)} h`, this._gotoAttr(d.slug, "onoff")],
          a.schedule_mode === "auto" && a.price_limit && [h.priceLimit, `${this._num(Number(a.max_price) || 0, 2)} ${this._esc(limitUnit)}`, this._gotoAttr(d.slug, "onoff")],
          Number(a.solar_hours) > 0 && [h.solarHours, `${this._num(Number(a.solar_hours), 1)} h`],
        ])}
      </div>`;
  }

  // Eco now or later (v0.35.0): what it is and why.
  _ecoLine(t, a, running) {
    const h = t.hp;
    // v0.41.1: the entity is in Eco although this is no Eco hour.
    if (a.eco_outside_hours && a.mode !== "read" && a.eco_expensive && a.control_type !== "onoff") {
      // v0.42.0: Control takes Eco away whoever set it.
      const why = a.mode !== "control" ? h.ecoOutsideWould
        : !a.eco_entity ? h.ecoNoEntity
        : h.ecoReleasing;
      return `<div class="plan-now"><b class="warn-text">${this._eco(h.ecoOutside)}</b><span class="plan-label">· ${this._eco(why)}</span></div>`;
    }
    if (!a.eco_expensive || !a.eco_reason || a.eco_reason === "read_mode" || a.control_type === "onoff") return "";
    const why = h.ecoReasons[a.eco_reason] || "";
    const hours = this._ecoRanges(a.eco_hours);
    if (a.eco_now) {
      const control = { owned: h.ecoSet, pending: h.ecoPending, failed: h.ecoFailed, by_hand: h.ecoByHand };
      // Control says what it does, Shadow what it would do (v0.39.0).
      const who = a.mode !== "control" ? h.ecoWould
        : !a.eco_entity ? h.ecoNoEntity
        : control[a.eco_control] || (a.eco_set_by_powerpilot ? h.ecoSet : h.ecoSets);
      // Eco is a saving mode, not off: running is expected (v0.38.0).
      const runs = running ? `<p class="muted small">${this._eco(h.ecoRunning)}</p>` : "";
      return `<div class="plan-now eco-now"><b>${h.ecoNow}</b><span class="plan-label">· ${this._eco(why)}${who ? ` · ${this._eco(who)}` : ""}</span></div>${runs}`;
    }
    return `<p class="muted small">${hours ? `${this._eco(h.ecoHours.replace("{hours}", hours))} · ` : ""}${this._eco(why)}</p>`;
  }

  // "17–19, 21–22" from a list of hour starts.
  _ecoRanges(list) {
    if (!Array.isArray(list) || !list.length) return "";
    const ms = list.map((x) => new Date(x).getTime()).sort((x, y) => x - y);
    const ranges = [];
    let from = ms[0];
    let to = ms[0];
    for (const v of ms.slice(1)) {
      if (v === to + 3600e3) { to = v; continue; }
      ranges.push([from, to]);
      from = v; to = v;
    }
    ranges.push([from, to]);
    return ranges.map(([x, y]) => `${this._hourLabel(new Date(x).toISOString())}–${this._hourLabel(new Date(y + 3600e3).toISOString())}`).join(", ");
  }
}
