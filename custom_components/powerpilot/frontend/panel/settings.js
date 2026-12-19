/*
 * PowerPilot panel part (v0.92.0): The Settings tab: view, battery strategy,
 * house picture, price chart, notifications, debug log, delete history,
 * export / import, the report form and the inverter profiles.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  PLAN, MODE, STRATEGY, PROFILE, PROFILE_STRATEGIES, LEARN_SETTINGS,
  COVERS_EV, DEBUG_LOG, WIPE_CATEGORIES, NOTIFY_PREFIX, NOTICES_REFRESH_MS, NOTIFY_EVENTS,
  SETTINGS, HOUSE_STYLE, CEILING, GREEN_LINE, PRICE_BASIS, SPOT_CEILING, SPOT_GREEN_LINE,
} = await import(`./core.js${Q}`);
const { TEXT } = await import(`./text.js${Q}`);

export class SettingsPart {
  // System-wide settings only; a device's own settings are on its tab.
  // Only what spans devices (v0.13.0): battery covers EV, the debug log.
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
    // The automation on / off per device first (v0.93.0, was on the
    // Overview).
    return `${this._autoCard(t, devices)}${this._viewCard(t)}${this._healthCard(t)}${this._strategyCard(t)}${this._houseStyleCard(t)}${this._ceilingCard(t)}${covers}${this._notifyCard(t)}${this._debugCard(t)}${this._xferCard(t)}${this._wipeCard(t)}`;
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

  // The house picture on the Overview (v0.21.0, PowerPilot's own select).
  _houseStyleCard(t) {
    const st = this._hass.states[HOUSE_STYLE];
    if (!st) return "";
    const options = (st.attributes.options || []).filter((o) => t.houseStyles[o]);
    return `
      <div class="card">
        <h2>${t.houseStyleTitle}</h2>
        <div class="segmented">
          ${options.map((o) => `
            <button data-select-entity="${HOUSE_STYLE}" data-option="${o}" class="${st.state === o ? "on" : ""}">${t.houseStyles[o]}</button>`).join("")}
        </div>
        <p class="muted small xp">${t.houseStyleNote}</p>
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

  // PowerPilot AI on the Settings tab (v0.44.0; the strategy was on the
  // battery's tab in v0.43.0): the strategy and its settings.
  _strategyCard(t) {
    const st = this._hass.states[STRATEGY];
    if (!st) return "";
    const options = (st.attributes.options || []).filter((o) => t.strategies[o]);
    const rows = SETTINGS.filter((def) => def.strategies && def.strategies.includes(st.state))
      .map((def) => this._settingRow(t, def)).join("");
    return `
      <div class="card">
        <h2>${t.aiTitle}</h2>
        <p class="muted small xp">${t.aiNote}</p>
        <div class="segmented">
          ${options.map((o) => `
            <button data-select-entity="${STRATEGY}" data-option="${o}" class="${st.state === o ? "on" : ""}">${t.strategies[o]}</button>`).join("")}
        </div>
        <p class="muted small xp">${t.strategyNotes[st.state] || t.strategyNotes.self_use}</p>
        ${rows}
        <p class="muted small xp">${t.strategyRead}</p>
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
    // The settings the compared strategy uses (wear cost, reserve).
    const rows = current
      ? SETTINGS.filter((def) => def.strategies && def.strategies.includes(current.strategy))
        .map((def) => this._settingRow(t, def)).join("")
      : "";
    return `
      <div class="card">
        <h2>${v.title} <span class="shadow">${v.badge}</span></h2>
        <p class="muted small">${v.intro}</p>
        <span class="setting-name block">${v.profile}</span>
        <div class="segmented">
          ${profiles.map((p) => `
            <button data-select-entity="${PROFILE}" data-option="${this._esc(p.name)}" class="${p.id === (l && l.profile) ? "on" : ""}">${this._esc(p.name)}</button>`).join("")}
        </div>
        ${current ? `<p class="muted small">${v.comparedWith.replace("{strategy}", `<b>${t.strategies[current.strategy] || current.strategy}</b>`)}</p>` : ""}
        ${tools}
        ${rows}
        <p class="muted small xp">${v.note}</p>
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

  // The battery's tab names the strategy (v0.44.0) and links to Settings.
  _strategyLine(t) {
    const st = this._hass.states[STRATEGY];
    if (!st) return "";
    const text = `${t.strategyNow}: <b>${t.strategies[st.state] || st.state}</b>`;
    return `
      <div class="card">
        <div class="setting">
          <span class="setting-name">${text}</span>
          <button class="link-btn" data-tab="settings">${t.strategyChange}</button>
        </div>
      </div>`;
  }

  // Only PowerPilot's own mode entity, only the modes it offers.
  async _setMode(option) {
    const st = this._hass && this._hass.states[MODE];
    if (!st || st.state === option || !(st.attributes.options || []).includes(option)) return;
    await this._hass.callService("select", "select_option", { entity_id: MODE, option });
  }

  /* ---------- plan against outcome ---------- */

}
