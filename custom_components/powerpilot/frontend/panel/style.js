/* PowerPilot panel styles (v0.92.0, were in powerpilot-panel.js). */
const STYLE = `
  /* The EV Smart Charger design, "Liquid Aurora" (v0.25.0): tokens from its
     DESIGN.md. Light and dark follow Home Assistant's theme (.shell.dark). */
  :host { --pp-purple: #a371f7; --pp-indigo: #6e40c9; --pp-solar: #f5a623; --pp-green: #3fb950;
    --pp-soc: #58a6ff; --pp-miss: #f85149; --pp-sell: #2bb7c4; display: block; min-height: 100vh; overflow-x: hidden; overflow-x: clip; }
  *, *::before, *::after { box-sizing: border-box; }
  .shell {
    --evsc-font: -apple-system, "SF Pro Display", "SF Pro Text", BlinkMacSystemFont, "Inter", "Segoe UI", system-ui, sans-serif;
    --evsc-bg-1: #f2f2f7; --evsc-bg-2: #e5e5ea;
    --evsc-surface: rgba(255, 255, 255, 0.62); --evsc-surface-strong: rgba(255, 255, 255, 0.78);
    --evsc-solid: #ffffff;
    --evsc-stroke: rgba(0, 0, 0, 0.07); --evsc-stroke-strong: rgba(0, 0, 0, 0.12);
    --evsc-fg: #1c1c1e; --evsc-fg-mid: rgba(60, 60, 67, 0.78); --evsc-fg-low: rgba(60, 60, 67, 0.55);
    --evsc-sys-blue: #007aff; --evsc-sys-green: #34c759; --evsc-sys-mint: #00c7be; --evsc-sys-teal: #30b0c7;
    --evsc-sys-indigo: #5856d6; --evsc-sys-purple: #af52de; --evsc-sys-red: #ff3b30; --evsc-sys-orange: #ff9500;
    --evsc-sys-cyan: #32ade6; --evsc-deep-orange: #ff6b00;
    --evsc-aurora-green: #00d35a; --evsc-aurora-cyan: #00d4ff; --evsc-aurora-violet: #b794ff;
    --evsc-shadow-soft: 0 1px 2px rgba(0, 0, 0, 0.04), 0 8px 24px rgba(0, 0, 0, 0.06);
    --evsc-shadow-lift: 0 1px 2px rgba(0, 0, 0, 0.06), 0 12px 36px rgba(0, 0, 0, 0.1);
    --evsc-blur: saturate(180%) blur(40px); --evsc-blur-light: saturate(160%) blur(20px);
    --evsc-spring: cubic-bezier(0.32, 0.72, 0, 1);
    --evsc-radius: 22px; --evsc-radius-lg: 28px;
    /* Home Assistant's colours inside the page follow the design, so the
       house picture, the price chart and the rest take it over. */
    --primary-text-color: var(--evsc-fg); --secondary-text-color: var(--evsc-fg-mid);
    --card-background-color: var(--evsc-solid); --secondary-background-color: var(--evsc-surface-strong);
    --divider-color: var(--evsc-stroke-strong);
    position: relative; min-height: 100vh; overflow: hidden; overflow: clip;
    color: var(--evsc-fg); font-family: var(--evsc-font);
    font-feature-settings: "tnum" on; -webkit-font-smoothing: antialiased; letter-spacing: -0.011em;
    background:
      radial-gradient(1200px 600px at 8% -10%, color-mix(in srgb, var(--evsc-sys-cyan) 22%, transparent), transparent 60%),
      radial-gradient(1000px 500px at 110% 10%, color-mix(in srgb, var(--evsc-sys-purple) 22%, transparent), transparent 60%),
      radial-gradient(900px 600px at 50% 110%, color-mix(in srgb, var(--evsc-sys-mint) 18%, transparent), transparent 70%),
      linear-gradient(160deg, var(--evsc-bg-1) 0%, var(--evsc-bg-2) 100%);
  }
  .shell.dark {
    --evsc-bg-1: #000000; --evsc-bg-2: #1c1c1e;
    --evsc-surface: rgba(28, 28, 30, 0.62); --evsc-surface-strong: rgba(44, 44, 46, 0.82);
    --evsc-solid: #1c1c1e;
    --evsc-stroke: rgba(255, 255, 255, 0.08); --evsc-stroke-strong: rgba(255, 255, 255, 0.16);
    --evsc-fg: #f2f2f7; --evsc-fg-mid: rgba(235, 235, 245, 0.6); --evsc-fg-low: rgba(235, 235, 245, 0.4);
    --evsc-shadow-soft: 0 1px 2px rgba(0, 0, 0, 0.4), 0 12px 32px rgba(0, 0, 0, 0.5);
    --evsc-shadow-lift: 0 1px 2px rgba(0, 0, 0, 0.5), 0 16px 48px rgba(0, 0, 0, 0.6);
  }
  .aurora { position: absolute; filter: blur(96px); opacity: 0.55; pointer-events: none;
    animation: floatGlow 28s ease-in-out infinite; will-change: transform, opacity; }
  .aurora-a { width: 440px; height: 440px; top: -120px; right: -100px;
    background: radial-gradient(circle, color-mix(in srgb, var(--evsc-aurora-cyan) 38%, transparent), transparent 65%); }
  .aurora-b { width: 520px; height: 520px; top: 55vh; left: -160px;
    background: radial-gradient(circle, color-mix(in srgb, var(--evsc-aurora-violet) 32%, transparent), transparent 70%);
    animation-delay: -11s; animation-duration: 36s; }
  @keyframes floatGlow {
    0%, 100% { transform: translate3d(0, 0, 0) scale(1); opacity: 0.48; }
    50% { transform: translate3d(28px, -22px, 0) scale(1.12); opacity: 0.72; }
  }
  .grain { position: absolute; inset: 0; pointer-events: none; opacity: 0.04; mix-blend-mode: overlay;
    background-image:
      radial-gradient(circle at 20% 20%, rgba(255, 255, 255, 0.6) 0, transparent 14%),
      radial-gradient(circle at 80% 35%, rgba(255, 255, 255, 0.4) 0, transparent 10%),
      radial-gradient(circle at 40% 78%, rgba(255, 255, 255, 0.45) 0, transparent 12%); }
  .toolbar, .tabs-wrap, .content { position: relative; z-index: 1; }
  .toolbar { display: flex; align-items: center; gap: 8px; height: 56px; padding: 0 16px; color: var(--evsc-fg); }
  .title { font-size: 20px; font-weight: 700; letter-spacing: -0.02em; flex: 1; }
  .tabs-wrap { display: flex; justify-content: center; padding: 4px 16px 0; }
  .tabs-wrap[hidden] { display: none !important; }
  /* The Simple view (v0.66.0). */
  .device-row.plain { cursor: default; }
  .view-lock { margin-top: 12px; }
  .tabs { display: inline-flex; flex-wrap: wrap; justify-content: center; gap: 2px; padding: 4px; max-width: 100%;
    background: var(--evsc-surface); border: 1px solid var(--evsc-stroke); border-radius: 999px;
    box-shadow: var(--evsc-shadow-soft); backdrop-filter: var(--evsc-blur); -webkit-backdrop-filter: var(--evsc-blur); }
  .tabs button { appearance: none; border: none; background: transparent; color: var(--evsc-fg-mid);
    font: inherit; font-size: 13px; font-weight: 600; padding: 9px 16px; border-radius: 999px; cursor: pointer;
    display: inline-flex; align-items: center; gap: 6px; transition: all 280ms var(--evsc-spring);
    touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
  .tabs button.on { background: var(--evsc-surface-strong); color: var(--evsc-fg);
    box-shadow: 0 1px 0 rgba(255, 255, 255, 0.5) inset, 0 6px 14px -6px rgba(15, 17, 40, 0.18); }
  .tab-dot { display: none; width: 6px; height: 6px; border-radius: 50%; background: var(--evsc-sys-green);
    box-shadow: 0 0 8px var(--evsc-sys-green); }
  .tabs button.on .tab-dot { display: inline-block; }
  .segmented { display: flex; flex-wrap: wrap; gap: 8px; }
  .segmented button { appearance: none; cursor: pointer; padding: 9px 14px; border-radius: 999px;
    font: inherit; font-size: 0.92rem; font-weight: 600; color: var(--evsc-fg);
    border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong);
    transition: transform 160ms var(--evsc-spring), background 160ms ease;
    touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
  .segmented button:active { transform: scale(0.96); }
  .segmented button.on { background: var(--evsc-sys-blue); color: #fff; border-color: var(--evsc-sys-blue);
    box-shadow: 0 4px 16px color-mix(in srgb, var(--evsc-sys-blue) 35%, transparent); }
  .phase { display: grid; grid-template-columns: 28px 1fr 64px; align-items: center; gap: 8px; margin: 6px 0; }
  .phase span { font-size: 13px; color: var(--secondary-text-color); }
  .phase b { text-align: right; font-size: 14px; }
  .phase-bar { display: flex; height: 12px; border-radius: 6px; overflow: hidden;
    background: var(--divider-color, rgba(0,0,0,0.12)); }
  .phase-bar i { display: block; height: 100%; background: var(--pp-soc); }
  .phase-bar i.ev { background: var(--pp-purple); }
  .phase-bar.hot i { background: #f85149; }
  .dot.fuse-house { background: var(--pp-soc); }
  .card:not(.xp-open) .xp { display: none !important; }
  .xp-btn { appearance: none; position: relative; flex: none; display: inline-flex; align-items: center; justify-content: center;
    width: 18px; height: 18px; min-width: 0; min-height: 0; padding: 0; margin: 0; border-radius: 50%; cursor: pointer;
    border: 1.5px solid currentColor; background: transparent; color: var(--evsc-fg-low);
    font: italic 700 11px/1 Georgia, "Times New Roman", serif; text-transform: none; letter-spacing: 0;
    transition: background 0.15s, color 0.15s, border-color 0.15s; }
  .xp-btn::after { content: ""; position: absolute; inset: -12px; }
  .xp-btn:hover { color: var(--evsc-fg-mid); }
  .card.xp-open .xp-btn { background: var(--evsc-sys-blue); border-color: var(--evsc-sys-blue); color: #fff; }
  .xp-btn.xp-corner { position: absolute; top: 14px; right: 14px; }
  .hchart { display: flex; height: 170px; margin: 8px 0 4px; }
  .hcol { flex: 1; display: flex; flex-direction: column; align-items: stretch; height: 100%; min-width: 0; padding: 0 3px; }
  .hcol > span { font-size: 11px; color: var(--secondary-text-color); margin-top: 6px; text-align: center; white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis; }
  .hbody { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  .hcol .hnow { display: block; font-size: 10px; font-style: italic; color: var(--evsc-fg-low); }
  .hcol.today .hb { opacity: 0.75; }
  .hpos, .hneg { display: flex; justify-content: center; gap: 4px; box-sizing: border-box; min-height: 0; }
  .hpos { align-items: flex-end; padding-top: 16px; flex: none; }
  .hneg { align-items: flex-start; padding: 0 3px 16px; margin: 0 -3px; flex: none; border-top: 1px dashed var(--evsc-fg-low); }
  .hchart.many .hneg { padding: 0 1px 16px; margin: 0 -1px; }
  .hchart:not(.split) .hpos { flex: 1; height: auto !important; border-bottom: 1px solid color-mix(in srgb, var(--evsc-fg) 12%, transparent); }
  .hb { position: relative; display: block; width: 42%; max-width: 40px; border-radius: 6px 6px 2px 2px; }
  .hneg .hb { border-radius: 2px 2px 6px 6px; }
  .hb em { position: absolute; left: 50%; transform: translateX(-50%); bottom: 100%; margin-bottom: 3px; font-style: normal;
    font-size: 11px; font-weight: 600; white-space: nowrap; color: var(--evsc-fg-mid); font-variant-numeric: tabular-nums; }
  .hneg .hb em { bottom: auto; top: 100%; margin: 3px 0 0; }
  .hb.out em { color: var(--evsc-fg); }
  .hchart.many .hb em { font-size: 9px; }
  .hchart.many .hpos, .hchart.many .hneg { gap: 2px; }
  .hchart.many .hcol { padding: 0 1px; }
  .hchart.many .hcol > span { font-size: 9px; line-height: 1.2; overflow: visible; }
  .hb.plan, .dot.hplan { background: var(--pp-purple); }
  .hb.out, .dot.hout { background: var(--pp-green); }
  .hb.neg { background-image: repeating-linear-gradient(135deg, rgba(0,0,0,0.28) 0 3px, transparent 3px 6px); opacity: 0.8; }
  .dot.hneg-dot { background: repeating-linear-gradient(135deg, var(--evsc-fg-mid) 0 2px, transparent 2px 4px); }
  .hb.none { height: 0; }
  .hb.cyc, .dot.cyc { background: var(--evsc-aurora-violet); }
  .hb.slf, .dot.slf { background: transparent; border: 1.5px dashed #f5a623; box-sizing: border-box; width: 34%; }
  .hb.sla, .dot.sla { background: #f5a623; width: 34%; }
  .dot.slf, .dot.sla { width: 10px; }
  .month-total { display: flex; align-items: baseline; gap: 8px; margin: 4px 0 8px; }
  .month-total b { font-size: 2rem; font-weight: 700; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }
  .month-readout { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; min-height: 1.4em; margin: 2px 0 6px; font-size: 0.86rem; }
  .month-readout .mr-sum { font-weight: 600; color: var(--pp-green); font-variant-numeric: tabular-nums; }
  .month-readout .mr-sum.neg { color: var(--evsc-sys-red, #ff453a); }
  .month-readout .mr-parts { flex-basis: 100%; font-size: 0.78rem; }
  .month-cal { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; margin: 4px 0 6px; }
  .mc-head { text-align: center; font-size: 0.68rem; color: var(--evsc-fg-mid); text-transform: capitalize; padding-bottom: 2px; }
  .mc-cell { appearance: none; position: relative; display: flex; flex-direction: column; justify-content: space-between; min-height: 48px;
    padding: 5px 6px; border: 1px solid color-mix(in srgb, var(--evsc-fg) 10%, transparent); border-radius: 10px;
    background: color-mix(in srgb, var(--evsc-fg) 4%, transparent); color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .mc-cell.pos { background: color-mix(in srgb, var(--pp-green) calc(var(--mc-a) * 100%), transparent); border-color: color-mix(in srgb, var(--pp-green) 45%, transparent); }
  .mc-cell.neg { background: color-mix(in srgb, var(--evsc-sys-red, #ff453a) calc(var(--mc-a) * 100%), transparent); border-color: color-mix(in srgb, var(--evsc-sys-red, #ff453a) 45%, transparent); }
  .mc-cell.sel { outline: 2px solid var(--evsc-fg); outline-offset: 1px; }
  .mc-pad { visibility: hidden; }
  .mc-future { cursor: default; opacity: 0.45; background: none; border-style: dashed; }
  .mc-day { font-size: 0.68rem; color: var(--evsc-fg-mid); line-height: 1; }
  .mc-cell.pos .mc-day, .mc-cell.neg .mc-day { color: inherit; opacity: 0.8; }
  .mc-val { align-self: flex-end; font-size: 0.95rem; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.1; white-space: nowrap; }
  @media (max-width: 600px) {
    .month-cal { gap: 3px; }
    .mc-cell { min-height: 42px; padding: 4px; border-radius: 8px; }
    .mc-val { font-size: 0.8rem; align-self: center; }
  }
  .month-legend { display: flex; align-items: center; gap: 4px 14px; flex-wrap: wrap; margin: 2px 0 10px; }
  .month-legend span { display: inline-flex; align-items: center; gap: 6px; }
  .mb-key { display: inline-block; width: 10px; height: 10px; border-radius: 2px; background: var(--pp-green); }
  .mb-key.neg { background: var(--evsc-sys-red, #ff453a); }
  .tile.month-solar b { color: #f5a623; }
  .tile small { display: block; margin-top: 2px; font-size: 0.72rem; }
  .month-view { margin: 2px 0 8px; gap: 4px; }
  .month-view button { padding: 5px 14px; font-size: 12px; }
  .month-nav { display: flex; align-items: center; justify-content: center; gap: 14px; margin: 0 0 8px; }
  .month-nav b { min-width: 9em; text-align: center; font-weight: 600; }
  .month-step { appearance: none; display: inline-flex; padding: 4px; border: 0; border-radius: 50%; background: none; color: var(--evsc-fg); cursor: pointer; }
  .month-step:disabled { opacity: 0.25; cursor: default; }
  .month-step ha-icon { --mdc-icon-size: 20px; }
  .month-cal.year { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .mc-cell.mc-month { min-height: 54px; }
  .mc-today { position: absolute; top: 5px; right: 6px; width: 6px; height: 6px; border-radius: 50%; background: var(--evsc-aurora-violet, #a78bfa); box-shadow: 0 0 6px var(--evsc-aurora-violet, #a78bfa); }
  .mb-key.today { background: var(--evsc-aurora-violet, #a78bfa); border-radius: 50%; width: 8px; height: 8px; }
  .month-simple { display: flex; align-items: center; gap: 10px; }
  .month-simple ha-icon { color: var(--pp-green); }
  .np-temp { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
  .np-temp polyline { fill: none; stroke: #64d2ff; stroke-width: 1.5; stroke-dasharray: 4 3; opacity: 0.85; }
  .np-temp-label { position: absolute; transform: translate(-50%, -130%); font-size: 10px; font-weight: 600;
    color: #64d2ff; pointer-events: none; font-variant-numeric: tabular-nums; }
  .dot.temp { background: none; border-top: 2px dashed #64d2ff; border-radius: 0; height: 0; width: 12px; }
  .cyc-area { position: relative; width: 100%; height: 100%; display: flex; justify-content: center; align-items: flex-end; }
  .cyc-limit { position: absolute; left: -3px; right: -3px; height: 0; border-top: 2px dashed var(--evsc-sys-red, #ff453a);
    opacity: 0.6; pointer-events: none; }
  .dot.cyc-line { background: none; border-top: 2px dashed var(--evsc-sys-red, #ff453a); border-radius: 0; height: 0; width: 12px; }
  .card .stats.hstats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .hstats b { display: flex; flex-direction: column; align-items: center; text-align: center; }
  .hstats b small { font-size: 0.72rem; font-weight: 600; color: var(--evsc-fg-mid); margin-bottom: 2px; }
  .hstats b.loss, .hstats b.loss small { color: var(--evsc-sys-red); }
  @media (max-width: 520px) {
    .card .stats.hstats { gap: 6px; }
    .card .stats.hstats > div { padding-left: 6px; padding-right: 6px; }
    .card .stats.hstats span { letter-spacing: 0.04em; font-size: 0.6rem; }
    .card .stats.hstats b { font-size: 0.95rem; white-space: nowrap; }
  }
  .content { max-width: 1180px; margin: 0 auto; padding: clamp(14px, 2.6vw, 36px);
    display: grid; gap: clamp(14px, 1.6vw, 22px); }
  .content > * { min-width: 0; }
  .card, .hero { position: relative; background: var(--evsc-surface); border: 1px solid var(--evsc-stroke);
    border-radius: var(--evsc-radius-lg); box-shadow: var(--evsc-shadow-soft); padding: 22px;
    backdrop-filter: var(--evsc-blur); -webkit-backdrop-filter: var(--evsc-blur); transform: translateZ(0);
    touch-action: pan-y; }
  h2 { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin: 0 0 14px;
    font-size: 13px; font-weight: 600; color: var(--evsc-fg-low); text-transform: uppercase; letter-spacing: 0.08em; }
  h2 > ha-icon { --mdc-icon-size: 18px; }
  h2 .shadow { text-transform: none; letter-spacing: 0; }
  h3.sub { margin: 16px 0 8px; font-size: 12px; font-weight: 600; color: var(--evsc-fg-low);
    text-transform: uppercase; letter-spacing: 0.08em; }
  .muted { color: var(--secondary-text-color); margin: 0; }
  .small { font-size: 12px; margin-top: 8px; }

  .scene { display: block; width: 100%; height: auto; max-height: 460px; overflow: visible; }
  /* The 3D house and the charger card (v0.72.0). */
  .iso-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; flex-wrap: wrap; }
  .iso-head h2 { margin: 0; }
  .iso-price { font-size: 12px; color: var(--evsc-fg-mid); display: flex; flex-direction: column; align-items: flex-end; gap: 1px; }
  .iso-price b { color: var(--evsc-fg); }
  /* Solar under the house picture (v0.81.0). */
  .sol-strip { display: grid; align-items: start; gap: 12px 16px; margin-top: 12px; padding-top: 12px;
    border-top: 1px solid var(--evsc-stroke); }
  .fuse-row { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--evsc-stroke); }
  .fuse-head { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; font-size: 13px;
    color: var(--evsc-fg-mid); margin-bottom: 4px; }
  .fuse-head b { color: var(--evsc-fg); }
  .fuse-over { color: #f85149; font-weight: 600; }
  .fuse-row p { margin: 4px 0 0; }
  .sol-label ha-icon { --mdc-icon-size: 16px; margin-right: 4px; vertical-align: -3px; }
  .sol-tile { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .sol-label { font-size: 12px; color: var(--evsc-fg-mid); }
  .sol-value b { font-size: 20px; font-weight: 650; color: var(--evsc-fg); font-variant-numeric: tabular-nums; }
  .sol-value small { font-size: 12px; color: var(--evsc-fg-mid); }
  .sol-sub { font-size: 12px; color: var(--evsc-fg-mid); }
  .sol-bar { position: relative; display: block; height: 5px; border-radius: 3px; background: var(--evsc-stroke); margin-top: 5px; }
  .sol-bar i { display: block; height: 100%; border-radius: 3px; background: #f5a623; }
  .sol-mark { position: absolute; top: -3px; width: 2px; height: 11px; margin-left: -1px; border-radius: 1px;
    background: var(--evsc-fg); opacity: .75; }
  .sol-pct { color: var(--evsc-fg); font-weight: 650; font-variant-numeric: tabular-nums; }
  .iso-price b.p-cheap, .price-now b.p-cheap { color: var(--pp-green); }
  .iso-price b.p-dear, .price-now b.p-dear { color: var(--evsc-sys-red); }
  .scene.iso { max-height: 520px; margin: 4px auto 0; }
  .iso-chip rect { fill: var(--evsc-solid); fill-opacity: 0.9; stroke: var(--evsc-stroke-strong); stroke-width: 1; }
  .iso-chip rect.iso-pill { fill-opacity: 0.14; stroke-opacity: 0.4; }
  .iso-chip.ev > rect:first-child { stroke-opacity: 0.6; }
  .iso-chip text { text-anchor: middle; }
  .iso-chip text.left { text-anchor: start; }
  .iso-v { font-size: 13px; font-weight: 700; fill: var(--evsc-fg); }
  .iso-s { font-size: 9.5px; font-weight: 600; fill: var(--evsc-fg-mid); }
  .iso-p { font-size: 10px; font-weight: 700; text-anchor: start !important; }
  /* Neon glass (v0.82.0): the picture always dark, its own glass labels
     and flows. Since v0.93.1 only the picture sits on the dark stage; the
     card around it (heading, solar and fuse rows) is like every other card. */
  .neon-card .scene.iso {
    --evsc-solid: #0c122c; --evsc-stroke: rgba(140, 170, 255, 0.14); --evsc-stroke-strong: rgba(140, 170, 255, 0.22);
    --evsc-fg: #eef1ff; --evsc-fg-mid: rgba(200, 210, 255, 0.68); --evsc-fg-low: rgba(200, 210, 255, 0.45);
    --primary-text-color: var(--evsc-fg); --secondary-text-color: var(--evsc-fg-mid);
    color: var(--evsc-fg);
    border-radius: 18px;
    background: radial-gradient(120% 80% at 50% 10%, #16204a 0%, #0a0f24 55%, #05070f 100%);
    border: 1px solid rgba(120, 160, 255, 0.16); }
  .neon-card .iso-chip rect { fill: rgba(12, 18, 44, 0.78); fill-opacity: 1; stroke: rgba(140, 170, 255, 0.24); }
  .neon-card .iso-chip rect.iso-pill { fill-opacity: 0.16; }
  .iso-accent { display: none; }
  .neon-card .iso-accent { display: inline; filter: drop-shadow(0 0 3px currentColor); }
  .nx-idle { fill: none; stroke: rgba(140, 160, 220, 0.3); stroke-width: 1.1; stroke-dasharray: 2 5; }
  .nx-glow { fill: none; stroke-linecap: round; stroke-linejoin: round; opacity: 0.16; filter: blur(2.4px); }
  .nx-core { fill: none; stroke-linecap: round; stroke-linejoin: round; opacity: 0.75; }
  .nx-run { fill: none; stroke-linecap: round; stroke-dasharray: 2 20; opacity: 0.9; animation: nx-run linear infinite; }
  .nx-run.back { animation-name: nx-run-back; }
  .nx-dot { filter: drop-shadow(0 0 3px currentColor); }
  @keyframes nx-run { to { stroke-dashoffset: -22; } }
  @keyframes nx-run-back { to { stroke-dashoffset: 22; } }
  .charger-card .cc-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .charger-card .cc-head > div:first-child { margin-right: auto; }
  .cc-badge { font-size: 11px; font-weight: 700; padding: 4px 9px; border-radius: 999px; white-space: nowrap;
    color: var(--cb); background: color-mix(in srgb, var(--cb) 14%, transparent); border: 1px solid color-mix(in srgb, var(--cb) 45%, transparent); }
  .cc-badge.plain { --cb: var(--evsc-fg-mid); background: transparent; border-color: var(--evsc-stroke-strong); }
  .cc-name { font-size: 12px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; }
  .cc-power { font-size: 22px; font-weight: 700; margin-top: 2px; }
  .cc-status { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 700; padding: 4px 10px;
    border-radius: 999px; border: 1px solid; background: color-mix(in srgb, currentColor 13%, transparent); white-space: nowrap; }
  .cc-status i { width: 7px; height: 7px; border-radius: 50%; background: currentColor; box-shadow: 0 0 8px currentColor; }
  .cc-status.plain { color: var(--evsc-fg-mid); border-color: var(--evsc-stroke-strong); }
  .cc-status.plain i { box-shadow: none; }
  .cc-car { display: flex; justify-content: space-between; gap: 8px; font-size: 12px; margin: 12px 0 4px; }
  .cc-bar { position: relative; height: 6px; border-radius: 3px; background: var(--evsc-stroke-strong); }
  .cc-bar div { height: 100%; border-radius: 3px; }
  .cc-bar i { position: absolute; top: -2px; width: 2px; height: 10px; background: var(--evsc-fg); opacity: 0.7; }
  .cc-tiles { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; }
  .cc-tile { padding: 8px 10px; border-radius: 14px; border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong); }
  .cc-tile span { display: block; font-size: 11px; font-weight: 600; color: var(--evsc-fg-mid); }
  .cc-tile b { font-size: 16px; }
  .cc-tile small { font-size: 11px; font-weight: 600; color: var(--evsc-fg-mid); margin-left: 4px; }
  .cc-force { margin-top: 12px; padding: 12px; border-radius: 16px;
    border: 1.5px solid color-mix(in srgb, var(--cc) 55%, transparent);
    background: linear-gradient(135deg, color-mix(in srgb, var(--cc) 16%, transparent), color-mix(in srgb, var(--cc) 5%, transparent)); }
  .cc-force-head { display: flex; align-items: center; gap: 10px; }
  .cc-force-head ha-icon { color: var(--cc); --mdc-icon-size: 20px; width: 30px; height: 30px; display: grid; place-items: center;
    border-radius: 50%; background: color-mix(in srgb, var(--cc) 18%, transparent); flex: none; }
  .cc-force-head div { flex: 1; min-width: 0; }
  .cc-force-head b { display: block; font-size: 15px; }
  .cc-force-head small { display: block; font-size: 11px; font-weight: 600; color: var(--evsc-fg-mid); }
  .cc-steps { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 10px; }
  .cc-steps > div { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 6px 4px;
    border-radius: 12px; border: 1px solid var(--evsc-stroke-strong); background: var(--evsc-surface); }
  .cc-steps span { font-size: 10px; font-weight: 600; color: var(--evsc-fg-mid); }
  .cc-force p { margin: 8px 0 0; }
  .sc-track { fill: none; stroke-width: 2.6; stroke-linecap: round; opacity: 0.35; }
  .sc-track.idle { stroke-width: 1.6; stroke-dasharray: 2 5; opacity: 0.6; }
  .sc-dot { filter: drop-shadow(0 0 3px currentColor); }
  .sc-eco { fill: #2fbf71; font-weight: 600; }
  .sc-chips { display: flex; flex-wrap: wrap; gap: 6px; justify-content: center; margin-top: 6px; }
  .sc-chip { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 14px;
    border: 1px solid var(--divider-color, rgba(127,127,127,0.3)); background: none; color: inherit;
    font: inherit; font-size: 12px; cursor: pointer; }
  .sc-chip ha-icon { --mdc-icon-size: 16px; }
  .situation { text-align: center; margin: 12px 0 0; }
  @media (max-width: 520px) {
    .content { padding: 12px; }
  }

  .price-head { display: flex; justify-content: space-between; align-items: baseline; }
  /* v0.99.0: the day always in the same spot (left, as today's), "Now"
     after the arrows only when another day shows. */
  .day-nav { display: flex; align-items: center; justify-content: flex-start; gap: 6px; margin: 2px 0 8px; }
  .day-now { height: 30px; padding: 0 12px; border-radius: 15px; border: 1px solid var(--primary-color, var(--evsc-sys-blue));
    background: none; color: var(--primary-color, var(--evsc-sys-blue)); font: inherit; font-size: 13px; font-weight: 600; cursor: pointer; }
  .day-step { width: 34px; height: 30px; border-radius: 15px; border: 1px solid var(--divider-color, rgba(127,127,127,.3));
    background: none; color: var(--primary-text-color); font-size: 20px; line-height: 1; cursor: pointer; }
  .day-step:disabled { opacity: .3; cursor: default; }
  .day-label { min-width: 120px; text-align: center; font-weight: 600; font-size: 14px; background: none; border: none;
    color: var(--primary-text-color); padding: 4px 8px; font-family: inherit; }
  button.day-label { cursor: pointer; color: var(--primary-color); }
  .price-now b { font-size: 22px; }
  .np-chart { position: relative; display: flex; align-items: flex-end; gap: 3px;
    height: 120px; padding: 8px 40px 18px 6px; margin: 2px 0 6px; border-radius: 14px;
    background: radial-gradient(60% 100% at 50% 100%,
      color-mix(in srgb, var(--pp-purple) 18%, transparent), transparent 75%); }
  .np-chart.detailed { height: 170px; }
  /* The quarter view (v0.65.0): a stepped line over 96 thin columns, the
     plan as a strip under it. */
  .np-chart.quarters { gap: 0; }
  .np-qline { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  .np-qline .line { fill: none; stroke: color-mix(in srgb, var(--primary-text-color) 45%, transparent);
    stroke-width: 1.5; stroke-linejoin: round; }
  .np-qline .fill { fill: color-mix(in srgb, var(--primary-text-color) 12%, transparent); stroke: none; }
  /* v0.66.0: only the cheapest quarters purple (as the cheap hours), or the
     plan's action per quarter, like the hour bars. */
  .np-qline .q-cheap { fill: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .np-qline .q-charge { fill: var(--pp-purple); }
  .np-qline .q-solar { fill: var(--pp-solar); }
  .np-qline .q-discharge { fill: var(--pp-green); }
  .np-qline .q-sell { fill: var(--pp-sell); }
  .np-qline .past { fill: var(--card-background-color); opacity: 0.55; }
  .np-qline .now { stroke: var(--primary-text-color); stroke-width: 1.5; stroke-dasharray: 3 3; }
  .np-qstrip { display: block; flex: none; height: 6px; margin-top: 3px;
    background: color-mix(in srgb, var(--primary-text-color) 12%, transparent); }
  .np-qstrip.a-charge { background: var(--pp-purple); }
  .np-qstrip.a-solar { background: var(--pp-solar); }
  .np-qstrip.a-discharge { background: var(--pp-green); }
  .np-qstrip.a-sell { background: var(--pp-sell); }
  .np-qstrip.past { opacity: 0.45; }
  .np-chart.quarters .np-col.sel::after { content: ""; position: absolute; top: 0; bottom: 0; left: 50%;
    border-left: 2px solid var(--pp-purple); pointer-events: none; }
  .dot.qstrip { height: 4px; width: 14px; vertical-align: 1px; background: linear-gradient(90deg, var(--pp-purple) 0 33%, var(--pp-solar) 33% 66%, var(--pp-green) 66%); }
  .price-tools { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 10px; }
  .segmented.res { gap: 4px; }
  /* v0.94.1: 60 / 15 min and Buy / Spot side by side. */
  /* v0.97.1: the two-day price card's Buy / Spot in the heading row. */
  .head-right { display: flex; align-items: center; gap: 10px; }
  .tool-group { display: flex; flex-wrap: wrap; gap: 6px; margin-left: auto; }
  .wipe-btn.primary { background: var(--evsc-sys-blue); color: #fff; border-color: var(--evsc-sys-blue); }
  .setting-name.block { display: block; margin: 10px 0 6px; }
  .setting-desc { display: block; margin-top: 2px; font-size: 12px; font-weight: 400; line-height: 1.35;
    color: var(--secondary-text-color, #6b7486); }
  .prof-edit { margin-top: 12px; display: grid; gap: 8px; }
  .prof-edit h3, .card h3 { margin: 8px 0 4px; font-size: 15px; }
  .wipe-actions.start { justify-content: flex-start; gap: 16px; }
  .learn-list { display: grid; gap: 6px; margin: 8px 0; }
  .learn-row { display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 8px 10px; border-radius: 12px; background: var(--evsc-fill, rgba(127,127,127,0.08)); }
  .learn-row > div { display: grid; gap: 2px; min-width: 0; }
  .learn-row small { color: var(--secondary-text-color); font-size: 12px; }
  .learn-row .gain { color: var(--evsc-sys-green, #2e7d32); white-space: nowrap; }
  .learn-row .loss { color: var(--evsc-sys-red); white-space: nowrap; }
  .segmented.res button { padding: 4px 10px; font-size: 12px; }
  .segmented.res.off { opacity: 0.45; }
  .np-grid { position: absolute; top: 8px; bottom: 18px; left: 6px; right: 40px; pointer-events: none; }
  .np-gridline { position: absolute; left: 0; right: 0;
    border-top: 1px dashed color-mix(in srgb, var(--primary-text-color) 18%, transparent); }
  .np-axis { position: absolute; left: calc(100% + 5px); top: -7px; font-size: 9px; font-weight: 600;
    color: var(--secondary-text-color); font-variant-numeric: tabular-nums; white-space: nowrap; }
  /* v0.88.0: the top line when a price raised the scale over the ceiling,
     and the zero line on a day with negative prices. */
  .np-gridline.raised { border-top: 1.5px solid var(--evsc-sys-orange, #ff9500); }
  .np-gridline.raised .np-axis { color: var(--evsc-sys-orange, #ff9500); font-weight: 700; pointer-events: auto; }
  /* v0.90.0: the user's green line, over the bars. */
  .np-gridline.green { border-top: 2.5px solid var(--evsc-sys-green, #34c759); z-index: 2;
    box-shadow: 0 0 6px color-mix(in srgb, var(--evsc-sys-green, #34c759) 60%, transparent); }
  .np-gridline.green .np-axis { color: var(--evsc-sys-green, #34c759); font-weight: 800; font-size: 10px; }
  .np-gridline.zero { border-top: 1px solid color-mix(in srgb, var(--primary-text-color) 40%, transparent); }
  .np-soc { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  .np-soc polyline { fill: none; stroke: var(--pp-soc); stroke-width: 2; stroke-linejoin: round; }
  .np-readout { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; min-height: 20px;
    margin: 8px 0 4px 6px; font-size: 12px; color: var(--secondary-text-color);
    font-variant-numeric: tabular-nums; }
  .np-readout strong { font-size: 15px; color: var(--primary-text-color); }
  .np-col { flex: 1 1 0; min-width: 0; height: 100%; display: flex; flex-direction: column;
    justify-content: flex-end; position: relative; cursor: pointer;
    -webkit-tap-highlight-color: transparent; }
  .np-bar { width: 100%; border-radius: 4px 4px 2px 2px;
    background: color-mix(in srgb, var(--primary-text-color) 16%, transparent);
    transition: height 280ms ease; }
  .np-bar.cheap { background: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .np-bar.a-charge { background: linear-gradient(180deg, var(--pp-purple), var(--pp-indigo));
    box-shadow: 0 0 10px color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .np-bar.a-solar { background: linear-gradient(180deg, var(--pp-solar), color-mix(in srgb, var(--pp-solar) 60%, #c77d00)); }
  .np-bar.a-discharge { background: linear-gradient(180deg, var(--pp-green), color-mix(in srgb, var(--pp-green) 65%, #0b6b2a)); }
  .np-bar.a-sell { background: linear-gradient(180deg, var(--pp-sell), color-mix(in srgb, var(--pp-sell) 60%, #0a5d66)); }
  /* An hour whose price is not published yet (v0.32.0): a faint hatched
     placeholder over the whole height, so it never looks like cheap power. */
  .np-bar.unknown, .np-bar.unknown[class*="a-"], .np-bar.unknown[class*="plan-"] {
    background: repeating-linear-gradient(135deg,
      color-mix(in srgb, var(--primary-text-color) 14%, transparent) 0 3px, transparent 3px 7px);
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 18%, transparent);
    opacity: 0.7; }
  .dot.unknown { background: repeating-linear-gradient(135deg,
      color-mix(in srgb, var(--primary-text-color) 40%, transparent) 0 2px, transparent 2px 4px);
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 30%, transparent); }
  /* The ready time in the charge plan (v0.32.0): a green line on the edge
     of the hour it falls in, with its label. */
  .np-ready { position: absolute; top: -4px; bottom: 0; width: 0; z-index: 2; pointer-events: none;
    border-left: 2px solid var(--pp-green); }
  .np-ready span { position: absolute; top: -2px; left: 4px; white-space: nowrap; font-size: 9px;
    font-weight: 700; color: var(--pp-green); background: color-mix(in srgb, var(--card-background-color, #000) 70%, transparent);
    padding: 0 3px; border-radius: 3px; }
  .np-ready.flip span { left: auto; right: 4px; }
  .dot.ready { width: 2px; height: 10px; border-radius: 1px; vertical-align: -2px; background: var(--pp-green); }
  /* Charge plan (v0.31.0): the cheapest hours only outlined, so planned
     charging (filled) stands out. */
  .np-bar.plan-cheap { background: color-mix(in srgb, var(--primary-text-color) 10%, transparent);
    box-shadow: inset 0 0 0 1.5px color-mix(in srgb, var(--pp-purple) 70%, transparent); }
  .np-bar.plan-blocked { background: color-mix(in srgb, var(--primary-text-color) 10%, transparent);
    box-shadow: inset 0 0 0 1.5px var(--pp-solar); }
  .dot.plan-blocked { background: transparent; box-shadow: inset 0 0 0 1.5px var(--pp-solar); }
  /* v0.122.0: the same for hours only the price limit stops, in red. */
  .np-bar.plan-price { background: color-mix(in srgb, var(--primary-text-color) 10%, transparent);
    box-shadow: inset 0 0 0 1.5px var(--pp-miss); }
  .dot.plan-price { background: transparent; box-shadow: inset 0 0 0 1.5px var(--pp-miss); }
  .np-bar.reserve { background-image: repeating-linear-gradient(135deg,
    color-mix(in srgb, var(--pp-solar) 35%, transparent) 0 3px, transparent 3px 6px); }
  .dot.plan-cheap { background: color-mix(in srgb, var(--primary-text-color) 10%, transparent);
    box-shadow: inset 0 0 0 1.5px color-mix(in srgb, var(--pp-purple) 70%, transparent); }
  /* v0.91.0: covers the house (green, bottom) and sells (turquoise). */
  .np-bar.both { background: linear-gradient(0deg, var(--pp-green) 0 var(--both, 50%), var(--pp-sell) var(--both, 50%) 100%); }
  .dot.a-both { background: linear-gradient(0deg, var(--pp-green) 0 50%, var(--pp-sell) 50% 100%); }
  .np-bar.past { opacity: 0.4; }
  .np-bar.now { outline: 2px solid var(--primary-text-color); outline-offset: 1px; }
  .np-col.sel .np-bar { outline: 2px solid var(--pp-purple); outline-offset: 1px; }
  .np-col.sel .np-bar.now { outline-color: var(--primary-text-color); }
  .np-outcome { display: block; height: 4px; margin-top: 3px; border-radius: 2px; }
  /* v0.50.0: followed above the bars, controlled below. */
  .np-barbox { flex: 1 1 auto; min-height: 0; display: flex; align-items: flex-end; }
  .np-top { flex: none; height: 10px; display: flex; flex-direction: column; justify-content: flex-start; }
  .np-top .np-outcome, .np-top .np-outcome.miss { margin-top: 0; }
  .np-lanes { flex: none; display: flex; flex-direction: column; }
  .np-lanes i { display: block; height: 3px; margin-top: 2px; border-radius: 2px; }
  .np-lanes i.none { background: none; }
  .dot.lane { height: 3px; width: 14px; vertical-align: 2px; }
  .dev-mark i { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 5px; vertical-align: 0; }
  .dev-mark.off { color: var(--evsc-fg-low); }
  .dev-mark.off i { background: var(--evsc-fg-low); opacity: 0.5; }
  .cdot { display: inline-block; flex: none; width: 10px; height: 10px; border-radius: 50%;
    box-shadow: 0 0 0 2px color-mix(in srgb, var(--card-background-color, #000) 60%, transparent); }
  .np-outcome.a-charge { background: var(--pp-purple); }
  .np-outcome.a-solar { background: var(--pp-solar); }
  .np-outcome.a-discharge { background: var(--pp-green); }
  .np-outcome.a-sell { background: var(--pp-sell); }
  .np-outcome.a-idle { background: color-mix(in srgb, var(--primary-text-color) 30%, transparent); }
  .np-outcome.miss { height: 6px; margin-top: 2px; box-shadow: 0 0 0 1.5px var(--pp-miss); }
  .np-outcome.split { display: flex; gap: 1px; overflow: hidden; }
  .np-outcome.split b { flex: 1; height: 100%; }
  .np-outcome.split b.a-charge { background: var(--pp-purple); }
  .np-outcome.split b.a-solar { background: var(--pp-solar); }
  .np-outcome.split b.a-discharge { background: var(--pp-green); }
  .np-outcome.split b.a-sell { background: var(--pp-sell); }
  .np-outcome.split b.a-idle { background: color-mix(in srgb, var(--primary-text-color) 30%, transparent); }
  .np-tick { position: absolute; bottom: -16px; left: 0; font-size: 9px; font-weight: 600;
    color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .np-legend { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 10px;
    color: var(--secondary-text-color); padding-left: 6px; }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 5px;
    vertical-align: -1px; background: color-mix(in srgb, var(--primary-text-color) 16%, transparent); }
  .dot.cheap { background: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .dot.a-charge { background: var(--pp-purple); }
  .dot.a-solar { background: var(--pp-solar); }
  .dot.a-discharge { background: var(--pp-green); }
  .dot.a-sell { background: var(--pp-sell); }
  .dot.soc { height: 2px; vertical-align: 2px; background: var(--pp-soc); }
  .dot.miss { height: 6px; width: 14px; vertical-align: 0; background: var(--pp-purple);
    box-shadow: 0 0 0 1.5px var(--pp-miss); }
  .followed { color: var(--pp-green); font-weight: 600; }
  .missed { color: var(--pp-miss); font-weight: 600; }
  .dot.strip { height: 4px; width: 14px; vertical-align: 1px; background: linear-gradient(90deg, var(--pp-purple) 0 33%, var(--pp-solar) 33% 66%, var(--pp-green) 66%); }
  .plan-now { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; margin: 4px 0 0;
    font-size: 14px; }
  .plan-label { color: var(--secondary-text-color); font-size: 12px; }
  .act.a-charge { color: var(--pp-purple); }
  .act.a-solar { color: var(--pp-solar); }
  .act.a-discharge { color: var(--pp-green); }
  .act.a-sell { color: var(--pp-sell); }
  .link-btn { background: none; border: 0; padding: 4px 0; color: var(--evsc-sys-blue); font: inherit; font-size: 13px; cursor: pointer; text-decoration: underline; }
  .shadow { margin-left: auto; font-size: 11px; padding: 1px 8px; border-radius: 10px;
    border: 1px solid color-mix(in srgb, var(--pp-purple) 50%, transparent); color: var(--pp-purple); }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(100px, 1fr)); gap: 8px;
    margin-top: 12px; text-align: center; }
  .stats div { display: flex; flex-direction: column; align-items: center; }
  .stats span, .tile span { font-size: 12px; color: var(--secondary-text-color); }
  .card > .segmented ~ .setting { margin-top: 12px; }
  .setting { display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 6px 0; border-bottom: 1px solid var(--divider-color, rgba(0,0,0,0.08)); }
  .setting:last-of-type { border-bottom: none; }
  .setting-name { font-size: 14px; }
  .stepper { display: flex; align-items: center; gap: 10px; }
  .stepper b { min-width: 72px; text-align: center; font-variant-numeric: tabular-nums; }
  .stepper small { font-weight: normal; color: var(--secondary-text-color); }
  .stepper button { width: 32px; height: 32px; border-radius: 50%; cursor: pointer; font-size: 18px; line-height: 1;
    border: 1px solid var(--divider-color, rgba(0,0,0,0.15)); background: none; color: var(--primary-text-color); }
  .link { margin-top: 8px; background: none; border: none; padding: 4px 0; cursor: pointer;
    color: var(--primary-color); font-size: 14px; }

  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; }
  .tile { display: flex; flex-direction: column; padding: 10px; border-radius: 8px;
    background: var(--secondary-background-color); }
  .tile b { font-size: 16px; }
  .tile small { font-size: 11px; color: var(--secondary-text-color); margin-top: 3px; }
  .cost-tiles { margin: 4px 0 12px; }
  h2 ha-icon { --mdc-icon-size: 20px; vertical-align: -3px; margin-right: 4px; }
  .device-row { display: flex; align-items: center; gap: 10px; width: 100%; padding: 10px 4px;
    background: none; border: none; border-bottom: 1px solid var(--divider-color, rgba(0,0,0,0.08));
    color: var(--primary-text-color); font-size: 14px; text-align: left; cursor: pointer; }
  .device-row:last-child { border-bottom: none; }
  .auto-row { display: flex; align-items: center; gap: 8px;
    border-bottom: 1px solid var(--divider-color, rgba(127,127,127,0.2)); }
  .auto-row:last-of-type { border-bottom: none; }
  .auto-row .device-row { border-bottom: none; flex: 1; min-width: 0; }
  .auto-row .toggle { flex: none; }
  .auto-row.off .device-row { opacity: 0.6; }
  .device-name { flex: 1; min-width: 0; }
  .device-name small { display: block; font-size: 11px; color: var(--secondary-text-color); }
  .device-state { font-size: 12px; color: var(--secondary-text-color); }
  .device-name small.state-line { display: none; }
  /* A phone (v0.74.0): in the automation card the mode badge on its own
     line under the name, the state on its own line, nothing beside them. */
  @media (max-width: 600px) {
    .auto-row .device-name .shadow { display: table; margin: 4px 0 2px; }
    .auto-row .device-name small.state-line { display: block; }
    .auto-row .device-row > .device-state { display: none; }
  }
  .device-select { width: 100%; padding: 8px; border-radius: 8px; font-size: 14px;
    background: var(--card-background-color, #fff); color: var(--primary-text-color);
    border: 1px solid var(--divider-color, rgba(0,0,0,0.15)); }
  .tabs { flex-wrap: wrap; }
  .setting-block { padding: 6px 0 10px; border-bottom: 1px solid var(--divider-color, rgba(0,0,0,0.08)); }
  .setting-block .setting-name { display: block; margin-bottom: 6px; }
  select.time { padding: 4px 6px; border-radius: 6px; font-size: 14px;
    background: var(--card-background-color, #fff); color: var(--primary-text-color);
    border: 1px solid var(--divider-color, rgba(0,0,0,0.15)); }
  .toggle { position: relative; width: 40px; height: 22px; border-radius: 11px; cursor: pointer; padding: 0;
    border: none; background: color-mix(in srgb, var(--primary-text-color) 25%, transparent); flex: none; }
  .toggle i { position: absolute; top: 3px; left: 3px; width: 16px; height: 16px; border-radius: 50%;
    background: #fff; transition: left 150ms ease; }
  .toggle.on { background: var(--pp-indigo); }
  .toggle.on i { left: 21px; }
  .toggle:disabled { opacity: 0.4; cursor: default; }
  .sched { display: flex; gap: 2px; height: 36px; margin: 10px 0 20px; }
  .sched-cell { position: relative; flex: 1 1 0; min-width: 0; display: flex; align-items: flex-end;
    border-radius: 3px; background: color-mix(in srgb, var(--primary-text-color) 10%, transparent); }
  .sched-cell i { display: block; width: 100%; border-radius: 3px;
    background: linear-gradient(180deg, var(--pp-purple), var(--pp-indigo)); }
  .sched-cell.blocked { outline: 1px dashed var(--pp-solar); outline-offset: -1px; }
  .sched-cell.solar i { background: linear-gradient(180deg, var(--pp-solar), #d4880f); }
  .sched-cell.cheap i { background: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .dot.a-cheap { background: color-mix(in srgb, var(--pp-purple) 45%, transparent); }
  .dot.a-solar { background: var(--pp-solar); }
  .sched-cell.now { outline: 2px solid var(--primary-text-color); outline-offset: 1px; }
  .sched-tick { position: absolute; bottom: -16px; left: 0; font-size: 9px; font-weight: 600;
    color: var(--secondary-text-color); }
  .dot.blocked { background: none; outline: 1px dashed var(--pp-solar); }
  .mini { display: flex; gap: 1px; height: 6px; margin-top: 4px; max-width: 260px; }
  .mini i { flex: 1 1 0; min-width: 0; border-radius: 1px;
    background: color-mix(in srgb, var(--primary-text-color) 10%, transparent); }
  .mini i.on { background: var(--pp-purple); }
  .mini.ev i.on { background: #58a6ff; }
  .mini.eco i.on { background: #2fbf71; }
  .np-ev { display: block; height: 3px; margin-top: 2px; border-radius: 2px; background: #58a6ff; }
  .np-eco { display: block; height: 3px; margin-top: 2px; border-radius: 2px; background: #2fbf71; }
  .dot.eco { background: #2fbf71; height: 3px; vertical-align: 2px; }
  .eco-text, .tile span.eco-text { color: #2fbf71; font-weight: 600; }
  .segmented button.on .eco-text { color: inherit; }
  .eco-now b { color: #2fbf71; }
  .warn-text { color: var(--warning-color, #f0a020); }
  .xfer-kind { margin: 10px 0 4px; }
  .xfer-file { margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--evsc-stroke); display: grid; gap: 10px; }
  .xfer-file ha-icon { --mdc-icon-size: 16px; vertical-align: -3px; }
  .xfer-missing-title { margin: 4px 0 0; font-size: 13px; font-weight: 600; }
  .xfer-missing { margin: 0; padding-left: 18px; font-size: 13px; color: var(--evsc-fg-mid); }
  .report-form { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--evsc-stroke); display: grid; gap: 10px; }
  .report-form h3 { margin: 0; font-size: 15px; }
  .report-dates { display: flex; gap: 12px; flex-wrap: wrap; }
  .report-dates .wipe-field { flex: 0 1 auto; display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
  [data-report="open"] ha-icon { --mdc-icon-size: 18px; vertical-align: -4px; }
  .wipe-actions { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; margin-top: 12px; }
  .wipe-btn, .wipe-cancel { appearance: none; cursor: pointer; padding: 9px 16px; border-radius: 999px;
    font: inherit; font-size: 0.92rem; font-weight: 600; color: var(--evsc-fg);
    border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong);
    touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
  .wipe-btn { color: var(--evsc-sys-red); border-color: color-mix(in srgb, var(--evsc-sys-red) 45%, transparent); }
  .wipe-btn.danger { background: var(--evsc-sys-red); color: #fff; border-color: var(--evsc-sys-red); }
  .wipe-btn:disabled, .wipe-cancel:disabled { opacity: 0.45; cursor: default; }
  .wipe-cats { display: grid; gap: 10px; margin: 4px 0 14px; }
  .wipe-cat { display: flex; gap: 10px; align-items: flex-start; cursor: pointer; }
  .wipe-cat input { width: 18px; height: 18px; margin: 2px 0 0; accent-color: var(--evsc-sys-red); flex: none; }
  .wipe-cat span { display: grid; gap: 2px; font-size: 14px; }
  .wipe-cat b { font-weight: 600; }
  .wipe-cat small { color: var(--evsc-fg-mid, var(--secondary-text-color)); font-size: 12px; }
  .wipe-field { display: flex; align-items: center; justify-content: space-between; gap: 10px;
    flex-wrap: wrap; margin: 10px 0 4px; font-size: 14px; }
  .wipe-field input { font: inherit; font-size: 14px; padding: 7px 10px; border-radius: 10px;
    border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong); color: var(--evsc-fg);
    min-width: 0; max-width: 100%; }
  .wipe-field input[type="text"] { width: 140px; }
  .wipe-warn { color: var(--evsc-sys-red); font-weight: 600; font-size: 14px; margin: 12px 0 0; }
  .wipe-result { font-size: 14px; margin: 10px 0 0; color: var(--evsc-sys-green); }
  .wipe-result.err { color: var(--evsc-sys-red); }
  .dot.ev { background: #58a6ff; height: 3px; vertical-align: 2px; }

  /* ---------- EV Smart Charger components (v0.25.0) ---------- */
  .muted { color: var(--evsc-fg-mid); }
  .small { font-size: 12px; line-height: 1.5; color: var(--evsc-fg-low); }
  button, select { touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
  .shadow { border-radius: 999px; padding: 2px 10px; font-weight: 600;
    background: color-mix(in srgb, var(--pp-purple) 14%, transparent); }
  .link { font-weight: 600; color: var(--evsc-sys-blue); }

  /* Metric tiles: glass, eyebrow label, a coloured corner per tile. */
  .tiles { grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
  .tile, .stats > div { position: relative; overflow: hidden; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 6px; text-align: center; min-width: 0;
    padding: 12px 14px; border-radius: var(--evsc-radius); border: 1px solid var(--evsc-stroke);
    background: var(--evsc-surface-strong); box-shadow: var(--evsc-shadow-soft),
      inset 0 1px 0 color-mix(in srgb, white 25%, transparent);
    overflow-wrap: anywhere; transition: transform 200ms var(--evsc-spring), box-shadow 200ms var(--evsc-spring); }
  .tile::before, .stats > div::before { content: ""; position: absolute; inset: 0; pointer-events: none; opacity: 0.18;
    background: radial-gradient(120% 80% at 100% 0%, var(--evsc-tone, transparent), transparent 60%); }
  .tile:nth-child(4n+1), .stats > div:nth-child(4n+1) { --evsc-tone: var(--evsc-sys-orange); }
  .tile:nth-child(4n+2), .stats > div:nth-child(4n+2) { --evsc-tone: var(--evsc-sys-red); }
  .tile:nth-child(4n+3), .stats > div:nth-child(4n+3) { --evsc-tone: var(--evsc-sys-teal); }
  .tile:nth-child(4n+4), .stats > div:nth-child(4n+4) { --evsc-tone: var(--evsc-sys-cyan); }
  .tile span, .stats span { font-size: 0.7rem; font-weight: 600; letter-spacing: 0.14em; text-transform: uppercase;
    color: var(--evsc-fg-low); }
  .tile b { font-size: clamp(1.1rem, 2vw, 1.5rem); font-weight: 700; letter-spacing: -0.02em; line-height: 1.1; }
  .stats { grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin-top: 14px; }
  .stats b { font-size: 1.05rem; font-weight: 700; letter-spacing: -0.01em; }

  /* Settings: each one a control card inside the card. */
  .setting, .setting-block { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 10px 12px; margin: 0 0 10px; padding: 14px 16px; border: 1px solid var(--evsc-stroke);
    border-radius: var(--evsc-radius); background: var(--evsc-surface-strong); }
  .setting:last-of-type { border-bottom: 1px solid var(--evsc-stroke); }
  .setting-block { display: block; }
  .setting-name { flex: 1 1 140px; min-width: 0; font-size: 0.98rem; font-weight: 600; line-height: 1.2; }
  .setting-block .setting-name { margin-bottom: 10px; }
  .setting + .muted.small, .setting-block .muted.small { margin: -4px 4px 12px; }
  .price-warn { display: flex; flex-direction: column; gap: 6px; padding: 12px 14px; border-radius: 12px;
    border: 1px solid rgba(245,166,35,.55); background: rgba(245,166,35,.10); color: var(--evsc-fg-mid); line-height: 1.45; }
  .price-warn b { color: var(--evsc-fg, inherit); }
  .notice-list { display: flex; flex-direction: column; gap: 8px; max-height: 420px; overflow-y: auto; }
  /* Health card and plan against outcome (v0.92.0). */
  .health-line { display: flex; align-items: center; gap: 10px; width: 100%; margin: 0; padding: 10px 14px; border: 0; border-radius: 14px;
    background: var(--evsc-glass-2, rgba(127,127,127,.08)); color: var(--evsc-fg); font: inherit; font-size: 14px; text-align: left; cursor: pointer; }
  .health-line .dot { width: 10px; height: 10px; border-radius: 50%; flex: none; }
  .health-line .health-go { margin-left: auto; color: var(--evsc-fg-low); font-size: 18px; line-height: 1; }
  .health-ok { display: flex; align-items: center; gap: 8px; margin: 4px 0; }
  .health-list { display: flex; flex-direction: column; gap: 8px; }
  .health-row { display: grid; grid-template-columns: auto 1fr; gap: 10px; align-items: start; padding: 10px 12px; border-radius: 12px; background: var(--evsc-glass-2, rgba(127,127,127,.08)); }
  .health-row .dot, .health-ok .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; flex: none; margin-top: 4px; }
  .health-ok .dot { margin-top: 0; }
  .health-title { font-weight: 600; }
  .oc-table { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr) minmax(0, 1fr); gap: 6px 12px; align-items: baseline; margin: 6px 0 4px; }
  .oc-col { font-size: 11px; letter-spacing: .06em; text-transform: uppercase; color: var(--evsc-fg-low); text-align: right; }
  .oc-name { color: var(--evsc-fg-mid); }
  .oc-val { text-align: right; font-variant-numeric: tabular-nums; }
  .oc-sub { display: block; font-size: 12px; color: var(--evsc-fg-low); }
  .oc-plus { color: var(--evsc-sys-green); }
  .oc-minus { color: var(--evsc-sys-red); }
  .oc-why { font-size: 13px; margin: 14px 0 6px; color: var(--evsc-fg-mid); font-weight: 600; }
  .oc-reasons { display: flex; flex-direction: column; gap: 6px; }
  .oc-reason { display: flex; justify-content: space-between; gap: 12px; padding: 8px 12px; border-radius: 12px; background: var(--evsc-glass-2, rgba(127,127,127,.08)); }
  .oc-money { font-variant-numeric: tabular-nums; font-weight: 600; white-space: nowrap; }
  .notice-row { padding: 10px 12px; border-radius: 12px; background: var(--evsc-glass-2, rgba(127,127,127,.08)); }
  .notice-head { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
  .notice-title { font-weight: 600; }
  .notice-time { font-size: 12px; color: var(--evsc-fg-low); white-space: nowrap; }
  .notice-msg { font-size: 13px; line-height: 1.45; color: var(--evsc-fg-mid); margin-top: 4px; }
  .notice-unsent { font-size: 12px; color: var(--evsc-fg-low); margin-top: 4px; font-style: italic; }
  .setting-block .muted.small { margin: 10px 0 0; }

  /* iOS toggle, green when on (red for stop, orange for boost). */
  .toggle { width: 51px; height: 31px; border-radius: 999px; padding: 2px;
    background: color-mix(in srgb, var(--evsc-fg-low) 24%, transparent); transition: background 250ms var(--evsc-spring); }
  .toggle i { top: 2px; left: 2px; width: 27px; height: 27px;
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.06), 0 3px 8px rgba(0, 0, 0, 0.15);
    transition: left 280ms var(--evsc-spring); }
  .toggle.on { background: var(--evsc-sys-green); }
  .toggle.on.tone-red { background: var(--evsc-sys-red); }
  .toggle.on.tone-amber { background: var(--evsc-deep-orange); }
  .toggle.on i { left: 22px; }

  /* Stepper: − value + in their own boxes. */
  .stepper { display: grid; grid-template-columns: auto minmax(84px, auto) auto; gap: 8px; align-items: center; }
  .stepper button { width: auto; height: auto; min-width: 44px; min-height: 40px; padding: 8px 12px;
    border-radius: 14px; border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong);
    color: var(--evsc-fg); font: inherit; font-weight: 600; font-size: 1rem;
    transition: transform 160ms var(--evsc-spring), background 160ms ease; }
  .stepper button:hover { background: color-mix(in srgb, var(--evsc-sys-blue) 12%, var(--evsc-surface-strong));
    border-color: color-mix(in srgb, var(--evsc-sys-blue) 30%, var(--evsc-stroke)); }
  .stepper button:active { transform: scale(0.96); }
  .stepper b { display: flex; align-items: center; justify-content: center; gap: 5px; min-height: 40px; padding: 0 12px;
    border-radius: 14px; border: 1px solid var(--evsc-stroke); background: var(--evsc-surface-strong);
    font-size: 1.05rem; font-weight: 700; letter-spacing: -0.02em; min-width: 84px; }
  .stepper small { font-size: 0.78rem; font-weight: 500; color: var(--evsc-fg-mid); }

  select.time, .device-select { appearance: auto; padding: 8px 10px; border-radius: 14px; font: inherit; font-size: 14px;
    font-weight: 600; color: var(--evsc-fg); background: var(--evsc-surface-strong); border: 1px solid var(--evsc-stroke); }
  .device-select { padding: 12px 14px; }

  /* Lists of devices (Overview). */
  .device-row, .auto-row { border-bottom-color: var(--evsc-stroke); }
  .device-row { color: var(--evsc-fg); font: inherit; font-size: 15px; font-weight: 600; padding: 12px 4px; }
  .device-name small { font-weight: 400; }
  .auto-row .device-row { font-size: 15px; }

  /* Weekly planner: one glass row per day, today in blue. */
  .cc-steps .stepper { grid-template-columns: auto minmax(52px, 1fr) auto; gap: 4px; width: 100%; }
  .cc-steps .stepper button { min-width: 32px; min-height: 32px; padding: 2px 6px; border-radius: 50%; }
  .cc-steps .stepper b { min-width: 0; min-height: 32px; padding: 0 4px; font-size: 1rem; }

  /* Weekly planner for a charger (v0.29.0): EV Smart Charger's layout. */
  .wp-grid { display: grid; grid-template-columns: 70px repeat(7, minmax(0, 1fr)); gap: 6px; align-items: center; }
  .wp-grid > * { min-width: 0; }
  .wp-header { font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--evsc-fg-low);
    font-weight: 700; text-align: center; padding: 4px 0; }
  .wp-header.today { color: var(--evsc-sys-blue); }
  .wp-row-label { font-size: 12px; color: var(--evsc-fg-mid); font-weight: 600; padding-right: 6px; }
  .wp-cell { padding: 6px 2px; border-radius: 12px; background: color-mix(in srgb, var(--evsc-fg) 4%, transparent);
    border: 1px solid var(--evsc-stroke); text-align: center; min-height: 26px; display: grid; place-items: center; }
  .wp-cell.today { background: color-mix(in srgb, var(--evsc-sys-blue) 14%, transparent);
    border-color: color-mix(in srgb, var(--evsc-sys-blue) 35%, transparent); }
  .wp-soc-row { display: flex; align-items: center; justify-content: center; gap: 2px; }
  .wp-soc { min-width: 28px; font-size: 13px; font-weight: 700; font-variant-numeric: tabular-nums; letter-spacing: -0.01em; }
  .wp-soc.ev { color: var(--evsc-sys-blue); }
  .wp-soc.time { color: var(--evsc-sys-purple); min-width: 38px; }
  /* v0.120.0: a time is tapped (the phone's wheel, an invisible input over
     the text; 16px or iOS zooms in) or typed. */
  .wp-time { display: grid; justify-items: center; }
  .wp-pick { position: relative; text-align: center; border-radius: 6px; }
  .wp-pick input { position: absolute; inset: -6px 0; width: 100%; height: calc(100% + 12px); min-width: 0; margin: 0; padding: 0;
    border: 0; opacity: 0; font-size: 16px; cursor: pointer; appearance: none; -webkit-appearance: none; }
  .card input.wp-type { box-sizing: border-box; width: 38px; min-width: 0; margin: 0; padding: 1px 0; border: 0; border-radius: 6px;
    background: transparent; font-family: inherit; text-align: center; cursor: pointer; outline: none; }
  .card input.wp-type:hover { background: color-mix(in srgb, var(--evsc-fg) 8%, transparent); }
  .wp-pick:focus-within, .card input.wp-type:focus { box-shadow: 0 0 0 1.5px var(--evsc-sys-purple); }
  .card input.wp-type:focus { cursor: text; }
  .wp-mini[data-time-step] { user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  .wp-next { min-height: 12px; font-size: 10px; line-height: 12px; font-weight: 600; color: var(--evsc-fg-mid); white-space: nowrap; }
  /* v0.99.0: a heat pump day that is off. */
  .wp-cell.off .wp-next, .wp-day-card.off .wp-next, .wp-cell.off .wp-soc, .wp-day-card.off .wp-soc, .wp-day-card.off .wp-kind { opacity: 0.4; }
  .wp-soc small { font-size: 9px; color: var(--evsc-fg-low); font-weight: 600; margin-left: 1px; }
  .card .wp-mini { appearance: none; border: none; background: transparent; width: 18px; height: 18px; min-width: 0;
    min-height: 0; padding: 0; border-radius: 5px; font-size: 13px; font-weight: 600; color: var(--evsc-fg-mid);
    cursor: pointer; line-height: 1; box-shadow: none; }
  .card .wp-mini:hover { background: color-mix(in srgb, var(--evsc-fg) 8%, transparent); }
  .card .wp-tog { appearance: none; width: 38px; height: 22px; min-width: 0; min-height: 0; border: none;
    border-radius: 999px; background: rgba(120, 120, 128, 0.32); position: relative; cursor: pointer;
    transition: background 240ms var(--evsc-spring); margin: 0 auto; padding: 0; box-shadow: none; }
  .card .wp-tog::after { content: ""; width: 18px; height: 18px; background: #fff; border-radius: 50%; position: absolute;
    top: 2px; left: 2px; transition: transform 240ms var(--evsc-spring); box-shadow: 0 2px 4px rgba(0, 0, 0, 0.15); }
  .card .wp-tog.on { background: var(--evsc-sys-purple); }
  .card .wp-tog.on::after { transform: translateX(16px); }
  .wp-all { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; gap: 4px; }
  .wp-all .wp-tog { margin: 0; }
  .wp-all-label { font-size: 10px; font-weight: 600; letter-spacing: 0.04em; color: var(--evsc-fg-mid); white-space: nowrap; }
  .wp-info { margin-top: 14px; padding: 12px 14px; border-radius: 12px; background: color-mix(in srgb, var(--evsc-fg) 5%, transparent);
    border: 1px solid var(--evsc-stroke); font-size: 12px; line-height: 1.5; color: var(--evsc-fg-mid); }
  .wp-mobile { display: none; }
  .wp-mobile-all .wp-all { flex-direction: row; justify-content: flex-end; gap: 8px; padding: 0 4px 8px; }
  .wp-day-card { padding: 14px 16px; border-radius: var(--evsc-radius); background: var(--evsc-surface-strong);
    border: 1px solid var(--evsc-stroke); display: grid; gap: 10px; }
  .wp-day-card.today { border-color: color-mix(in srgb, var(--evsc-sys-blue) 40%, var(--evsc-stroke));
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--evsc-sys-blue) 22%, transparent); }
  .wp-day-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: 10px;
    border-bottom: 1px solid color-mix(in srgb, var(--evsc-fg) 6%, transparent); }
  .wp-day-name { font-size: 17px; font-weight: 700; letter-spacing: -0.02em; }
  .wp-day-card.today .wp-day-name { color: var(--evsc-sys-blue); }
  .wp-today-badge { display: inline-block; margin-left: 8px; padding: 3px 9px; border-radius: 999px; background: var(--evsc-sys-blue);
    color: #fff; font-size: 10px; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase; vertical-align: middle; }
  .wp-day-ready { display: flex; align-items: center; gap: 8px; font-size: 12px; font-weight: 600; color: var(--evsc-fg-mid); }
  .wp-day-ready .wp-tog { margin: 0; }
  .wp-day-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 12px; }
  .wp-kind { font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; }
  .wp-kind.ev { color: var(--evsc-sys-blue); }
  .wp-kind.time { color: var(--evsc-sys-purple); align-self: start; line-height: 30px; }
  @media (max-width: 768px) {
    .wp-grid { display: none; }
    .wp-mobile { display: flex; flex-direction: column; gap: 10px; }
    .wp-day-card .wp-soc-row { justify-content: flex-end; gap: 6px; }
    .card .wp-day-card .wp-mini { width: 30px; height: 30px; font-size: 17px; border-radius: 9px; font-weight: 500;
      background: color-mix(in srgb, var(--evsc-fg) 6%, transparent); }
    .wp-day-card .wp-soc { font-size: 16px; min-width: 42px; text-align: center; }
    .card .wp-day-card input.wp-type { width: 52px; }
  }

  /* House view and prices. */
  .situation { font-size: 0.95rem; font-weight: 600; color: var(--evsc-fg-mid); }
  .sc-chip { background: var(--evsc-surface-strong); border-color: var(--evsc-stroke); font-weight: 600; }
  .price-now b { font-size: 26px; font-weight: 700; letter-spacing: -0.03em; }
  .plan-now b { font-weight: 700; }

  /* Hero: ring with the level, a banner while something live happens. */
  .hero { padding: 0; overflow: hidden; }
  .hero-body { display: grid; grid-template-columns: minmax(0, auto) minmax(0, 1fr); gap: 26px; align-items: center; padding: 26px; }
  .hero-main { min-width: 0; }
  .hero-main h1 { display: flex; align-items: center; gap: 8px; margin: 0 0 4px;
    font-size: clamp(20px, 1.8vw, 26px); font-weight: 700; letter-spacing: -0.02em; }
  .hero-main h1 ha-icon { --mdc-icon-size: 22px; color: var(--evsc-fg-mid); }
  .hero-status { margin: 0 0 14px; font-size: 0.92rem; line-height: 1.4; color: var(--evsc-fg-mid); }
  .hero-status[data-tone="charging"] { color: var(--evsc-sys-green); }
  .hero-status[data-tone="alert"] { color: var(--evsc-sys-red); }
  .hero-ring-wrap { display: flex; flex-direction: column; align-items: center; }
  .hero-ring { position: relative; width: 200px; height: 200px; display: grid; place-items: center; }
  .hero-ring svg { width: 100%; height: 100%; transform: rotate(-90deg); display: block; overflow: visible; }
  .hero-ring circle { fill: none; stroke-linecap: round; }
  /* v0.117.0: the empty part in a light tone of the ring's own colour. */
  .hero-ring .ring-track { stroke: color-mix(in srgb, currentColor 26%, transparent); }
  .hero-ring .ring-progress { transition: stroke-dashoffset 800ms var(--evsc-spring);
    filter: drop-shadow(0 0 9px color-mix(in srgb, currentColor 75%, transparent)); }
  .hero-ring .ring-target line { stroke: var(--evsc-fg); stroke-width: 4; stroke-linecap: round; opacity: 0.9; }
  .hero-ring-center { position: absolute; inset: 0; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 2px; }
  .ring-headline { font-size: 2.2rem; font-weight: 700; letter-spacing: -0.04em; }
  .ring-sub { margin-top: 2px; font-size: 0.85rem; font-weight: 600; color: var(--evsc-fg-mid); }
  .ring-inner { font-size: 1.3rem; font-weight: 700; letter-spacing: -0.02em; color: var(--evsc-aurora-violet); }
  .hero-ring-legend { display: flex; flex-direction: column; align-items: center; gap: 4px; margin-top: 12px;
    font-size: 0.78rem; color: var(--evsc-fg-mid); }
  .hero-ring-legend > div { display: flex; align-items: center; gap: 6px; }
  .ring-ev { color: var(--evsc-aurora-green); }
  .ring-home { color: var(--evsc-aurora-violet); }
  .ring-dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor;
    box-shadow: 0 0 8px color-mix(in srgb, currentColor 60%, transparent); }
  .hero-banner { position: relative; overflow: hidden; display: flex; align-items: center; gap: 10px;
    padding: 11px 22px; font-weight: 600; font-size: 0.85rem; letter-spacing: 0.1em; text-transform: uppercase; color: #fff; }
  .banner-stop, .banner-paused { background: var(--evsc-sys-red); }
  .banner-boost { background: var(--evsc-deep-orange); }
  .banner-plan { background: var(--evsc-sys-indigo); }
  .banner-charging { background: linear-gradient(90deg, #00b34a 0%, var(--evsc-aurora-green) 50%, #00b34a 100%);
    background-size: 220% 100%; animation: evsc-charge-flow 3.2s ease-in-out infinite; }
  .banner-charging::after { content: ""; position: absolute; inset: 0; pointer-events: none; transform: translateX(-100%);
    background: linear-gradient(100deg, transparent 38%, rgba(255, 255, 255, 0.45) 50%, transparent 62%);
    animation: evsc-charge-sweep 2.2s linear infinite; }
  @keyframes evsc-charge-flow { 0%, 100% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } }
  @keyframes evsc-charge-sweep { 0% { transform: translateX(-100%); } 100% { transform: translateX(120%); } }
  .hero-banner-dot { width: 8px; height: 8px; border-radius: 50%; background: #fff;
    box-shadow: 0 0 8px rgba(255, 255, 255, 0.6); animation: evsc-dot 1.4s ease-in-out infinite; }
  @keyframes evsc-dot { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.5; transform: scale(0.7); } }
  .hero[class*="hero-state-"] { --hero-accent: var(--evsc-sys-green);
    box-shadow: 0 0 0 2px var(--hero-accent), 0 0 24px 4px color-mix(in srgb, var(--hero-accent) 45%, transparent), var(--evsc-shadow-soft); }
  .hero-state-stop, .hero-state-paused { --hero-accent: var(--evsc-sys-red) !important; }
  .hero-state-boost { --hero-accent: var(--evsc-deep-orange) !important; }
  .hero-state-plan { --hero-accent: var(--evsc-sys-indigo) !important; }
  @media (max-width: 720px) {
    .hero-body { grid-template-columns: minmax(0, 1fr); gap: 22px; padding: 22px; }
  }
  @media (max-width: 480px) {
    .card { padding: 18px 16px; }
    .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .tile { padding: 10px; }
    .setting, .setting-block { padding: 12px 14px; }
  }
  @media (prefers-reduced-motion: reduce) {
    .aurora, .banner-charging, .hero-banner-dot { animation: none; }
    .banner-charging::after { content: none; }
  }
  /* Energy statistics (v0.46.0): the inverter apps' Sankey. */
  .flow-card { --pp-flow-solar: #e9d16b; --pp-flow-battery: #6fd6d0; --pp-flow-grid: #8f8dfb; --pp-flow-load: #9d6cf2; }
  .flow-head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; flex-wrap: wrap; }
  .flow-head h2 { margin-bottom: 14px; font-size: 1rem; font-weight: 700; color: var(--evsc-fg);
    text-transform: none; letter-spacing: -0.01em; }
  .flow-sub { font-size: 0.8rem; color: var(--evsc-fg-mid); margin-left: auto; font-feature-settings: normal; }
  .flow-area, .flow-total { max-width: 720px; margin-left: auto; margin-right: auto; }
  .flow-area { position: relative; margin-top: 4px; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  .flow-links { position: absolute; top: 0; bottom: 0; left: 78px; right: 78px; width: calc(100% - 156px); height: 100%; overflow: visible; }
  .flow-link { opacity: 0.5; transition: opacity 0.25s ease; }
  .flow-link.on { opacity: 0.9; }
  .flow-link.off { opacity: 0.1; }
  .flow-node { position: absolute; width: 78px; box-sizing: border-box; padding: 6px 8px; border-radius: 6px;
    display: flex; flex-direction: column; align-items: flex-start; color: #1b1b29; overflow: hidden;
    border: 2px solid transparent; transition: opacity 0.25s ease, border-color 0.25s ease; outline: none; }
  .flow-node.src { left: 0; }
  .flow-node.dst { right: 0; }
  .flow-node.n-solar { background: var(--pp-flow-solar); }
  .flow-node.n-battery { background: var(--pp-flow-battery); }
  .flow-node.n-grid { background: var(--pp-flow-grid); }
  .flow-node.n-load { background: var(--pp-flow-load); }
  .flow-node.picked { border-color: #fff; box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.25); }
  .flow-node.dim { opacity: 0.35; }
  .flow-node.empty { background: color-mix(in srgb, var(--primary-text-color) 12%, transparent) !important;
    color: var(--secondary-text-color) !important; filter: grayscale(1); opacity: 0.6; }
  .flow-name { font-size: 0.66rem; font-weight: 700; letter-spacing: 0.02em; text-transform: uppercase; line-height: 1.2; }
  .flow-node b { font-size: 1.05rem; font-weight: 700; line-height: 1.15; letter-spacing: -0.01em; }
  .flow-node small { font-size: 0.68rem; line-height: 1.1; }
  .flow-pct { position: absolute; left: 8px; bottom: 6px; font-size: 0.68rem; }
  .flow-share { position: absolute; transform: translateY(-50%); font-size: 0.68rem; font-weight: 700; color: #fff;
    text-shadow: 0 0 3px rgba(0, 0, 0, 0.9), 0 1px 2px rgba(0, 0, 0, 0.8); pointer-events: none; white-space: nowrap; }
  .flow-share.from { left: 84px; }
  .flow-share.to { right: 84px; }
  .flow-total { margin-top: 18px; padding: 16px; border-radius: 14px; text-align: center;
    border: 1px solid var(--evsc-stroke-strong); background: color-mix(in srgb, var(--evsc-fg) 4%, transparent); }
  .flow-total b { font-size: 1.6rem; font-weight: 700; letter-spacing: -0.02em; }
  .flow-total span { color: var(--evsc-fg-mid); }
  .flow-total small { display: block; margin-top: 2px; color: var(--evsc-fg-mid); font-size: 0.8rem; }

  /* A charger's Controls (v0.109.0): a caption over each name, Stop
     charging in its own box, Force charging's steppers side by side. */
  .ctl-card h2 .ctl-hint { margin-left: auto; font-size: 0.7rem; font-weight: 500; letter-spacing: 0;
    text-transform: none; color: var(--evsc-fg-low); }
  .ctl-box { margin: 0 0 12px; border: 1px solid var(--evsc-stroke); border-radius: var(--evsc-radius);
    background: var(--evsc-surface-strong); }
  .ctl-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px; }
  .ctl-name { min-width: 0; }
  .ctl-cap { display: block; margin-bottom: 2px; font-size: 0.65rem; font-weight: 600; letter-spacing: 0.1em;
    text-transform: uppercase; color: var(--evsc-fg-low); }
  .ctl-name b, .ctl-step > b { display: block; font-size: 0.92rem; }
  .ctl-steps { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; padding: 12px 16px 14px;
    border-top: 1px solid var(--evsc-stroke); }
  .ctl-step { min-width: 0; }
  .ctl-step .stepper { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 8px; margin-top: 10px; }
  .ctl-step .stepper b { min-width: 0; padding: 8px 0; border: 1px solid var(--evsc-stroke); border-radius: 12px; }
  .ctl-step .stepper button { width: 40px; height: 40px; border-radius: 12px; }
  @media (max-width: 600px) { .ctl-steps { grid-template-columns: 1fr; } }

  /* Settings in groups (v0.98.0): one box with a small heading, the rows
     inside without their own boxes. */
  /* v0.112.0: a value that is a setting goes to it; the group glows. */
  .setup-tabs { justify-content: center; }
  .setup-link { text-align: center; padding: 4px 0 8px; }
  .setup-link .link-btn { font-size: 14px; padding: 8px 12px; }
  [data-goto] { cursor: pointer; }
  [data-goto]:hover b, [data-goto]:focus-visible b { text-decoration: underline dotted; text-underline-offset: 3px; }
  [data-goto]:focus-visible { outline: 2px solid var(--evsc-sys-blue); outline-offset: 2px; }
  .goto-flash { animation: goto-flash 2s ease-out; }
  @keyframes goto-flash {
    0%, 50% { box-shadow: 0 0 0 3px var(--evsc-sys-blue); }
    100% { box-shadow: 0 0 0 3px transparent; }
  }
  @media (prefers-reduced-motion: reduce) { .goto-flash { animation: none; outline: 3px solid var(--evsc-sys-blue); } }
  .setting-group { margin: 0 0 12px; padding: 4px 16px 6px; border: 1px solid var(--evsc-stroke);
    border-radius: var(--evsc-radius); background: var(--evsc-surface-strong); }
  .setting-group.plain { margin: 0; padding: 0; border: none; border-radius: 0; background: none; }
  .setting-group .group-title { margin: 10px 0 2px; font-size: 0.7rem; font-weight: 600; color: var(--evsc-fg-low);
    text-transform: uppercase; letter-spacing: 0.12em; }
  .setting-group .group-sub { margin: 14px 0 0; font-size: 0.85rem; font-weight: 600; color: var(--evsc-fg-mid, var(--evsc-fg)); }
  .setting-group .setting, .setting-group .setting-block { margin: 0; padding: 12px 0; border: none; border-radius: 0;
    background: none; border-bottom: 1px solid var(--evsc-stroke); }
  .setting-group > .setting:last-child, .setting-group > .setting-block:last-child,
  .setting-group > .setting:last-of-type { border-bottom: none; }
  .setting-group .setting { flex-wrap: nowrap; }
  .setting-group .setting-name { flex: 1 1 auto; }
  .setting-group .setting-block .muted.small { margin: 8px 0 0; }
  .setting-group > .setting + .muted.small { margin-left: 0; margin-right: 0; }
  /* The user's own Overview (v0.104.0): the edit button and the editor. */
  .ov-editbtn { appearance: none; cursor: pointer; border: 1px solid var(--evsc-stroke); background: transparent;
    color: var(--evsc-fg); border-radius: 999px; padding: 7px 14px; font: inherit; font-size: 13px; font-weight: 600; }
  .ov-editbtn.on { background: var(--evsc-sys-blue); border-color: var(--evsc-sys-blue); color: #fff; }
  .ov-hero { cursor: pointer; }
  .ov-edit .ov-h { margin: 18px 0 8px; font-size: 0.7rem; font-weight: 600; color: var(--evsc-fg-low);
    text-transform: uppercase; letter-spacing: 0.06em; }
  .ov-list { display: grid; gap: 8px; }
  .ov-row { display: flex; align-items: center; gap: 12px; padding: 12px; border: 1px solid var(--evsc-stroke);
    border-radius: 14px; background: rgba(127, 127, 127, 0.06); }
  .ov-row.dragging { opacity: 0.4; }
  .ov-row.over { border-color: var(--evsc-sys-blue); }
  .ov-row.ov-off { border-style: dashed; background: transparent; }
  .ov-row.ov-off .ov-name b { color: var(--evsc-fg-mid); }
  .ov-grip { color: var(--evsc-fg-low); font-size: 14px; letter-spacing: -3px; cursor: grab; padding-right: 2px; }
  .ov-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; }
  .ov-name { flex: 1 1 auto; min-width: 0; display: grid; gap: 2px; }
  .ov-name b { font-size: 15px; color: var(--evsc-fg); }
  .ov-name small { font-size: 12px; color: var(--evsc-fg-mid); }
  .ov-below { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 8px; font-size: 12px;
    color: var(--evsc-fg-low); }
  .ov-chip { appearance: none; cursor: pointer; font: inherit; font-size: 12px; padding: 4px 10px; border-radius: 999px;
    border: 1px solid var(--evsc-stroke); background: transparent; color: var(--evsc-fg-mid); }
  .ov-chip.on { background: var(--evsc-sys-blue); border-color: var(--evsc-sys-blue); color: #fff; }
  .ov-btns { display: flex; gap: 6px; flex: none; }
  .ov-btn { appearance: none; cursor: pointer; width: 38px; height: 38px; border-radius: 10px;
    border: 1px solid var(--evsc-stroke); background: transparent; color: var(--evsc-fg); font-size: 16px; }
  .ov-btn[disabled] { opacity: 0.3; cursor: default; }
  .ov-rm { color: var(--evsc-sys-red, #ff453a); }
  .ov-add { appearance: none; cursor: pointer; flex: none; font: inherit; font-size: 13px; font-weight: 600;
    padding: 8px 14px; border-radius: 999px; border: 1px solid var(--evsc-sys-blue); background: transparent;
    color: var(--evsc-sys-blue); }
  .ov-foot { display: flex; justify-content: space-between; gap: 10px; margin-top: 18px; }
  .ov-reset, .ov-done { appearance: none; cursor: pointer; font: inherit; font-size: 14px; font-weight: 600;
    padding: 10px 18px; border-radius: 999px; }
  .ov-reset { border: 1px solid var(--evsc-stroke); background: transparent; color: var(--evsc-fg-mid); }
  .ov-done { border: none; background: var(--evsc-sys-blue); color: #fff; }
  @media (max-width: 600px) {
    .ov-row { gap: 8px; padding: 10px; align-items: flex-start; flex-wrap: wrap; }
    .ov-grip { display: none; }
    .ov-dot { margin-top: 6px; }
    .ov-name { flex: 1 1 calc(100% - 40px); }
    .ov-btns { margin-left: 18px; }
    .ov-row.ov-off { align-items: center; flex-wrap: nowrap; }
  }
`;

export { STYLE };
