// Plan as stacked panels sharing one time axis: price, power, states of charge, device modes.

const version = new URL(import.meta.url).search;
const { EosBridgeBase, STYLE, text, zone, fmtTime, esc, num, niceTicks, slotHours, segments } = await import(`./shared.js${version}`);

const PRICE = "#257de0";
const PV = "#f2a600";
const LOAD = "var(--primary-text-color)";
const SOC_COLORS = ["#6a4ce2", "#00b894", "#f47230", "#ee7fac"];
const MODES = {
  SELF_CONSUMPTION: { fill: "#a9c8f0", ink: "#1b3a5c" },
  NON_EXPORT: { fill: "#c9c9c9", ink: "#303030" },
  FORCED_CHARGE: { fill: "#008a17", ink: "#ffffff" },
  GRID_SUPPORT_EXPORT: { fill: "#f47230", ink: "#ffffff" },
  GRID_SUPPORT_IMPORT: { fill: "#008a17", ink: "#ffffff" },
};

const L = 44, R = 48, GAP = 12, TITLE = 26, AXIS = 18;
const PANEL = { price: 64, power: 84, soc: 64 };
const BAND = 18;

const PLAN_STYLE = `
  .plot { position: relative; }
  .plot svg { margin-top: 4px; }
  .plot text { font-family: inherit; }
  .box { position: absolute; top: 0; pointer-events: none; display: none; z-index: 1;
    background: var(--card-background-color, #fff); color: var(--primary-text-color);
    border: 1px solid var(--divider-color); border-radius: 6px; padding: 6px 8px;
    font-size: 12px; line-height: 1.5; white-space: nowrap;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.15); }
  .box b { font-weight: 500; }
  .box i { display: inline-block; width: 8px; height: 8px; border-radius: 2px;
    margin-right: 6px; background: var(--c); }
`;

function stepPath(slots, xs, xe, y) {
  return slots.map((s, i) => `${i ? "L" : "M"}${xs(s).toFixed(1)},${y(s).toFixed(1)}H${xe(s).toFixed(1)}`).join("");
}

export class EosBridgePlanCard extends EosBridgeBase {
  static getStubConfig() {
    return { hours: 24 };
  }

  getCardSize() {
    return 7;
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
    this.shadowRoot.innerHTML = `<style>${STYLE}${PLAN_STYLE}</style><ha-card>
      <div class="head"><div class="title">${esc(this._config.title || t.plan)}</div>
      <div class="sub">${sub}</div></div>${body}</ha-card>`;
    this._bindTooltip(data, t);
  }

  _window(data) {
    const now = Date.parse(data.now);
    const h = slotHours(data.slots);
    const hours = Number(this._config.hours) || 24;
    const slots = data.slots.filter((s) => Date.parse(s.start) + h * 3.6e6 > now);
    const shown = slots.slice(0, Math.max(1, Math.round(hours / h)));
    return { now, h, slots: shown };
  }

  _layout(data, slots, W) {
    const scale = Math.min(1.6, Math.max(1, W / 700));
    const storages = data.devices.filter((d) => slots.some((s) => s.soc?.[d.id] != null));
    const banded = data.devices.filter((d) => d.modes.length);
    let y = 0;
    const panel = (height) => {
      const p = { title: y + 12, top: y + TITLE, bottom: y + TITLE + height };
      y = p.bottom + GAP;
      return p;
    };
    const price = panel(PANEL.price * scale);
    const power = panel(PANEL.power * scale);
    const soc = storages.length ? panel(PANEL.soc * scale) : null;
    const bands = banded.map((d) => {
      const b = { device: d, title: y + 12, top: y + 18 };
      y = b.top + BAND + 8;
      return b;
    });
    const axis = y + 4;
    return { storages, price, power, soc, bands, height: axis + AXIS - 4, axis };
  }

  _chart(data, t) {
    const { now, h, slots } = this._window(data);
    const W = this._width();
    this._drawnWidth = W;
    const lay = this._layout(data, slots, W);
    this._lay = lay;
    const start = Date.parse(slots[0].start);
    const end = Date.parse(slots[slots.length - 1].start) + h * 3.6e6;
    const x = (ms) => L + ((ms - start) / (end - start)) * (W - L - R);
    const xs = (s) => x(Date.parse(s.start));
    const xe = (s) => x(Date.parse(s.start) + h * 3.6e6);
    const kw = (wh) => (wh ?? 0) / h / 1000;
    const muted = "var(--secondary-text-color)";
    const grid = "var(--divider-color)";
    const label = (px, py, content, anchor = "end", color = muted) =>
      `<text x="${px}" y="${py}" font-size="11" text-anchor="${anchor}" fill="${color}">${content}</text>`;
    const swatch = (px, py, color, line) => line
      ? `<rect x="${px}" y="${py - 5}" width="12" height="2" rx="1" fill="${color}"/>`
      : `<rect x="${px}" y="${py - 8}" width="10" height="10" rx="2" fill="${color}"/>`;
    const title = (p, name, items = []) => {
      let px = L + 2;
      let out = `<text x="0" y="${p.title}" font-size="12" font-weight="500" fill="var(--primary-text-color)">${esc(name)}</text>`;
      px = Math.max(px, name.length * 7 + 16);
      for (const it of items) {
        out += swatch(px, p.title, it.color, it.line) + label(px + 16, p.title, esc(it.name), "start");
        px += 16 + it.name.length * 6.5 + 14;
      }
      return out;
    };
    const hGrid = (p, ticks, y, fmt) => ticks.map((v) =>
      `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="${grid}"/>${label(L - 6, y(v) + 4, fmt(v))}`).join("");

    const parts = [];

    const prices = slots.map((s) => (s.price ?? 0) * 100);
    const pLo = Math.max(0, Math.floor(Math.min(...prices) / 5) * 5);
    const pTicks = niceTicks(Math.max(...prices) - pLo, 2).map((v) => v + pLo);
    const pHi = pTicks[pTicks.length - 1];
    const yP = (v) => lay.price.bottom - ((v - pLo) / (pHi - pLo || 1)) * (lay.price.bottom - lay.price.top);
    parts.push(title(lay.price, `${t.price} (ct/kWh)`));
    parts.push(hGrid(lay.price, pTicks, yP, (v) => num(v)));
    parts.push(`<path d="${stepPath(slots, xs, xe, (s) => yP((s.price ?? 0) * 100))}" fill="none" stroke="${PRICE}" stroke-width="1.5" stroke-linejoin="round"/>`);
    const cheapest = slots.reduce((a, s) => ((s.price ?? 0) < (a.price ?? 0) ? s : a), slots[0]);
    const cx = (xs(cheapest) + xe(cheapest)) / 2;
    const cy = yP(cheapest.price * 100);
    const cheapText = `${t.cheapest} ${num(cheapest.price * 100, 1)} · ${fmtTime(this._hass, cheapest.start)}`;
    parts.push(`<circle cx="${cx}" cy="${cy}" r="3.5" fill="${PRICE}" stroke="var(--card-background-color, #fff)" stroke-width="1.5"/>`,
      label(W - R, lay.price.title, `● ${esc(cheapText)}`, "end", PRICE));

    const maxKw = Math.max(0.5, ...slots.map((s) => Math.max(kw(s.pv_wh), kw(s.load_wh))));
    const kTicks = niceTicks(maxKw, 2);
    const kHi = kTicks[kTicks.length - 1];
    const yK = (v) => lay.power.bottom - (v / kHi) * (lay.power.bottom - lay.power.top);
    parts.push(title(lay.power, `${t.power} (kW)`, [{ name: t.pv, color: PV }, { name: t.load, color: LOAD, line: true }]));
    parts.push(hGrid(lay.power, kTicks, yK, (v) => num(v, kHi < 3 ? 1 : 0)));
    const pvArea = `M${xs(slots[0])},${yK(0)}` + slots.map((s) => `L${xs(s).toFixed(1)},${yK(kw(s.pv_wh)).toFixed(1)}H${xe(s).toFixed(1)}`).join("") + `V${yK(0)}Z`;
    parts.push(`<path d="${pvArea}" fill="${PV}" fill-opacity="0.45"/>`);
    parts.push(`<path d="${stepPath(slots, xs, xe, (s) => yK(kw(s.load_wh)))}" fill="none" stroke="${LOAD}" stroke-opacity="0.75" stroke-width="1.5" stroke-linejoin="round"/>`);

    if (lay.soc) {
      const yS = (v) => lay.soc.bottom - (v / 100) * (lay.soc.bottom - lay.soc.top);
      const colors = lay.storages.map((_, n) => SOC_COLORS[n % SOC_COLORS.length]);
      parts.push(title(lay.soc, `${t.soc} (%)`, lay.storages.map((d, n) => ({ name: d.name, color: colors[n], line: true }))));
      parts.push(hGrid(lay.soc, [0, 50, 100], yS, (v) => v));
      const ends = [];
      lay.storages.forEach((d, n) => {
        const pts = slots.filter((s) => s.soc?.[d.id] != null);
        const path = pts.map((s, i) => `${i ? "L" : "M"}${xe(s).toFixed(1)},${yS(s.soc[d.id]).toFixed(1)}`).join("");
        parts.push(`<path d="${path}" fill="none" stroke="${colors[n]}" stroke-width="1.5" stroke-linejoin="round"/>`);
        const last = pts[pts.length - 1];
        if (last) ends.push({ y: yS(last.soc[d.id]), value: last.soc[d.id] });
      });
      ends.sort((a, b) => a.y - b.y);
      for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 12);
      ends.forEach((e) => parts.push(label(W - R + 6, e.y + 4, `${num(e.value)} %`, "start", "var(--primary-text-color)")));
    }

    const until = Date.parse(data.valid_until || slots[slots.length - 1].start);
    for (const b of lay.bands) {
      const d = b.device;
      parts.push(`<text x="0" y="${b.title}" font-size="12" font-weight="500" fill="var(--primary-text-color)">${esc(d.name)}</text>`);
      parts.push(`<rect x="${L}" y="${b.top}" width="${W - L - R}" height="${BAND}" rx="4" fill="${grid}" fill-opacity="0.5"/>`);
      const vehicle = d.kind === "vehicle";
      const segs = segments(d.modes, until)
        .filter((g) => g.to > start && g.from < end && g.mode !== "IDLE")
        .map((g) => ({ ...g, mode: vehicle ? "GRID_SUPPORT_IMPORT" : g.mode }));
      if (!segs.length) {
        parts.push(label(L + 8, b.top + 13, esc(vehicle ? t.noCharging : t.modes.IDLE), "start"));
        continue;
      }
      for (const g of segs) {
        const x0 = x(Math.max(g.from, start)) + 1;
        const x1 = x(Math.min(g.to, end)) - 1;
        const style = MODES[g.mode] || MODES.NON_EXPORT;
        const name = t.modes[g.mode] || g.mode;
        const factor = vehicle && g.factor != null && g.factor < 1 ? ` ${Math.round(g.factor * 100)} %` : "";
        parts.push(`<rect x="${x0}" y="${b.top}" width="${Math.max(1, x1 - x0)}" height="${BAND}" rx="4" fill="${style.fill}"/>`);
        const caption = name + factor;
        if (x1 - x0 > caption.length * 6.2 + 10) {
          parts.push(`<text x="${x0 + 6}" y="${b.top + 13}" font-size="11" fill="${style.ink}">${esc(caption)}</text>`);
        }
      }
    }

    const top = lay.price.top;
    const bottom = lay.bands.length ? lay.bands[lay.bands.length - 1].top + BAND : (lay.soc || lay.power).bottom;
    const step = (end - start) / 3.6e6 > 12 ? 6 : 3;
    const ticks = [];
    for (const s of slots) {
      const d = new Date(s.start);
      const hour = Number(d.toLocaleString("en-GB", { hour: "2-digit", hour12: false, timeZone: zone(this._hass) }));
      const minute = Number(d.toLocaleString("en-GB", { minute: "2-digit", timeZone: zone(this._hass) }));
      if (minute === 0 && hour % step === 0) {
        ticks.push(`<line x1="${xs(s)}" x2="${xs(s)}" y1="${top}" y2="${bottom}" stroke="${grid}" stroke-dasharray="2 3"/>`
          + label(xs(s), lay.axis + 10, fmtTime(this._hass, s.start), "middle"));
      }
    }
    const nowLine = now > start
      ? `<line x1="${x(now)}" x2="${x(now)}" y1="${top}" y2="${bottom}" stroke="var(--primary-color)" stroke-width="1"/>`
      : "";

    this._geom = { W, x, start, end, top, bottom };
    return `<div class="plot"><svg id="chart" viewBox="0 0 ${W} ${lay.height}" width="${W}" height="${lay.height}">
      ${ticks.join("")}${parts.join("")}${nowLine}
      <line id="cross" y1="${top}" y2="${bottom}" stroke="var(--primary-text-color)" stroke-opacity="0.35" visibility="hidden"/>
      <rect id="hit" x="${L}" y="0" width="${W - L - R}" height="${lay.height}" fill="transparent"/>
      </svg><div class="box" id="box"></div></div>`;
  }

  _bindTooltip(data, t) {
    const svg = this.shadowRoot.getElementById("chart");
    if (!svg || !data) return;
    const { h, slots } = this._window(data);
    const box = this.shadowRoot.getElementById("box");
    const cross = svg.querySelector("#cross");
    const { W, x } = this._geom;
    const until = Date.parse(data.valid_until || slots[slots.length - 1].start);
    const modeAt = (d, ms) => segments(d.modes, until).find((g) => g.from <= ms && ms < g.to);
    const show = (ev) => {
      const rect = svg.getBoundingClientRect();
      const px = ((ev.touches?.[0]?.clientX ?? ev.clientX) - rect.left) / rect.width * W;
      const i = Math.min(slots.length - 1, Math.max(0, Math.floor((px - L) / (W - L - R) * slots.length)));
      const s = slots[i];
      if (!s) return;
      const ms = Date.parse(s.start);
      const cx = (x(ms) + x(ms + h * 3.6e6)) / 2;
      cross.setAttribute("x1", cx);
      cross.setAttribute("x2", cx);
      cross.setAttribute("visibility", "visible");
      const row = (color, content) => `<div>${color ? `<i style="--c:${color}"></i>` : ""}${content}</div>`;
      const socs = this._lay.storages.map((d, n) => s.soc?.[d.id] != null
        ? row(SOC_COLORS[n % SOC_COLORS.length], `${esc(d.name)} <b>${num(s.soc[d.id])} %</b>`) : "");
      const modes = data.devices.filter((d) => d.modes.length).map((d) => {
        const g = modeAt(d, ms);
        if (!g) return "";
        const mode = d.kind === "vehicle" && g.mode !== "IDLE" ? "GRID_SUPPORT_IMPORT" : g.mode;
        return row(MODES[mode]?.fill, `${esc(d.name)}: ${esc(t.modes[mode] || mode)}`);
      });
      box.innerHTML = [
        `<div><b>${fmtTime(this._hass, s.start)} – ${fmtTime(this._hass, new Date(ms + h * 3.6e6).toISOString())}</b></div>`,
        row(PRICE, `${t.price} <b>${num((s.price ?? 0) * 100, 1)} ct/kWh</b>`),
        row(PV, `${t.pv} <b>${num((s.pv_wh ?? 0) / h / 1000, 2)} kW</b>`),
        row(LOAD, `${t.load} <b>${num((s.load_wh ?? 0) / h / 1000, 2)} kW</b>`),
        ...socs,
        ...modes,
      ].join("");
      box.style.display = "block";
      const scale = rect.width / W;
      const left = cx * scale + 12;
      box.style.left = `${left + box.offsetWidth > rect.width ? cx * scale - box.offsetWidth - 12 : left}px`;
      box.style.top = `${this._lay.price.top * scale}px`;
    };
    const hide = () => {
      box.style.display = "none";
      cross.setAttribute("visibility", "hidden");
    };
    svg.addEventListener("mousemove", show);
    svg.addEventListener("touchstart", show, { passive: true });
    svg.addEventListener("touchmove", show, { passive: true });
    svg.addEventListener("mouseleave", hide);
  }
}
