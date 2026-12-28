/*
 * PowerPilot sidebar panel (v0.3.0, settings since v0.6.0, tabs since v0.7.0,
 * devices since v0.8.0).
 *
 * Tabs (layout rule since v0.11.0):
 * - Overview: only what the automation does for the whole house (energy
 *   flows, price chart with the battery plan, when each device is planned
 *   to run). No settings. Solar and the battery are nodes of the house view
 *   only when they exist (v0.13.0).
 * - One tab per device (a single Devices tab with a dropdown above
 *   MAX_DEVICE_TABS): everything about that device, its readings, its
 *   planned run and all its own settings (heat pump: mode, Auto / Manual,
 *   schedule, outdoor limit; home battery since v0.13.0: mode, planner
 *   settings, plan against outcome; solar: forecast, self-use, export).
 * - Settings: only what spans devices (battery covers EV charging, debug
 *   log).
 * - EV chargers (v0.16.0): mode Read / Shadow / Control, target level,
 *   ready by, solar charging and the charge plan on the charger's tab; the
 *   main fuse (current per phase, room for the chargers) under the house
 *   picture (v0.93.0, was a card of its own).
 * - Reports (v0.93.0): the monthly report (Month / Year) and the report on
 *   demand. Settings opens with the automation on / off per device.
 *   The panel only changes PowerPilot's own settings; Control is carried
 *   out by the integration, never by the panel.
 * - Cars (v0.17.0): a car is a device of its own (level, charge limit,
 *   home / plugged in); each charger's tab picks its car (or the guest).
 * - Renders are held while a pointer is down (v0.16.0), so a tap is never
 *   lost to a re-render between press and release. The devices come from the house sensor's `devices`
 * attribute; each has sensor.powerpilot_<slug>_status / _energy_today.
 *
 * Draws the house with its energy flows, the electricity price and the
 * battery planner's decisions (shadow mode) from PowerPilot's own sensors.
 * The only services it calls are number.set_value, select.select_option and
 * switch.turn_on / turn_off on PowerPilot's own settings (number.powerpilot_*,
 * select.powerpilot_*, since v0.9.0 a heat pump's switch.powerpilot_* and since
 * v0.10.0 switch.powerpilot_battery_covers_ev, since v0.12.0
 * switch.powerpilot_debug_log),
 * like the EV Smart Charger dashboard; it never calls a service on a device. The price chart follows the design of
 * the EV Smart Charger price chart.
 */
// The panel is split in modules (v0.92.0): constants and helpers
// (panel/core.js), texts (panel/text.js), styles (panel/style.js) and the
// methods by area (panel/*.js, listed in PARTS), each loaded with this
// module's own query.
const Q = new URL(import.meta.url).search;
const {
  HOUSE, PRICE, DEVICE_KEY, MAX_DEVICE_TABS, HP_SETTINGS, EV_SETTINGS,
  CAR_SETTINGS, FUSE, LIVE_MS, LIVE_STALE_MS, HOLD_MS, DRAG_HOLD_MS, TAP_MS, TAP_MOVE_PX,
  SELECT_HOLD_MS, PLAN, MODE, STRATEGY, PROFILE, TAB_KEY, GOTO_KEY, GOTO_WAIT_MS, GOTO_FLASH_MS, EXPLAIN_KEY,
  COVERS_EV, DEBUG_LOG, NOTIFY_PREFIX, NOTIFY_EVENTS, LIVE_PREFIX,
  LIVE_SWITCHES, QUIET, QUIET_FUSE, QUIET_START, QUIET_END, SETTINGS, DEVICE_COLORS, DEVICE_PALETTE, COLOR_TYPES, HOUSE_STYLE, HOUSE_PRICE_BASIS,
  RESOLUTION, CEILING, GREEN_LINE, PRICE_BASIS, SPOT_CEILING,
  SPOT_GREEN_LINE, VIEW_LOCK, SOLAR_LEARNING, MONTH, VIEW_DATA_KEY, VIEW_KEY,
  VIEW_EVENT, VIEWS, VIEW_STATE, DEVICE_SECTIONS,
} = await import(`./panel/core.js${Q}`);
const { TEXT } = await import(`./panel/text.js${Q}`);
const { STYLE } = await import(`./panel/style.js${Q}`);
const PARTS = await Promise.all([
  import(`./panel/house.js${Q}`),
  import(`./panel/chart.js${Q}`),
  import(`./panel/prices.js${Q}`),
  import(`./panel/day.js${Q}`),
  import(`./panel/energy.js${Q}`),
  import(`./panel/settings.js${Q}`),
  import(`./panel/controls.js${Q}`),
  import(`./panel/devices.js${Q}`),
  import(`./panel/heat-pump.js${Q}`),
  import(`./panel/ev.js${Q}`),
  import(`./panel/battery.js${Q}`),
  import(`./panel/solar.js${Q}`),
  import(`./panel/simple.js${Q}`),
  import(`./panel/month.js${Q}`),
  import(`./panel/device-tab.js${Q}`),
  import(`./panel/outcome.js${Q}`),
  import(`./panel/overview.js${Q}`),
  import(`./panel/device-settings.js${Q}`),
]);

class PowerPilotPanel extends HTMLElement {
  constructor() {
    super();
    this._details = false;
    this._tab = "overview";
    try {
      const saved = window.localStorage.getItem(TAB_KEY);
      if (saved) this._tab = saved;
      this._device = window.localStorage.getItem(DEVICE_KEY) || "";
    } catch (err) {
      // No storage (private window): start on the overview.
    }
    this._device = this._device || "";
    // The Settings tab's open group (v0.115.0, device-settings.js).
    this._setupGroup = "general";
    // Explanations sit behind an (i) per card (v0.45.0); the open ones are
    // remembered per browser.
    this._explain = new Set();
    try {
      const open = JSON.parse(window.localStorage.getItem(EXPLAIN_KEY) || "[]");
      if (Array.isArray(open)) open.forEach((k) => typeof k === "string" && this._explain.add(k));
    } catch (err) {
      // No storage or a bad value: every explanation starts closed.
    }
    // The day the price chart and Bought and sold show (v0.24.0): null is
    // today (live), else "YYYY-MM-DD"; past days are fetched once and kept.
    this._day = null;
    // The live price chart on tomorrow's page (v0.54.0), only while
    // tomorrow's prices are out; the other cards stay on today.
    this._priceTomorrow = false;
    this._tomorrowOk = false;
    this._days = {};
    this._key = "";
    // The view changed (here, on another card or once loaded): draw again.
    this._onView = () => {
      this._key = "";
      if (this._hass) this._render();
    };
    this.attachShadow({ mode: "open" });
    // A state change between press and release would replace the pressed
    // button and the click would be lost (tabs needing two taps): hold
    // renders while a pointer is down, catch up on release.
    this._pointer = 0;
    this._drag = 0;
    this._pending = false;
    this.shadowRoot.addEventListener("pointerdown", () => { this._pointer = Date.now(); }, true);
    this._catchUp = () => {
      if (!this._pending) return;
      this._pending = false;
      // After the click that follows the release.
      setTimeout(() => { if (this._hass) this.hass = this._hass; }, 0);
    };
    this._release = () => {
      if (!this._pointer && !this._drag) return;
      this._pointer = 0;
      this._drag = 0;
      this._catchUp();
    };
    // v0.19.1: an open dropdown closed by itself, because a state change
    // re-rendered the page and replaced the select while its list was open.
    // Renders now also wait while a select has focus (at most 30 s) and
    // catch up once a choice is made or the select loses focus.
    this._select = 0;
    // v0.120.0: the same while a time in a weekly planner is picked. Its
    // `change` comes for every turn of the wheel, so only leaving it counts.
    const isTime = (ev) => !!ev.target && ev.target.dataset !== undefined && ev.target.dataset.timePick !== undefined;
    const isSelect = (ev) => !!ev.target && (ev.target.tagName === "SELECT" || isTime(ev));
    this.shadowRoot.addEventListener("focusin", (ev) => {
      if (isSelect(ev)) this._select = Date.now();
    }, true);
    this.shadowRoot.addEventListener("input", (ev) => {
      if (isTime(ev)) this._select = Date.now();
    }, true);
    const leave = (ev) => {
      if (!isSelect(ev) || !this._select || (ev.type === "change" && isTime(ev))) return;
      this._select = 0;
      this._catchUp();
    };
    this.shadowRoot.addEventListener("focusout", leave, true);
    this.shadowRoot.addEventListener("change", leave, true);
  }

  connectedCallback() {
    window.addEventListener(VIEW_EVENT, this._onView);
    window.addEventListener("pointerup", this._release, true);
    window.addEventListener("pointercancel", this._release, true);
    if (this._hass) this._subscribeLive();
    // v0.112.1: Home Assistant draws a panel before it puts it on the page.
    this._showGoto();
  }

  disconnectedCallback() {
    if (this._liveTimer) clearTimeout(this._liveTimer);
    this._liveTimer = null;
    this._unsubscribeLive();
    window.removeEventListener(VIEW_EVENT, this._onView);
    window.removeEventListener("pointerup", this._release, true);
    window.removeEventListener("pointercancel", this._release, true);
    if (this._readoutSize) this._readoutSize.disconnect();
    this._readoutSize = null;
  }

  // What the page shows that is a setting (v0.56.0): every PowerPilot
  // setting entity, whatever the tab, so a tap shows at once.
  _settingIds(hass, devices) {
    const lists = { heat_pump: HP_SETTINGS, ev_charger: EV_SETTINGS, car: CAR_SETTINGS };
    return [
      MODE, STRATEGY, PROFILE, HOUSE_STYLE, HOUSE_PRICE_BASIS, RESOLUTION, CEILING, GREEN_LINE,
      PRICE_BASIS, SPOT_CEILING, SPOT_GREEN_LINE, COVERS_EV, DEBUG_LOG, VIEW_LOCK, SOLAR_LEARNING,
      ...NOTIFY_EVENTS.map((e) => `${NOTIFY_PREFIX}${e}`),
      ...LIVE_SWITCHES.map((k) => `${LIVE_PREFIX}${k}`),
      QUIET, QUIET_FUSE, QUIET_START, QUIET_END,
      ...SETTINGS.map((x) => x.id),
      ...devices.flatMap((d) => (lists[d.type] || [])
        .filter(([dom]) => dom !== "sensor")
        .map(([dom, key]) => this._hpId(d, dom, key))),
    ];
  }

  // A device's own live sensors.
  _deviceLiveIds(d) {
    return [
      this._statusId(d), ...(d.type === "ev_charger" ? [] : [this._energyId(d)]),
      ...(d.type === "battery" ? [this._cyclesId(d)] : []),
      ...(d.type === "heat_pump" ? [this._scheduleId(d)] : []),
      ...(d.type === "ev_charger" ? [this._chargePlanId(d), this._hpId(d, "sensor", "charged_today")] : []),
    ];
  }

  // What a device's whole tab shows (v0.121.0, shared with the device card).
  _deviceTabIds(device, devices) {
    const cars = device.type === "ev_charger" ? devices.filter((d) => d.type === "car") : [];
    return [HOUSE, PRICE, PLAN, FUSE, MONTH, ...this._deviceLiveIds(device), ...cars.map((c) => this._statusId(c))];
  }

  // The live values the open tab shows (v0.56.0): a device's tab follows
  // only its own sensors (and the cars, for a charger), Settings only the
  // house and the plan.
  _liveIds(hass, devices) {
    // Settings shows the automation card (v0.93.0): each device's state.
    if (this._tab === "settings") return [HOUSE, PLAN, ...devices.flatMap((d) => this._deviceLiveIds(d))];
    if (this._tab === "reports") return [HOUSE, MONTH];
    const device = this._tabDevice(devices);
    if (device) return this._deviceTabIds(device, devices);
    return [HOUSE, PRICE, PLAN, FUSE, MONTH, ...devices.flatMap((d) => this._deviceLiveIds(d))];
  }

  _stateKey(hass, ids) {
    return ids.map((id) => {
      const s = hass.states[id];
      return s ? `${s.state}|${s.last_updated}` : "-";
    }).join("#");
  }

  // The page follows the meters live (v0.57.0); the dashboard cards show
  // no live powers and do not subscribe.
  _wantsLive() { return true; }

  _subscribeLive() {
    if (!this._wantsLive() || this._liveSub || this._liveFailed || !this.isConnected) return;
    const conn = this._hass && this._hass.connection;
    if (!conn || typeof conn.subscribeMessage !== "function") return;
    this._liveSub = conn.subscribeMessage((msg) => {
      this._live = { ...msg, at: Date.now() };
      this._patchLive();
    }, { type: "powerpilot/live" }).catch(() => {
      // An older PowerPilot without live values: the sensors as before.
      this._liveSub = null;
      this._liveFailed = true;
      return null;
    });
  }

  _unsubscribeLive() {
    const sub = this._liveSub;
    this._liveSub = null;
    this._live = null;
    if (sub) sub.then((unsub) => { if (unsub) unsub(); }).catch(() => {});
  }

  // The live values when fresh, else null (the sensors then).
  _liveNow() {
    const live = this._live;
    return live && Date.now() - live.at < LIVE_STALE_MS ? live : null;
  }

  // The house sensor's attributes with the live powers over them.
  _liveHouse(house) {
    const a = house.attributes;
    const live = this._liveNow();
    if (!live) return { a, houseW: Number(house.state) };
    const pick = (key) => (live[key] === null || live[key] === undefined ? a[key] : live[key]);
    return {
      a: {
        ...a, grid_w: pick("grid_w"), solar_w: pick("solar_w"), battery_w: pick("battery_w"),
        battery_soc: pick("battery_soc"), export_w: pick("export_w"),
      },
      houseW: Number(live.house_w === null || live.house_w === undefined ? house.state : live.house_w),
    };
  }

  // A device with its live power.
  _liveDevice(d) {
    const live = this._liveNow();
    const p = live && live.devices ? live.devices[d.slug] : undefined;
    return p === null || p === undefined ? d : { ...d, power_w: p };
  }

  // Live values in place (v0.57.0): the cards marked data-live-card are
  // built again and only their parts (data-part) that changed are swapped,
  // so the flow dots keep running and nothing else is drawn. A part that
  // comes or goes (the sun rises, a device appears) draws the whole page.
  _patchLive() {
    if (!this._hass || !this.shadowRoot) return;
    const cards = this.shadowRoot.querySelectorAll("[data-live-card]");
    if (!cards.length) return;
    if (this._held()) return;
    const t = this._t();
    const devices = this._devices();
    for (const card of cards) {
      const html = this._liveCardHtml(card.dataset.liveCard, t, devices);
      const tpl = document.createElement("template");
      tpl.innerHTML = html || "";
      const fresh = tpl.content.querySelector(`[data-live-card="${card.dataset.liveCard}"]`);
      if (!fresh || !this._patchParts(card, fresh)) {
        this._key = "";
        this._render();
        return;
      }
    }
  }

  _liveCardHtml(name, t, devices) {
    if (name === "house") return this._houseCard(t, this._hass.states[HOUSE], devices);
    return "";
  }

  // Swap the parts of `card` that differ in `fresh`; false when the parts
  // are not the same set. A part's data-sig, when it has one, stands for
  // it (a flow: its path, colour, direction and speed).
  _patchParts(card, fresh) {
    const olds = new Map([...card.querySelectorAll("[data-part]")].map((n) => [n.dataset.part, n]));
    const news = [...fresh.querySelectorAll("[data-part]")];
    if (olds.size !== news.length || news.some((n) => !olds.has(n.dataset.part))) return false;
    const sig = (n) => n.getAttribute("data-sig") || n.outerHTML;
    const scene = card.querySelector("svg.scene");
    const clock = scene && typeof scene.getCurrentTime === "function" ? scene.getCurrentTime() : 0;
    for (const node of news) {
      const old = olds.get(node.dataset.part);
      if (sig(old) === sig(node)) continue;
      // A dot's start is worked out for a picture that starts now; this
      // picture has run `clock` seconds.
      node.querySelectorAll("animateMotion").forEach((m) => {
        m.setAttribute("begin", `${(Number.parseFloat(m.getAttribute("begin")) + clock).toFixed(2)}s`);
      });
      old.replaceWith(node);
    }
    return true;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._liveSub) this._subscribeLive();
    const house = hass.states[HOUSE];
    const devices = this._devices(hass);
    // Settings and what decides the layout draw at once; live values at
    // most every LIVE_MS (v0.56.0: before, every new house reading, every
    // 2 s or more often, drew the whole page again).
    const key = this._stateKey(hass, this._settingIds(hass, devices))
      + `#${devices.map((d) => `${d.slug}:${d.type}:${d.name}:${d.color || ""}`).join(",")}`
      + `#${hass.language}#${this._dark(hass)}#${this._simple()}#${this._details}#${this._tab}#${this._device}#${house ? 1 : 0}`;
    const live = this._stateKey(hass, this._liveIds(hass, devices));
    if (key === this._key && live === this._liveKey) return;
    // The delete history form keeps what was typed (v0.68.0).
    const maintenance = this._tab === "settings" && this._setupGroup === "maintenance";
    if (this._wipe && this._wipe.open && maintenance) {
      this._pending = true;
      return;
    }
    // ... and so do an import in progress and the report form (v0.87.0).
    if ((this._xfer && (this._xfer.busy || this._xfer.reading) && maintenance)
      || (this._report && this._report.open && this._tab === "reports")) {
      this._pending = true;
      return;
    }
    // ... and so does the inverter profile form (v0.69.0).
    if (this._profileEdit && this._tab === "settings" && this._setupGroup === "device"
      && devices.some((d) => d.slug === this._device && d.type === "battery")) {
      this._pending = true;
      return;
    }
    if (this._held()) {
      this._pending = true;
      return;
    }
    if (key === this._key) {
      const wait = LIVE_MS - (Date.now() - (this._drawnAt || 0));
      if (wait > 0) {
        if (!this._liveTimer) {
          this._liveTimer = setTimeout(() => {
            this._liveTimer = null;
            if (this._hass) this.hass = this._hass;
          }, wait);
        }
        return;
      }
    }
    this._key = key;
    this._liveKey = live;
    this._render();
  }

  set narrow(value) {
    this._narrow = value;
    if (this._menu) this._menu.narrow = value;
  }

  set panel(value) {
    this._panel = value;
  }

  /* ---------- devices ---------- */

  _devices(hass) {
    const house = (hass || this._hass).states[HOUSE];
    const list = house && Array.isArray(house.attributes.devices) ? house.attributes.devices : [];
    return list.filter((d) => d && typeof d.slug === "string");
  }

  // A heat pump's or EV charger's colour (v0.50.0); null for other types.
  // A device without one (an older PowerPilot) gets one by its place.
  _deviceColor(d) {
    if (!d || !COLOR_TYPES.includes(d.type)) return null;
    if (DEVICE_PALETTE[d.color]) return DEVICE_PALETTE[d.color];
    const names = Object.keys(DEVICE_PALETTE);
    const idx = this._devices().filter((x) => COLOR_TYPES.includes(x.type)).findIndex((x) => x.slug === d.slug);
    return DEVICE_PALETTE[names[Math.max(0, idx) % names.length]];
  }

  // A device's dot: its own colour, else its type's (v0.120.0).
  _dotColor(d) {
    return this._deviceColor(d) || DEVICE_COLORS[d.type] || DEVICE_COLORS.other;
  }

  // The coloured dot by a device's name (v0.50.0).
  _colorDot(d) {
    return `<i class="cdot" style="background:${this._dotColor(d)}" aria-hidden="true"></i>`;
  }

  _statusId(d) {
    return `sensor.powerpilot_${d.slug}_status`;
  }

  _energyId(d) {
    return `sensor.powerpilot_${d.slug}_energy_today`;
  }

  // Home battery cycles today (v0.51.0).
  _cyclesId(d) {
    return `sensor.powerpilot_${d.slug}_cycles_today`;
  }

  _scheduleId(d) {
    return `sensor.powerpilot_${d.slug}_schedule`;
  }

  _chargePlanId(d) {
    return `sensor.powerpilot_${d.slug}_charge_plan`;
  }

  _hpId(d, domain, key) {
    return `${domain}.powerpilot_${d.slug}_${key}`;
  }

  // Only a device's own PowerPilot settings: a heat pump's (v0.9.0) or an
  // EV charger's (v0.16.0), of a device PowerPilot lists.
  _isHpSetting(entityId, domain) {
    const lists = { heat_pump: HP_SETTINGS, ev_charger: EV_SETTINGS, car: CAR_SETTINGS };
    return this._devices().filter((d) => lists[d.type]).some((d) =>
      lists[d.type].some(([dom, key]) => dom === domain && entityId === this._hpId(d, dom, key)));
  }

  /* ---------- Simple / Advanced view (v0.66.0) ---------- */

  _admin() {
    return Boolean(this._hass && this._hass.user && this._hass.user.is_admin);
  }

  // The user's own choice, or null while none is known.
  _userView() {
    const hass = this._hass;
    const user = hass && hass.user ? hass.user.id || "" : "";
    if (VIEW_STATE.user !== user) {
      VIEW_STATE.user = user;
      VIEW_STATE.value = null;
      VIEW_STATE.loading = null;
      try {
        const saved = window.localStorage.getItem(VIEW_KEY + user);
        if (VIEWS.includes(saved)) VIEW_STATE.value = saved;
      } catch (err) {
        // No storage: wait for the user data.
      }
    }
    if (!VIEW_STATE.loading && hass && typeof hass.callWS === "function") {
      VIEW_STATE.loading = Promise.resolve()
        .then(() => hass.callWS({ type: "frontend/get_user_data", key: VIEW_DATA_KEY }))
        .then((res) => {
          const value = res && res.value;
          if (!VIEWS.includes(value) || value === VIEW_STATE.value || VIEW_STATE.user !== user) return;
          VIEW_STATE.value = value;
          this._keepView(user, value);
          window.dispatchEvent(new CustomEvent(VIEW_EVENT));
        })
        .catch(() => { /* older frontend or no connection: by role */ });
    }
    return VIEW_STATE.value;
  }

  _keepView(user, value) {
    try {
      window.localStorage.setItem(VIEW_KEY + user, value);
    } catch (err) {
      // Not kept in this browser: the user data still has it.
    }
  }

  // Users who are not administrators are held on Simple.
  _viewLocked() {
    const st = this._hass && this._hass.states[VIEW_LOCK];
    return Boolean(st && st.state === "on" && !this._admin());
  }

  _simple() {
    if (this._viewLocked()) return true;
    const view = this._userView();
    if (view) return view === "simple";
    return !this._admin();
  }

  // A solar forecast as the page shows it (v0.94.5): the learnt one,
  // never the raw (user). The learning's correction for the day's total
  // (`solar_learning` on the house sensor) scaled onto `raw`, a device's
  // or the sum's; the forecast as it stands while nothing is learnt.
  _solarForecast(raw, day) {
    if (!this._hasPrice(raw)) return null;
    const house = this._hass.states[HOUSE];
    const L = house && house.attributes.solar_learning;
    const r = L ? Number(L[`${day}_raw`]) : NaN;
    const c = L ? Number(L[`${day}_corrected`]) : NaN;
    if (!L || !L.enabled || !(r > 0) || !Number.isFinite(c)) return Number(raw);
    return Number(raw) * (c / r);
  }

  // The price now green in the day's cheapest hours, red in its most
  // expensive ones, neutral else; no word, since cheap is a matter of
  // opinion (v0.74.1). v0.84.0: judged against the whole calendar day
  // 00-24 (the price sensor's `level`; the quarter now against the day's
  // quarters, `quarter_level`, in the 15 min view), not the hours ahead.
  // v0.127.0: a shown spot price against the day's spot prices.
  _priceTone(price, quarter = false, spot = false) {
    const a = (price && price.attributes) || {};
    const own = spot ? { hour: a.spot_level, quarter: a.spot_quarter_level } : { hour: a.level, quarter: a.quarter_level };
    const level = quarter && own.quarter ? own.quarter : own.hour;
    return level === "low" ? "p-cheap" : level === "high" ? "p-dear" : "";
  }

  // Tabs: overview, one per device (or one "devices" tab), reports
  // (v0.93.0), settings. Simple: the overview and, unless locked, the
  // settings (the view only).
  _tabList(devices) {
    const tabs = [{ id: "overview" }];
    if (this._simple()) {
      if (!this._viewLocked()) tabs.push({ id: "settings" });
      return tabs;
    }
    if (devices.length > MAX_DEVICE_TABS) {
      tabs.push({ id: "devices" });
    } else {
      devices.forEach((d) => tabs.push({ id: `device:${d.slug}`, name: d.name }));
    }
    tabs.push({ id: "reports" });
    tabs.push({ id: "settings" });
    return tabs;
  }

  // The device a tab shows, or null.
  _tabDevice(devices) {
    if (this._tab === "devices") {
      return devices.find((d) => d.slug === this._device) || devices[0] || null;
    }
    if (this._tab.startsWith("device:")) {
      const slug = this._tab.slice(7);
      return devices.find((d) => d.slug === slug) || null;
    }
    return null;
  }

  _openDevice(slug, devices) {
    this._device = slug;
    this._tab = devices.length > MAX_DEVICE_TABS ? "devices" : `device:${slug}`;
    this._remember();
    this._key = "";
    this._render();
  }

  _remember() {
    try {
      window.localStorage.setItem(TAB_KEY, this._tab);
      window.localStorage.setItem(DEVICE_KEY, this._device || "");
    } catch (err) {
      // Not kept: fine.
    }
  }

  // Every "Eco" in a text in green (v0.42.0): it is Eco. HTML text only,
  // never attributes or SVG.
  _eco(text) {
    return String(text === null || text === undefined ? "" : text)
      .replace(/\bEco\b/g, '<span class="eco-text">Eco</span>');
  }

  // A plugged-in car that is full or has reached its target says so
  // (v0.124.0), also without a car-ready day or Force charging; "" else.
  // ``d``: a charger or a car of the device list. ``short``: the last part only.
  _levelText(t, d, short = false) {
    const l = t.levelState;
    if (!d || !l[d.level_state] || d.status === "charging") return "";
    const text = l[d.level_state].replace("{target}", this._num(Number(d.level_target), 0));
    return short ? text : `${l.connected} · ${text}`;
  }

  // A device's state in words, as the device list has it: narrow, and the
  // row's own line says that the car is connected.
  _stateText(t, d) {
    return this._levelText(t, d, true) || this._deviceStateText(t, d.type, d.status, this._ecoShown(d));
  }

  _deviceStateText(t, type, state, eco) {
    if (type === "heat_pump") return this._hpLine(t, state, eco);
    const states = t.deviceState[type] || t.deviceState.other;
    return states[state] || state || t.deviceState.other.unknown;
  }

  // A heat pump's run state and its Eco apart (v0.52.0). ``status`` is the
  // status sensor's state (off / on / eco / eco_off / unknown), ``eco`` its
  // Eco reading (null without an Eco entity, "hidden" where Eco is not
  // used, `_ecoShown`). pump: true running, false
  // stopped, null unknown; eco: true on, false off, null not known.
  _hpParts(status, eco) {
    const pump = status === "on" || status === "eco" ? true
      : status === "off" || status === "eco_off" ? false : null;
    const ecoOn = eco === "hidden" ? null : status === "eco" || status === "eco_off" ? true
      : eco === true ? true : eco === false ? false : null;
    return { pump, eco: ecoOn };
  }

  // One line for lists: "Pump running · Eco on" (Eco only when known).
  _hpLine(t, status, eco) {
    const p = this._hpParts(status, eco);
    const h = t.hpState;
    if (p.pump === null) return t.deviceState.heat_pump.unknown;
    const pump = p.pump ? h.pumpRunning : h.pumpStopped;
    if (p.eco === null) return pump;
    return `${pump} · ${p.eco ? h.ecoOn : h.ecoOff}`;
  }

  // Home Assistant's dark theme (the design's light / dark tokens follow it).
  _dark(hass) {
    const h = hass || this._hass;
    return !!(h && h.themes && h.themes.darkMode);
  }

  _t() {
    const lang = (this._hass && this._hass.language) || "en";
    return lang.startsWith("sv") ? TEXT.sv : TEXT.en;
  }

  // Shown as 0 with these decimals (v0.129.0): then without a minus sign.
  _isZero(value, digits) {
    return Math.abs(Number(value)) < 0.5 * 10 ** -digits;
  }

  _num(value, digits) {
    const lang = (this._hass && this._hass.language) || "en";
    return new Intl.NumberFormat(lang, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(this._isZero(value, digits) ? 0 : value);
  }

  _power(w) {
    if (w === null || w === undefined || Number.isNaN(Number(w))) return "–";
    const v = Math.abs(Number(w));
    return v < 1000 ? `${this._num(v, 0)} W` : `${this._num(v / 1000, 1)} kW`;
  }

  _render() {
    // v0.112.0: a card asked for a setting; the page shows it once drawn.
    if (this._tab !== "card" && !this._goto) {
      try {
        const anchor = window.localStorage.getItem(GOTO_KEY);
        if (anchor) {
          window.localStorage.removeItem(GOTO_KEY);
          this._goto = { anchor, until: Date.now() + GOTO_WAIT_MS, waited: true };
          if (this._isSetupAnchor(anchor)) this._setupGroup = "device";
        }
      } catch (err) {
        // No storage: nothing asked.
      }
    }
    const t = this._t();
    const house = this._hass.states[HOUSE];
    const price = this._hass.states[PRICE];
    const plan = this._hass.states[PLAN];
    const devices = this._devices();
    const tabs = this._tabList(devices);
    // Few devices: one tab each; many: one Devices tab with a dropdown.
    if (this._tab.startsWith("device:") && devices.length > MAX_DEVICE_TABS) {
      this._device = this._tab.slice(7);
      this._tab = "devices";
    } else if (this._tab === "devices" && devices.length <= MAX_DEVICE_TABS && this._device) {
      this._tab = `device:${this._device}`;
    }
    // A tab that is gone (device removed): the overview. Before the house
    // sensor exists the saved tab is kept.
    if (house && !tabs.some((tab) => tab.id === this._tab)) this._tab = "overview";
    const device = this._tabDevice(devices);
    let body;
    if (this._tab === "settings") {
      body = this._settingsTab(t, devices);
    } else if (this._tab === "reports" && !this._simple()) {
      // Reports (v0.93.0): the month / year calendar and the report on
      // demand.
      body = this._monthCard(t) || `<div class="card"><h2>${t.month.title}</h2><p class="muted">${t.month.empty}</p></div>`;
    } else if (this._simple()) {
      // The Simple view (v0.66.0): the house, the price and the devices.
      body = `
          ${this._houseCard(t, house, devices)}
          ${this._chargerCards(t, devices)}
          ${this._priceCard(t, price, plan)}
          ${this._simpleMonthCard(t)}
          ${this._simpleDevicesCard(t, devices)}`;
    } else if (device || this._tab === "devices") {
      body = this._deviceTab(t, devices, device);
    } else {
      // v0.104.0: the user's own Overview (overview.js); without a saved
      // layout the standard one (`overviewDefault`).
      body = this._overviewBody(t, house, price, plan, devices);
    }
    // The EV Smart Charger design (v0.25.0, "Liquid Aurora"): an aurora
    // background with two slow glow blobs and a grain, glass cards on top,
    // pill tabs. Light or dark follows Home Assistant's theme.
    this._drawnAt = Date.now();
    // A list that scrolls on its own (the recent notices) keeps where the
    // user scrolled to over a redraw (v0.74.2).
    const scrolled = {};
    this.shadowRoot.querySelectorAll("[data-keep-scroll]").forEach((el) => {
      scrolled[el.dataset.keepScroll] = el.scrollTop;
    });
    this._swap(`
      <style>${STYLE}</style>
      <div class="shell${this._dark() ? " dark" : ""}">
        <div class="aurora aurora-a"></div><div class="aurora aurora-b"></div><div class="grain"></div>
        <div class="toolbar">
          <span class="menu"></span>
          <div class="title">${t.title}</div>
          ${this._overviewEditButton(t)}
        </div>
        <div class="tabs-wrap"${tabs.length > 1 ? "" : " hidden"}>
          <div class="tabs" role="tablist">
            ${tabs.map((tab) => `
              <button role="tab" data-tab="${this._esc(tab.id)}" class="${this._tab === tab.id ? "on" : ""}"
                aria-selected="${this._tab === tab.id}"><i class="tab-dot"></i>${this._esc(tab.name || t.tabs[tab.id])}</button>`).join("")}
          </div>
        </div>
        <div class="content">${body}</div>
      </div>`, () => {
      this.shadowRoot.querySelectorAll("[data-keep-scroll]").forEach((el) => {
        const top = scrolled[el.dataset.keepScroll];
        if (top) el.scrollTop = top;
      });
      this._mountMenu();
      this._mountExplain(t);
      this._wire(devices);
    });
  }

  // Put new content in place and wire it, without moving the page
  // (v0.119.0). WebKit (the companion app on an iPad or iPhone) first lays
  // out a size container (the device card) without its content; the page is
  // then a moment too short and the browser scrolls it up. The element
  // keeps its height until the new content is laid out.
  _swap(html, wire) {
    const height = this.isConnected ? Math.ceil(this.getBoundingClientRect().height) : 0;
    if (height) this.style.minHeight = `${height}px`;
    try {
      this.shadowRoot.innerHTML = html;
      wire();
    } finally {
      if (height) {
        // Reading a height lays the new content out before the hold ends.
        const shell = this.shadowRoot.querySelector(".shell");
        if (shell) shell.getBoundingClientRect();
        this.style.minHeight = "";
      }
    }
  }

  // Whether a redraw waits: a pressed pointer (HOLD_MS), a finger dragging
  // along a price chart (DRAG_HOLD_MS, v0.90.1), an open dropdown or a
  // card dragged in the Overview's editor (v0.104.0).
  _held() {
    const now = Date.now();
    return (this._pointer && now - this._pointer < HOLD_MS)
      || (this._drag && now - this._drag < DRAG_HOLD_MS)
      || (this._select && now - this._select < SELECT_HOLD_MS)
      || (this._ovDrag !== null && this._ovDrag !== undefined);
  }

  // The listeners of what was just drawn (v0.53.0: shared with the
  // dashboard cards, which draw single cards with the same methods).
  _wire(devices) {
    // Tap a column to read its price and decision (touch has no hover).
    // Hovering with a mouse reads it too (v0.31.0).
    const readCol = (node) => {
      const data = this._cols;
      const col = data && data.cols[Number(node.dataset.idx)];
      if (!col || col.start === this._sel && node.classList.contains("sel")) return;
      this._sel = col.start;
      this.shadowRoot.querySelectorAll("[data-idx]").forEach((n) => n.classList.toggle("sel", n === node));
      const out = this.shadowRoot.querySelector("[data-readout]");
      if (out) out.innerHTML = this._readout(this._t(), col, data.unit);
    };
    this.shadowRoot.querySelectorAll("[data-idx]").forEach((node) => {
      node.addEventListener("click", () => readCol(node));
      node.addEventListener("pointerenter", (ev) => { if (ev.pointerType === "mouse") readCol(node); });
    });
    // v0.65.3: drag a finger along the chart to read the columns, no need
    // to lift and tap again. The card keeps touch-action: pan-y, so an
    // upward or downward swipe still scrolls the page (the browser then
    // cancels the pointer).
    this.shadowRoot.querySelectorAll(".np-chart").forEach((chart) => {
      const cols = [...chart.querySelectorAll("[data-idx]")];
      if (!cols.length) return;
      let active = null;
      let from = null;    // where and when the finger came down
      let read = false;   // a finger that read the chart, not a tap
      const at = (x) => cols.find((n) => {
        const r = n.getBoundingClientRect();
        return x >= r.left && x < r.right;
      });
      const follow = (ev) => {
        if (active !== ev.pointerId) return;
        if (from && Math.abs(ev.clientX - from.x) > TAP_MOVE_PX) read = true;
        const node = at(ev.clientX);
        if (node) readCol(node);
      };
      // The readout back to the hour (or quarter) now.
      const goHome = () => {
        if (!this._cols) return;
        const home = cols.find((n) => Number(n.dataset.idx) === this._cols.home);
        this._sel = null;
        if (!home) return;
        this.shadowRoot.querySelectorAll("[data-idx]").forEach((n) => n.classList.toggle("sel", n === home));
        const out = this.shadowRoot.querySelector("[data-readout]");
        const col = this._cols.cols[this._cols.home];
        if (out && col) out.innerHTML = this._readout(this._t(), col, this._cols.unit);
      };
      // v0.105.0: a finger that dragged along the chart or rested on it
      // takes the readout back to now when lifted, like a mouse leaving
      // (also when the browser takes the touch to scroll). A quick tap
      // stays on its column, or it could never be read.
      const stop = (ev) => {
        if (active !== ev.pointerId) return;
        active = null;
        this._drag = 0;
        if (ev.type === "pointercancel" || Date.now() - from.at > TAP_MS) read = true;
        if (read) goHome();
      };
      // The click a browser may send after such a lift is no tap.
      chart.addEventListener("click", (ev) => {
        if (!read) return;
        read = false;
        ev.stopPropagation();
      }, true);
      // v0.90.1: no redraw while the finger is on the chart (it would
      // replace the chart under the finger); the page catches up on release.
      chart.addEventListener("pointerdown", (ev) => {
        read = false;
        if (ev.pointerType === "mouse") return;
        active = ev.pointerId;
        from = { x: ev.clientX, at: Date.now() };
        this._drag = Date.now();
        follow(ev);
      });
      chart.addEventListener("pointermove", follow);
      chart.addEventListener("pointerup", stop);
      chart.addEventListener("pointercancel", stop);
      // v0.89.0: a mouse leaving the chart takes the readout back to the
      // hour (or quarter) now.
      chart.addEventListener("pointerleave", (ev) => {
        if (ev.pointerType === "mouse") goHome();
      });
    });
    this.shadowRoot.querySelectorAll("[data-tab]").forEach((node) => {
      node.addEventListener("click", () => {
        this._tab = node.dataset.tab;
        this._ovEdit = false;
        if (this._tab.startsWith("device:")) this._device = this._tab.slice(7);
        this._remember();
        this._key = "";
        this._render();
      });
    });
    // Energy statistics (v0.46.0): tap a box to follow its energy, tap it
    // again (or beside the boxes) to see everything.
    this.shadowRoot.querySelectorAll("[data-flow-area]").forEach((area) => {
      area.addEventListener("click", (ev) => {
        const node = ev.target.closest("[data-flow-node]");
        const id = node ? node.dataset.flowNode : null;
        this._flowSel = id && id !== this._flowSel ? id : null;
        this._key = "";
        this._render();
      });
    });
    this.shadowRoot.querySelectorAll("[data-open-device]").forEach((node) => {
      node.addEventListener("click", () => this._openDevice(node.dataset.openDevice, devices));
    });
    // v0.112.0: a value that is a setting opens that setting's group.
    this.shadowRoot.querySelectorAll("[data-goto]").forEach((node) => {
      const go = (ev) => {
        ev.stopPropagation();
        const [slug, anchor] = node.dataset.goto.split("|");
        this._goSetting(slug, anchor, devices);
      };
      node.addEventListener("click", go);
      node.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); go(ev); } });
    });
    this._wireSetup();
    this._wireOverview(devices);
    this._wireHealthLine();
    // The monthly report's bars (v0.89.0): tap (or hover with a mouse) a
    // day to read it; the mouse leaving the bars goes back to the last day,
    // a tapped day stays.
    const readDay = (idx, pick) => {
      const got = this._monthDays;
      const d = got && got.days[idx];
      if (!d) return;
      if (pick) this._monthDay = d.date;
      this.shadowRoot.querySelectorAll("[data-month-day]").forEach((n) => n.classList.toggle("sel", Number(n.dataset.monthDay) === idx));
      const out = this.shadowRoot.querySelector("[data-month-readout]");
      if (out) out.innerHTML = this._monthReadout(this._t(), idx);
    };
    this.shadowRoot.querySelectorAll("[data-month-day]").forEach((node) => {
      node.addEventListener("click", () => readDay(Number(node.dataset.monthDay), true));
      node.addEventListener("pointerenter", (ev) => { if (ev.pointerType === "mouse") readDay(Number(node.dataset.monthDay), false); });
    });
    this.shadowRoot.querySelectorAll("[data-month-bars]").forEach((bars) => {
      bars.addEventListener("pointerleave", (ev) => {
        const got = this._monthDays;
        if (ev.pointerType !== "mouse" || !got) return;
        const idx = got.days.findIndex((d) => d.date === this._monthDay);
        readDay(idx >= 0 ? idx : got.home, false);
      });
    });
    const monthRedraw = () => { this._key = ""; this._render(); };
    this.shadowRoot.querySelectorAll("[data-month-view]").forEach((node) => {
      node.addEventListener("click", () => { this._monthView = node.dataset.monthView; monthRedraw(); });
    });
    this.shadowRoot.querySelectorAll("[data-month-step]").forEach((node) => {
      node.addEventListener("click", () => {
        const to = node.dataset.monthStep;
        if (this._monthView === "year") this._monthYear = to;
        else { this._month = to; this._monthDay = null; }
        monthRedraw();
      });
    });
    this.shadowRoot.querySelectorAll("[data-month-go]").forEach((node) => {
      node.addEventListener("click", () => {
        this._month = node.dataset.monthGo;
        this._monthDay = null;
        this._monthView = "month";
        monthRedraw();
      });
    });
    const picker = this.shadowRoot.querySelector("[data-device-select]");
    if (picker) {
      picker.addEventListener("change", () => {
        this._device = picker.value;
        this._remember();
        this._key = "";
        this._render();
      });
    }
    this.shadowRoot.querySelectorAll("[data-select-entity]").forEach((node) => {
      node.addEventListener("click", () => this._selectOption(node.dataset.selectEntity, node.dataset.option));
    });
    this.shadowRoot.querySelectorAll("[data-learn-apply]").forEach((node) => {
      node.addEventListener("click", () => this._applySuggestion(Number(node.dataset.learnApply)));
    });
    this.shadowRoot.querySelectorAll("[data-time-entity]").forEach((node) => {
      node.addEventListener("change", () => this._selectOption(node.dataset.timeEntity, node.value));
    });
    this._wireTimes();
    this.shadowRoot.querySelectorAll("[data-all-ready]").forEach((node) => {
      node.addEventListener("click", () => this._toggleAll(node.dataset.allReady.split(",")));
    });
    this.shadowRoot.querySelectorAll("[data-toggle]").forEach((node) => {
      node.addEventListener("click", () => this._toggle(node.dataset.toggle));
    });
    this.shadowRoot.querySelectorAll("[data-view]").forEach((node) => {
      node.addEventListener("click", () => this._setView(node.dataset.view));
    });
    this.shadowRoot.querySelectorAll("[data-auto-toggle]").forEach((node) => {
      node.addEventListener("click", () => this._autoToggle(node.dataset.autoToggle));
    });
    this.shadowRoot.querySelectorAll("[data-mode]").forEach((node) => {
      node.addEventListener("click", () => this._setMode(node.dataset.mode));
    });
    this.shadowRoot.querySelectorAll("[data-step]").forEach((node) => {
      node.addEventListener("click", () => this._stepSetting(node.dataset.entity, Number(node.dataset.step)));
    });
    this.shadowRoot.querySelectorAll("[data-day-step]").forEach((node) => {
      node.addEventListener("click", () => this._shiftDay(Number(node.dataset.dayStep)));
    });
    this.shadowRoot.querySelectorAll("[data-day-today]").forEach((node) => {
      node.addEventListener("click", () => this._shiftDay(0));
    });
    this.shadowRoot.querySelectorAll("[data-tomorrow]").forEach((node) => {
      node.addEventListener("click", () => this._showTomorrow(node.dataset.tomorrow === "1"));
    });
    this._wireWipe();
    this._wireXfer();
    this._wireReport();
    this._wireProfiles();
    const toggle = this.shadowRoot.querySelector("[data-details]");
    if (toggle) {
      toggle.addEventListener("click", () => {
        this._details = !this._details;
        this._key = "";
        this._render();
      });
    }
    this._fitReadouts();
    this._showGoto();
  }

  // v0.112.0: a tap on a value that is a setting (a heat pump's run hours,
  // a charger's ready time, ...) goes to the group that sets it: the
  // device's tab, or since v0.114.0 the Settings tab for what is set once
  // (SETUP_ANCHORS), scrolled to the group, which glows a moment. A card
  // (powerpilot-cards.js) hands it to the page instead.
  _goSetting(slug, anchor, devices) {
    this._goto = { anchor, until: Date.now() + GOTO_WAIT_MS };
    if (this._isSetupAnchor(anchor)) {
      this._openSetup(slug);
      return;
    }
    const tab = devices.length > MAX_DEVICE_TABS ? "devices" : `device:${slug}`;
    if (this._tab !== tab || (tab === "devices" && this._device !== slug)) this._openDevice(slug, devices);
    else this._showGoto();
  }

  // The attributes of such a value; "" without a slug and in Simple, which
  // shows no device settings.
  _gotoAttr(slug, anchor) {
    return slug && !this._simple() ? ` data-goto="${this._esc(`${slug}|${anchor}`)}" role="button" tabindex="0"` : "";
  }

  // v0.112.1: Home Assistant draws a panel before it puts it on the page,
  // and a card's tap opens a page that is not drawn yet: the group is
  // looked for again until it is on screen (or GOTO_WAIT_MS has passed).
  // The glow lasts over a redraw of the page.
  _showGoto() {
    this._keepFlash();
    const go = this._goto;
    if (!go) return;
    if (Date.now() > go.until) {
      this._goto = null;
      return;
    }
    const node = this.shadowRoot && this.shadowRoot.querySelector(`[data-anchor="${go.anchor}"]`);
    if (!node || !this.isConnected || !node.getClientRects().length) {
      if (!this._gotoTimer) {
        this._gotoTimer = window.setTimeout(() => {
          this._gotoTimer = null;
          this._showGoto();
        }, 100);
      }
      return;
    }
    this._goto = null;
    const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this._scrollTo(go.anchor, reduce || go.waited ? "auto" : "smooth");
    // A redraw or Home Assistant's own layout can stop a smooth scroll:
    // checked again, and put in place at once if it did not get there.
    window.setTimeout(() => this._scrollTo(go.anchor, "auto", true), 700);
    this._flash = { anchor: go.anchor, at: Date.now() };
    this._keepFlash();
  }

  // v0.112.1: scrolls the element that really scrolls (in Home Assistant
  // a container outside the panel, not the window) so the group sits in
  // the middle. With `onlyIfOff` it scrolls only when the group is not on
  // screen.
  _scrollTo(anchor, behavior, onlyIfOff = false) {
    const node = this.shadowRoot && this.shadowRoot.querySelector(`[data-anchor="${anchor}"]`);
    if (!node || !this.isConnected) return;
    let scroller = null;
    let el = node.parentElement || (node.getRootNode() && node.getRootNode().host);
    while (el && el !== document.body && el !== document.documentElement) {
      const style = window.getComputedStyle(el);
      if (/(auto|scroll|overlay)/.test(style.overflowY) && el.scrollHeight > el.clientHeight + 1) {
        scroller = el;
        break;
      }
      el = el.parentElement || (el.getRootNode() && el.getRootNode().host) || null;
    }
    const page = !scroller;
    if (page) scroller = document.scrollingElement || document.documentElement;
    const box = node.getBoundingClientRect();
    const view = page ? { top: 0, height: window.innerHeight } : scroller.getBoundingClientRect();
    if (onlyIfOff && box.top >= view.top && box.bottom <= view.top + view.height) return;
    const top = Math.max(0, scroller.scrollTop + box.top - view.top - Math.max(0, (view.height - box.height) / 2));
    if (typeof scroller.scrollTo === "function") scroller.scrollTo({ top, behavior });
    else scroller.scrollTop = top;
  }

  _keepFlash() {
    const f = this._flash;
    if (!f || !this.shadowRoot) return;
    const gone = Date.now() - f.at;
    if (gone >= GOTO_FLASH_MS) {
      this._flash = null;
      return;
    }
    const node = this.shadowRoot.querySelector(`[data-anchor="${f.anchor}"]`);
    if (!node || node.classList.contains("goto-flash")) return;
    node.style.animationDelay = `-${gone}ms`;
    node.classList.add("goto-flash");
    window.setTimeout(() => {
      node.classList.remove("goto-flash");
      node.style.animationDelay = "";
    }, GOTO_FLASH_MS - gone);
  }

  // v0.91.1: a chart's readout keeps the height of its tallest text, so
  // reading another hour or day never moves the chart under the pointer.
  // Every text the readout can show is measured once (in a hidden copy of
  // the same width) and the tallest sets its min-height; a new width (the
  // window, a phone turned) measures again.
  _fitReadouts() {
    const t = this._t();
    const fit = [];
    const price = this.shadowRoot.querySelector("[data-readout]");
    if (price && this._cols) {
      const { cols, unit } = this._cols;
      fit.push([price, () => [this._readout(t, null, unit), ...cols.map((c) => this._readout(t, c, unit))]]);
    }
    const month = this.shadowRoot.querySelector("[data-month-readout]");
    if (month && this._monthDays) {
      fit.push([month, () => this._monthDays.days.map((_, i) => this._monthReadout(t, i))]);
    }
    if (!this._readoutFit) this._readoutFit = new Map();
    if (this._readoutSize) this._readoutSize.disconnect();
    this._readoutSize = null;
    if (!fit.length) return;
    const measure = (node, texts) => {
      const width = node.clientWidth;
      if (!width) return;
      const inner = getComputedStyle(node).width;
      const all = texts();
      const key = `${width}|${all.join("\u0001")}`;
      let tallest = this._readoutFit.get(key);
      if (tallest === undefined) {
        const probe = node.cloneNode(false);
        probe.removeAttribute("data-readout");
        probe.removeAttribute("data-month-readout");
        probe.style.cssText = `position:absolute;visibility:hidden;pointer-events:none;left:0;top:0;width:${inner};min-height:0;margin:0`;
        node.parentNode.appendChild(probe);
        tallest = 0;
        for (const html of all) {
          probe.innerHTML = html;
          tallest = Math.max(tallest, probe.getBoundingClientRect().height);
        }
        probe.remove();
        if (this._readoutFit.size > 40) this._readoutFit.clear();
        this._readoutFit.set(key, tallest);
      }
      node.style.minHeight = tallest ? `${Math.ceil(tallest)}px` : "";
      node.dataset.fitWidth = String(width);
    };
    fit.forEach(([node, texts]) => measure(node, texts));
    if (typeof ResizeObserver === "undefined") return;
    this._readoutSize = new ResizeObserver(() => {
      fit.forEach(([node, texts]) => {
        if (node.isConnected && String(node.clientWidth) !== node.dataset.fitWidth) measure(node, texts);
      });
    });
    fit.forEach(([node]) => this._readoutSize.observe(node));
  }

  // Explanations and help texts (class "xp") are hidden behind an (i) in
  // their card's title (v0.45.0); since v0.98.0 a chart's colour legend is
  // always shown. Warnings, errors and states stay
  // visible. The card's key is the tab and its title, so it stays open over
  // renders and visits.
  _mountExplain(t) {
    // The Simple view has no explanations (v0.66.0).
    if (this._simple()) return;
    this.shadowRoot.querySelectorAll(".card").forEach((card, idx) => {
      if (!card.querySelector(".xp")) return;
      const head = card.querySelector("h2");
      const title = head ? head.textContent.replace(/\s+/g, " ").trim() : "";
      const key = `${this._tab}|${card.dataset.xpKey || title || idx}`;
      const open = this._explain.has(key);
      card.classList.toggle("xp-open", open);
      const btn = document.createElement("button");
      btn.className = head ? "xp-btn" : "xp-btn xp-corner";
      btn.type = "button";
      btn.textContent = "i";
      const label = () => (card.classList.contains("xp-open") ? t.explainHide : t.explain);
      btn.setAttribute("aria-label", label());
      btn.title = label();
      btn.setAttribute("aria-expanded", String(open));
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const now = !card.classList.contains("xp-open");
        card.classList.toggle("xp-open", now);
        if (now) this._explain.add(key); else this._explain.delete(key);
        btn.setAttribute("aria-expanded", String(now));
        btn.setAttribute("aria-label", label());
        btn.title = label();
        try {
          window.localStorage.setItem(EXPLAIN_KEY, JSON.stringify([...this._explain].slice(-200)));
        } catch (err) {
          // No storage: open for this visit only.
        }
      });
      if (head) head.appendChild(btn); else card.prepend(btn);
    });
  }

  _mountMenu() {
    const slot = this.shadowRoot.querySelector(".menu");
    if (!slot || !customElements.get("ha-menu-button")) return;
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    slot.appendChild(this._menu);
  }

  /* ---------- house ---------- */

  _esc(text) {
    return String(text === null || text === undefined ? "" : text)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

}

// Each part's methods become the panel's own (v0.92.0).
for (const part of PARTS) {
  for (const Part of Object.values(part)) {
    for (const key of Object.getOwnPropertyNames(Part.prototype)) {
      if (key === "constructor") continue;
      Object.defineProperty(PowerPilotPanel.prototype, key, Object.getOwnPropertyDescriptor(Part.prototype, key));
    }
  }
}


// The element name carries the file's hash (`?h=` in the module url, the
// same name the integration registers). After an update Home Assistant often
// reconnects without reloading the page; a custom element can not be
// defined twice, so under a fixed name the old panel stayed in use until a
// hard refresh (v0.14.1).
const PANEL_TAG = (() => {
  try {
    const h = new URL(import.meta.url).searchParams.get("h");
    return h && /^[0-9a-f]+$/.test(h) ? `powerpilot-panel-${h}` : "powerpilot-panel";
  } catch (err) {
    return "powerpilot-panel";
  }
})();
if (!customElements.get(PANEL_TAG)) {
  customElements.define(PANEL_TAG, class extends PowerPilotPanel {});
}

// The dashboard cards (powerpilot-cards.js, v0.53.0) draw single cards with
// the page's own methods and styles.
export { PowerPilotPanel, STYLE, TEXT, DEVICE_SECTIONS, GOTO_KEY };
