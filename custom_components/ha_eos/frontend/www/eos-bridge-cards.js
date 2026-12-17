// Lovelace cards of EOS Bridge, served by the integration. No build step, no dependencies.

const REFRESH_MS = 60_000;
const CHART_LEFT = 64;

const TEXT = {
  en: {
    plan: "EOS plan",
    updated: "Planned",
    costs: "Costs",
    revenues: "Revenues",
    price: "Price",
    pv: "PV",
    load: "Consumption",
    noPlan: "No plan yet.",
    notLoaded: "EOS Bridge is not loaded.",
    soc: "State of charge",
    plugged: "Plugged in",
    unplugged: "Not plugged in",
    nextTarget: "Next target",
    noTarget: "No target",
    oneOff: "one-off",
    charging: "Planned charging",
    noCharging: "No charging planned.",
    chargeLimit: "Charge limit",
    oneOffTarget: "One-off target",
    active: "Active",
    departure: "Departure",
    target: "Target",
    weeklyPlan: "Weekly plan",
    weeklyHelp: "Time and target for each day the car has to be charged by then. Leave a day empty for no target.",
    cheapPrice: "Cheap charging up to",
    cheapHelp: "Besides the targets, charge up to the charge limit whenever a kWh costs less. Empty: off.",
    save: "Save",
    saved: "Saved. EOS plans again.",
    adminOnly: "Only administrators can change the weekly plan.",
    days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    statistics: "Statistics",
    byDay: "Days",
    byMonth: "Months",
    gridCost: "Grid energy cost",
    savings: "Savings",
    gridEnergy: "Grid energy",
    avgPrice: "Average price",
    feedIn: "Feed-in revenue",
    chargingCost: "Charging cost",
    chargingSavings: "Charging savings",
    charged: "Charged",
    total: "Total",
    noMeter: "Statistics need a grid import meter in the integration options.",
    noData: "No statistics recorded yet.",
    modes: {
      SELF_CONSUMPTION: "Self-consumption",
      NON_EXPORT: "Hold",
      FORCED_CHARGE: "Grid charging",
      GRID_SUPPORT_EXPORT: "Export",
      GRID_SUPPORT_IMPORT: "Charging",
      IDLE: "Idle",
    },
  },
  de: {
    plan: "EOS-Plan",
    updated: "Geplant",
    costs: "Kosten",
    revenues: "Erlöse",
    price: "Preis",
    pv: "PV",
    load: "Verbrauch",
    noPlan: "Noch kein Plan.",
    notLoaded: "EOS Bridge ist nicht geladen.",
    soc: "Ladestand",
    plugged: "Angesteckt",
    unplugged: "Nicht angesteckt",
    nextTarget: "Nächstes Ziel",
    noTarget: "Kein Ziel",
    oneOff: "einmalig",
    charging: "Geplantes Laden",
    noCharging: "Kein Laden geplant.",
    chargeLimit: "Ladelimit",
    oneOffTarget: "Einmaliges Ziel",
    active: "Aktiv",
    departure: "Abfahrt",
    target: "Ziel",
    weeklyPlan: "Wochenplan",
    weeklyHelp: "Uhrzeit und Ziel für jeden Tag, an dem das Auto bis dahin geladen sein soll. Leerer Tag: kein Ziel.",
    cheapPrice: "Günstig laden bis",
    cheapHelp: "Neben den Zielen bis zum Ladelimit laden, wann immer eine kWh weniger kostet. Leer: aus.",
    save: "Speichern",
    saved: "Gespeichert. EOS plant neu.",
    adminOnly: "Nur Administratoren können den Wochenplan ändern.",
    days: ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"],
    statistics: "Statistik",
    byDay: "Tage",
    byMonth: "Monate",
    gridCost: "Netzstromkosten",
    savings: "Ersparnis",
    gridEnergy: "Netzbezug",
    avgPrice: "Durchschnittspreis",
    feedIn: "Einspeiseerlös",
    chargingCost: "Ladekosten",
    chargingSavings: "Ersparnis beim Laden",
    charged: "Geladen",
    total: "Summe",
    noMeter: "Für die Statistik fehlt ein Netzbezugszähler in den Optionen der Integration.",
    noData: "Noch keine Statistik aufgezeichnet.",
    modes: {
      SELF_CONSUMPTION: "Eigenverbrauch",
      NON_EXPORT: "Halten",
      FORCED_CHARGE: "Netzladen",
      GRID_SUPPORT_EXPORT: "Einspeisen",
      GRID_SUPPORT_IMPORT: "Laden",
      IDLE: "Ruhe",
    },
  },
};

const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const MODE_COLORS = {
  SELF_CONSUMPTION: "#4c8bf5",
  NON_EXPORT: "#9e9e9e",
  FORCED_CHARGE: "#2e9d5b",
  GRID_SUPPORT_EXPORT: "#e07b39",
  GRID_SUPPORT_IMPORT: "#2e9d5b",
  IDLE: "transparent",
};
const SERIES_COLORS = ["#8e44ad", "#16a085", "#c0392b", "#2c3e50"];

const STYLE = `
  :host { display: block; }
  ha-card { padding: 16px; }
  .head { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
  .title { font-size: 1.2em; font-weight: 500; }
  .sub, .help, .legend { color: var(--secondary-text-color); font-size: 0.85em; }
  .muted { color: var(--secondary-text-color); }
  svg { width: 100%; height: auto; display: block; margin-top: 8px; touch-action: pan-y; }
  .legend { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 6px; }
  .legend span::before { content: ""; display: inline-block; width: 10px; height: 10px;
    margin-right: 4px; border-radius: 2px; background: var(--c); vertical-align: -1px; }
  .section { margin-top: 16px; }
  .section h3 { font-size: 1em; font-weight: 500; margin: 0 0 6px; }
  .big { font-size: 2em; font-weight: 400; }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 4px 0; }
  .row label { flex: 1; }
  input { font: inherit; color: var(--primary-text-color); background: transparent;
    border: 1px solid var(--divider-color); border-radius: 4px; padding: 4px 6px; }
  input[type=number] { width: 4.5em; }
  input[type=range] { flex: 2; }
  table { border-collapse: collapse; }
  td { padding: 2px 8px 2px 0; }
  td:first-child { width: 2.5em; }
  button { font: inherit; color: var(--text-primary-color, #fff);
    background: var(--primary-color); border: none; border-radius: 4px; padding: 6px 14px;
    cursor: pointer; }
  button[disabled] { opacity: 0.5; cursor: default; }
  ul { margin: 0; padding-left: 18px; }
  .error { color: var(--error-color, #db4437); }
  .tip { pointer-events: none; }
`;

function text(hass) {
  const lang = (hass?.locale?.language || hass?.language || "en").split("-")[0];
  return TEXT[lang] || TEXT.en;
}

function zone(hass) {
  return hass?.config?.time_zone;
}

function fmtTime(hass, iso) {
  return new Date(iso).toLocaleTimeString(hass?.locale?.language, {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: zone(hass),
  });
}

function fmtDayTime(hass, iso) {
  return new Date(iso).toLocaleString(hass?.locale?.language, {
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: zone(hass),
  });
}

function localInput(hass, iso) {
  if (!iso) return "";
  const parts = new Intl.DateTimeFormat("sv-SE", {
    timeZone: zone(hass),
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(iso));
  return parts.replace(" ", "T").slice(0, 16);
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

function num(value, digits = 0) {
  return value == null || Number.isNaN(value) ? "–" : Number(value).toFixed(digits);
}

function stateOf(hass, entityId) {
  return entityId ? hass.states[entityId] : undefined;
}

function slotHours(slots) {
  if (slots.length < 2) return 0.25;
  return (Date.parse(slots[1].start) - Date.parse(slots[0].start)) / 3_600_000;
}

function segments(modes, end) {
  return modes.map((m, i) => ({
    ...m,
    from: Date.parse(m.start),
    to: i + 1 < modes.length ? Date.parse(modes[i + 1].start) : end,
  }));
}

class EosBridgeBase extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = undefined;
    this._error = undefined;
    this._loaded = 0;
  }

  setConfig(config) {
    this._config = config || {};
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first || Date.now() - this._loaded > REFRESH_MS) this._load();
    else if (!this._editing()) this._render();
  }

  connectedCallback() {
    this._timer = setInterval(() => this._load(), REFRESH_MS);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  _editing() {
    const active = this.shadowRoot.activeElement;
    return active && ["INPUT", "BUTTON"].includes(active.tagName);
  }

  async _load() {
    if (!this._hass) return;
    this._loaded = Date.now();
    try {
      const msg = { type: "ha_eos/overview" };
      if (this._config.entry_id) msg.entry_id = this._config.entry_id;
      this._data = await this._hass.callWS(msg);
      this._error = undefined;
    } catch (err) {
      this._error = err?.code === "not_loaded" ? text(this._hass).notLoaded : err?.message;
    }
    if (!this._editing()) this._render();
  }

  getCardSize() {
    return 5;
  }
}

class EosBridgePlanCard extends EosBridgeBase {
  static getStubConfig() {
    return { hours: 24 };
  }

  _render() {
    const t = text(this._hass);
    const data = this._data;
    let body;
    if (this._error) body = `<div class="error">${esc(this._error)}</div>`;
    else if (!data) body = "";
    else if (!data.slots.length) body = `<div class="muted">${t.noPlan}</div>`;
    else body = this._chart(data, t);
    const sub = data?.generated_at
      ? `${t.updated} ${fmtTime(this._hass, data.generated_at)}` +
        (data.total_costs != null ? ` · ${t.costs} ${num(data.total_costs, 2)} ${esc(data.currency)}` : "")
      : "";
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>
      <div class="head"><div class="title">${esc(this._config.title || t.plan)}</div>
      <div class="sub">${sub}</div></div>${body}</ha-card>`;
    this._bindTooltip(data, t);
  }

  _window(data) {
    const now = Date.parse(data.now);
    const hours = Number(this._config.hours) || 24;
    const slots = data.slots.filter((s) => Date.parse(s.start) + slotHours(data.slots) * 3.6e6 > now);
    const shown = slots.slice(0, Math.max(1, Math.round(hours / slotHours(data.slots))));
    return { now, slots: shown };
  }

  _chart(data, t) {
    const { now, slots } = this._window(data);
    const W = 600, H = 200, L = CHART_LEFT, R = 40, T = 8, B = 22;
    const h = slotHours(data.slots);
    const start = Date.parse(slots[0].start);
    const end = Date.parse(slots[slots.length - 1].start) + h * 3.6e6;
    const x = (ms) => L + ((ms - start) / (end - start)) * (W - L - R);
    const kw = (wh) => (wh ?? 0) / h / 1000;
    const maxKw = Math.max(1, ...slots.map((s) => Math.max(kw(s.pv_wh), kw(s.load_wh), kw(s.grid_import_wh))));
    const prices = slots.map((s) => (s.price ?? 0) * 100);
    const pMin = Math.floor(Math.min(...prices) - 1), pMax = Math.ceil(Math.max(...prices) + 1);
    const yKw = (v) => T + (1 - v / maxKw) * (H - T - B);
    const yPrice = (v) => T + (1 - (v - pMin) / (pMax - pMin || 1)) * (H - T - B);
    const ySoc = (v) => T + (1 - v / 100) * (H - T - B);
    const xs = (s) => x(Date.parse(s.start));
    const xe = (s) => x(Date.parse(s.start) + h * 3.6e6);

    const pv = slots.map((s) => `<rect x="${xs(s)}" y="${yKw(kw(s.pv_wh))}" width="${xe(s) - xs(s)}"
      height="${H - B - yKw(kw(s.pv_wh))}" fill="#f4b400" opacity="0.45"/>`).join("");
    const loadPath = slots.map((s, i) => `${i ? "L" : "M"}${xs(s)},${yKw(kw(s.load_wh))}H${xe(s)}`).join("");
    const pricePath = slots.map((s, i) => `${i ? "L" : "M"}${xs(s)},${yPrice((s.price ?? 0) * 100)}H${xe(s)}`).join("");
    const storages = data.devices.filter((d) => slots.some((s) => s.soc?.[d.id] != null));
    const socPaths = storages.map((d, n) => {
      const pts = slots.filter((s) => s.soc?.[d.id] != null).map((s, i) => `${i ? "L" : "M"}${xe(s)},${ySoc(s.soc[d.id])}`).join("");
      return `<path d="${pts}" fill="none" stroke="${SERIES_COLORS[n % SERIES_COLORS.length]}" stroke-width="2" stroke-dasharray="5 3"/>`;
    }).join("");

    const ticks = [];
    const step = (end - start) / 3.6e6 > 12 ? 6 : 3;
    for (const s of slots) {
      const d = new Date(s.start);
      const hour = Number(d.toLocaleString("en-GB", { hour: "2-digit", hour12: false, timeZone: zone(this._hass) }));
      const minute = Number(d.toLocaleString("en-GB", { minute: "2-digit", timeZone: zone(this._hass) }));
      if (minute === 0 && hour % step === 0) {
        ticks.push(`<line x1="${xs(s)}" x2="${xs(s)}" y1="${T}" y2="${H - B}" stroke="var(--divider-color)"/>
          <text x="${xs(s)}" y="${H - 6}" font-size="10" text-anchor="middle" fill="var(--secondary-text-color)">${fmtTime(this._hass, s.start)}</text>`);
      }
    }
    const axis = `<text x="${L - 4}" y="${T + 8}" font-size="10" text-anchor="end" fill="var(--secondary-text-color)">${num(maxKw, 1)} kW</text>
      <text x="${W - R + 4}" y="${T + 8}" font-size="10" fill="#1a73e8">${pMax} ct</text>
      <text x="${W - R + 4}" y="${H - B}" font-size="10" fill="#1a73e8">${pMin} ct</text>`;
    const nowX = now > start ? `<line x1="${x(now)}" x2="${x(now)}" y1="${T}" y2="${H - B}" stroke="var(--primary-color)" stroke-width="1.5"/>` : "";

    const bands = data.devices.filter((d) => d.modes.length).map((d) => {
      const segs = segments(d.modes, Date.parse(data.valid_until || slots[slots.length - 1].start))
        .filter((g) => g.to > start && g.from < end && MODE_COLORS[g.mode] !== "transparent");
      const rects = segs.map((g) => {
        const charging = d.kind === "vehicle";
        const opacity = charging ? 0.35 + 0.65 * (g.factor ?? 1) : 0.85;
        const color = charging && g.mode === "IDLE" ? "transparent" : MODE_COLORS[g.mode] || "#bbb";
        return `<rect x="${x(Math.max(g.from, start))}" y="2" width="${Math.max(0, x(Math.min(g.to, end)) - x(Math.max(g.from, start)))}" height="14" rx="2" fill="${color}" opacity="${opacity}"><title>${esc(t.modes[g.mode] || g.mode)} ${g.factor != null ? Math.round(g.factor * 100) + " %" : ""}</title></rect>`;
      }).join("");
      return `<svg viewBox="0 0 ${W} 18" style="margin-top:2px"><text x="${L - 4}" y="13" font-size="10" text-anchor="end" fill="var(--secondary-text-color)">${esc(d.name.length > 11 ? d.name.slice(0, 10) + "…" : d.name)}</text>${rects}</svg>`;
    }).join("");

    const usedModes = new Set(data.devices.flatMap((d) => d.modes.map((m) => (d.kind === "vehicle" && m.mode !== "IDLE" ? "GRID_SUPPORT_IMPORT" : m.mode))));
    const legend = [
      `<span style="--c:#f4b400">${t.pv}</span>`,
      `<span style="--c:var(--secondary-text-color)">${t.load}</span>`,
      `<span style="--c:#1a73e8">${t.price}</span>`,
      ...storages.map((d, n) => `<span style="--c:${SERIES_COLORS[n % SERIES_COLORS.length]}">${esc(d.name)} ${t.soc}</span>`),
      ...[...usedModes].filter((m) => MODE_COLORS[m] && MODE_COLORS[m] !== "transparent").map((m) => `<span style="--c:${MODE_COLORS[m]}">${t.modes[m] || m}</span>`),
    ].join("");

    return `<svg id="chart" viewBox="0 0 ${W} ${H}">
      ${ticks.join("")}${pv}
      <path d="${loadPath}" fill="none" stroke="var(--secondary-text-color)" stroke-width="1.5"/>
      <path d="${pricePath}" fill="none" stroke="#1a73e8" stroke-width="2"/>
      ${socPaths}${axis}${nowX}<g id="tip" class="tip"></g></svg>
      ${bands}<div class="legend">${legend}</div>`;
  }

  _bindTooltip(data, t) {
    const svg = this.shadowRoot.getElementById("chart");
    if (!svg || !data) return;
    const { slots } = this._window(data);
    const h = slotHours(data.slots);
    const tip = svg.querySelector("#tip");
    const W = 600, L = CHART_LEFT, R = 40;
    const show = (ev) => {
      const box = svg.getBoundingClientRect();
      const px = ((ev.touches?.[0]?.clientX ?? ev.clientX) - box.left) / box.width * W;
      const i = Math.min(slots.length - 1, Math.max(0, Math.floor((px - L) / (W - L - R) * slots.length)));
      const s = slots[i];
      if (!s) return;
      const lines = [
        `${fmtTime(this._hass, s.start)}`,
        `${t.price} ${num((s.price ?? 0) * 100, 1)} ct`,
        `${t.pv} ${num((s.pv_wh ?? 0) / h / 1000, 1)} kW · ${t.load} ${num((s.load_wh ?? 0) / h / 1000, 1)} kW`,
        ...data.devices.filter((d) => s.soc?.[d.id] != null).map((d) => `${d.name} ${num(s.soc[d.id])} %`),
      ];
      const cx = L + (i + 0.5) / slots.length * (W - L - R);
      const bx = cx > W / 2 ? cx - 170 : cx + 8;
      tip.innerHTML = `<line x1="${cx}" x2="${cx}" y1="8" y2="178" stroke="var(--primary-text-color)" stroke-opacity="0.3"/>
        <rect x="${bx}" y="10" width="162" height="${lines.length * 14 + 8}" rx="4" fill="var(--card-background-color, #fff)" stroke="var(--divider-color)"/>
        ${lines.map((l, n) => `<text x="${bx + 6}" y="${24 + n * 14}" font-size="11" fill="var(--primary-text-color)">${esc(l)}</text>`).join("")}`;
    };
    svg.addEventListener("mousemove", show);
    svg.addEventListener("touchstart", show, { passive: true });
    svg.addEventListener("mouseleave", () => (tip.innerHTML = ""));
  }
}

class EosBridgeVehicleCard extends EosBridgeBase {
  static getStubConfig() {
    return {};
  }

  _vehicle() {
    const vehicles = this._data?.vehicles || [];
    return vehicles.find((v) => v.id === this._config.vehicle) || vehicles[0];
  }

  _render() {
    const t = text(this._hass);
    const hass = this._hass;
    const v = this._vehicle();
    if (this._error || !v) {
      const msg = this._error ? `<div class="error">${esc(this._error)}</div>` : "";
      this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${msg}</ha-card>`;
      return;
    }
    const e = v.entities;
    const soc = stateOf(hass, v.soc_entity);
    const plugged = stateOf(hass, v.plugged_entity);
    const limit = stateOf(hass, e.charge_limit);
    const oneOff = stateOf(hass, e.one_off);
    const oneOffAt = stateOf(hass, e.one_off_departure);
    const oneOffSoc = stateOf(hass, e.one_off_soc);
    const target = v.next_target
      ? `${fmtDayTime(hass, v.next_target.at)} → ${num(v.next_target.soc)} %${v.next_target.one_off ? ` (${t.oneOff})` : ""}`
      : t.noTarget;

    const device = this._data.devices.find((d) => d.id === v.id);
    const end = Date.parse(this._data.valid_until || this._data.now);
    const slots = this._data.slots;
    const h = slotHours(slots);
    const charging = segments(device?.modes || [], end)
      .filter((g) => g.mode === "GRID_SUPPORT_IMPORT" && (g.factor ?? 0) > 0 && g.to > Date.parse(this._data.now))
      .map((g) => {
        const inside = slots.filter((s) => Date.parse(s.start) >= g.from && Date.parse(s.start) < g.to);
        const price = inside.length ? inside.reduce((a, s) => a + (s.price ?? 0), 0) / inside.length * 100 : null;
        return `<li>${fmtDayTime(hass, new Date(g.from).toISOString())}–${fmtTime(hass, new Date(g.to).toISOString())} · ${num(g.factor * v.rated_power_w / 1000, 1)} kW · ${num(price, 1)} ct</li>`;
      });
    const merged = charging.length ? `<ul>${charging.join("")}</ul>` : `<div class="muted">${t.noCharging}</div>`;

    const admin = hass.user?.is_admin;
    const plan = v.weekly_plan || {};
    const rows = WEEKDAYS.map((day, i) => `<tr><td>${t.days[i]}</td>
      <td><input type="time" data-day="${day}" data-field="time" value="${esc((plan[`${day}_time`] || "").slice(0, 5))}" ${admin ? "" : "disabled"}></td>
      <td><input type="number" min="0" max="100" step="1" data-day="${day}" data-field="soc" value="${esc(plan[`${day}_soc`] ?? "")}" ${admin ? "" : "disabled"}> %</td></tr>`).join("");
    const extra = (this._config.extra_entities || []).map((id) => this._extraRow(id)).join("");

    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>
      <div class="head"><div class="title">${esc(this._config.title || v.name)}</div>
        <div class="sub">${plugged ? (plugged.state === "on" ? t.plugged : t.unplugged) : ""}</div></div>
      <div class="row"><div><div class="big">${soc && !Number.isNaN(parseFloat(soc.state)) ? `${num(parseFloat(soc.state))} %` : "–"}</div><div class="sub">${t.soc}</div></div>
        <div style="text-align:right"><div>${esc(target)}</div><div class="sub">${t.nextTarget}</div></div></div>
      ${extra ? `<div class="section">${extra}</div>` : ""}
      <div class="section"><h3>${t.charging}</h3>${merged}</div>
      <div class="section">
        <div class="row"><label>${t.chargeLimit}</label>
          <input type="range" min="0" max="100" step="5" id="limit" value="${esc(limit?.state ?? 100)}">
          <span>${esc(limit?.state ?? "–")} %</span></div>
      </div>
      <div class="section"><h3>${t.oneOffTarget}</h3>
        <div class="row"><label>${t.active}</label><input type="checkbox" id="oneoff" ${oneOff?.state === "on" ? "checked" : ""}></div>
        <div class="row"><label>${t.departure}</label><input type="datetime-local" id="oneoffat" value="${esc(localInput(hass, oneOffAt?.state && oneOffAt.state !== "unknown" ? oneOffAt.state : null))}"></div>
        <div class="row"><label>${t.target}</label><span><input type="number" min="0" max="100" step="1" id="oneoffsoc" value="${esc(oneOffSoc?.state ?? "")}"> %</span></div>
      </div>
      <div class="section"><h3>${t.weeklyPlan}</h3><div class="help">${t.weeklyHelp}</div>
        <table>${rows}</table>
        <div class="row"><label>${t.cheapPrice}</label><span><input type="number" min="0" max="200" step="0.1" id="cheap" value="${esc(v.cheap_price_ct_kwh ?? "")}" ${admin ? "" : "disabled"}> ct/kWh</span></div>
        <div class="help">${t.cheapHelp}</div>
        <div class="row"><span class="sub" id="status">${admin ? "" : t.adminOnly}</span>
          <button id="save" ${admin ? "" : "disabled"}>${t.save}</button></div>
      </div></ha-card>`;
    this._bind(v, t);
  }

  _extraRow(id) {
    const s = stateOf(this._hass, id);
    if (!s) return `<div class="row"><label>${esc(id)}</label><span class="error">?</span></div>`;
    const name = esc(s.attributes.friendly_name || id);
    const domain = id.split(".")[0];
    const unit = esc(s.attributes.unit_of_measurement || "");
    if (["input_number", "number"].includes(domain)) {
      return `<div class="row"><label>${name}</label><span><input type="number" data-extra="${esc(id)}"
        min="${esc(s.attributes.min ?? "")}" max="${esc(s.attributes.max ?? "")}" step="${esc(s.attributes.step ?? "any")}"
        value="${esc(s.state)}"> ${unit}</span></div>`;
    }
    if (["input_boolean", "switch"].includes(domain)) {
      return `<div class="row"><label>${name}</label><input type="checkbox" data-toggle="${esc(id)}" ${s.state === "on" ? "checked" : ""}></div>`;
    }
    return `<div class="row"><label>${name}</label><span>${esc(s.state)} ${unit}</span></div>`;
  }

  _bind(v, t) {
    const root = this.shadowRoot;
    const call = (domain, service, data) => this._hass.callService(domain, service, data);
    const e = v.entities;
    root.getElementById("limit")?.addEventListener("change", (ev) =>
      call("number", "set_value", { entity_id: e.charge_limit, value: Number(ev.target.value) }));
    root.getElementById("oneoff")?.addEventListener("change", (ev) =>
      call("switch", ev.target.checked ? "turn_on" : "turn_off", { entity_id: e.one_off }));
    root.getElementById("oneoffat")?.addEventListener("change", (ev) => {
      if (ev.target.value) call("datetime", "set_value", { entity_id: e.one_off_departure, datetime: ev.target.value.replace("T", " ") + ":00" });
    });
    root.getElementById("oneoffsoc")?.addEventListener("change", (ev) =>
      call("number", "set_value", { entity_id: e.one_off_soc, value: Number(ev.target.value) }));
    root.querySelectorAll("[data-extra]").forEach((input) => input.addEventListener("change", (ev) =>
      call(ev.target.dataset.extra.split(".")[0], "set_value", { entity_id: ev.target.dataset.extra, value: Number(ev.target.value) })));
    root.querySelectorAll("[data-toggle]").forEach((input) => input.addEventListener("change", (ev) =>
      call(ev.target.dataset.toggle.split(".")[0], ev.target.checked ? "turn_on" : "turn_off", { entity_id: ev.target.dataset.toggle })));
    root.getElementById("save")?.addEventListener("click", async () => {
      const plan = {};
      root.querySelectorAll("[data-day]").forEach((input) => {
        const key = `${input.dataset.day}_${input.dataset.field}`;
        plan[key] = input.value === "" ? null : input.dataset.field === "soc" ? Number(input.value) : `${input.value}:00`;
      });
      const cheap = root.getElementById("cheap").value;
      const status = root.getElementById("status");
      const msg = { type: "ha_eos/vehicle/update", vehicle: v.id, weekly_plan: plan, cheap_price_ct_kwh: cheap === "" ? null : Number(cheap) };
      if (this._data.entry_id) msg.entry_id = this._data.entry_id;
      try {
        await this._hass.callWS(msg);
        status.className = "sub";
        status.textContent = t.saved;
        setTimeout(() => this._load(), 3000);
      } catch (err) {
        status.className = "error";
        status.textContent = err?.message || String(err);
      }
    });
  }

  getCardSize() {
    return 9;
  }
}

class EosBridgeStatisticsCard extends EosBridgeBase {
  static getStubConfig() {
    return { period: "day" };
  }

  setConfig(config) {
    super.setConfig(config);
    this._period = this._period || this._config.period || "day";
  }

  async _load() {
    await super._load();
    await this._loadStatistics();
  }

  async _loadStatistics() {
    const stats = this._data?.statistics;
    if (!stats?.grid_meter) return;
    const now = new Date();
    const start = new Date(now);
    if (this._period === "month") {
      start.setMonth(start.getMonth() - ((Number(this._config.months) || 12) - 1), 1);
    } else {
      start.setDate(start.getDate() - ((Number(this._config.days) || 14) - 1));
    }
    start.setHours(0, 0, 0, 0);
    const ids = [stats.grid_meter, stats.grid_cost, stats.savings, stats.feed_in_revenue,
      ...stats.vehicles.flatMap((v) => [v.meter, v.charging_cost, v.charging_savings])].filter(Boolean);
    try {
      this._stats = await this._hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        statistic_ids: ids,
        period: this._period,
        types: ["change"],
        units: { energy: "kWh" },
      });
      this._statsError = undefined;
    } catch (err) {
      this._statsError = err?.message || String(err);
    }
    if (!this._editing()) this._render();
  }

  _series(id) {
    const map = new Map();
    for (const row of (id && this._stats?.[id]) || []) {
      const start = typeof row.start === "number" ? row.start : Date.parse(row.start);
      map.set(start, row.change ?? 0);
    }
    return map;
  }

  _label(ms) {
    const opts = this._period === "month"
      ? { month: "short", timeZone: zone(this._hass) }
      : { day: "numeric", month: "numeric", timeZone: zone(this._hass) };
    return new Date(ms).toLocaleDateString(this._hass?.locale?.language, opts);
  }

  _render() {
    const t = text(this._hass);
    const stats = this._data?.statistics;
    const currency = esc(this._data?.currency || "");
    let body = "";
    if (this._error) body = `<div class="error">${esc(this._error)}</div>`;
    else if (this._statsError) body = `<div class="error">${esc(this._statsError)}</div>`;
    else if (stats && !stats.grid_meter) body = `<div class="muted">${t.noMeter}</div>`;
    else if (stats && this._stats) body = this._content(t, stats, currency);
    const tabs = ["day", "month"].map((p) => `<button data-period="${p}" ${this._period === p ? "disabled" : ""}>${p === "day" ? t.byDay : t.byMonth}</button>`).join(" ");
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>
      <div class="head"><div class="title">${esc(this._config.title || t.statistics)}</div><div>${tabs}</div></div>
      ${body}</ha-card>`;
    this.shadowRoot.querySelectorAll("[data-period]").forEach((b) => b.addEventListener("click", () => {
      this._period = b.dataset.period;
      this._stats = undefined;
      this._render();
      this._loadStatistics();
    }));
  }

  _content(t, stats, currency) {
    const energy = this._series(stats.grid_meter);
    const cost = this._series(stats.grid_cost);
    const savings = this._series(stats.savings);
    const feedIn = this._series(stats.feed_in_revenue);
    const keys = [...new Set([...energy.keys(), ...cost.keys(), ...savings.keys()])].sort((a, b) => a - b);
    if (!keys.length) return `<div class="muted">${t.noData}</div>`;
    const sum = (m) => [...m.values()].reduce((a, b) => a + b, 0);

    const W = 600, H = 170, L = 40, B = 18, T = 8;
    const values = keys.flatMap((k) => [cost.get(k) ?? 0, savings.get(k) ?? 0]);
    const max = Math.max(0.01, ...values), min = Math.min(0, ...values);
    const y = (v) => T + (max - v) / (max - min) * (H - T - B);
    const slot = (W - L) / keys.length, bar = Math.min(18, slot * 0.38);
    const bars = keys.map((k, i) => {
      const x0 = L + i * slot + slot / 2;
      const c = cost.get(k) ?? 0, s = savings.get(k) ?? 0;
      const e = energy.get(k);
      const tip = `${this._label(k)}: ${t.gridCost} ${num(c, 2)} ${currency}, ${t.savings} ${num(s, 2)} ${currency}` +
        (e ? `, ${num(e, 1)} kWh, ${num(c / e * 100, 1)} ct/kWh` : "");
      const label = keys.length <= 16 || i % 2 === 0
        ? `<text x="${x0}" y="${H - 4}" font-size="10" text-anchor="middle" fill="var(--secondary-text-color)">${esc(this._label(k))}</text>` : "";
      return `<g><title>${esc(tip)}</title>
        <rect x="${x0 - bar - 1}" y="${y(Math.max(c, 0))}" width="${bar}" height="${Math.abs(y(c) - y(0))}" fill="#4c8bf5"/>
        <rect x="${x0 + 1}" y="${y(Math.max(s, 0))}" width="${bar}" height="${Math.abs(y(s) - y(0))}" fill="${s >= 0 ? "#2e9d5b" : "#db4437"}"/>
        ${label}</g>`;
    }).join("");
    const axis = `<line x1="${L}" x2="${W}" y1="${y(0)}" y2="${y(0)}" stroke="var(--divider-color)"/>
      <text x="${L - 4}" y="${y(max) + 8}" font-size="10" text-anchor="end" fill="var(--secondary-text-color)">${num(max, 2)}</text>
      ${min < 0 ? `<text x="${L - 4}" y="${y(min)}" font-size="10" text-anchor="end" fill="var(--secondary-text-color)">${num(min, 2)}</text>` : ""}`;

    const totalEnergy = sum(energy), totalCost = sum(cost);
    const rows = [
      [t.gridEnergy, `${num(totalEnergy, 1)} kWh`],
      [t.gridCost, `${num(totalCost, 2)} ${currency}`],
      [t.avgPrice, totalEnergy > 0 ? `${num(totalCost / totalEnergy * 100, 1)} ct/kWh` : "–"],
      [t.savings, `${num(sum(savings), 2)} ${currency}`],
      ...(stats.feed_in_revenue ? [[t.feedIn, `${num(sum(feedIn), 2)} ${currency}`]] : []),
    ];
    const vehicles = stats.vehicles.map((v) => {
      const e = sum(this._series(v.meter)), c = sum(this._series(v.charging_cost));
      return `<div class="section"><h3>${esc(v.name)}</h3>
        <div class="row"><span>${t.charged}</span><span>${num(e, 1)} kWh</span></div>
        <div class="row"><span>${t.chargingCost}</span><span>${num(c, 2)} ${currency}</span></div>
        <div class="row"><span>${t.avgPrice}</span><span>${e > 0 ? `${num(c / e * 100, 1)} ct/kWh` : "–"}</span></div>
        <div class="row"><span>${t.chargingSavings}</span><span>${num(sum(this._series(v.charging_savings)), 2)} ${currency}</span></div></div>`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}">${axis}${bars}</svg>
      <div class="legend"><span style="--c:#4c8bf5">${t.gridCost}</span><span style="--c:#2e9d5b">${t.savings}</span></div>
      <div class="section"><h3>${t.total}</h3>${rows.map(([a, b]) => `<div class="row"><span>${a}</span><span>${b}</span></div>`).join("")}</div>
      ${vehicles}`;
  }
}

customElements.get("eos-bridge-plan-card") || customElements.define("eos-bridge-plan-card", EosBridgePlanCard);
customElements.get("eos-bridge-vehicle-card") || customElements.define("eos-bridge-vehicle-card", EosBridgeVehicleCard);
customElements.get("eos-bridge-statistics-card") || customElements.define("eos-bridge-statistics-card", EosBridgeStatisticsCard);

window.customCards = window.customCards || [];
for (const card of [
  { type: "eos-bridge-plan-card", name: "EOS Bridge plan", description: "Prices, PV, consumption, states of charge and modes planned by EOS." },
  { type: "eos-bridge-vehicle-card", name: "EOS Bridge vehicle", description: "Charge targets, weekly plan and planned charging of a vehicle." },
  { type: "eos-bridge-statistics-card", name: "EOS Bridge statistics", description: "Grid energy cost, savings and charging cost per day or month." },
]) {
  if (!window.customCards.some((c) => c.type === card.type)) window.customCards.push({ ...card, preview: false });
}
