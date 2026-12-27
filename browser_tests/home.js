// A stand-in for Home Assistant's frontend around the page and the cards.
// The states and answers come from the real integration (tests/test_whole_house.py).
// Everything the page does wrong lands in `Home.problems`.
window.Home = class Home {
  static problems = [];

  constructor(house, options) {
    this.house = house;
    this.options = options;
    this.calls = [];       // [service, entity id, value]
    this.asked = [];       // every websocket message
    this.shown = [];       // elements that follow the states
    this.userData = { powerpilot_view: options.view, ...(options.userData || {}) };
    this.states = structuredClone(house.states);
    this.live = [];
  }

  // Home Assistant gives every element a new object for every change.
  hass() {
    return {
      states: this.states,
      language: this.options.language,
      locale: { language: this.options.language },
      themes: { darkMode: this.options.dark },
      user: { id: "user", is_admin: this.options.admin },
      callWS: (message) => this.answer(message),
      callService: (domain, service, data) => this.service(domain, service, data),
      fetchWithAuth: (path) => {
        this.asked.push({ type: path });
        return Promise.resolve(new Response("{}", { status: 400 }));
      },
      connection: {
        subscribeMessage: (callback, message) => {
          if (message.type !== "powerpilot/live") Home.problems.push(`unknown subscription ${message.type}`);
          this.live.push(callback);
          callback(this.house.live);
          return Promise.resolve(() => { this.live = this.live.filter((x) => x !== callback); });
        },
      },
    };
  }

  show(element) {
    this.shown.push(element);
    element.hass = this.hass();
    document.getElementById("home").appendChild(element);
  }

  set(id, state, attributes) {
    const old = this.states[id];
    this.states = { ...this.states, [id]: {
      ...old, entity_id: id, state: String(state), attributes: { ...old.attributes, ...attributes },
      last_updated: `${Date.now()}-${this.calls.length}`,
    } };
    this.shown.forEach((element) => { element.hass = this.hass(); });
  }

  // Only PowerPilot's own settings, with a value they can have: the rule
  // that the page never touches a device itself.
  async service(domain, service, data) {
    const ids = [].concat(data.entity_id);
    for (const id of ids) {
      const state = this.states[id];
      const what = `${domain}.${service} ${JSON.stringify(data)}`;
      this.calls.push([`${domain}.${service}`, id, data.value ?? data.option ?? null]);
      if (!state) { Home.problems.push(`${what}: no such entity`); continue; }
      if (!id.startsWith(`${domain}.powerpilot_`)) Home.problems.push(`${what}: not PowerPilot's own setting`);
      const { options, min, max } = state.attributes;
      if (domain === "select" && service === "select_option") {
        if (!options.includes(data.option)) Home.problems.push(`${what}: no such option`);
        this.set(id, data.option);
      } else if (domain === "number" && service === "set_value") {
        if (!(data.value >= min && data.value <= max)) Home.problems.push(`${what}: outside ${min} to ${max}`);
        this.set(id, data.value);
      } else if (domain === "switch" && ["turn_on", "turn_off"].includes(service)) {
        this.set(id, service === "turn_on" ? "on" : "off");
      } else {
        Home.problems.push(`${what}: a service the page may not call`);
      }
    }
  }

  async answer(message) {
    this.asked.push(message);
    if (message.type === "frontend/get_user_data") return { value: this.userData[message.key] ?? null };
    if (message.type === "frontend/set_user_data") {
      this.userData[message.key] = message.value;
      return null;
    }
    const same = (question) => JSON.stringify(Object.entries(question).sort()) === JSON.stringify(Object.entries(message).sort());
    const found = this.house.answers.find((x) => same(x.question));
    if (found) return structuredClone(found.answer);
    // Known, but not recorded: another day or month, or something that
    // changes PowerPilot. The page has to cope with a refusal.
    if (["day", "outcome", "month", "report", "delete_history", "inverter_profiles"].some((x) => message.type === `powerpilot/${x}`)) {
      throw { code: "not_found", message: "not recorded" };
    }
    Home.problems.push(`unknown question ${JSON.stringify(message)}`);
    throw { code: "unknown_command", message: "Unknown command." };
  }
};

// Everything below looks through shadow roots.
window.everything = (root = document.getElementById("home")) => {
  const out = [];
  const walk = (node) => {
    for (const child of node.children) {
      out.push(child);
      if (child.shadowRoot) walk(child.shadowRoot);
      walk(child);
    }
  };
  walk(root);
  return out;
};

// Values that never belong on a page, in its texts or its drawing.
window.badText = () => {
  const bad = /\bundefined\b|\bNaN\b|\[object |\bInfinity\b|\bnull\b/;
  const found = new Set();
  for (const node of window.everything()) {
    if (node.localName === "style") continue;
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE && bad.test(child.data)) found.add(child.data.trim().slice(0, 120));
    }
    for (const { name, value } of node.attributes) {
      if (bad.test(value)) found.add(`<${node.localName} ${name}="${value.slice(0, 120)}">`);
    }
  }
  return [...found];
};

// Visible HTML that sticks out to the right of the window, not counting
// what scrolls or is cut on its own.
window.tooWide = () => {
  const width = document.documentElement.clientWidth;
  const found = [];
  if (document.scrollingElement.scrollWidth > width) found.push(`the page is ${document.scrollingElement.scrollWidth} px`);
  const inside = (node) => {
    for (let up = node; up; up = up.parentElement || (up.getRootNode().host ?? null)) {
      if (up !== node && getComputedStyle(up).overflowX !== "visible" && up.getBoundingClientRect().right <= width + 1) return true;
    }
    return false;
  };
  for (const node of window.everything()) {
    if (node.closest("svg") || !node.getClientRects().length) continue;
    const box = node.getBoundingClientRect();
    if (box.width && box.right > width + 1 && !inside(node)) found.push(`<${node.localName} class="${node.className}"> to ${Math.round(box.right)} px`);
  }
  return found.slice(0, 8);
};
