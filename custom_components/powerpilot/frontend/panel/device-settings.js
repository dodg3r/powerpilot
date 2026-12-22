/*
 * PowerPilot panel part (v0.114.0): Settings → Devices: the settings a user
 * makes once per device (its mode, the planner's numbers, fine-tuning). What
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

  // The Devices card on the Settings tab: a button per device and the
  // picked one's settings (the device last opened, else the first). The
  // battery's lessons from the inverter's AI follow in their own card.
  _deviceSettingsCard(t, devices) {
    const list = devices.map((d) => ({ d, html: this._deviceSetup(t, d) })).filter((x) => x.html);
    if (!list.length) return "";
    const picked = list.find((x) => x.d.slug === this._device) || list[0];
    return `
      <div class="card" data-anchor="devices" data-xp-key="devices">
        <h2>${t.tabs.devices}</h2>
        <div class="segmented setup-devices">
          ${list.map(({ d }) => `<button data-setup-device="${this._esc(d.slug)}" aria-pressed="${d.slug === picked.d.slug}"
            class="${d.slug === picked.d.slug ? "on" : ""}">${this._esc(d.name)}</button>`).join("")}
        </div>
        ${picked.html}
      </div>
      ${picked.d.type === "battery" ? this._learningCard(t) : ""}`;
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
    this.shadowRoot.querySelectorAll("[data-setup-device]").forEach((node) => {
      node.addEventListener("click", () => this._openSetup(node.dataset.setupDevice));
    });
  }

  // The Settings tab with this device picked.
  _openSetup(slug) {
    this._device = slug;
    this._tab = "settings";
    this._remember();
    this._key = "";
    this._render();
  }
}
