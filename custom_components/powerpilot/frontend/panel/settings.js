/*
 * PowerPilot panel part (v0.92.0): the Settings tab: house picture, price
 * chart, notifications, live activities, debug log, delete history,
 * export / import and the report form (v0.102.2: the battery's cards are
 * in battery.js, the view in simple.js).
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  MODE, COVERS_EV, DEBUG_LOG, WIPE_CATEGORIES, NOTIFY_PREFIX,
  NOTICES_REFRESH_MS, NOTIFY_EVENTS, LIVE_PREFIX, HOUSE_STYLE, HOUSE_PRICE_BASIS, CEILING,
  GREEN_LINE, PRICE_BASIS, SPOT_CEILING, SPOT_GREEN_LINE, QUIET,
  QUIET_FUSE, QUIET_START, QUIET_END,
} = await import(`./core.js${Q}`);

export class SettingsPart {
  // What spans devices (v0.13.0) and each device's one-time settings
  // (v0.114.0); what is changed in daily use is on the device's tab.
  // v0.115.0: a row of buttons on top, only the picked group is shown.
  _settingsTab(t, devices = this._devices()) {
    // Battery covers EV only where it means something (v0.74.0): a home
    // battery that PowerPilot plans (not Read, not the inverter's own AI)
    // and an EV charger. Hidden, the switch keeps its value.
    const types = this._devices().map((d) => d.type);
    const mode = this._hass.states[MODE];
    const planned = !!mode && mode.state !== "read" && !this._inverter();
    const covers = this._hass.states[COVERS_EV] && planned
      && types.includes("battery") && types.includes("ev_charger") ? `
      <div class="card">
        <h2>${t.systemTitle}</h2>
        <div class="setting">
          <span class="setting-name">${t.coversEv}</span>
          ${this._switchButton(COVERS_EV, t.coversEv)}
        </div>
        <p class="muted small xp">${t.coversEvNote}</p>
      </div>` : "";
    // Simple (v0.66.0): only the view.
    if (this._simple()) return this._viewCard(t);
    const groups = this._setupGroups(t, devices);
    const bodies = {
      // The automation on / off per device first (v0.93.0).
      general: () => `${this._autoCard(t, devices)}${this._viewCard(t)}${this._houseStyleCard(t)}${this._ceilingCard(t)}${covers}`,
      notices: () => `${this._notifyCard(t)}${this._quietCard(t)}${this._liveCard(t, devices)}`,
      maintenance: () => `${this._healthCard(t)}${this._xferCard(t)}${this._debugCard(t)}${this._wipeCard(t)}`,
      device: () => this._deviceSettingsCard(t, groups.picked),
    };
    return `${this._setupTabs(t, groups)}${bodies[groups.group]()}`;
  }

  // Notifications to the mobile app (v0.22.0): one switch per kind; the
  // phones are picked under Configure -> Notifications.
  _notifyCard(t) {
    const n = t.notify;
    const rows = NOTIFY_EVENTS.filter((e) => this._hass.states[`${NOTIFY_PREFIX}${e}`]).map((e) => `
      <div class="setting">
        <span class="setting-name">${this._eco(n.events[e])}</span>
        ${this._switchButton(`${NOTIFY_PREFIX}${e}`, n.events[e])}
      </div>`).join("");
    return `
      <div class="card">
        <h2>${n.title}</h2>
        ${rows || `<p class="muted">${n.none}</p>`}
        ${rows ? `<p class="muted small xp">${n.note}</p>` : ""}
      </div>
      ${this._recentNoticesCard(t)}`;
  }

  // Quiet nights (v0.118.0): no sound between two times, for the
  // notifications and the live activities; the times and the main fuse's
  // exception only while it is on.
  _quietCard(t) {
    const st = this._hass.states[QUIET];
    if (!st) return "";
    const q = t.quiet;
    const time = (id, name) => `
        <div class="setting">
          <span class="setting-name">${name}</span>
          ${this._timeSelect(id, name)}
        </div>`;
    return `
      <div class="card">
        <h2>${q.title}</h2>
        <div class="setting">
          <span class="setting-name">${q.on}</span>
          ${this._switchButton(QUIET, q.title)}
        </div>
        ${st.state === "on" ? `${time(QUIET_START, q.from)}${time(QUIET_END, q.until)}
        <div class="setting">
          <span class="setting-name">${q.fuse}<span class="setting-desc xp">${q.fuseDesc}</span></span>
          ${this._switchButton(QUIET_FUSE, q.fuse)}
        </div>` : ""}
        <p class="muted small xp">${q.note}</p>
      </div>`;
  }

  // Live activities on the phones' lock screens (v0.101.0): what is shown,
  // each a PowerPilot switch; a case for a device the house lacks is left
  // out, and so is "also while waiting" while EV charging is off.
  _liveCard(t, devices) {
    const l = t.live;
    const id = (k) => `${LIVE_PREFIX}${k}`;
    if (!this._hass.states[id("live_charging")]) return "";
    const on = (k) => (this._hass.states[id(k)] || {}).state === "on";
    const has = (type) => devices.some((d) => d.type === type);
    const row = (k) => `
      <div class="setting">
        <span class="setting-name">${l.cases[k]}<span class="setting-desc xp">${l.descs[k]}</span></span>
        ${this._switchButton(id(k), l.cases[k])}
      </div>`;
    const shown = [
      ...(has("ev_charger") ? ["live_charging", ...(on("live_charging") ? ["live_charging_waiting"] : [])] : []),
      ...(has("battery") ? ["live_battery"] : []),
      ...(has("heat_pump") ? ["live_heat_pump_eco"] : []),
    ];
    return `
      <div class="card">
        <h2>${l.title}</h2>
        <p class="muted small xp">${l.note}</p>
        ${this._group(l.phones, row("live_only_home"))}
        ${this._group(l.shown, shown.map(row).join("") || `<p class="muted small">${l.nothing}</p>`)}
      </div>`;
  }

  // The latest notices, to read a missed one again (v0.27.0).
  _recentNoticesCard(t) {
    const n = t.notify;
    this._loadNotices();
    const list = (this._notices && this._notices.notices) || [];
    const lang = (this._hass && this._hass.language) || "en";
    const today = this._isoDay(new Date());
    const when = (iso) => {
      const d = new Date(iso);
      if (isNaN(d)) return "";
      const time = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
      if (this._isoDay(d) === today) return time;
      return `${d.toLocaleDateString(lang, { weekday: "short", day: "numeric", month: "short" })} ${time}`;
    };
    const items = list.map((x) => `
      <div class="notice-row">
        <div class="notice-head">
          <span class="notice-title">${this._esc(x.title)}</span>
          <span class="notice-time">${when(x.time)}</span>
        </div>
        <div class="notice-msg">${this._esc(x.message)}</div>
        ${x.sent ? "" : `<div class="notice-unsent">${x.phone_off ? n.phoneOff : n.unsent}</div>`}
      </div>`).join("");
    return `
      <div class="card">
        <h2>${n.recentTitle}</h2>
        ${items ? `<div class="notice-list" data-keep-scroll="notices">${items}</div>` : `<p class="muted">${n.recentNone}</p>`}
        <p class="muted small xp">${n.recentNote}</p>
      </div>`;
  }

  async _loadNotices() {
    const known = this._notices;
    if (this._noticesLoading || (known && Date.now() - known.at < NOTICES_REFRESH_MS)) return;
    this._noticesLoading = true;
    try {
      const data = await this._hass.callWS({ type: "powerpilot/notices" });
      this._notices = { ...data, at: Date.now() };
    } catch (err) {
      this._notices = { notices: (known && known.notices) || [], at: Date.now() };
    }
    this._noticesLoading = false;
    if (this._tab === "settings") {
      this._key = "";
      this._render();
    }
  }

  // The house picture on the Overview (v0.21.0, PowerPilot's own select)
  // and the price in its heading (v0.127.0, its own choice).
  _houseStyleCard(t) {
    const st = this._hass.states[HOUSE_STYLE];
    if (!st) return "";
    const options = (st.attributes.options || []).filter((o) => t.houseStyles[o]);
    const basis = this._hass.states[HOUSE_PRICE_BASIS];
    return `
      <div class="card">
        <h2>${t.houseStyleTitle}</h2>
        <div class="segmented">
          ${options.map((o) => `
            <button data-select-entity="${HOUSE_STYLE}" data-option="${o}" class="${st.state === o ? "on" : ""}">${t.houseStyles[o]}</button>`).join("")}
        </div>
        <p class="muted small xp">${t.houseStyleNote}</p>
        ${basis ? `
        <div class="setting">
          <span class="setting-name">${t.basisTitle}</span>
          <div class="segmented">
            ${["buy", "spot"].map((o) => `
            <button data-select-entity="${HOUSE_PRICE_BASIS}" data-option="${o}" class="${basis.state === o ? "on" : ""}">${t.basis[o]}</button>`).join("")}
          </div>
        </div>
        <p class="muted small xp">${t.houseBasisNote}</p>` : ""}
      </div>`;
  }

  // The price charts' ceiling (v0.88.0, PowerPilot's own number). v0.94.0:
  // buy or spot price first; the ceiling and green line of the one shown.
  _ceilingCard(t) {
    if (!this._hass.states[CEILING]) return "";
    const basis = this._hass.states[PRICE_BASIS];
    const spot = this._spotMode() && this._hass.states[SPOT_CEILING];
    const ceiling = spot ? SPOT_CEILING : CEILING;
    const green = spot ? SPOT_GREEN_LINE : GREEN_LINE;
    return `
      <div class="card">
        <h2>${t.ceilingTitle}</h2>
        ${basis ? `
        <div class="setting">
          <span class="setting-name">${t.basisTitle}</span>
          <div class="segmented">
            ${["buy", "spot"].map((o) => `
            <button data-select-entity="${PRICE_BASIS}" data-option="${o}" class="${basis.state === o ? "on" : ""}">${t.basis[o]}</button>`).join("")}
          </div>
        </div>
        <p class="muted small xp">${t.basisNote}</p>` : ""}
        ${this._settingRow(t, { id: ceiling, key: "ceiling", digits: spot ? 2 : 1 })}
        <p class="muted small xp">${t.ceilingNote}</p>
        ${this._settingRow(t, { id: green, key: "greenLine", digits: 2, offAtZero: true })}
        ${this._hass.states[green] ? `<p class="muted small xp">${t.greenLineNote}</p>` : ""}
      </div>`;
  }

  // The debug log to a file (v0.12.0, PowerPilot's own switch).
  _debugCard(t) {
    if (!this._hass.states[DEBUG_LOG]) return "";
    return `
      <div class="card">
        <h2>${t.debugTitle}</h2>
        <div class="setting">
          <span class="setting-name">${t.debugLog}</span>
          ${this._switchButton(DEBUG_LOG, t.debugLog)}
        </div>
        <p class="muted small xp">${t.debugNote}</p>
      </div>`;
  }

  /* ---------- delete history (v0.68.0) ---------- */

  // Administrators only: PowerPilot's own history, after a warning and the
  // typed word. The form's state lives in this._wipe so a redraw keeps it;
  // while the form is open, state changes do not draw the page.
  _wipeCard(t) {
    if (!this._admin()) return "";
    const w = t.wipe;
    const st = this._wipe;
    const result = st && st.result
      ? `<p class="wipe-result${st.error ? " err" : ""}">${this._esc(st.result)}</p>` : "";
    if (!st || !st.open) {
      return `
      <div class="card">
        <h2>${w.title}</h2>
        <p class="muted small">${w.intro}</p>
        ${result}
        <div class="wipe-actions"><button class="wipe-btn" data-wipe="open">${w.open}</button></div>
        <p class="muted small xp">${w.note}</p>
      </div>`;
    }
    const off = st.busy ? " disabled" : "";
    const cats = WIPE_CATEGORIES.map((c) => `
        <label class="wipe-cat">
          <input type="checkbox" data-wipe-cat="${c}"${st.cats.has(c) ? " checked" : ""}${off}>
          <span><b>${w.cats[c]}</b><small>${w.catNotes[c]}</small></span>
        </label>`).join("");
    return `
      <div class="card wipe-open">
        <h2>${w.title}</h2>
        <div class="wipe-cats">${cats}</div>
        <label class="wipe-field">
          <span>${w.before}</span>
          <input type="date" data-wipe-before value="${this._esc(st.before)}" max="${this._isoDay(new Date())}"${off}>
        </label>
        <p class="muted small">${w.beforeNote}</p>
        <p class="wipe-warn">${w.warning}</p>
        <label class="wipe-field">
          <span>${w.confirm.replace("{word}", `<b>${w.word}</b>`)}</span>
          <input type="text" data-wipe-word autocomplete="off" autocapitalize="off" spellcheck="false" value="${this._esc(st.typed)}"${off}>
        </label>
        ${result}
        <div class="wipe-actions">
          <button class="wipe-cancel" data-wipe="cancel"${off}>${w.cancel}</button>
          <button class="wipe-btn danger" data-wipe="go"${this._wipeReady(t) ? "" : " disabled"}>${st.busy ? w.busy : w.go}</button>
        </div>
      </div>`;
  }

  _wipeReady(t) {
    const st = this._wipe;
    return Boolean(st && st.open && !st.busy && st.cats.size
      && st.typed.trim().toLowerCase() === t.wipe.word.toLowerCase());
  }

  _wireWipe() {
    const root = this.shadowRoot;
    const t = this._t();
    const sync = () => {
      const go = root.querySelector('[data-wipe="go"]');
      if (go) go.disabled = !this._wipeReady(t);
    };
    root.querySelectorAll("[data-wipe]").forEach((node) => {
      node.addEventListener("click", () => this._wipeAction(node.dataset.wipe));
    });
    root.querySelectorAll("[data-wipe-cat]").forEach((node) => {
      node.addEventListener("change", () => {
        if (node.checked) this._wipe.cats.add(node.dataset.wipeCat);
        else this._wipe.cats.delete(node.dataset.wipeCat);
        sync();
      });
    });
    const before = root.querySelector("[data-wipe-before]");
    if (before) before.addEventListener("input", () => { this._wipe.before = before.value || ""; });
    const word = root.querySelector("[data-wipe-word]");
    if (word) word.addEventListener("input", () => { this._wipe.typed = word.value; sync(); });
  }

  async _wipeAction(action) {
    const t = this._t();
    const redraw = () => { this._key = ""; this._render(); };
    if (action === "open") {
      this._wipe = { open: true, cats: new Set(WIPE_CATEGORIES), before: "", typed: "", busy: false, result: "" };
      redraw();
      return;
    }
    if (action === "cancel") {
      this._wipe = null;
      redraw();
      return;
    }
    if (action !== "go" || !this._wipeReady(t)) return;
    const st = this._wipe;
    st.busy = true;
    st.result = "";
    redraw();
    try {
      await this._hass.callWS({
        type: "powerpilot/delete_history",
        categories: [...st.cats],
        before: st.before || null,
      });
      this._wipe = { open: false, result: t.wipe.done, error: false };
      // What the page keeps of past days and notices is read again.
      this._days = {};
      this._notices = null;
    } catch (err) {
      st.busy = false;
      st.error = true;
      st.result = t.wipe.failed.replace("{error}", (err && (err.message || err.code)) || "?");
    }
    redraw();
  }

  /* ---------- export / import (v0.87.0) ---------- */

  // A file to the browser's downloads.
  _download(name, mime, content) {
    const blob = content instanceof Blob ? content : new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  _xferError(t, err) {
    const code = err && (err.error || err.code);
    return (code && t.xfer.errors[code]) || (err && (err.message || code)) || "?";
  }

  // Administrators only: download the settings (and learning) as a file,
  // or import one. The form's state lives in this._xfer; while a file is
  // being imported, state changes do not draw the page.
  _xferCard(t) {
    if (!this._admin()) return "";
    const x = t.xfer;
    const st = this._xfer || (this._xfer = { learning: true });
    const off = st.busy ? " disabled" : "";
    const result = st.result ? `<p class="wipe-result${st.error ? " err" : ""}">${this._esc(st.result)}</p>` : "";
    const missing = (list) => list && list.length ? `
        <p class="xfer-missing-title">${x.missing}</p>
        <ul class="xfer-missing">${list.map((m) => `<li>${this._esc(m.device ? `${m.device}: ${m.key}` : m.key)}</li>`).join("")}</ul>` : "";
    let file = "";
    if (st.file) {
      const info = st.file.info || {};
      const made = info.created ? this._dateOf(String(info.created).slice(0, 10)).toLocaleDateString((this._hass && this._hass.language) || "en") : "?";
      const line = x.fileInfo.replace("{version}", this._esc(info.powerpilot || "?")).replace("{date}", made)
        .replace("{devices}", (info.devices || []).length).replace("{days}", info.days || 0);
      file = `
        <div class="xfer-file">
          <p class="muted small"><ha-icon icon="mdi:file-outline"></ha-icon> ${this._esc(st.file.name)}<br>${line}</p>
          <label class="wipe-cat"><input type="checkbox" data-xfer-part="settings"${st.parts.settings ? " checked" : ""}${off}>
            <span><b>${x.partSettings}</b><small>${x.partSettingsNote}</small></span></label>
          <label class="wipe-cat"><input type="checkbox" data-xfer-part="learning"${st.parts.learning ? " checked" : ""}${info.has_learning ? off : " disabled"}>
            <span><b>${x.partLearning}</b><small>${info.has_learning ? x.partLearningNote : x.noLearning}</small></span></label>
          ${st.parts.settings ? missing(info.missing) : ""}
          <p class="wipe-warn">${x.warning}</p>
          <div class="wipe-actions">
            <button class="wipe-cancel" data-xfer="cancel"${off}>${x.cancel}</button>
            <button class="wipe-btn primary" data-xfer="${st.sure ? "go" : "sure"}"${st.parts.settings || st.parts.learning ? off : " disabled"}>${
              st.busy ? x.busy : st.sure ? x.confirm : x.go}</button>
          </div>
        </div>`;
    }
    return `
      <div class="card" data-part="xfer">
        <h2>${x.title}</h2>
        <p class="muted small">${x.intro}</p>
        <div class="segmented xfer-kind">
          <button class="${st.learning ? "" : "on"}" data-xfer-kind="0"${off}>${x.settingsOnly}</button>
          <button class="${st.learning ? "on" : ""}" data-xfer-kind="1"${off}>${x.withLearning}</button>
        </div>
        ${st.learning ? `<p class="muted small">${x.learningNote}</p>` : ""}
        <div class="wipe-actions start">
          <button class="wipe-btn primary" data-xfer="export"${off}>${st.exporting ? x.downloading : x.download}</button>
          <button class="wipe-cancel" data-xfer="choose"${off}>${st.reading ? x.reading : x.choose}</button>
          <input type="file" accept=".json,application/json" data-xfer-file hidden>
        </div>
        ${file}
        ${result}
        ${st.done ? missing(st.done.missing) : ""}
      </div>`;
  }

  _wireXfer() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-xfer]").forEach((node) => {
      node.addEventListener("click", () => this._xferAction(node.dataset.xfer));
    });
    root.querySelectorAll("[data-xfer-kind]").forEach((node) => {
      node.addEventListener("click", () => {
        this._xfer.learning = node.dataset.xferKind === "1";
        this._key = "";
        this._render();
      });
    });
    root.querySelectorAll("[data-xfer-part]").forEach((node) => {
      node.addEventListener("change", () => {
        this._xfer.parts[node.dataset.xferPart] = node.checked;
        this._xfer.sure = false;
        this._key = "";
        this._render();
      });
    });
    const input = root.querySelector("[data-xfer-file]");
    if (input) input.addEventListener("change", () => this._xferRead(input.files && input.files[0]));
  }

  async _xferRead(f) {
    if (!f) return;
    const t = this._t();
    const st = this._xfer;
    const redraw = () => { this._key = ""; this._render(); };
    Object.assign(st, { reading: true, result: "", error: false, file: null, done: null, sure: false });
    redraw();
    try {
      const text = await f.text();
      const res = await this._hass.fetchWithAuth("/api/powerpilot/import?check=1", {
        method: "POST", body: text, headers: { "Content-Type": "application/json" },
      });
      const info = await res.json();
      if (!res.ok) throw info;
      st.file = { name: f.name, text, info };
      st.parts = { settings: true, learning: Boolean(info.has_learning) };
    } catch (err) {
      st.error = true;
      st.result = t.xfer.failed.replace("{error}", this._xferError(t, err));
    }
    st.reading = false;
    redraw();
  }

  async _xferAction(action) {
    const t = this._t();
    const st = this._xfer;
    const redraw = () => { this._key = ""; this._render(); };
    if (action === "choose") {
      const input = this.shadowRoot.querySelector("[data-xfer-file]");
      if (input) { input.value = ""; input.click(); }
      return;
    }
    if (action === "cancel") {
      this._xfer = { learning: st.learning };
      redraw();
      return;
    }
    if (action === "sure") {
      st.sure = true;
      redraw();
      return;
    }
    if (action === "export") {
      st.exporting = true;
      st.result = "";
      redraw();
      try {
        const res = await this._hass.fetchWithAuth(`/api/powerpilot/export?learning=${st.learning ? 1 : 0}`);
        if (!res.ok) throw await res.json().catch(() => ({ code: res.status }));
        const disposition = res.headers.get("Content-Disposition") || "";
        const match = disposition.match(/filename="([^"]+)"/);
        this._download(match ? match[1] : "powerpilot.json", "application/json", await res.blob());
      } catch (err) {
        st.error = true;
        st.result = t.xfer.failed.replace("{error}", this._xferError(t, err));
      }
      st.exporting = false;
      redraw();
      return;
    }
    if (action !== "go" || !st.file) return;
    const parts = Object.keys(st.parts).filter((k) => st.parts[k]);
    st.busy = true;
    st.result = "";
    redraw();
    try {
      const res = await this._hass.fetchWithAuth(`/api/powerpilot/import?parts=${parts.join(",")}`, {
        method: "POST", body: st.file.text, headers: { "Content-Type": "application/json" },
      });
      const out = await res.json();
      if (!res.ok) throw out;
      const missing = out.missing || [];
      this._xfer = {
        learning: st.learning, done: { missing }, error: false,
        result: `${t.xfer.done.replace("{n}", out.entities || 0)}${missing.length ? ` ${t.xfer.doneMissing}` : ""}`,
      };
      // What the page keeps of past days, months and notices is read again.
      this._days = {};
      this._months = {};
      this._notices = null;
    } catch (err) {
      st.busy = false;
      st.sure = false;
      st.error = true;
      st.result = t.xfer.failed.replace("{error}", this._xferError(t, err));
    }
    redraw();
  }

  /* ---------- the report on demand (v0.87.0) ---------- */

  _reportForm(t) {
    const m = t.month;
    const st = this._report;
    if (!st || !st.open) {
      return `<div class="wipe-actions start"><button class="wipe-cancel" data-report="open"><ha-icon icon="mdi:file-download-outline"></ha-icon> ${m.report}</button></div>`;
    }
    const off = st.busy ? " disabled" : "";
    const today = this._isoDay(new Date());
    const periods = Object.keys(m.periods).map((k) => `
        <button class="${st.period === k ? "on" : ""}" data-report-period="${k}"${off}>${m.periods[k]}</button>`).join("");
    const formats = Object.keys(m.formats).map((k) => `
        <button class="${st.format === k ? "on" : ""}" data-report-format="${k}"${off}>${m.formats[k]}</button>`).join("");
    const dates = st.period === "custom" ? `
        <div class="report-dates">
          <label class="wipe-field"><span>${m.from}</span><input type="date" data-report-date="start" value="${this._esc(st.start)}" max="${today}"${off}></label>
          <label class="wipe-field"><span>${m.to}</span><input type="date" data-report-date="end" value="${this._esc(st.end)}" max="${today}"${off}></label>
        </div>` : "";
    const ready = st.period !== "custom" || (st.start && st.end);
    return `
      <div class="report-form" data-part="report">
        <h3>${m.reportTitle}</h3>
        <div class="segmented">${periods}</div>
        ${dates}
        <div class="segmented">${formats}</div>
        <p class="muted small">${m.reportNote}</p>
        ${st.result ? `<p class="wipe-result err">${this._esc(st.result)}</p>` : ""}
        <div class="wipe-actions">
          <button class="wipe-cancel" data-report="close"${off}>${m.close}</button>
          <button class="wipe-btn primary" data-report="go"${ready ? off : " disabled"}>${st.busy ? m.reportBusy : m.reportGo}</button>
        </div>
      </div>`;
  }

  _wireReport() {
    const root = this.shadowRoot;
    const redraw = () => { this._key = ""; this._render(); };
    root.querySelectorAll("[data-report]").forEach((node) => {
      node.addEventListener("click", () => this._reportAction(node.dataset.report));
    });
    root.querySelectorAll("[data-report-period]").forEach((node) => {
      node.addEventListener("click", () => { this._report.period = node.dataset.reportPeriod; redraw(); });
    });
    root.querySelectorAll("[data-report-format]").forEach((node) => {
      node.addEventListener("click", () => { this._report.format = node.dataset.reportFormat; redraw(); });
    });
    root.querySelectorAll("[data-report-date]").forEach((node) => {
      node.addEventListener("change", () => { this._report[node.dataset.reportDate] = node.value || ""; redraw(); });
    });
  }

  async _reportAction(action) {
    const t = this._t();
    const redraw = () => { this._key = ""; this._render(); };
    if (action === "open") {
      const today = new Date();
      this._report = {
        open: true, period: "this_month", format: "csv", busy: false, result: "",
        start: this._isoDay(new Date(today.getFullYear(), today.getMonth(), 1)), end: this._isoDay(today),
      };
      redraw();
      return;
    }
    if (action === "close") {
      this._report = null;
      redraw();
      return;
    }
    const st = this._report;
    if (action !== "go" || !st || st.busy) return;
    st.busy = true;
    st.result = "";
    redraw();
    try {
      const msg = { type: "powerpilot/report", period: st.period, format: st.format,
        language: (this._hass && this._hass.language) || "en" };
      if (st.period === "custom") Object.assign(msg, { start: st.start, end: st.end });
      const res = await this._hass.callWS(msg);
      if (st.format === "html") {
        // A page to print or save as PDF; downloaded where no window opens.
        const url = URL.createObjectURL(new Blob([res.content], { type: res.mime }));
        const win = window.open(url, "_blank");
        if (!win) this._download(res.filename, res.mime, res.content);
        setTimeout(() => URL.revokeObjectURL(url), 60000);
      } else {
        this._download(res.filename, res.mime, res.content);
      }
    } catch (err) {
      st.result = t.month.reportFailed.replace("{error}", (err && (err.message || err.code)) || "?");
    }
    st.busy = false;
    redraw();
  }

}
