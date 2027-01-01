/*
 * PowerPilot panel part (v0.102.2): an EV charger's and a car's cards:
 * the charge plan and its chart, the charger's settings and weekly planner,
 * the priority when the fuse runs short and the main fuse row.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  PRICE, GUEST_CAR, FUSE,
} = await import(`./core.js${Q}`);

export class EvPart {
  _weeklyPlanner(t, d) {
    const e = t.ev;
    const id = (dom, key) => this._hpId(d, dom, key);
    return this._weekPlanner(t, {
      title: e.week, note: e.weekNote, toggleLabel: e.carReady, anchor: "week",
      toggle: (day) => id("switch", `${day}_ready`),
      rows: [
        { label: e.weekEv, kind: "ev", cell: (day) => this._wpNumber(id("number", `${day}_target`)) },
        { toggle: true, label: e.carReady },
        { label: e.readyBy, kind: "time", cell: (day) => this._wpTime(id("select", `${day}_ready_time`), `${t.hp.days[day]} ${e.readyBy}`) },
      ],
    });
  }

  // The charger's Controls card (its tab; v0.109.0 also the section
  // `force` under its device card): Stop charging, then Force charging
  // with its current and target in one group. ``withStop`` false (the
  // device card in Simple view) leaves Stop charging out, as the charger's
  // card on the Overview does.
  _evControlsCard(t, d, withStop = true) {
    const e = t.ev;
    const c = e.ctl;
    const id = (dom, key) => this._hpId(d, dom, key);
    // v0.109.0: a small caption over each name; Stop charging its own box;
    // Force charging's current and target side by side with wide steppers
    // (stacked when narrow).
    const row = (cap, name, entity, tone) => `
        <div class="ctl-row">
          <div class="ctl-name"><span class="ctl-cap">${cap}</span><b>${name}</b></div>
          ${this._switchButton(entity, name, tone)}
        </div>`;
    const step = (key, cap, name) => (this._hass.states[id("number", key)] ? `
          <div class="ctl-step">
            <span class="ctl-cap">${cap}</span><b>${name}</b>
            ${this._stepper(t, id("number", key), 0)}
          </div>` : "");
    return `
      <div class="card ctl-card">
        <h2>${e.controls}<span class="ctl-hint">${c.hint}</span></h2>
        ${withStop ? `<div class="ctl-box">${row(c.stopCap, e.stop, id("switch", "stop"), "red")}</div>` : ""}
        <div class="ctl-box">
          ${row(c.boostCap, e.boost, id("switch", "boost"), "amber")}
          <div class="ctl-steps">
            ${step("boost_amps", c.currentCap, t.groups.current)}
            ${step("boost_target", c.targetCap, t.groups.target)}
          </div>
        </div>
        <p class="muted small xp">${e.controlsNote}</p>
      </div>`;
  }

  // v0.98.0: Force charging with its current and target in one group, then
  // the weekly planner. v0.114.0: the card below holds what is changed in
  // daily use; the rest is in `_evSetup`.
  _evSettingsCard(t, d) {
    const e = t.ev;
    const id = (dom, key) => this._hpId(d, dom, key);
    return `
      ${this._evControlsCard(t, d)}
      ${this._weeklyPlanner(t, d)}
      ${this._groupCard(t.groups.chargePlan, `
        ${this._hass.states[id("select", "car")] ? `
        <div class="setting">
          <span class="setting-name">${e.car}</span>
          ${this._carSelect(t, id("select", "car"))}
        </div>
        <p class="muted small xp">${e.carNote}</p>` : ""}
        ${this._evStep(t, d, "night_amps", e.nightAmps)}
        <div class="setting">
          <span class="setting-name">${e.keepWeekly}</span>
          ${this._switchButton(id("switch", "keep_weekly"), e.keepWeekly)}
        </div>
        <p class="muted small xp">${e.keepWeeklyNote}</p>
        <p class="muted small xp">${e.settingsNote}</p>`, "chargeplan")}`;
  }

  // One number of a charger with its note; "" when it does not exist.
  _evStep(t, d, key, name, note, digits = 0) {
    const id = this._hpId(d, "number", key);
    return this._hass.states[id] ? `
        <div class="setting">
          <span class="setting-name">${name}</span>
          ${this._stepper(t, id, digits)}
        </div>
        ${note ? `<p class="muted small xp">${note}</p>` : ""}` : "";
  }

  // Set once (v0.114.0, the Settings tab): the mode, the charge plan's
  // sun and battery limits, and Solar charging: on / off (v0.116.0, the
  // charger's `profile` select) and, while on, its fine-tuning.
  _evSetup(t, d) {
    const e = t.ev;
    const g = t.groups;
    const id = (dom, key) => this._hpId(d, dom, key);
    const mode = this._hass.states[id("select", "mode")];
    const m = mode ? mode.state : "read";
    const prof = this._hass.states[id("select", "profile")];
    const solar = prof && prof.state === "solar_surplus";
    const step = (...args) => this._evStep(t, d, ...args);
    return `${this._group(g.mode, `
        <div class="setting-block">
          <span class="setting-name">${t.hp.mode}</span>
          ${this._segmented(id("select", "mode"), t.modes)}
          <p class="muted small xp">${e.modeNotes[m] || e.modeNotes.read}</p>
        </div>`)}
        ${this._group(g.chargePlan, this._planStepSetting(t, d), "planstep")}
        ${this._group(g.planLimits, `
        ${step("solar_skip_kwh", e.solarSkip, e.solarSkipNote)}
        ${step("battery_first", e.batteryFirst, e.batteryFirstNote)}`)}
        ${this._group(g.solar, `
        <div class="setting">
          <span class="setting-name">${e.solarOn}</span>
          ${this._optionToggle(id("select", "profile"), "solar_surplus", "manual", e.solarOn)}
        </div>
        <p class="muted small xp">${e.solarOnNote}</p>
        ${solar ? `
        ${step("solar_start_offset", e.solarStart, e.solarStartNote, 1)}
        ${step("solar_max_amps", e.solarMax, e.solarMaxNote)}
        ${step("solar_drop_delay", e.solarDrop, e.solarDropNote)}
        ${step("spike_delay", e.spikeDelay, e.spikeDelayNote)}
        ${step("import_threshold", e.importThreshold, e.importThresholdNote)}` : ""}`)}`;
  }

  // The charge plan per hour or quarter hour (v0.128.0).
  _planStepSetting(t, d) {
    const e = t.ev;
    const id = this._hpId(d, "select", "plan_step");
    if (!this._hass.states[id]) return "";
    const hourly = !this._hasQuarters(this._hass.states[PRICE]);
    return `
        <div class="setting-block">
          <span class="setting-name">${e.planStep}</span>
          ${this._segmented(id, e.planSteps)}
          ${hourly ? `<p class="muted small">${e.planStepHourly}</p>` : ""}
          <p class="muted small xp">${e.planStepNote}</p>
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

  // v0.122.0: the car's sensors are silent and the level is the last known
  // one: what was read, when, and what the charger gave since. "" else.
  _rememberedLine(t, a) {
    if (!a.level_remembered || !this._hasPrice(a.level_read)) return "";
    const kwh = Number(a.charged_since_kwh) || 0;
    return t.ev.levelRemembered.replace("{level}", this._num(Number(a.level_read), 0))
      .replace("{at}", this._readAt(a.level_read_at))
      + (kwh >= 0.05 ? ` ${t.ev.levelCharged.replace("{kwh}", this._num(kwh, 1))}` : "");
  }

  // When something was read: the weekday, or the date from a week back.
  _readAt(iso) {
    const d = new Date(iso);
    if (!iso || Number.isNaN(d.getTime())) return "–";
    if (Date.now() - d.getTime() < 6 * 864e5) return `${this._weekday(d)} ${this._clock(d)}`;
    const lang = (this._hass && this._hass.language) || "en";
    return `${new Intl.DateTimeFormat(lang, { day: "numeric", month: "short" }).format(d)} ${this._clock(d)}`;
  }

  _weekday(d) {
    return new Intl.DateTimeFormat((this._hass && this._hass.language) || "en", { weekday: "short" }).format(d);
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
    const quarters = this._planQuarters(a);
    const chart = this._evChart(t, a);
    if (chartOnly) {
      return `<div class="card">${this._planHead(e.title, !!quarters)}
        ${chart || `<p class="muted">${this._noPricesText(t, this._hass.states[PRICE])}</p>`}</div>`;
    }
    const control = a.mode === "control";
    const now = e.states[st.state] || e.states.idle;
    const reason = this._evReason(t, a);
    const amps = (v) => `${this._num(Number(v) || 0, 0)} A`;
    // Short (v0.78.0): "Charger off" / "Charger 10 A".
    const action = Number(a.current_a) > 0
      ? (control ? e.sets : e.wouldSet).replace("{a}", amps(a.current_a))
      : (control ? e.sets : e.wouldSet).replace("{a}", e.off);
    // v0.99.0: on the charger's tab, not what its header shows (the car,
    // its level and target, the charger's state, charged today); the
    // charge plan card has no header and keeps them (the device card,
    // v0.103.0, has the header).
    const card = !!this._config && !this._withHero;
    const stats = [
      ...(card && a.car ? [[e.car, this._esc(this._carName(t, a.car))]] : []),
      ...(card ? [[e.carLevel, this._hasPrice(a.car_soc) ? `${a.level_remembered ? "≈ " : ""}${this._num(Number(a.car_soc), 0)} %` : "–"],
        [e.target, this._hasPrice(a.target_soc) ? `${this._num(Number(a.target_soc), 0)} %` : "–", this._gotoAttr(d.slug, "week")]] : []),
      [e.needed, this._hasPrice(a.needed_kwh) ? `${this._num(Number(a.needed_kwh), 1)} kWh` : "–"],
      [e.planned, `${quarters ? this._hoursText(quarters.size / 4) : (a.planned_hours || []).length} h · ${this._num(Number(a.planned_kwh) || 0, 1)} kWh`],
      [e.readyByShort, a.deadline ? this._untilLabel(a.deadline) : "–", this._gotoAttr(d.slug, "week")],
      ...(card ? [[e.charger, a.connected === false ? e.noCar
        : a.charger_state ? this._levelText(t, d) || this._deviceStateText(t, "ev_charger", a.charger_state)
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
    // v0.112.1: with one charger there is nothing to rank.
    const priority = this._manyChargers() ? this._priorityText(t, a) : "";
    // v0.112.0: the priority is the car's setting (the Settings tab).
    const car = a.car && this._hass.states[this._hpId({ slug: a.car }, "select", "priority")] ? a.car : "";
    if (priority) stats.push([e.priority.title, priority, this._gotoAttr(car, "priority")]);
    const charged = this._hass.states[this._hpId(d, "sensor", "charged_today")];
    if (card && charged && this._hasPrice(charged.state)) {
      stats.push([e.chargedToday, `${this._num(Number(charged.state), 1)} kWh`]);
    }
    if (Number(a.solar_hours) > 0) stats.push([t.hp.solarHours, `${this._hoursText(Number(a.solar_hours))} h`]);
    return `
      <div class="card">
        ${this._planHead(e.title, !!quarters)}
        <div class="plan-now">
          <b>${now}</b>
          ${reason ? `<span class="plan-label">· ${reason}</span>` : ""}
        </div>
        ${a.reason === "no_car" && (a.planned_hours || []).length
          ? `<p class="muted small">${e.plugInPlan.replace("{at}", this._untilLabel(quarters ? a.planned_quarters[0] : a.planned_hours[0]))}</p>` : ""}
        <p class="muted small">${action}</p>
        ${a.level_remembered ? `<p class="muted small">${this._rememberedLine(t, a)}</p>` : ""}
        ${this._solarLine(e, a)}
        ${a.solar_skip ? `<p class="muted small">${e.reserve}</p>` : ""}
        ${a.fuse_gave_way ? `<p class="muted small">${e.priority.gaveWay}</p>` : ""}
        ${chart}
        ${this._stats(stats)}
      </div>`;
  }

  // Hours counted in quarters: "3", "3,5", "3,25".
  _hoursText(h) {
    return this._num(h, Number.isInteger(h) ? 0 : Number.isInteger(h * 2) ? 1 : 2);
  }

  // Why the charger does what it does. A plan that waits for prices says
  // about when it is made (v0.131.0): "planned Thu around 13".
  _evReason(t, a) {
    const e = t.ev;
    const at = a.reason === "waiting_for_prices" && a.plan_expected_at ? new Date(a.plan_expected_at) : null;
    if (!at || !(at.getTime() > Date.now())) return e.reasons[a.reason] || "";
    const today = this._isoDay(at) === this._isoDay(new Date());
    const day = today ? e.plannedToday
      : new Intl.DateTimeFormat((this._hass && this._hass.language) || "en", { weekday: "short" }).format(at);
    return e.plannedAbout.replace("{day}", day).replace("{hour}", String(at.getHours()).padStart(2, "0"));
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
    // A plan per quarter hour (v0.128.0): the chart's columns are quarters.
    const price = this._hass.states[PRICE];
    const quarters = !!this._planQuarters(a) && this._hasQuarters(price);
    const shown = !quarters ? cols : this._quarterFrame(price, cols).map((c) => {
      const h = hours.find((x) => new Date(x.start).getTime() === this._hourStart(new Date(c.start))) || {};
      const k = Math.floor(new Date(c.start).getMinutes() / 15);
      const ev = Array.isArray(h.charge_q) ? Number(h.charge_q[k]) || 0 : 0;
      const kind = ev > 0 ? (Number(h.surplus_kwh) > 0 ? "solar" : "charge")
        : Array.isArray(h.cheapest_q) && h.cheapest_q[k] ? "cheap" : "";
      return { ...c, ev, kind, planLabel: kind === "solar" ? e.readSolar : kind === "charge" ? e.legendCharge : "" };
    });
    const has = (k) => shown.some((c) => c.kind === k);
    const legend = [
      // Planned charging and the cheapest hours always (v0.98.0).
      `<span><i class="dot a-charge"></i>${e.legendCharge}</span>`,
      has("solar") ? `<span><i class="dot a-solar"></i>${t.hp.legendSolar}</span>` : "",
      `<span><i class="dot ${quarters ? "cheap" : "plan-cheap"}"></i>${quarters ? e.legendCheapQ : e.legendCheap}</span>`,
      a.deadline ? `<span><i class="dot ready"></i>${e.chartEnds.replace("{at}", this._untilLabel(a.deadline))}</span>` : "",
      this._unknownLegend(t, shown),
    ].join("");
    // Every known hour is shown (v0.32.0, was cut at the ready time); the
    // ready time is a green line where it falls.
    const ready = a.deadline ? { at: a.deadline, label: e.readyMark.replace("{at}", this._untilLabel(a.deadline)) } : null;
    return this._planChart(t, shown, legend, ready, { quarters });
  }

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

  // v0.112.1: the priority only decides which of two or more chargers
  // gives way at the main fuse; with one it is not shown.
  _manyChargers() {
    return this._devices().filter((d) => d.type === "ev_charger").length > 1;
  }

  // A car's priority at the main fuse (v0.28.0; since v0.114.0 under
  // the Settings tab).
  _carSetup(t, d) {
    const p = t.ev.priority;
    const id = this._hpId(d, "select", "priority");
    if (!this._hass.states[id] || !this._manyChargers()) return "";
    return this._group(p.title, `
        <div class="setting">
          <span class="setting-name">${p.label}</span>
          ${this._segmented(id, p.options)}
        </div>
        <p class="muted small xp">${p.note}</p>`, "priority");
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

  // A phase's current as shown: a phase that sells is no load, 0 A
  // (v0.130.0, the user's wish; no minus). null = no reading.
  _phaseLoad(p) {
    const grid = p.grid_a === null || p.grid_a === undefined ? NaN : Number(p.grid_a);
    return Number.isFinite(grid) ? Math.max(0, grid) : null;
  }

  // The main fuse under the house picture (v0.93.0, its own Overview card
  // since v0.16.0): the current per phase against the fuse and the room
  // left for the chargers. Read only. Not in the Simple view, unless a
  // house card asks for it (`always`, v0.96.0: the card's show_fuse).
  // `head` false (v0.111.0, the load balancing card): without the
  // fuse's own heading, which the card's header shows.
  _fuseRow(t, always = false, head = true) {
    const st = this._hass.states[FUSE];
    if (!st || (this._simple() && !always)) return "";
    const f = t.fuse;
    const a = st.attributes;
    const fuse = Number(a.fuse_a) || 0;
    if (!fuse) return "";
    const phases = Array.isArray(a.phases) ? a.phases : [];
    const rows = phases.map((p) => {
      const grid = this._phaseLoad(p);
      const known = grid !== null;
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
        ${head ? `<div class="fuse-head"><span>${f.title} <b>${this._num(fuse, 0)} A</b></span></div>` : ""}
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

  // The load balancing card (v0.111.0): the main fuse as a device header,
  // so that it stacks with the device cards. The circle is the most loaded
  // phase against the fuse (green, amber from 80 %, red over the fuse),
  // the tiles each phase's current, and the phase bars (house and EV
  // chargers) under it. Read only; also in Simple. "" without a fuse.
  _loadBalanceCard(t) {
    const st = this._hass.states[FUSE];
    const f = t.fuse;
    const a = st ? st.attributes : {};
    const fuse = Number(a.fuse_a) || 0;
    if (!st || !fuse) return "";
    const phases = Array.isArray(a.phases) ? a.phases : [];
    const known = phases.filter((p) => this._phaseLoad(p) !== null);
    const top = a.valid && known.length
      ? known.reduce((m, p) => (Number(p.grid_a) > Number(m.grid_a) ? p : m)) : null;
    const load = top ? (this._phaseLoad(top) / fuse) * 100 : null;
    const color = load === null ? "var(--evsc-fg-mid)" : load > 100 ? "var(--evsc-sys-red)"
      : load >= 80 ? "var(--evsc-sys-orange)" : "var(--evsc-aurora-green)";
    const tiles = (phases.length ? phases : [{ phase: 1 }, { phase: 2 }, { phase: 3 }]).map((p) => {
      const ok = a.valid && known.includes(p);
      return `<div class="tile"><span>L${this._esc(p.phase)}</span><b>${ok ? `${this._num(this._phaseLoad(p), 1)} A` : "–"}</b></div>`;
    }).join("");
    let status = f.modes[a.mode] || "";
    let tone = "";
    if (a.overloaded) [status, tone] = [f.overloaded, "alert"];
    else if (!a.valid) status = f.noDataShort;
    const legend = top
      ? [`<div style="color:${color}"><span class="ring-dot"></span>${f.mostLoaded.replace("{phase}", `L${this._esc(top.phase)}`)}</div>`] : [];
    const hero = this._hero({
      banner: "", bannerText: "", outer: load === null ? null : Math.min(100, load), inner: null, tick: null,
      big: top ? `${this._num(this._phaseLoad(top), 1)} A` : "–", sub: f.of.replace("{a}", `${this._num(fuse, 0)} A`),
      legend, color, icon: "mdi:fuse", name: f.title, status, tone, tileHtml: tiles,
    });
    return `${hero}<div class="card fuse-card">${this._fuseRow(t, true, false)}</div>`;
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
}
