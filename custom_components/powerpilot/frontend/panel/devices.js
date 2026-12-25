/*
 * PowerPilot panel part (v0.92.0): the devices across the page: the
 * Overview's device list with each device's planned run and mode badge,
 * and the automation card (v0.102.2: each device's own cards moved to
 * heat-pump.js, ev.js, battery.js, solar.js; the shared controls to
 * controls.js).
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  PLAN, MODE, STRATEGY, PROFILE, AUTO_MODE_KEY, DEVICE_COLORS, DEVICE_ICONS,
} = await import(`./core.js${Q}`);

export class DevicesPart {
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
            <span class="device-state">${this._eco(this._stateText(t, d))}</span>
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
      const text = this._esc(this._chargerLine(t, d, true));
      if (!ahead.length) return { text };
      const set = new Set(ahead.map((x) => Math.floor(new Date(x).getTime() / 3600e3)));
      const quarters = this._planQuarters(own.attributes);
      // An hour charging in some of its quarters only is weaker (v0.128.0).
      const share = (k) => (!quarters ? 1 : [0, 1, 2, 3].filter((q) => quarters.has(k * 3600e3 + q * 900e3)).length / 4);
      const start = new Date(this._hourStart());
      const last = Math.max(...set);
      const cells = [];
      for (let k = Math.floor(start.getTime() / 3600e3); k <= last && cells.length < 48; k++) {
        cells.push([new Date(k * 3600e3).toISOString(), set.has(k) ? share(k) : 0]);
      }
      return { text, strip: this._miniStrip(cells, "ev", this._deviceColor(d)) };
    }
    if (d.type === "car") {
      // A car (v0.17.0): its level and the charger it is on.
      const st = this._hass.states[this._statusId(d)];
      const a = st ? st.attributes : {};
      const parts = [];
      if (this._hasPrice(a.level)) parts.push(`${a.level_remembered ? "≈ " : ""}${this._num(Number(a.level), 0)} %`);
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
      const state = this._eco(this._stateText(t, d));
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

}
