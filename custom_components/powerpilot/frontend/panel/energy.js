/*
 * PowerPilot panel part (v0.102.2): energy statistics: the cost tiles
 * and where the day's energy went (Sankey).
 *
 * Methods of PowerPilotPanel, mixed into it by powerpilot-panel.js. Loaded
 * with the panel's own ?v=&h= query, so a new version is always loaded.
 */
const Q = new URL(import.meta.url).search;
const {
  HOUSE, PRICE, PLAN,
} = await import(`./core.js${Q}`);
const { TEXT } = await import(`./text.js${Q}`);

export class EnergyPart {
  // The Overview's cost tiles (v0.73.0) for today or the picked day: the
  // net cost (bought less sold, both under it), the average price paid
  // for bought power and, with a home battery, what it saved.
  _costTiles(t, house) {
    const c = t.cost;
    const a = house.attributes;
    let bought;
    let sold;
    let kwh;
    let saved = null;
    let unit;
    if (this._day) {
      const { msg, data } = this._dayState(t);
      if (msg || !data) return "";
      const tot = data.totals || {};
      ({ import_cost: bought, export_value: sold, import_kwh: kwh, saving_actual: saved } = tot);
      unit = data.unit || "";
    } else {
      const today = a.grid_today || {};
      ({ import_cost: bought, export_value: sold, import_kwh: kwh } = today);
      const price = this._hass.states[PRICE];
      unit = (price && price.attributes.unit_of_measurement) || "";
      const plan = this._hass.states[PLAN];
      const days = plan && Array.isArray(plan.attributes.days) ? plan.attributes.days : [];
      const entry = days.find((d) => d && d.date === this._isoDay(new Date()));
      saved = entry ? entry.actual : null;
    }
    if (!this._hasPrice(bought) && !this._hasPrice(sold)) return "";
    const raw = unit.split("/")[0] || "";
    const money = raw === "SEK" && t === TEXT.sv ? "kr" : raw;
    const kr = (v) => (this._hasPrice(v) ? `${this._num(Number(v), 2)}${money ? ` ${this._esc(money)}` : ""}` : "–");
    const num = (v) => (this._hasPrice(v) ? this._num(Number(v), 2) : "–");
    const net = this._hasPrice(bought) ? Number(bought) - (Number(sold) || 0) : null;
    const paid = this._hasPrice(bought) && Number(kwh) > 0 ? Number(bought) / Number(kwh) : null;
    const tiles = [
      [c.cost, kr(net), c.costSub.replace("{bought}", num(bought)).replace("{sold}", kr(sold))],
      [c.paid, paid === null ? "–" : `${this._num(paid, 2)}`, this._esc(unit)],
    ];
    if (a.has_battery) tiles.push([c.saved, kr(saved), ""]);
    return `
      <div class="tiles cost-tiles" style="grid-template-columns:repeat(${tiles.length}, minmax(0, 1fr))">
        ${tiles.map(([label, value, sub]) => `<div class="tile"><span>${label}</span><b>${value}</b>${sub ? `<small>${sub}</small>` : ""}</div>`).join("")}
      </div>`;
  }

  // Energy statistics (v0.46.0): a Sankey of where the day's energy came
  // from (solar, battery, grid) and where it went (battery, house, grid),
  // like the inverter apps. The split is estimated per 5 minutes
  // (energy_flow.py). Today from the house sensor, a past day from the day
  // view. Only boxes with energy are drawn, so a house without solar or a
  // battery gets only what it has.
  // ``nav`` (v0.53.0, the dashboard card): the day arrows also on today.
  // ``money`` (v0.73.0, the Overview): the day's cost tiles on top (was
  // the card "Bought and sold"), one day picker for both.
  _flowCard(t, nav = false, money = false) {
    const house = this._hass.states[HOUSE];
    if (!house || !house.attributes.has_grid) return "";
    const f = t.flow;
    let info = null;
    let msg = "";
    if (this._day) {
      const state = this._dayState(t);
      if (state.msg) msg = state.msg;
      else info = state.data.flows;
    } else {
      info = house.attributes.flows_today;
    }
    if (!msg && (!info || !info.flows)) msg = f.noData;
    const dataText = info && info.data
      ? { "5min": f.data5min, hour: f.dataHour, mixed: f.dataMixed }[info.data] || "" : "";
    const head = `
      <div class="flow-head"><h2>${f.title}</h2>
        ${dataText ? `<span class="flow-sub">${f.estimated} · ${dataText}</span>` : ""}</div>
      ${this._day || nav ? this._dayNav(t) : ""}
      ${money ? this._costTiles(t, house) : ""}`;
    if (msg) return `<div class="card flow-card">${head}<p class="muted">${msg}</p></div>`;
    const fl = info.flows;
    const v = (k) => Math.max(0, Number(fl[k]) || 0);
    const EPS = 0.005;
    const links = [
      ["solar", "battery", v("solar_battery")], ["solar", "load", v("solar_load")],
      ["solar", "grid", v("solar_grid")], ["battery", "load", v("battery_load")],
      ["battery", "grid", v("battery_grid")], ["grid", "battery", v("grid_battery")],
      ["grid", "load", v("grid_load")],
    ].filter((l) => l[2] >= EPS);
    const order = ["solar", "battery", "grid"];
    const tOrder = ["battery", "load", "grid"];
    const sum = (arr) => arr.reduce((a, b) => a + b, 0);
    const srcVal = (n) => sum(links.filter((l) => l[0] === n).map((l) => l[2]));
    const dstVal = (n) => sum(links.filter((l) => l[1] === n).map((l) => l[2]));
    // Every box the house has is always shown, with 0.00 kWh when nothing
    // went through it (v0.52.0, like the inverter apps): Solar only with
    // solar, Battery only with a home battery; Grid and Load always.
    const ha = house.attributes;
    const has = (n) => (n === "solar" ? !!ha.has_solar : n === "battery" ? !!ha.has_battery : true);
    const left = order.filter(has).map((n) => ({ id: `s:${n}`, key: n, side: "s", value: srcVal(n) }));
    const right = tOrder.filter(has).map((n) => ({ id: `t:${n}`, key: n, side: "t", value: dstVal(n) }));
    if (!links.length) return `<div class="card flow-card">${head}<p class="muted">${f.noData}</p></div>`;
    const H = 340;
    const GAP = 10;
    const MIN = 54;
    // Heights in proportion to the energy, but never below what the label
    // needs; returns the px per kWh the proportional boxes got.
    const place = (nodes) => {
      const avail = H - GAP * (nodes.length - 1);
      const small = new Set();
      let k = 0;
      for (let round = 0; round <= nodes.length; round += 1) {
        const rest = sum(nodes.filter((n) => !small.has(n.id)).map((n) => n.value));
        k = rest > 0 ? (avail - MIN * small.size) / rest : 0;
        let changed = false;
        nodes.forEach((n) => {
          if (!small.has(n.id) && n.value * k < MIN) { small.add(n.id); changed = true; }
        });
        if (!changed) break;
      }
      let y = 0;
      nodes.forEach((n) => {
        n.h = small.has(n.id) ? MIN : n.value * k;
        n.y = y;
        y += n.h + GAP;
      });
    };
    place(left);
    place(right);
    const totalL = sum(left.map((n) => n.value));
    const totalR = sum(right.map((n) => n.value));
    const byId = Object.fromEntries([...left, ...right].map((n) => [n.id, n]));
    // Bands stack from each box's top: a source's in the order of the
    // targets, a target's in the order of the sources. Each end takes its
    // share of its own box's height, so the bands fill every box from top
    // to bottom (v0.52.0: a box raised to its smallest height left a gap).
    const outY = {};
    const inY = {};
    left.forEach((n) => { outY[n.key] = n.y; });
    right.forEach((n) => { inY[n.key] = n.y; });
    const bands = [];
    order.forEach((src) => tOrder.forEach((dst) => {
      const l = links.find((x) => x[0] === src && x[1] === dst);
      const a = byId[`s:${src}`];
      const z = byId[`t:${dst}`];
      if (!l || !a || !z) return;
      const w0 = a.value > 0 ? a.h * (l[2] / a.value) : 0;
      const w1 = z.value > 0 ? z.h * (l[2] / z.value) : 0;
      bands.push({ src, dst, kwh: l[2], w0, w1, y0: outY[src], y1: 0 });
      outY[src] += w0;
    }));
    tOrder.forEach((dst) => order.forEach((src) => {
      const b = bands.find((x) => x.src === src && x.dst === dst);
      if (!b) return;
      b.y1 = inY[dst];
      inY[dst] += b.w1;
    }));
    const sel = this._flowSel && byId[this._flowSel] ? byId[this._flowSel] : null;
    const touches = (b) => sel && (sel.side === "s" ? b.src === sel.key : b.dst === sel.key);
    const name = (key) => f[key];
    const kwhText = (x) => this._num(x, 2);
    const colour = { solar: "var(--pp-flow-solar)", battery: "var(--pp-flow-battery)", grid: "var(--pp-flow-grid)", load: "var(--pp-flow-load)" };
    const W = 1000;
    const paths = bands.map((b, i) => {
      const mid = W / 2;
      const d = `M0,${b.y0} C${mid},${b.y0} ${mid},${b.y1} ${W},${b.y1} L${W},${b.y1 + b.w1} C${mid},${b.y1 + b.w1} ${mid},${b.y0 + b.w0} 0,${b.y0 + b.w0} Z`;
      const cls = sel ? (touches(b) ? " on" : " off") : "";
      return `<linearGradient id="pp-fg${i}" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="${W}" y2="0">
          <stop offset="0" style="stop-color:${colour[b.src]}"/><stop offset="1" style="stop-color:${colour[b.dst]}"/></linearGradient>
        <path class="flow-link${cls}" d="${d}" fill="url(#pp-fg${i})"/>`;
    }).join("");
    // With a box picked: each of its bands says its share of the box.
    // Thin bands sit close: the labels are pushed apart to stay readable.
    let lastY = -Infinity;
    const shares = sel ? bands.filter(touches)
      .map((b) => ({ b, y: (sel.side === "s" ? b.y0 : b.y1) + Math.min((sel.side === "s" ? b.w0 : b.w1) / 2, 9) }))
      .sort((a, b) => a.y - b.y)
      .map(({ b, y }) => {
        const top = Math.max(y, lastY + 14);
        lastY = top;
        const pct = sel.value > 0 ? (b.kwh / sel.value) * 100 : 0;
        return `<span class="flow-share ${sel.side === "s" ? "from" : "to"}" style="top:${top.toFixed(1)}px">${this._num(pct, 2)}%</span>`;
      }).join("") : "";
    const nodeHtml = (n) => {
      let value = n.value;
      let dim = false;
      if (sel && n.id !== sel.id) {
        const b = bands.find((x) => (sel.side === "s" ? x.src === sel.key && `t:${x.dst}` === n.id : x.dst === sel.key && `s:${x.src}` === n.id));
        if (b) value = b.kwh; else dim = true;
      }
      const total = n.side === "s" ? totalL : totalR;
      const pct = !sel && n.h >= 96 && total > 0
        ? `<span class="flow-pct">${this._num((n.value / total) * 100, 2)}%</span>` : "";
      // A box nothing went through is greyed out (v0.65.1).
      const empty = n.value < EPS;
      const cls = `flow-node ${n.side === "s" ? "src" : "dst"} n-${n.key}${sel && n.id === sel.id ? " picked" : ""}${dim ? " dim" : ""}${empty ? " empty" : ""}`;
      return `<div class="${cls}" data-flow-node="${n.id}" role="button" tabindex="0"
          style="top:${n.y.toFixed(1)}px;height:${n.h.toFixed(1)}px">
          <span class="flow-name">${this._esc(name(n.key))}</span>
          <b>${kwhText(value)}</b><small>kWh</small>${pct}</div>`;
    };
    const summary = sel ? `
      <div class="flow-total"><b>${kwhText(sel.value)}</b> <span>kWh</span>
        <small>${this._esc((sel.side === "s" ? f.from : f.to)[sel.key])}</small></div>` : "";
    return `
      <div class="card flow-card">
        ${head}
        <div class="flow-area${sel ? " has-sel" : ""}" data-flow-area style="height:${H}px">
          <svg class="flow-links" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${paths}</svg>
          ${left.map(nodeHtml).join("")}${right.map(nodeHtml).join("")}${shares}
        </div>
        ${summary}
        <p class="muted small xp">${f.note}</p>
      </div>`;
  }
}
