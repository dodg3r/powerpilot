/*
 * PowerPilot panel part (v0.114.0): the Settings tab's groups and the settings
 * a user makes once per device (its mode, the planner's numbers, fine-tuning). What
 * is changed in daily use stays on the device's tab.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const { PLAN, SETUP_ANCHORS } = await import(`./core.js${Q}`);

export class DeviceSettingsPart {
  // A device's groups of one-time settings; "" when it has none (the
  // Settings tab and the link on its tab then leave it out).
  _deviceSetup(t, d) {
    let html = "";
    if (d.type === "heat_pump") html = this._hpSetup(t, d);
    else if (d.type === "ev_charger") html = this._hass.states[this._chargePlanId(d)] ? this._evSetup(t, d) : "";
    else if (d.type === "battery") html = this._hass.states[PLAN] ? this._batterySetup(t) : "";
    else if (d.type === "solar") html = this._solarSetup(t);
    else if (d.type === "car") html = this._carSetup(t, d);
    return html.trim();
  }

  // The Settings tab's groups (v0.115.0): General, Notifications,
  // Maintenance and one per device with one-time settings. The open one is
  // `_setupGroup` ("device" = the one in `_device`); General at first and
  // when the device has none.
  _setupGroups(t, devices) {
    const list = devices.map((d) => ({ d, html: this._deviceSetup(t, d) })).filter((x) => x.html);
    const picked = this._setupGroup === "device" ? list.find((x) => x.d.slug === this._device) : null;
    const group = picked ? "device" : ["notices", "maintenance"].includes(this._setupGroup) ? this._setupGroup : "general";
    return { list, picked, group };
  }

  _setupTabs(t, { list, picked, group }) {
    const button = (attr, name, on) => `<button ${attr} aria-pressed="${on}" class="${on ? "on" : ""}">${name}</button>`;
    return `
      <div class="segmented setup-tabs">
        ${["general", "notices", "maintenance"].map((g) => button(`data-setup-group="${g}"`, t.setupGroups[g], group === g)).join("")}
        ${list.map(({ d }) => button(`data-setup-device="${this._esc(d.slug)}"`, this._esc(d.name), !!picked && picked.d.slug === d.slug)).join("")}
      </div>`;
  }

  // One device's settings. The battery's lessons from the inverter's AI
  // follow in their own card.
  _deviceSettingsCard(t, { d, html }) {
    return `
      <div class="card" data-anchor="devices" data-xp-key="devices">
        <h2>${this._esc(d.name)}</h2>
        ${html}
      </div>
      ${d.type === "battery" ? this._learningCard(t) : ""}`;
  }

  // Last on a device's tab: the way to its settings.
  _setupLink(t, d) {
    if (!this._deviceSetup(t, d)) return "";
    return `<div class="setup-link"><button class="link-btn"${this._gotoAttr(d.slug, "devices")}>${
      t.setupLink.replace("{name}", this._esc(d.name))}</button></div>`;
  }

  // Whether an anchor (`_gotoAttr`) sits on the Settings tab.
  _isSetupAnchor(anchor) {
    return SETUP_ANCHORS.includes(anchor);
  }

  _wireSetup() {
    this.shadowRoot.querySelectorAll("[data-setup-group]").forEach((node) => {
      node.addEventListener("click", () => {
        this._setupGroup = node.dataset.setupGroup;
        this._key = "";
        this._render();
      });
    });
    this.shadowRoot.querySelectorAll("[data-setup-device]").forEach((node) => {
      node.addEventListener("click", () => this._openSetup(node.dataset.setupDevice));
    });
  }

  // The Settings tab with this device picked.
  _openSetup(slug) {
    this._setupGroup = "device";
    this._device = slug;
    this._tab = "settings";
    this._remember();
    this._key = "";
    this._render();
  }
}
