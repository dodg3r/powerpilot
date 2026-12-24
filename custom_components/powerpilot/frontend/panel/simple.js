/*
 * PowerPilot panel part (v0.102.2): the Simple view: picking the view,
 * one plain line per device and the charger's line.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  DEVICE_COLORS, DEVICE_ICONS, VIEW_LOCK, VIEW_DATA_KEY, VIEW_EVENT, VIEWS,
  VIEW_STATE,
} = await import(`./core.js${Q}`);

export class SimplePart {
  async _setView(view) {
    if (!VIEWS.includes(view) || !this._hass || this._viewLocked()) return;
    const user = this._hass.user ? this._hass.user.id || "" : "";
    VIEW_STATE.user = user;
    VIEW_STATE.value = view;
    this._keepView(user, view);
    window.dispatchEvent(new CustomEvent(VIEW_EVENT));
    try {
      await this._hass.callWS({ type: "frontend/set_user_data", key: VIEW_DATA_KEY, value: view });
    } catch (err) {
      // Kept in this browser only.
    }
  }

  _viewCard(t) {
    const v = t.view;
    const simple = this._simple();
    const lock = this._admin() && this._hass.states[VIEW_LOCK];
    return `
      <div class="card" data-xp-key="view">
        <h2>${v.title}</h2>
        <div class="segmented">
          <button data-view="simple" class="${simple ? "on" : ""}">${v.simple}</button>
          <button data-view="advanced" class="${simple ? "" : "on"}">${v.advanced}</button>
        </div>
        <p class="muted small${simple ? "" : " xp"}">${v.note}</p>
        ${lock ? `
        <div class="setting view-lock">
          <span class="setting-name">${v.lock}</span>
          ${this._switchButton(VIEW_LOCK, v.lock)}
        </div>
        <p class="muted small${simple ? "" : " xp"}">${v.lockNote}</p>` : ""}
      </div>`;
  }

  // One plain line per device for the Simple view: what it does now and
  // when, in everyday words.
  _plainLine(t, d) {
    const p = t.plain;
    const state = this._stateText(t, d);
    const time = (ms) => this._clock(new Date(ms));
    if (d.type === "heat_pump") {
      const st = this._hass.states[this._scheduleId(d)];
      const a = st ? st.attributes : null;
      if (!a || a.mode === "read" || !Array.isArray(a.hours)) return state;
      const eco = new Set((Array.isArray(a.eco_hours) ? a.eco_hours : []).map((x) => new Date(x).getTime()));
      if (a.eco_now && eco.size) {
        let end = this._hourStart();
        while (eco.has(end)) end += 3600e3;
        return p.hpEcoNow.replace("{time}", time(end));
      }
      if (a.schedule_used && a.plan_state === "off") {
        const next = a.hours.find((x) => Number(x.run) > 0);
        return next ? p.hpOff.replace("{time}", time(new Date(next.start).getTime())) : p.hpOffNow;
      }
      const ranges = this._ecoRanges(a.eco_hours);
      return ranges ? p.hpEcoLater.replace("{hours}", ranges) : p.hpNormal;
    }
    if (d.type === "ev_charger") return this._chargerLine(t, d);
    if (d.type === "battery") {
      const st = this._hass.states[this._statusId(d)];
      const level = st ? st.attributes.level : null;
      return this._hasPrice(level) ? `${this._num(Number(level), 0)} % · ${state}` : state;
    }
    if (d.type === "solar") {
      const st = this._hass.states[this._statusId(d)];
      const kwh = this._solarForecast(st ? st.attributes.forecast_today_kwh : null, "today");
      return kwh !== null ? `${state} · ${p.solarToday.replace("{kwh}", this._num(kwh, 1))}` : state;
    }
    if (d.type === "car") {
      const run = this._plannedRun(t, d);
      const level = this._levelText(t, d, true);
      return run ? [run.text, level].filter(Boolean).join(" · ") : state;
    }
    return state;
  }

  // An EV charger's line in the automation and device cards (v0.74.0):
  // what happens, nothing more. "EX90 · not connected", "EX90 · waiting",
  // "Charging 01–04", "Charging now · 7.2 kW · 3.1 kWh". Plain text (the
  // caller escapes it). ``inList``: the row has the state beside it.
  _chargerLine(t, d, inList = false) {
    const p = t.plain;
    const own = this._hass.states[this._chargePlanId(d)];
    const pa = own ? own.attributes : {};
    const plans = pa.mode !== undefined && pa.mode !== "read";
    const status = d.status;
    if (status === "charging") {
      const today = this._hass.states[this._hpId(d, "sensor", "charged_today")];
      const kwh = today && this._hasPrice(today.state) ? Number(today.state) : null;
      return [p.evCharging, this._power(d.power_w), kwh === null ? "" : `${this._num(kwh, 1)} kWh`]
        .filter(Boolean).join(" · ");
    }
    const next = plans ? this._nextCharge(t, pa.planned_hours) : null;
    if (next && !["no_car", "complete", "offline"].includes(status)) return p.evAt.replace("{when}", next.when);
    const level = this._levelText(t, d);
    const word = level ? (inList ? t.levelState.connected : level).toLowerCase() : status === "no_car" ? p.evNoCar
      : status === "connected" && plans ? p.evWaiting
        : this._deviceStateText(t, d.type, status).replace(/^./, (c) => c.toLowerCase());
    const car = pa.car ? this._carName(t, pa.car) : "";
    return car ? `${car} · ${word}` : word.replace(/^./, (c) => c.toUpperCase());
  }

  // The Simple view's device card: a plain line per device and, unless the
  // view is locked, each device's automation on / off (as on the
  // Overview's automation card).
  _simpleDevicesCard(t, devices) {
    if (!devices.length) return "";
    const toggles = !this._viewLocked();
    const rows = devices.map((d) => {
      const entityId = this._autoModeEntity(d);
      const st = entityId && this._hass.states[entityId];
      const on = st ? st.state !== "read" : null;
      // The inverter's own AI (v0.93.5): the battery's on / off follows
      // the strategy, so no switch.
      const learns = d.type === "battery" && this._inverter();
      const toggle = toggles && st && !learns ? `
          <button class="toggle ${on ? "on" : ""}" data-auto-toggle="${this._esc(d.slug)}" role="switch"
            aria-checked="${on}" aria-label="${this._esc(t.auto.toggle.replace("{name}", d.name))}"><i></i></button>` : "";
      return `
        <div class="auto-row${on === false ? " off" : ""}">
          <div class="device-row plain">
            ${this._colorDot(d)}
            <ha-icon icon="${DEVICE_ICONS[d.type] || DEVICE_ICONS.other}"
              style="color:${DEVICE_COLORS[d.type] || DEVICE_COLORS.other}"></ha-icon>
            <span class="device-name">${this._esc(d.name)}
              <small>${this._eco(this._esc(this._plainLine(t, d)))}</small></span>
            <b>${this._power(d.power_w)}</b>
          </div>
          ${toggle}
        </div>`;
    }).join("");
    return `<div class="card"><h2>${t.devices}</h2>${rows}</div>`;
  }
}
