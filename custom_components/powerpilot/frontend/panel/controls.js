/*
 * PowerPilot panel part (v0.102.2): the setting controls the device tabs
 * share: setting rows, steppers, segmented choices, switches, time selects,
 * setting groups and the weekly planner, and what a tap on them calls.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  DAYS, COVERS_EV, DEBUG_LOG, NOTIFY_PREFIX, NOTIFY_EVENTS, LIVE_PREFIX,
  LIVE_SWITCHES, SETTINGS, SELECTS_OWN, CEILING, GREEN_LINE, SPOT_CEILING,
  SPOT_GREEN_LINE, VIEW_LOCK, QUIET, QUIET_FUSE,
  TIME_HOLD_MS, TIME_REPEAT_MS, TIME_SET_MS, quarterTime,
} = await import(`./core.js${Q}`);

export class ControlsPart {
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

  // A select with two options as an on / off toggle (v0.116.0): `on` and
  // `off` are its options.
  _optionToggle(entityId, on, off, label) {
    const st = this._hass.states[entityId];
    const isOn = !!st && st.state === on;
    return `<button class="toggle ${isOn ? "on" : ""}" data-select-entity="${entityId}" data-option="${isOn ? off : on}" role="switch"
      aria-checked="${isOn}" aria-label="${this._esc(label)}" ${st ? "" : "disabled"}><i></i></button>`;
  }

  _timeSelect(entityId, label) {
    const st = this._hass.states[entityId];
    if (!st) return "";
    return `<select class="time" data-time-entity="${entityId}" aria-label="${this._esc(label)}">
      ${(st.attributes.options || []).map((o) => `<option ${o === st.state ? "selected" : ""}>${o}</option>`).join("")}
    </select>`;
  }

  // A group of settings in one box with a small heading (v0.98.0); an
  // empty group is left out.
  // `anchor` (v0.112.0): the name a tap on the setting's value elsewhere
  // goes to (`_gotoAttr`).
  _group(title, body, anchor = "") {
    return body.trim() ? `<div class="setting-group"${anchor ? ` data-anchor="${anchor}"` : ""}><h3 class="group-title">${title}</h3>${body}</div>` : "";
  }

  // A group as a card of its own on a device's tab (v0.117.0), its name as
  // the card's title.
  _groupCard(title, body, anchor) {
    return body.trim() ? `
      <div class="card" data-anchor="${anchor}" data-xp-key="group-${anchor}">
        <h2><span>${title}</span></h2>
        <div class="setting-group plain">${body}</div>
      </div>` : "";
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

  _wpNumber(ent) {
    const st = this._hass.states[ent];
    const v = st && this._hasPrice(st.state) ? this._num(Number(st.state), 0) : "–";
    return `<div class="wp-soc-row">
          <button class="wp-mini" data-entity="${ent}" data-step="-1" aria-label="−">−</button>
          <span class="wp-soc ev">${v}<small>%</small></span>
          <button class="wp-mini" data-entity="${ent}" data-step="1" aria-label="+">+</button>
        </div>`;
  }

  // A time (v0.120.0): − / + step 15 min, held an hour at a time; a tap on
  // the time itself picks it: the phone's own time wheel (an invisible time
  // input over the text), a field to type in with a mouse. ``next``: a line
  // under it, always there so nothing moves ("" = empty).
  _wpTime(ent, label, next) {
    const v = this._timeOf(ent);
    const touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
    const attrs = `data-time-pick="${ent}" aria-label="${this._esc(label)}" ${v ? "" : "disabled"}`;
    const time = touch
      ? `<span class="wp-soc time wp-pick"><span data-time-text>${v || "--:--"}</span><input type="time" step="900" value="${v}" ${attrs}></span>`
      : `<input class="wp-soc time wp-type" type="text" inputmode="numeric" maxlength="5" autocomplete="off" value="${v || "--:--"}" ${attrs}>`;
    return `<div class="wp-time">
        <div class="wp-soc-row" data-time-row>
          <button class="wp-mini" data-time-step="${ent}" data-dir="-1" aria-label="${this._esc(label)} −">−</button>
          ${time}
          <button class="wp-mini" data-time-step="${ent}" data-dir="1" aria-label="${this._esc(label)} +">+</button>
        </div>${next === undefined ? "" : `
        <span class="wp-next">${next}</span>`}
      </div>`;
  }

  // The time a select holds: the one just set until Home Assistant has it.
  _timeOf(ent) {
    const st = this._hass && this._hass.states[ent];
    if (!st) return "";
    const set = this._timeSet && this._timeSet[ent];
    if (set && set.value !== st.state && Date.now() - set.at < TIME_SET_MS) return set.value;
    return quarterTime(st.state);
  }

  // The time shown in a row, without a redraw.
  _showTime(row, value) {
    const input = row.querySelector("[data-time-pick]");
    const text = row.querySelector("[data-time-text]");
    if (input) input.value = value;
    if (text) text.textContent = value;
  }

  async _setTime(ent, value) {
    if (!value || value === this._timeOf(ent)) return;
    this._timeSet = { ...(this._timeSet || {}), [ent]: { value, at: Date.now() } };
    try {
      await this._selectOption(ent, value);
    } catch (err) {
      delete this._timeSet[ent];
      this._key = "";
      this.hass = this._hass;
      throw err;
    }
  }

  _wireTimes() {
    const moved = (value, minutes) => {
      const [h, m] = value.split(":").map(Number);
      const to = (h * 60 + m + minutes + 1440) % 1440;
      return quarterTime(`${Math.floor(to / 60)}:${String(to % 60).padStart(2, "0")}`);
    };
    this.shadowRoot.querySelectorAll("[data-time-step]").forEach((node) => {
      const ent = node.dataset.timeStep;
      const dir = Number(node.dataset.dir);
      const row = node.closest("[data-time-row]");
      let timer = null;
      let value = "";     // what a held button has reached
      let held = false;   // the click after a hold is no tap
      const tick = () => {
        if (!node.isConnected) { timer = null; return; }
        held = true;
        // No redraw while it is held (a drag holds them too).
        this._drag = Date.now();
        value = moved(value, dir * 60);
        this._showTime(row, value);
        timer = window.setTimeout(tick, TIME_REPEAT_MS);
      };
      const stop = () => {
        if (timer === null) return;
        window.clearTimeout(timer);
        timer = null;
        if (held) this._setTime(ent, value);
      };
      node.addEventListener("pointerdown", (ev) => {
        if (ev.button || timer !== null) return;
        held = false;
        value = this._timeOf(ent);
        if (!value) return;
        // The release is heard even when the pointer has slid off.
        try { node.setPointerCapture(ev.pointerId); } catch (err) { /* already gone */ }
        timer = window.setTimeout(tick, TIME_HOLD_MS);
      });
      ["pointerup", "pointercancel", "lostpointercapture"].forEach((type) => node.addEventListener(type, stop));
      // A finger that moves a little while holding must not start a scroll.
      node.addEventListener("touchmove", (ev) => { if (held && timer !== null) ev.preventDefault(); }, { passive: false });
      node.addEventListener("contextmenu", (ev) => { if (timer !== null || held) ev.preventDefault(); });
      node.addEventListener("click", (ev) => {
        if (held && ev.detail) { held = false; return; }
        const now = this._timeOf(ent);
        if (!now) return;
        const to = moved(now, dir * 15);
        this._setTime(ent, to);
        this._showTime(row, to);
      });
    });
    this.shadowRoot.querySelectorAll("[data-time-pick]").forEach((node) => {
      const ent = node.dataset.timePick;
      const row = node.closest("[data-time-row]");
      const typed = node.type === "text";
      // Set when the field is left: a phone's wheel tells of every turn.
      node.addEventListener("blur", () => {
        const to = quarterTime(node.value) || this._timeOf(ent);
        this._setTime(ent, to);
        this._showTime(row, to);
      });
      if (typed) {
        node.addEventListener("focus", () => node.select());
        node.addEventListener("keydown", (ev) => {
          // Home Assistant's own keyboard shortcuts are not for this field.
          ev.stopPropagation();
          if (ev.key === "Escape") node.value = this._timeOf(ent);
          if (ev.key === "Escape" || ev.key === "Enter") node.blur();
        });
        return;
      }
      node.addEventListener("input", () => {
        const to = quarterTime(node.value);
        const text = row.querySelector("[data-time-text]");
        if (to && text) text.textContent = to;
      });
      // Android's clock closes on its answer but the field keeps the focus.
      if (/Android/i.test(navigator.userAgent)) node.addEventListener("change", () => node.blur());
    });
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
      <div class="card weekly"${spec.anchor ? ` data-anchor="${spec.anchor}"` : ""}>
        <h2>${spec.title}</h2>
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

  // Only a device's own selects, only options they offer.
  async _selectOption(entityId, option) {
    // Only PowerPilot's own selects (v0.65.1: the price chart's resolution
    // was missing, so 15 min only flickered).
    if (!this._hass || !(SELECTS_OWN.includes(entityId) || this._isHpSetting(entityId, "select"))) return;
    const st = this._hass.states[entityId];
    if (!st || st.state === option || !(st.attributes.options || []).includes(option)) return;
    await this._hass.callService("select", "select_option", { entity_id: entityId, option });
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
    if (!this._hass || !([COVERS_EV, DEBUG_LOG, QUIET, QUIET_FUSE].includes(entityId) || (entityId === VIEW_LOCK && this._admin())
      || NOTIFY_EVENTS.some((e) => entityId === `${NOTIFY_PREFIX}${e}`)
      || LIVE_SWITCHES.some((k) => entityId === `${LIVE_PREFIX}${k}`) || this._isHpSetting(entityId, "switch"))) return;
    const st = this._hass.states[entityId];
    if (!st) return;
    await this._hass.callService("switch", st.state === "on" ? "turn_off" : "turn_on", { entity_id: entityId });
  }
}
