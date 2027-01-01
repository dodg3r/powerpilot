/*
 * PowerPilot panel part (v0.92.0): A device's tab: weather, the battery's
 * value and cycles, the device card and the hero card (level ring).
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  HOUSE, PRICE, PLAN, COVERS_EV, IDLE_W, DEVICE_COLORS,
  DEVICE_ICONS, DEVICE_SECTIONS,
} = await import(`./core.js${Q}`);

export class DeviceTabPart {
  // The outdoor temperature over the price chart (v0.85.0, details): a
  // thin line, the coldest and warmest hour marked by their value.
  _tempLine(t, price, hourCols) {
    const list = price && Array.isArray(price.attributes.temps) ? price.attributes.temps : [];
    if (!list.length || !hourCols.length) return "";
    const map = new Map(list.map(([s, v]) => [new Date(s).getTime(), Number(v)]));
    const pts = [];
    hourCols.forEach((c, i) => {
      const v = map.get(new Date(c.start).getTime());
      if (Number.isFinite(v)) pts.push([i + 0.5, v]);
    });
    if (pts.length < 2) return "";
    const lo = Math.min(...pts.map((p) => p[1]));
    const hi = Math.max(...pts.map((p) => p[1]));
    const span = Math.max(4, hi - lo);
    const y = (v) => (88 - ((v - lo) / span) * 70).toFixed(1);
    const at = (v) => pts.find((p) => p[1] === v);
    const label = (p) => `<span class="np-temp-label" style="left:${Math.min(90, Math.max(4, (p[0] / hourCols.length) * 100)).toFixed(1)}%;top:${y(p[1])}%">${this._num(p[1], 0)}°</span>`;
    return `
      <svg class="np-temp" viewBox="0 0 ${hourCols.length} 100" preserveAspectRatio="none" aria-hidden="true">
        <polyline points="${pts.map((p) => `${p[0]},${y(p[1])}`).join(" ")}" vector-effect="non-scaling-stroke"/>
      </svg>
      ${label(at(lo))}${hi !== lo ? label(at(hi)) : ""}`;
  }

  // Battery tab (v0.19.0): the battery used at home, now and today.
  _batteryValueCard(t) {
    const house = this._hass.states[HOUSE];
    if (!house) return "";
    const h = house.attributes;
    if (!h.has_grid || !h.battery_today) return "";
    const b = t.batteryValue;
    const price = this._hass.states[PRICE];
    const unit = (price && price.attributes.unit_of_measurement) || "";
    const money = unit.split("/")[0] || "";
    const kr = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 2)}${money ? ` ${money}` : ""}` : "–");
    const kwh = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 1)} kWh` : "–");
    const today = h.battery_today;
    const tiles = [
      [b.homeNow, this._power(h.battery_home_w)],
      [b.homeToday, `${kwh(today.self_use_kwh)} · ${kr(today.self_use_value)}`],
    ];
    return `
      <div class="card">
        <h2>${b.title}</h2>
        <div class="tiles">
          ${tiles.map(([label, value]) => `<div class="tile"><span>${label}</span><b>${value}</b></div>`).join("")}
        </div>
        <p class="muted small xp">${b.note}</p>
      </div>`;
  }

  // Battery tab (v0.51.0): cycles per day, the last 14 days as bars with
  // the battery plan's daily limit as a dashed line when it has one.
  _cyclesCard(t, device) {
    const st = this._hass.states[this._cyclesId(device)];
    if (!st) return "";
    const c = t.cycles;
    const a = st.attributes;
    if (!this._hasPrice(a.capacity_kwh)) {
      return `<div class="card"><h2>${c.title}</h2><p class="muted">${c.noSize}</p></div>`;
    }
    const days = (Array.isArray(a.days) ? a.days : []).filter((d) => this._hasPrice(d.cycles)).slice(-14);
    if (!days.length) {
      return `<div class="card"><h2>${c.title}</h2><p class="muted">${c.empty}</p></div>`;
    }
    const limitSt = this._hass.states["number.powerpilot_max_battery_cycles"];
    const limit = limitSt && Number(limitSt.state) > 0 ? Number(limitSt.state) : null;
    const top = Math.max(0.1, limit || 0, ...days.map((d) => Number(d.cycles))) * 1.08;
    const many = days.length > 7;
    const lang = (this._hass && this._hass.language) || "en";
    const dayName = (iso) => {
      const d = this._dateOf(String(iso).slice(0, 10));
      const wd = d.toLocaleDateString(lang, { weekday: "short" }).replace(/\.$/, "");
      const name = `${wd.charAt(0).toUpperCase()}${wd.slice(1)}`;
      return many ? `${name}<br>${d.getDate()}` : `${name} ${d.getDate()}`;
    };
    const line = limit ? `<i class="cyc-limit" style="bottom:${((limit / top) * 100).toFixed(1)}%"></i>` : "";
    const cols = days.map((d) => {
      const n = Number(d.cycles);
      const pct = Math.max(2, (n / top) * 100);
      return `
      <div class="hcol">
        <div class="hbody"><div class="hpos"><div class="cyc-area"><i class="hb cyc" style="height:${pct.toFixed(1)}%"
          title="${this._num(n, 2)} · ${c.out.replace("{kwh}", this._num(Number(d.discharged_kwh), 1))}"><em>${this._num(n, 1)}</em></i>${line}</div></div></div>
        <span>${dayName(d.date)}</span>
      </div>`;
    }).join("");
    // The limit line sits in the bars' area (below the 16 px label room).
    const finished = (Array.isArray(a.days) ? a.days : []).filter((d) => this._hasPrice(d.cycles)).length - (this._hasPrice(st.state) ? 1 : 0);
    const today = this._hasPrice(st.state)
      ? `<b><small>${c.out.replace("{kwh}", this._num(Number(a.discharged_today_kwh), 1))}</small>${this._num(Number(st.state), 2)}</b>`
      : "<b>–</b>";
    const avg = this._hasPrice(a.average_cycles) ? `<b>${this._num(Number(a.average_cycles), 2)}</b>` : "<b>–</b>";
    return `
      <div class="card">
        <h2>${c.title}</h2>
        <div class="hchart${many ? " many" : ""}">${cols}</div>
        <div class="np-legend">
          <span><i class="dot cyc"></i>${c.legend}</span>
          ${limit ? `<span><i class="dot cyc-line"></i>${c.legendLimit}</span>` : ""}
        </div>
        <div class="stats hstats">
          <div><span>${c.today}</span>${today}</div>
          <div><span>${c.average.replace("{n}", Math.max(0, finished))}</span>${avg}</div>
          <div><span>${c.limit}</span><b>${limit ? this._num(limit, 1) : c.noLimit}</b></div>
        </div>
        <p class="muted small xp">${c.note}</p>
      </div>`;
  }

  // ``color`` (v0.50.0): the device's colour for the hours it marks.
  _miniStrip(cells, kind, color) {
    return `<span class="mini${kind ? ` ${kind}` : ""}">${cells.map(([, run]) =>
      `<i style="opacity:${run > 0 ? Math.max(0.35, run) : 1}${run > 0 && color ? `;background:${color}` : ""}" class="${run > 0 ? "on" : ""}"></i>`).join("")}</span>`;
  }

  // "Fri 24:00" for the end of the plan (midnight reads as 24:00 of the day before).
  _untilLabel(iso) {
    if (!iso) return "–";
    let d = new Date(iso);
    let time = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    if (d.getHours() === 0 && d.getMinutes() === 0) {
      d = new Date(d.getTime() - 60e3);
      time = "24:00";
    }
    const lang = (this._hass && this._hass.language) || "en";
    const day = new Intl.DateTimeFormat(lang, { weekday: "short" }).format(d);
    return `${day} ${time}`;
  }


  // Battery tab (v0.99.0): the battery's plan in the same card as the
  // other devices' plans: what it does now, the plan over the prices and
  // the plan's basis (the weather card's lines, v0.85.0). Under the
  // inverter's own AI the hours are PowerPilot's suggestion.
  _batteryPlanCard(t) {
    const plan = this._hass.states[PLAN];
    if (!plan) return "";
    const a = plan.attributes;
    const hours = Array.isArray(a.hours) ? a.hours : [];
    if (!hours.length) return "";
    const b = t.batteryPlan;
    // v0.100.0: the readout names the hour's action once (it said it
    // twice, "Sells to the grid Sells to the grid", from a plan label),
    // as PowerPilot's suggestion under the inverter's own AI.
    const cols = hours.map((h) => ({
      start: h.start, price: h.price, kind: h.action || "", action: h.action,
      batHouse: h.battery_house_kwh, batSold: h.battery_export_kwh, suggested: !!a.suggestion,
    }));
    const legend = (a.suggestion ? this._suggestKey(t) : "") + this._actionLegend(t, cols) + this._unknownLegend(t, cols);
    const action = a.suggestion ? a.suggestion_action : plan.state;
    const now = t.action[action] ? this._actionName(t, action, this._hourNow(a)) : "";
    const reason = !a.suggestion && a.reason && t.reason[a.reason];
    const count = (k) => hours.filter((h) => h.action === k).length;
    const stats = this._actionKeys(cols).filter((k) => count(k) > 0).map((k) => [t.action[k], `${count(k)} h`]);
    if (this._hasPrice(a.outdoor_temperature)) stats.push([t.outdoorNow, `${this._num(Number(a.outdoor_temperature), 1)} °C`]);
    const slope = Number(a.load_slope_kw_per_c);
    if (slope > 0) stats.push([t.tempEffect, `+${this._num(slope, 2)} kW`]);
    const day = hours.slice(0, 24);
    const temps = day.filter((h) => this._hasPrice(h.temp));
    const w = t.weather;
    const load = day.reduce((x, h) => x + (Number(h.load_kwh) || 0), 0);
    const weather = temps.length
      ? `<p class="muted small">${w.ahead.replace("{h}", day.length).replace("{kwh}", this._num(load, 1))
        .replace("{temp}", this._num(temps.reduce((x, h) => x + Number(h.temp), 0) / temps.length, 1))}</p>
        <p class="muted small xp">${slope > 0 ? w.slope.replace("{kw}", this._num(slope, 2)) : w.noSlope}</p>` : "";
    return `
      <div class="card">
        ${this._planHead(b.title)}
        ${now ? `<div class="plan-now">${a.suggestion ? `<span class="plan-label">${t.suggestion}:</span>` : ""}<b class="act a-${action}">${now}</b>${reason ? `<span class="plan-label">· ${reason}</span>` : ""}</div>` : ""}
        ${weather}
        ${this._planChart(t, cols, legend)}
        ${stats.length ? this._stats(stats) : ""}
      </div>`;
  }

  _deviceTab(t, devices, device) {
    if (!devices.length || !device) {
      return `<div class="card"><p class="muted">${t.devicesEmpty}</p></div>`;
    }
    const picker = this._tab === "devices" ? `
      <div class="card">
        <select class="device-select" data-device-select aria-label="${t.devices}">
          ${devices.map((d) => `<option value="${this._esc(d.slug)}" ${d.slug === device.slug ? "selected" : ""}>
            ${this._esc(d.name)}</option>`).join("")}
        </select>
      </div>` : "";
    return picker + this._deviceWhole(t, device);
  }

  // Everything on a device's tab (v0.121.0: also the dashboard device card
  // with `whole`, so the two never differ). In Simple, which has no device
  // tabs, the parts that are plain enough for it (`_deviceSection`).
  _deviceWhole(t, device) {
    if (this._simple()) {
      return this._deviceCard(t, device)
        + (DEVICE_SECTIONS[device.type] || []).map((key) => this._deviceSection(t, device, key)).join("");
    }
    // v0.99.0: every device tab in the same order: the device, its plan,
    // what controls it now (an EV charger's Force charging), its weekly
    // planner, what it gave and the settings changed in daily use, each
    // group a card of its own (v0.117.0). v0.114.0:
    // what is set once is on the Settings tab, linked last.
    let extra = "";
    if (device.type === "solar") extra = this._solarValueCard(t) + this._solarLearnCard(t);
    if (device.type === "ev_charger" && this._hass.states[this._chargePlanId(device)]) {
      extra = this._evPlanCard(t, device) + this._evSettingsCard(t, device);
    }
    if (device.type === "heat_pump") {
      const sched = this._hass.states[this._hpId(device, "select", "schedule_mode")];
      const week = sched && sched.state === "manual" && this._hpUsesSchedule(device) ? this._hpWeekCard(t, device) : "";
      extra = this._scheduleCard(t, device) + week + this._hpSettingsCard(t, device);
    } else if (device.type === "battery") {
      // The battery's plan and what it gave.
      const plan = this._hass.states[PLAN];
      extra = plan
        ? `${this._batteryPlanCard(t)}${this._batteryValueCard(t)}${this._historyCard(t, plan, this._inverter())}${this._cyclesCard(t, device)}`
        : `${this._batteryValueCard(t)}${this._cyclesCard(t, device)}<div class="card"><p class="muted">${t.planHint}</p></div>`;
    }
    return this._deviceCard(t, device) + extra + this._setupLink(t, device);
  }

  // One of a device's own cards under its header (v0.103.0 the dashboard
  // device card, v0.104.0 also the Overview's device card), by
  // DEVICE_SECTIONS: its plan, its weekly planner (a heat pump's only with
  // a manual schedule; Advanced only: it sets PowerPilot's own settings)
  // or what it gave; v0.107.0: a heat pump's Auto / Manual schedule choice
  // (Advanced only, as on its tab, where the schedule is used). Empty where
  // the device has nothing to show.
  _deviceSection(t, device, key) {
    const type = device.type;
    if (key === "schedule") {
      if (this._simple() || type !== "heat_pump" || !this._hpUsesSchedule(device)) return "";
      const h = t.hp;
      if (!this._hass.states[this._hpId(device, "select", "schedule_mode")]) return "";
      return `
      <div class="card section-schedule">
        <div class="setting">
          <span class="setting-name">${h.schedule}</span>
          ${this._segmented(this._hpId(device, "select", "schedule_mode"), h.schedules)}
        </div>
      </div>`;
    }
    if (key === "plan") {
      if (type === "heat_pump") return this._scheduleCard(t, device);
      if (type === "ev_charger") return this._evPlanCard(t, device);
      if (type === "battery") return this._hass.states[PLAN] ? this._batteryPlanCard(t) : "";
    }
    if (key === "force") {
      // v0.109.0: the charger tab's grey Controls card (Stop charging and
      // Force charging), not the Overview card's coloured box; in Simple
      // without Stop charging.
      if (type !== "ev_charger" || !this._hass.states[this._hpId(device, "switch", "boost")]) return "";
      return this._evControlsCard(t, device, !this._simple());
    }
    if (key === "week") {
      if (this._simple()) return "";
      if (type === "ev_charger") return this._hass.states[this._chargePlanId(device)] ? this._weeklyPlanner(t, device) : "";
      if (type === "heat_pump") {
        const sched = this._hass.states[this._hpId(device, "select", "schedule_mode")];
        return sched && sched.state === "manual" && this._hpUsesSchedule(device) ? this._hpWeekCard(t, device) : "";
      }
    }
    if (key === "value") {
      if (type === "battery") return this._batteryValueCard(t);
      if (type === "solar") return this._solarValueCard(t);
    }
    return "";
  }

  // v0.99.0: one header for every device (the hero: a circle, the name,
  // a status line and tiles). The tiles hold numbers only; the state is
  // the status line's.
  _deviceCard(t, device) {
    const status = this._hass.states[this._statusId(device)];
    const energy = this._hass.states[this._energyId(device)];
    const a = status ? status.attributes : {};
    const temp = (v) => (v === null || v === undefined ? "–" : `${this._num(Number(v), 1)} °C`);
    const kwhOf = (v) => (v === null || v === undefined || Number.isNaN(Number(v)) ? "–" : `${this._num(Number(v), 1)} kWh`);
    let power = this._power(a.power_w !== undefined ? a.power_w : device.power_w);
    // Power worked out from a current sensor (v0.97.0): an estimate.
    if (a.power_source === "current" && power !== "–") power = `≈ ${power}`;
    const tiles = [];
    if (device.type === "heat_pump") {
      const hp = this._hpParts(status ? status.state : device.status, this._ecoShown(device, a.eco !== undefined ? a.eco : device.eco));
      if (hp.eco !== null) tiles.push([this._eco(t.hpState.eco), hp.eco ? t.hpState.on : t.hpState.off, this._gotoAttr(device.slug, "eco")]);
      tiles.push([t.indoor, temp(a.indoor_temperature)], [t.outdoor, temp(a.outdoor_temperature)]);
    } else if (device.type === "ev_charger") {
      tiles.push([t.power, power]);
      const charged = this._hass.states[this._hpId(device, "sensor", "charged_today")];
      if (charged && this._hasPrice(charged.state)) {
        const cost = this._hasPrice(charged.attributes.cost) ? ` · ${this._num(Number(charged.attributes.cost), 2)} ${this._money(t)}` : "";
        tiles.push([t.ev.chargedToday, `${kwhOf(charged.state)}${cost}`]);
      }
      const word = this._chargerWord(t, device);
      if (word) tiles.push([t.ev.chargerStatus, this._esc(word)]);
    } else if (device.type === "car") {
      const e = t.ev;
      const on = Array.isArray(a.chargers) ? a.chargers : [];
      const names = this._devices().filter((x) => on.includes(x.slug)).map((x) => this._esc(x.name));
      tiles.push([e.carLimit, this._hasPrice(a.limit) ? `${this._num(Number(a.limit), 0)} %` : "–"],
        [e.carBattery, this._hasPrice(a.capacity_kwh) ? `${this._num(Number(a.capacity_kwh), 0)} kWh` : "–"],
        [e.carOn, names.length ? names.join(", ") : e.carNone]);
    } else if (device.type === "battery") {
      tiles.push([t.power, power]);
      // What the house can still take from it before the plan's lowest level (v0.36.0).
      if (this._hasPrice(a.usable_kwh)) tiles.push([t.usableEnergy, kwhOf(a.usable_kwh), this._gotoAttr(device.slug, "planner")]);
      const cyc = this._hass.states[this._cyclesId(device)];
      if (cyc && this._hasPrice(cyc.state)) tiles.push([t.cycles.todayTile, this._num(Number(cyc.state), 2)]);
    } else if (device.type === "solar") {
      const house = this._hass.states[HOUSE];
      const h = house ? house.attributes : {};
      tiles.push([t.forecastToday, kwhOf(this._solarForecast(a.forecast_today_kwh, "today"))],
        [t.forecastTomorrow, kwhOf(this._solarForecast(a.forecast_tomorrow_kwh, "tomorrow"))]);
      // Sold is one figure for the whole house on the Overview (v0.20.0).
      if (h.has_grid) tiles.push([t.selfUse, this._power(h.solar_self_use_w)]);
    }
    // v0.112.0: a tile that is a setting goes to it (`_gotoAttr`).
    const tileHtml = tiles.map(([label, value, go]) => `<div class="tile"${go || ""}><span>${label}</span><b>${value}</b></div>`).join("");
    return this._heroCard(t, device, a, tileHtml, { power, energy: energy ? energy.state : null });
  }

  // The charger's own status in its integration's words (v0.123.0), next to
  // PowerPilot's in the status line; "" without a status sensor.
  _chargerWord(t, device) {
    const plan = this._hass.states[this._chargePlanId(device)];
    const id = plan && plan.attributes.charger_status_entity;
    if (!id) return "";
    const state = this._hass.states[id];
    const raw = state ? state.state : plan.attributes.charger_status;
    if (!raw || ["unavailable", "unknown"].includes(raw)) return t.states.ev_charger.offline;
    if (state && typeof this._hass.formatEntityState === "function") {
      const text = this._hass.formatEntityState(state);
      if (text && text !== raw) return text;
    }
    const plain = String(raw).replace(/_/g, " ");
    return plain.charAt(0).toUpperCase() + plain.slice(1);
  }

  // The EV Smart Charger hero (v0.25.0): a ring with the level, a banner
  // while something live happens and the device's tiles beside it.
  // Charger: the car's level (outer, green, a mark at the target) and the
  // home battery (inner, violet) only when it is set to cover the car
  // (v0.32.0; was always, an EV Smart Charger leftover). Car: its level and a
  // mark at its charge limit. Home battery: its level.
  _heroCard(t, device, a, tileHtml, live = {}) {
    const e = t.ev;
    const pct = (v) => (this._hasPrice(v) ? Math.max(0, Math.min(100, Number(v))) : null);
    const pctText = (v) => `${this._num(v, 0)}%`;
    const house = this._hass.states[HOUSE];
    const h = house ? house.attributes : {};
    let outer = null;
    let inner = null;
    let tick = null;
    let banner = "";
    let status = "";
    let tone = "";
    let sub = "";
    let big = null;
    const legend = [];
    if (device.type === "ev_charger") {
      const plan = this._hass.states[this._chargePlanId(device)];
      const pa = plan ? plan.attributes : {};
      outer = pct(pa.car_soc);
      tick = pct(pa.target_soc);
      if (pa.level_remembered && outer !== null) sub = e.lastKnown;
      const covers = this._hass.states[COVERS_EV];
      if (h.has_battery && covers && covers.state === "on") inner = pct(h.battery_soc);
      const on = (key) => {
        const st = this._hass.states[this._hpId(device, "switch", key)];
        return st && st.state === "on";
      };
      const w = Number(a.power_w !== undefined ? a.power_w : device.power_w);
      const charging = w > IDLE_W;
      if (on("stop")) banner = "stop";
      else if (on("boost") && charging) banner = "boost";
      else if (plan && plan.state === "paused") banner = "paused";
      else if (charging && pa.reason === "planned") banner = "plan";
      else if (charging) banner = "charging";
      if (plan) {
        status = e.states[plan.state] || e.states.idle;
        const reason = this._evReason(t, pa);
        if (pa.reason === "full") {
          status = this._deviceStateText(t, device.type, "complete") + (on("boost") ? ` · ${e.boost}` : "");
        } else if (reason) status += ` · ${reason}`;
        const level = charging || plan.state === "paused" ? "" : this._levelText(t, device);
        if (level) status = level + (on("boost") ? ` · ${e.boost}` : "");
        tone = charging ? "charging" : plan.state === "paused" ? "alert" : "";
      }
      const name = pa.car ? this._esc(this._carName(t, pa.car)) : e.ringCar;
      legend.push(`<div class="ring-ev"${tick !== null ? this._gotoAttr(device.slug, "week") : ""}><span class="ring-dot"></span>${name}${tick !== null ? ` · ${e.ringTarget.replace("{v}", pctText(tick))}` : ""}</div>`);
      if (inner !== null) legend.push(`<div class="ring-home"><span class="ring-dot"></span>${e.ringBattery}</div>`);
    } else if (device.type === "car") {
      outer = pct(a.level);
      tick = pct(a.limit);
      status = this._levelText(t, device) || this._deviceStateText(t, device.type, a.status || device.status);
      if (a.level_remembered && outer !== null) {
        sub = e.lastKnown;
        status += ` · ${this._rememberedLine(t, a)}`;
      }
      legend.push(`<div class="ring-ev"><span class="ring-dot"></span>${e.ringCar}${tick !== null ? ` · ${e.ringLimit.replace("{v}", pctText(tick))}` : ""}</div>`);
    } else if (device.type !== "battery") {
      // A heat pump, solar panels or another device (v0.99.0): its power
      // now in the circle and its energy today under it; solar fills the
      // circle with produced today against the forecast.
      big = live.power;
      status = this._deviceStateText(t, device.type, (this._hass.states[this._statusId(device)] || {}).state || device.status, this._ecoShown(device));
      const kwh = device.type === "solar" ? Number(a.produced_today_kwh) : Number(live.energy);
      if (live.energy !== null || device.type === "solar") {
        if (Number.isFinite(kwh)) sub = t.hero.today.replace("{kwh}", `${this._num(kwh, 1)} kWh`);
      }
      if (device.type === "solar") {
        const forecast = Number(this._solarForecast(a.forecast_today_kwh, "today"));
        if (forecast > 0 && Number.isFinite(kwh)) {
          outer = Math.min(100, (kwh / forecast) * 100);
          legend.push(`<div class="ring-solar"><span class="ring-dot"></span>${t.hero.solar}</div>`);
        }
      }
    } else {
      inner = null;
      outer = pct(a.level);
      // The energy in the home battery under its level (v0.36.0).
      if (outer !== null && this._hasPrice(a.stored_kwh)) {
        sub = this._hasPrice(a.capacity_kwh)
          ? `${this._num(Number(a.stored_kwh), 1)} / ${this._num(Number(a.capacity_kwh), 1)} kWh`
          : `${this._num(Number(a.stored_kwh), 1)} kWh`;
      }
      status = this._deviceStateText(t, device.type, a.status || device.status);
      legend.push(`<div class="ring-home"><span class="ring-dot"></span>${e.ringBattery}</div>`);
    }
    const ringTone = { heat_pump: this._deviceColor(device) || DEVICE_COLORS.heat_pump, solar: DEVICE_COLORS.solar, other: DEVICE_COLORS.other };
    const color = device.type === "battery" ? "var(--evsc-aurora-violet)" : ringTone[device.type] || "var(--evsc-aurora-green)";
    return this._hero({
      banner, bannerText: banner ? e.banner[banner] : "", outer, inner, tick, big, sub, legend, color,
      icon: DEVICE_ICONS[device.type] || DEVICE_ICONS.other, name: this._esc(device.name), status, tone, tileHtml,
    });
  }

  // The header's drawing (v0.111.0, shared with the load balancing card):
  // the circle (outer value 0-100 in `color`, an optional inner violet
  // one, a mark at `tick`, the headline `big` or the outer value, `sub`
  // under it, `legend` lines under the circle), a banner, the icon and
  // name, the status line and the tiles.
  _hero(o) {
    const { banner, bannerText, outer, inner, tick, big, sub, legend, color: outerColor, icon, name, status, tone, tileHtml } = o;
    const pctText = (v) => `${this._num(v, 0)}%`;
    const R = 96;
    const r = 76;
    const C = 2 * Math.PI * R;
    const c = 2 * Math.PI * r;
    const mark = (radius, v) => {
      if (v === null) return "";
      const ang = (v / 100) * 360;
      return `<g class="ring-target" transform="rotate(${ang.toFixed(1)} 110 110)">
        <line x1="${110 + radius - 10}" y1="110" x2="${110 + radius + 10}" y2="110"/></g>`;
    };
    const ring = `
      <div class="hero-ring-wrap">
        <div class="hero-ring">
          <svg viewBox="0 0 220 220" aria-hidden="true">
            <circle class="ring-track" cx="110" cy="110" r="${R}" stroke-width="13" style="color:${outerColor}"/>
            ${outer !== null ? `<circle class="ring-progress" cx="110" cy="110" r="${R}" stroke-width="13"
              style="color:${outerColor};stroke:${outerColor}" stroke-dasharray="${C.toFixed(1)}"
              stroke-dashoffset="${(C * (1 - outer / 100)).toFixed(1)}"/>` : ""}
            ${inner !== null ? `<circle class="ring-track" cx="110" cy="110" r="${r}" stroke-width="13" style="color:var(--evsc-aurora-violet)"/>
            <circle class="ring-progress" cx="110" cy="110" r="${r}" stroke-width="13"
              style="color:var(--evsc-aurora-violet);stroke:var(--evsc-aurora-violet)" stroke-dasharray="${c.toFixed(1)}"
              stroke-dashoffset="${(c * (1 - inner / 100)).toFixed(1)}"/>` : ""}
            ${mark(R, tick)}
          </svg>
          <div class="hero-ring-center">
            <div class="ring-headline${big ? " power" : ""}" style="color:${outerColor}">${big || (outer !== null ? pctText(outer) : "–")}</div>
            ${inner !== null ? `<div class="ring-inner">${pctText(inner)}</div>` : ""}
            ${sub ? `<div class="ring-sub">${sub}</div>` : ""}
          </div>
        </div>
        ${legend.length ? `<div class="hero-ring-legend">${legend.join("")}</div>` : ""}
      </div>`;
    return `
      <div class="hero${banner ? ` hero-state-${banner}` : ""}">
        ${banner ? `<div class="hero-banner banner-${banner}" role="status"><span class="hero-banner-dot"></span>${bannerText}</div>` : ""}
        <div class="hero-body">
          ${ring}
          <div class="hero-main">
            <h1><ha-icon icon="${icon}"></ha-icon>${name}</h1>
            ${status ? `<p class="hero-status"${tone ? ` data-tone="${tone}"` : ""}>${status}</p>` : ""}
            <div class="tiles">${tileHtml}</div>
          </div>
        </div>
      </div>`;
  }
}
