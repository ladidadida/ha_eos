// Formatting helpers, styles and the base element of the cards.

const { TEXT } = await import(`./i18n.js${new URL(import.meta.url).search}`);

export const REFRESH_MS = 60_000;
export const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

export const STYLE = `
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
  .range { display: flex; align-items: center; gap: 6px; flex: 2; justify-content: flex-end; }
  .range input[type=range] { flex: 1; min-width: 60px; padding: 0; border: none; }
  .range input[type=range].empty { opacity: 0.4; }
  table { border-collapse: collapse; width: 100%; }
  td { padding: 2px 8px 2px 0; }
  td:first-child { width: 2.5em; }
  button { font: inherit; color: var(--text-primary-color, #fff);
    background: var(--primary-color); border: none; border-radius: 4px; padding: 6px 14px;
    cursor: pointer; }
  button[disabled] { opacity: 0.5; cursor: default; }
  ul { margin: 0; padding-left: 18px; }
  .error { color: var(--error-color, #db4437); }
  .outdated { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px;
    padding: 6px 10px; border-radius: 6px; background: var(--warning-color, #ffa600); color: var(--text-primary-color, #fff); }
  .tip { pointer-events: none; }
`;

export function text(hass) {
  const lang = (hass?.locale?.language || hass?.language || "en").split("-")[0];
  return TEXT[lang] || TEXT.en;
}

export function zone(hass) {
  return hass?.config?.time_zone;
}

export function fmtTime(hass, iso) {
  return new Date(iso).toLocaleTimeString(hass?.locale?.language, {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: zone(hass),
  });
}

export function fmtDayTime(hass, iso) {
  return new Date(iso).toLocaleString(hass?.locale?.language, {
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: zone(hass),
  });
}

export function localInput(hass, iso) {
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

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

export function num(value, digits = 0) {
  return value == null || Number.isNaN(value) ? "–" : Number(value).toFixed(digits);
}

export function stateOf(hass, entityId) {
  return entityId ? hass.states[entityId] : undefined;
}

export function niceTicks(max, count) {
  const raw = max / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((f) => f * mag).find((s) => s >= raw);
  const ticks = [];
  for (let v = 0; v <= max + 1e-9; v += step) ticks.push(Number(v.toFixed(6)));
  if (ticks[ticks.length - 1] < max) ticks.push(Number((ticks[ticks.length - 1] + step).toFixed(6)));
  return ticks;
}

export function slotHours(slots) {
  if (slots.length < 2) return 0.25;
  return (Date.parse(slots[1].start) - Date.parse(slots[0].start)) / 3_600_000;
}

export function segments(modes, end) {
  return modes.map((m, i) => ({
    ...m,
    from: Date.parse(m.start),
    to: i + 1 < modes.length ? Date.parse(modes[i + 1].start) : end,
  }));
}

export function rangeInput(attrs, value, { min = 0, max = 100, step = 1, unit = "%", disabled = false } = {}) {
  const empty = value === null || value === undefined || value === "" || Number.isNaN(Number(value));
  const off = disabled ? "disabled" : "";
  const limits = `min="${esc(min)}" max="${esc(max)}" step="${esc(step)}"`;
  return `<span class="range"><input type="range" ${limits} class="${empty ? "empty" : ""}"
    value="${esc(empty ? min : value)}" ${off}><input type="number" ${limits} ${attrs}
    value="${esc(empty ? "" : value)}" ${off}> ${esc(unit)}</span>`;
}

export function bindRangeInputs(root, card) {
  root.querySelectorAll(".range").forEach((pair) => {
    const [range, box] = pair.querySelectorAll("input");
    const done = () => (card._dragging = false);
    const copy = (type) => {
      box.value = range.value;
      range.classList.remove("empty");
      box.dispatchEvent(new Event(type, { bubbles: true }));
    };
    range.addEventListener("pointerdown", () => (card._dragging = true));
    range.addEventListener("pointerup", done);
    range.addEventListener("pointercancel", done);
    range.addEventListener("input", () => copy("input"));
    range.addEventListener("change", () => {
      done();
      copy("change");
    });
    box.addEventListener("input", () => {
      range.classList.toggle("empty", box.value === "");
      if (box.value !== "") range.value = box.value;
    });
  });
}

const LOADED = new URL(import.meta.url).searchParams.get("v");

function same(a, b) {
  return !!b && a.length === b.length && a.every((v, i) => v === b[i]);
}

export function setRange(box, value, card) {
  if (!box || box === card.shadowRoot.activeElement || card._dragging) return;
  const empty = value === null || value === undefined || value === "" || Number.isNaN(Number(value));
  box.value = empty ? "" : value;
  const range = box.parentElement?.querySelector("input[type=range]");
  if (!range) return;
  range.classList.toggle("empty", empty);
  if (!empty) range.value = value;
}

export function outdated(data, t) {
  if (!LOADED || !data?.version || data.version === LOADED) return "";
  return `<div class="outdated">${t.outdated} <button class="reload">${t.reload}</button></div>`;
}

export class EosBridgeBase extends HTMLElement {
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
    const locale = [hass.language, hass.locale, hass.config?.time_zone];
    const states = this._watched().map((id) => hass.states[id]);
    const localeChanged = !same(locale, this._localeKey);
    const statesChanged = !same(states, this._statesKey);
    this._localeKey = locale;
    this._statesKey = states;
    if (first || Date.now() - this._loaded > REFRESH_MS) this._load();
    else if (localeChanged || this._stale) this._draw();
    else if (statesChanged) this._live();
  }

  _watched() {
    return [];
  }

  _live() {}

  _draw() {
    if (this._editing()) {
      this._stale = true;
      return;
    }
    this._stale = false;
    this._render();
    this._live();
    this.shadowRoot.querySelector("button.reload")?.addEventListener("click", () => location.reload());
  }

  connectedCallback() {
    this._timer = setInterval(() => this._load(), REFRESH_MS);
    this._resize = new ResizeObserver(() => {
      if (this._drawnWidth && this._width() !== this._drawnWidth) this._draw();
    });
    this._resize.observe(this);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._resize?.disconnect();
  }

  _width() {
    return Math.max(280, Math.round((this.getBoundingClientRect().width || 632) - 32));
  }

  _editing() {
    const active = this.shadowRoot.activeElement;
    if (this._dragging) return true;
    return active?.tagName === "INPUT" && !["range", "checkbox"].includes(active.type);
  }

  async _fetch() {
    try {
      const msg = { type: "ha_eos/overview" };
      if (this._config.entry_id) msg.entry_id = this._config.entry_id;
      this._data = await this._hass.callWS(msg);
      this._error = undefined;
    } catch (err) {
      this._error = err?.code === "not_loaded" ? text(this._hass).notLoaded : err?.message;
    }
    const { now, ...rest } = this._data || {};
    const key = JSON.stringify([rest, this._error]);
    const changed = key !== this._dataKey;
    this._dataKey = key;
    return changed;
  }

  async _load() {
    if (!this._hass) return;
    this._loaded = Date.now();
    if ((await this._fetch()) || this._stale) this._draw();
  }

  getCardSize() {
    return 5;
  }
}
