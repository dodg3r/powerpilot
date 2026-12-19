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
  DEVICE_ICONS,
} = await import(`./core.js${Q}`);

export class DeviceTabPart {
  // Battery tab (v0.85.0): the weather in the plan, the house use ahead
  // and what one degree colder costs.
  _weatherCard(t) {
    const plan = this._hass.states[PLAN];
    if (!plan) return "";
    const a = plan.attributes;
    const hours = (Array.isArray(a.hours) ? a.hours : []).slice(0, 24);
    const temps = hours.filter((h) => this._hasPrice(h.temp));
    if (!temps.length) return "";
    const w = t.weather;
    const load = hours.reduce((x, h) => x + (Number(h.load_kwh) || 0), 0);
    const mean = temps.reduce((x, h) => x + Number(h.temp), 0) / temps.length;
    const slope = Number(a.load_slope_kw_per_c);
    return `
      <div class="card">
        <h2>${w.title}</h2>
        <p>${w.ahead.replace("{h}", hours.length).replace("{kwh}", this._num(load, 1)).replace("{temp}", this._num(mean, 1))}</p>
        <p class="muted small">${slope > 0 ? w.slope.replace("{kw}", this._num(slope, 2)) : w.noSlope}</p>
      </div>`;
  }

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
        <div class="np-legend xp">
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
    let extra = "";
    if (device.type === "solar") extra = this._solarValueCard(t) + this._solarLearnCard(t);
    if (device.type === "ev_charger" && this._hass.states[this._chargePlanId(device)]) {
      extra = this._evPlanCard(t, device) + this._evSettingsCard(t, device);
    }
    if (device.type === "car") extra = this._carSettingsCard(t, device);
    if (device.type === "heat_pump") {
      extra = this._scheduleCard(t, device) + this._hpSettingsCard(t, device);
    } else if (device.type === "battery") {
      // The battery's own mode, plan settings and plan against outcome (v0.13.0).
      const plan = this._hass.states[PLAN];
      extra = plan
        ? `${this._batteryValueCard(t)}${this._cyclesCard(t, device)}${this._weatherCard(t)}${this._modeCard(t)}${this._learningCard(t)}${this._strategyLine(t)}${this._settingsCard(t)}${this._historyCard(t, plan, this._inverter())}`
        : `${this._batteryValueCard(t)}${this._cyclesCard(t, device)}<div class="card"><p class="muted">${t.planHint}</p></div>`;
    }
    return picker + this._deviceCard(t, device) + extra;
  }

  _deviceCard(t, device) {
    const status = this._hass.states[this._statusId(device)];
    const energy = this._hass.states[this._energyId(device)];
    const a = status ? status.attributes : {};
    const temp = (v) => (v === null || v === undefined ? "–" : `${this._num(Number(v), 1)} °C`);
    const kwh = energy && !Number.isNaN(Number(energy.state))
      ? `${this._num(Number(energy.state), 1)} kWh` : "–";
    const state = status ? status.state : device.status;
    const tiles = [
      [t.deviceTypes[device.type] || "", this._eco(this._deviceStateText(t, device.type, state))],
      [t.power, this._power(a.power_w !== undefined ? a.power_w : device.power_w)],
    ];
    // Power worked out from a current sensor (v0.97.0): an estimate.
    if (a.power_source === "current" && tiles[1][1] !== "–") tiles[1] = [t.powerFromCurrent, `≈ ${tiles[1][1]}`];
    if (device.type === "heat_pump") {
      // The pump and Eco in tiles of their own (v0.52.0).
      const hp = this._hpParts(state, a.eco !== undefined ? a.eco : device.eco);
      const h = t.hpState;
      tiles[0] = [h.pump, hp.pump === null ? t.deviceState.heat_pump.unknown : hp.pump ? h.running : h.stopped];
      if (hp.eco !== null) tiles.splice(1, 0, [this._eco(h.eco), hp.eco ? h.on : h.off]);
    }
    if (!["battery", "car", "ev_charger"].includes(device.type)) tiles.push([t.energyToday, kwh]);
    const kwhOf = (v) => (v === null || v === undefined || Number.isNaN(Number(v)) ? "–" : `${this._num(Number(v), 1)} kWh`);
    if (device.type === "battery") {
      tiles.push([t.level, a.level === null || a.level === undefined ? "–" : `${this._num(Number(a.level), 0)} %`]);
      // What the house can still take from it before the plan's lowest level (v0.36.0).
      if (this._hasPrice(a.usable_kwh)) tiles.push([t.usableEnergy, kwhOf(a.usable_kwh)]);
      const plan = this._hass.states[PLAN];
      if (plan && t.action[plan.state]) tiles.push([t.planNow, this._actionName(t, plan.state, this._hourNow(plan.attributes))]);
      // The house use estimate follows the outdoor temperature (v0.14.0).
      const pa = plan ? plan.attributes : {};
      if (this._hasPrice(pa.outdoor_temperature)) tiles.push([t.outdoorNow, `${this._num(Number(pa.outdoor_temperature), 1)} °C`]);
      if (Number(pa.load_slope_kw_per_c) > 0) tiles.push([t.tempEffect, `+${this._num(Number(pa.load_slope_kw_per_c), 2)} kW`]);
    }
    if (device.type === "solar") {
      const house = this._hass.states[HOUSE];
      const h = house ? house.attributes : {};
      tiles.push([t.forecastToday, kwhOf(this._solarForecast(a.forecast_today_kwh, "today"))],
        [t.forecastTomorrow, kwhOf(this._solarForecast(a.forecast_tomorrow_kwh, "tomorrow"))]);
      // Sold is one figure for the whole house on the Overview (v0.20.0).
      if (h.has_grid) tiles.push([t.selfUse, this._power(h.solar_self_use_w)]);
    }
    if (device.type === "heat_pump") {
      tiles.push([t.indoor, temp(a.indoor_temperature)], [t.outdoor, temp(a.outdoor_temperature)]);
    }
    if (device.type === "car") {
      const e = t.ev;
      const pct = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 0)} %` : "–");
      const on = Array.isArray(a.chargers) ? a.chargers : [];
      const names = this._devices().filter((x) => on.includes(x.slug)).map((x) => this._esc(x.name));
      // The car has no power of its own: drop the power tile.
      tiles.splice(1, 1);
      tiles.push([e.carLevel2, pct(a.level)], [e.carLimit, pct(a.limit)],
        [e.carBattery, this._hasPrice(a.capacity_kwh) ? `${this._num(Number(a.capacity_kwh), 0)} kWh` : "–"],
        [e.carOn, names.length ? names.join(", ") : e.carNone]);
    }
    if (device.type === "ev_charger" && a.charger_status) {
      tiles.push([t.chargerStatus, this._esc(a.charger_status)]);
    }
    const tileHtml = tiles.map(([label, value]) => `<div class="tile"><span>${label}</span><b>${value}</b></div>`).join("");
    if (["ev_charger", "car", "battery"].includes(device.type)) return this._heroCard(t, device, a, tileHtml);
    return `
      <div class="card">
        <h2><ha-icon icon="${DEVICE_ICONS[device.type] || DEVICE_ICONS.other}"
          style="color:${DEVICE_COLORS[device.type] || DEVICE_COLORS.other}"></ha-icon>
          ${this._esc(device.name)}</h2>
        <div class="tiles">${tileHtml}</div>
      </div>`;
  }

  // The EV Smart Charger hero (v0.25.0): a ring with the level, a banner
  // while something live happens and the device's tiles beside it.
  // Charger: the car's level (outer, green, a mark at the target) and the
  // home battery (inner, violet) only when it is set to cover the car
  // (v0.32.0; was always, an EV Smart Charger leftover). Car: its level and a
  // mark at its charge limit. Home battery: its level.
  _heroCard(t, device, a, tileHtml) {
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
    const legend = [];
    if (device.type === "ev_charger") {
      const plan = this._hass.states[this._chargePlanId(device)];
      const pa = plan ? plan.attributes : {};
      outer = pct(pa.car_soc);
      tick = pct(pa.target_soc);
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
        const reason = e.reasons[pa.reason];
        if (reason) status += ` · ${reason}`;
        tone = charging ? "charging" : plan.state === "paused" ? "alert" : "";
      }
      const name = pa.car ? this._esc(this._carName(t, pa.car)) : e.ringCar;
      legend.push(`<div class="ring-ev"><span class="ring-dot"></span>${name}${tick !== null ? ` · ${e.ringTarget.replace("{v}", pctText(tick))}` : ""}</div>`);
      if (inner !== null) legend.push(`<div class="ring-home"><span class="ring-dot"></span>${e.ringBattery}</div>`);
    } else if (device.type === "car") {
      outer = pct(a.level);
      tick = pct(a.limit);
      status = this._deviceStateText(t, device.type, a.status || device.status);
      legend.push(`<div class="ring-ev"><span class="ring-dot"></span>${e.ringCar}${tick !== null ? ` · ${e.ringLimit.replace("{v}", pctText(tick))}` : ""}</div>`);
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
    const R = 96;
    const r = 76;
    const C = 2 * Math.PI * R;
    const c = 2 * Math.PI * r;
    const outerColor = device.type === "battery" ? "var(--evsc-aurora-violet)" : "var(--evsc-aurora-green)";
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
            <circle class="ring-track" cx="110" cy="110" r="${R}" stroke-width="13"/>
            ${outer !== null ? `<circle class="ring-progress" cx="110" cy="110" r="${R}" stroke-width="13"
              style="color:${outerColor};stroke:${outerColor}" stroke-dasharray="${C.toFixed(1)}"
              stroke-dashoffset="${(C * (1 - outer / 100)).toFixed(1)}"/>` : ""}
            ${inner !== null ? `<circle class="ring-track" cx="110" cy="110" r="${r}" stroke-width="13"/>
            <circle class="ring-progress" cx="110" cy="110" r="${r}" stroke-width="13"
              style="color:var(--evsc-aurora-violet);stroke:var(--evsc-aurora-violet)" stroke-dasharray="${c.toFixed(1)}"
              stroke-dashoffset="${(c * (1 - inner / 100)).toFixed(1)}"/>` : ""}
            ${mark(R, tick)}
          </svg>
          <div class="hero-ring-center">
            <div class="ring-headline" style="color:${outerColor}">${outer !== null ? pctText(outer) : "–"}</div>
            ${inner !== null ? `<div class="ring-inner">${pctText(inner)}</div>` : ""}
            ${sub ? `<div class="ring-sub">${sub}</div>` : ""}
          </div>
        </div>
        <div class="hero-ring-legend">${legend.join("")}</div>
      </div>`;
    return `
      <div class="hero${banner ? ` hero-state-${banner}` : ""}">
        ${banner ? `<div class="hero-banner banner-${banner}" role="status"><span class="hero-banner-dot"></span>${e.banner[banner]}</div>` : ""}
        <div class="hero-body">
          ${ring}
          <div class="hero-main">
            <h1><ha-icon icon="${DEVICE_ICONS[device.type] || DEVICE_ICONS.other}"></ha-icon>${this._esc(device.name)}</h1>
            ${status ? `<p class="hero-status"${tone ? ` data-tone="${tone}"` : ""}>${status}</p>` : ""}
            <div class="tiles">${tileHtml}</div>
          </div>
        </div>
      </div>`;
  }
}
