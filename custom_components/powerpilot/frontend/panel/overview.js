/*
 * PowerPilot panel part (v0.104.0): the user's own Overview. An edit mode
 * on the Overview (Advanced view) picks which cards show and in which
 * order: the Overview's own cards, each EV charger's card and a card per
 * device (the header of its tab, with its plan, weekly planner or what it
 * gave under it). Kept per Home Assistant user in the frontend's user data
 * (`powerpilot_overview`), like the view; no saved layout is the standard
 * Overview. The Simple view keeps its fixed cards.
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  HOUSE, DEVICE_COLORS, OVERVIEW_DATA_KEY, OVERVIEW_KEY, OVERVIEW_STATE, VIEW_EVENT,
  overviewCatalog, overviewLayout, overviewMove,
} = await import(`./core.js${Q}`);

export class OverviewPart {
  // The user's saved layout (a list), or null for the standard Overview.
  // Read from the browser's copy first, then from the user data once.
  _overviewSaved() {
    const hass = this._hass;
    const user = hass && hass.user ? hass.user.id || "" : "";
    if (OVERVIEW_STATE.user !== user) {
      OVERVIEW_STATE.user = user;
      OVERVIEW_STATE.value = null;
      OVERVIEW_STATE.loading = null;
      try {
        const saved = JSON.parse(window.localStorage.getItem(OVERVIEW_KEY + user) || "null");
        if (Array.isArray(saved)) OVERVIEW_STATE.value = saved;
      } catch (err) {
        // No storage: wait for the user data.
      }
    }
    if (!OVERVIEW_STATE.loading && hass && typeof hass.callWS === "function") {
      OVERVIEW_STATE.loading = Promise.resolve()
        .then(() => hass.callWS({ type: "frontend/get_user_data", key: OVERVIEW_DATA_KEY }))
        .then((res) => {
          const value = res && Array.isArray(res.value) ? res.value : null;
          if (OVERVIEW_STATE.user !== user) return;
          if (JSON.stringify(value) === JSON.stringify(OVERVIEW_STATE.value)) return;
          OVERVIEW_STATE.value = value;
          this._keepOverview(user, value);
          window.dispatchEvent(new CustomEvent(VIEW_EVENT));
        })
        .catch(() => { /* older frontend or no connection: the browser's copy */ });
    }
    return OVERVIEW_STATE.value;
  }

  _keepOverview(user, value) {
    try {
      if (value) window.localStorage.setItem(OVERVIEW_KEY + user, JSON.stringify(value));
      else window.localStorage.removeItem(OVERVIEW_KEY + user);
    } catch (err) {
      // Not kept in this browser: the user data still has it.
    }
  }

  // A new layout (null: back to the standard Overview), kept at once.
  async _saveOverview(layout) {
    if (!this._hass) return;
    const user = this._hass.user ? this._hass.user.id || "" : "";
    OVERVIEW_STATE.user = user;
    OVERVIEW_STATE.value = layout;
    this._keepOverview(user, layout);
    this._key = "";
    this._render();
    try {
      await this._hass.callWS({ type: "frontend/set_user_data", key: OVERVIEW_DATA_KEY, value: layout });
    } catch (err) {
      // Kept in this browser only.
    }
  }

  _overviewLayout(devices) {
    return overviewLayout(this._overviewSaved(), devices);
  }

  // The edit button in the toolbar: the Overview in Advanced only.
  _overviewEditButton(t) {
    if (this._tab !== "overview" || this._simple() || !this._hass.states[HOUSE]) return "";
    const o = t.overview;
    return `<button class="ov-editbtn${this._ovEdit ? " on" : ""}" data-ov-edit>${this._ovEdit ? o.done : `✎ ${o.edit}`}</button>`;
  }

  // The Overview: the editor, or the user's cards in their order.
  _overviewBody(t, house, price, plan, devices) {
    if (this._ovEdit) return this._overviewEditor(t, devices);
    return this._healthLine(t)
      + this._overviewLayout(devices).map((item) => this._overviewCard(t, item, house, price, plan, devices)).join("");
  }

  _overviewCard(t, item, house, price, plan, devices) {
    const [kind, slug] = item.id.split(":");
    const device = slug ? devices.find((d) => d.slug === slug) : null;
    if (kind === "house") return this._houseCard(t, house, devices);
    if (kind === "energy") return this._flowCard(t, true, true);
    if (kind === "outcome") return this._outcomeCard(t);
    if (kind === "price") return this._day ? this._priceDayCard(t) : this._priceCard(t, price, plan);
    if (kind === "devices") return this._devicesCard(t, devices);
    if (kind === "month") return this._simpleMonthCard(t);
    if (!device) return "";
    if (kind === "charger") return this._chargerCard(t, device);
    if (kind === "device") {
      // The header opens the device's tab, as on a dashboard.
      const hero = this._deviceCard(t, device)
        .replace('<div class="hero', `<div data-open-device="${this._esc(device.slug)}" class="hero ov-hero`);
      return hero + (item.below || []).map((key) => this._deviceSection(t, device, key)).join("");
    }
    return "";
  }

  // A card's name and what it shows, for the editor.
  _overviewName(t, card) {
    const o = t.overview;
    if (card.kind === "charger") return [card.device.name, o.charger];
    if (card.kind === "device") return [card.device.name, o.device];
    return o.cards[card.kind];
  }

  _overviewDot(card) {
    const d = card.device;
    const color = d ? this._deviceColor(d) || DEVICE_COLORS[d.type] || DEVICE_COLORS.other : "var(--evsc-fg-low)";
    return `<i class="ov-dot" style="background:${color}"></i>`;
  }

  // The edit mode: the cards shown, in order (move up / down, drag with a
  // mouse, remove; a device card's parts under its header), the cards
  // that can be added, back to standard, done.
  _overviewEditor(t, devices) {
    const o = t.overview;
    const catalog = overviewCatalog(devices);
    const byId = new Map(catalog.map((c) => [c.id, c]));
    const layout = this._overviewLayout(devices);
    const shown = new Set(layout.map((item) => item.id));
    const last = layout.length - 1;
    const row = (item, i) => {
      const card = byId.get(item.id);
      const [name, desc] = this._overviewName(t, card);
      const below = card.sections && card.sections.length ? `
            <div class="ov-below"><span>${o.below}</span>
              ${card.sections.map((key) => `<button class="ov-chip${item.below.includes(key) ? " on" : ""}" data-ov-below="${i}:${key}"
                aria-pressed="${item.below.includes(key)}">${o.sections[key]}</button>`).join("")}
            </div>` : "";
      return `
          <div class="ov-row" draggable="true" data-ov-row="${i}">
            <span class="ov-grip" aria-hidden="true">⋮⋮</span>
            ${this._overviewDot(card)}
            <div class="ov-name"><b>${this._esc(name)}</b><small>${this._esc(desc)}</small>${below}</div>
            <div class="ov-btns">
              <button class="ov-btn" data-ov-move="${i}:-1" aria-label="${o.up}"${i === 0 ? " disabled" : ""}>↑</button>
              <button class="ov-btn" data-ov-move="${i}:1" aria-label="${o.down}"${i === last ? " disabled" : ""}>↓</button>
              <button class="ov-btn ov-rm" data-ov-remove="${i}" aria-label="${o.remove}">✕</button>
            </div>
          </div>`;
    };
    const rest = catalog.filter((c) => !shown.has(c.id));
    const add = (card) => {
      const [name, desc] = this._overviewName(t, card);
      return `
          <div class="ov-row ov-off">
            ${this._overviewDot(card)}
            <div class="ov-name"><b>${this._esc(name)}</b><small>${this._esc(desc)}</small></div>
            <button class="ov-add" data-ov-add="${this._esc(card.id)}">+ ${o.add}</button>
          </div>`;
    };
    return `
      <div class="card ov-edit">
        <h2>${o.title}</h2>
        <p class="muted small">${o.lead}</p>
        <h3 class="ov-h">${o.shown}</h3>
        <div class="ov-list">${layout.length ? layout.map(row).join("") : `<p class="muted small">${o.empty}</p>`}</div>
        ${rest.length ? `
        <h3 class="ov-h">${o.addTitle}</h3>
        <div class="ov-list">${rest.map(add).join("")}</div>` : ""}
        <div class="ov-foot">
          <button class="ov-reset" data-ov-reset>${o.reset}</button>
          <button class="ov-done" data-ov-edit>${o.done}</button>
        </div>
      </div>`;
  }

  // The editor's buttons and the drag with a mouse; each change is kept
  // at once.
  _wireOverview(devices) {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-ov-edit]").forEach((node) => node.addEventListener("click", () => {
      this._ovEdit = !this._ovEdit;
      this._key = "";
      this._render();
    }));
    if (!this._ovEdit) return;
    const layout = () => this._overviewLayout(devices);
    root.querySelectorAll("[data-ov-move]").forEach((node) => node.addEventListener("click", () => {
      const [i, step] = node.dataset.ovMove.split(":").map(Number);
      this._saveOverview(overviewMove(layout(), i, i + step));
    }));
    root.querySelectorAll("[data-ov-remove]").forEach((node) => node.addEventListener("click", () => {
      const list = layout();
      list.splice(Number(node.dataset.ovRemove), 1);
      this._saveOverview(list);
    }));
    root.querySelectorAll("[data-ov-add]").forEach((node) => node.addEventListener("click", () => {
      const id = node.dataset.ovAdd;
      this._saveOverview([...layout(), id.startsWith("device:") ? { id, below: [] } : { id }]);
    }));
    root.querySelectorAll("[data-ov-below]").forEach((node) => node.addEventListener("click", () => {
      const [i, key] = node.dataset.ovBelow.split(":");
      const list = layout();
      const item = list[Number(i)];
      if (!item || !item.below) return;
      const below = item.below.includes(key) ? item.below.filter((k) => k !== key) : [...item.below, key];
      list[Number(i)] = { ...item, below };
      this._saveOverview(overviewLayout(list, devices));
    }));
    const reset = root.querySelector("[data-ov-reset]");
    if (reset) reset.addEventListener("click", () => this._saveOverview(null));
    // Drag a row with a mouse; no redraw while it is held.
    root.querySelectorAll("[data-ov-row]").forEach((node) => {
      node.addEventListener("dragstart", (ev) => {
        this._ovDrag = Number(node.dataset.ovRow);
        node.classList.add("dragging");
        if (ev.dataTransfer) ev.dataTransfer.effectAllowed = "move";
      });
      node.addEventListener("dragover", (ev) => {
        if (this._ovDrag === null || this._ovDrag === undefined) return;
        ev.preventDefault();
        node.classList.add("over");
      });
      node.addEventListener("dragleave", () => node.classList.remove("over"));
      node.addEventListener("drop", (ev) => {
        ev.preventDefault();
        const from = this._ovDrag;
        this._ovDrag = null;
        this._saveOverview(overviewMove(layout(), from, Number(node.dataset.ovRow)));
      });
      node.addEventListener("dragend", () => {
        this._ovDrag = null;
        node.classList.remove("dragging");
        this._catchUp();
      });
    });
  }
}
