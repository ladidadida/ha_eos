// Plan: a summary line, then price, power and states of charge on one time axis, then device modes.

const version = new URL(import.meta.url).search;
const { EosBridgeBase, STYLE, text, zone, fmtTime, esc, num, niceTicks, slotHours, segments } = await import(`./shared.js${version}`);

const PRICE = "#257de0";
const PV = "#f2a600";
const LOAD = "var(--primary-text-color)";
const SOC_COLORS = ["#6a4ce2", "#00b894", "#f47230", "#ee7fac"];
const MODE_COLORS = {
  SELF_CONSUMPTION: "#257de0",
  NON_EXPORT: "#9e9e9e",
  FORCED_CHARGE: "#00a31a",
  GRID_SUPPORT_EXPORT: "#f47230",
  GRID_SUPPORT_IMPORT: "#00a31a",
};
const PANEL = { price: 72, power: 84, soc: 68 };
const BAND = 20, GAP = 16, HEAD = 20;

const PLAN_STYLE = `
  .facts { display: flex; flex-wrap: wrap; gap: 4px 20px; margin: 10px 0 2px; font-size: 13px;
    color: var(--secondary-text-color); }
  .facts b { color: var(--primary-text-color); font-weight: 500; }
  .facts i { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px;
    background: var(--c); }
  .plot { position: relative; }
  .plot svg { margin-top: 6px; overflow: visible; }
  .box { position: absolute; top: 0; pointer-events: none; display: none; z-index: 1;
    background: var(--card-background-color, #fff); color: var(--primary-text-color);
    border: 1px solid var(--divider-color); border-radius: 8px; padding: 6px 10px;
    font-size: 12px; line-height: 1.6; white-space: nowrap;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2); }
  .box b { font-weight: 500; }
  .box i { display: inline-block; width: 8px; height: 8px; border-radius: 2px;
    margin-right: 6px; background: var(--c); }
`;

function merge(segs, vehicle) {
  const out = [];
  for (const g of segs) {
    const mode = vehicle ? (g.mode === "IDLE" ? "IDLE" : "GRID_SUPPORT_IMPORT") : g.mode;
    const last = out[out.length - 1];
    if (last && last.mode === mode && last.to === g.from) last.to = g.to;
    else out.push({ from: g.from, to: g.to, mode });
  }
  return out;
}

function kwOf(wh, h) {
  return (wh ?? 0) / h / 1000;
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
    else body = this._facts(data, t) + this._chart(data, t);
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
    const start = Date.parse(shown[0].start);
    const end = Date.parse(shown[shown.length - 1].start) + h * 3.6e6;
    return { now, h, slots: shown, start, end };
  }

  _plans(data, start, end) {
    const until = Date.parse(data.valid_until || data.slots[data.slots.length - 1].start);
    return data.devices.filter((d) => d.modes.length).map((d) => {
      const vehicle = d.kind === "vehicle";
      const segs = merge(segments(d.modes, until), vehicle)
        .filter((g) => g.to > start && g.from < end)
        .map((g) => ({ ...g, from: Math.max(g.from, start), to: Math.min(g.to, end) }));
      return { device: d, vehicle, segs };
    });
  }

  _facts(data, t) {
    const { now, slots, start, end } = this._window(data);
    const hass = this._hass;
    const current = slots.find((s) => Date.parse(s.start) <= now) || slots[0];
    const cheapest = slots.reduce((a, s) => ((s.price ?? Infinity) < (a.price ?? Infinity) ? s : a), slots[0]);
    const time = (ms) => fmtTime(hass, new Date(ms).toISOString());
    const items = [
      `<span>${t.priceNow} <b>${num((current.price ?? 0) * 100, 1)} ct</b></span>`,
      `<span>${t.cheapest} <b>${fmtTime(hass, cheapest.start)}</b> · ${num((cheapest.price ?? 0) * 100, 1)} ct</span>`,
    ];
    for (const p of this._plans(data, start, end)) {
      const name = esc(p.device.name);
      if (p.vehicle) {
        const charge = p.segs.find((g) => g.mode !== "IDLE");
        items.push(charge
          ? `<span><i style="--c:${MODE_COLORS.GRID_SUPPORT_IMPORT}"></i>${name}: <b>${t.modes.GRID_SUPPORT_IMPORT}</b> ${time(charge.from)}–${time(charge.to)}</span>`
          : `<span><i style="--c:var(--disabled-text-color, #999)"></i>${name}: ${t.noCharging}</span>`);
        continue;
      }
      const [first, next] = p.segs;
      if (!first) continue;
      const mode = t.modes[first.mode] || first.mode;
      items.push(`<span><i style="--c:${MODE_COLORS[first.mode] || "#999"}"></i>${name}: <b>${esc(mode)}</b>${next ? ` ${t.until} ${time(first.to)}, ${t.then} ${esc(t.modes[next.mode] || next.mode)}` : ""}</span>`);
    }
    return `<div class="facts">${items.join("")}</div>`;
  }

  _layout(data, plans, wide) {
    const storages = data.devices.filter((d) => data.slots.some((s) => s.soc?.[d.id] != null));
    const head = wide ? 0 : HEAD;
    let y = 6;
    const panel = (height) => {
      const p = { head: y + 12, top: y + head, bottom: y + head + height };
      y = p.bottom + GAP;
      return p;
    };
    const price = panel(PANEL.price);
    const power = panel(PANEL.power);
    const soc = storages.length ? panel(PANEL.soc) : null;
    const bands = plans.map((p) => {
      const b = { ...p, head: y + 12, top: y + (wide ? 0 : 18) };
      y = b.top + BAND + 10;
      return b;
    });
    return { storages, price, power, soc, bands, axis: y + 2, height: y + 20 };
  }

  _chart(data, t) {
    const { h, slots, start, end } = this._window(data);
    const W = this._width();
    this._drawnWidth = W;
    const wide = W >= 520;
    const L = wide ? 132 : 34, R = wide ? 44 : 36;
    const plans = this._plans(data, start, end);
    const lay = this._layout(data, plans, wide);
    this._lay = lay;
    const x = (ms) => L + ((ms - start) / (end - start)) * (W - L - R);
    const xs = (s) => x(Date.parse(s.start));
    const xe = (s) => x(Date.parse(s.start) + h * 3.6e6);
    const kw = (wh) => kwOf(wh, h);
    const ink = "var(--primary-text-color)";
    const muted = "var(--secondary-text-color)";
    const grid = "var(--divider-color)";
    const txt = (px, py, content, { anchor = "start", color = muted, size = 11, weight = 400 } = {}) =>
      `<text x="${px}" y="${py}" font-size="${size}" font-weight="${weight}" text-anchor="${anchor}" fill="${color}">${content}</text>`;
    const key = (px, py, it) => (it.line
      ? `<rect x="${px}" y="${py - 5}" width="12" height="2.5" rx="1" fill="${it.color}"/>`
      : `<rect x="${px + 1}" y="${py - 9}" width="10" height="10" rx="2" fill="${it.color}" fill-opacity="0.6"/>`)
      + txt(px + 17, py, esc(wide && it.name.length > 14 ? `${it.name.slice(0, 13)}…` : it.name));
    const heading = (p, title, unit, items = []) => {
      if (wide) {
        return txt(0, p.top + 10, esc(title), { color: ink, size: 12, weight: 500 })
          + txt(0, p.top + 25, esc(unit))
          + items.map((it, i) => key(0, p.top + 44 + i * 16, it)).join("");
      }
      let out = txt(0, p.head, `${esc(title)} <tspan fill="${muted}" font-weight="400">${esc(unit)}</tspan>`, { color: ink, size: 12, weight: 500 });
      let px = title.length * 7 + unit.length * 6 + 18;
      for (const it of items) {
        out += key(px, p.head, it);
        px += 30 + it.name.length * 6.2;
      }
      return out;
    };
    const yGrid = (ticks, y, fmt) => ticks.map((v) =>
      `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="${grid}"/>`
      + txt(L - 6, y(v) + 4, fmt(v), { anchor: "end" })).join("");
    const steps = (y) => slots.map((s, i) => `${i ? "L" : "M"}${xs(s).toFixed(1)},${y(s).toFixed(1)}H${xe(s).toFixed(1)}`).join("");
    const parts = [];

    const prices = slots.map((s) => (s.price ?? 0) * 100);
    const pLo = Math.max(0, Math.floor(Math.min(...prices) / 5) * 5);
    const pTicks = niceTicks(Math.max(1, Math.max(...prices) - pLo), 2).map((v) => v + pLo);
    const pHi = pTicks[pTicks.length - 1];
    const yP = (v) => lay.price.bottom - ((v - pLo) / (pHi - pLo || 1)) * (lay.price.bottom - lay.price.top);
    const priceLine = steps((s) => yP((s.price ?? 0) * 100));
    parts.push(heading(lay.price, t.price, "ct/kWh"), yGrid(pTicks, yP, (v) => num(v)),
      `<path d="${priceLine}V${lay.price.bottom}H${L}Z" fill="${PRICE}" fill-opacity="0.08"/>`,
      `<path d="${priceLine}" fill="none" stroke="${PRICE}" stroke-width="1.5" stroke-linejoin="round"/>`);
    const cheapest = slots.reduce((a, s) => ((s.price ?? Infinity) < (a.price ?? Infinity) ? s : a), slots[0]);
    parts.push(`<circle cx="${(xs(cheapest) + xe(cheapest)) / 2}" cy="${yP((cheapest.price ?? 0) * 100)}" r="3.5" fill="${PRICE}" stroke="var(--card-background-color, #fff)" stroke-width="1.5"/>`);

    const kTicks = niceTicks(Math.max(0.5, ...slots.map((s) => Math.max(kw(s.pv_wh), kw(s.load_wh)))), 2);
    const kHi = kTicks[kTicks.length - 1];
    const yK = (v) => lay.power.bottom - (v / kHi) * (lay.power.bottom - lay.power.top);
    parts.push(heading(lay.power, t.power, "kW", [{ name: t.pv, color: PV }, { name: t.load, color: LOAD, line: true }]),
      yGrid(kTicks, yK, (v) => num(v, kHi < 3 ? 1 : 0)),
      `<path d="${steps((s) => yK(kw(s.pv_wh)))}V${yK(0)}H${L}Z" fill="${PV}" fill-opacity="0.5"/>`,
      `<path d="${steps((s) => yK(kw(s.load_wh)))}" fill="none" stroke="${LOAD}" stroke-opacity="0.8" stroke-width="1.5" stroke-linejoin="round"/>`);

    if (lay.soc) {
      const yS = (v) => lay.soc.bottom - (v / 100) * (lay.soc.bottom - lay.soc.top);
      const items = lay.storages.map((d, n) => ({ name: d.name, color: SOC_COLORS[n % SOC_COLORS.length], line: true }));
      parts.push(heading(lay.soc, t.soc, "%", items), yGrid([0, 50, 100], yS, (v) => v));
      const ends = [];
      lay.storages.forEach((d, n) => {
        const pts = slots.filter((s) => s.soc?.[d.id] != null);
        if (!pts.length) return;
        const path = pts.map((s, i) => `${i ? "L" : "M"}${xe(s).toFixed(1)},${yS(s.soc[d.id]).toFixed(1)}`).join("");
        parts.push(`<path d="${path}" fill="none" stroke="${items[n].color}" stroke-width="1.5" stroke-linejoin="round"/>`);
        const last = pts[pts.length - 1];
        ends.push({ y: yS(last.soc[d.id]), value: last.soc[d.id] });
      });
      ends.sort((a, b) => a.y - b.y);
      for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 13);
      ends.forEach((e) => parts.push(txt(W - R + 6, e.y + 4, `${num(e.value)} %`, { color: ink })));
    }

    for (const b of lay.bands) {
      const name = esc(wide && b.device.name.length > 16 ? `${b.device.name.slice(0, 15)}…` : b.device.name);
      parts.push(wide
        ? txt(0, b.top + 14, name, { color: ink, size: 12, weight: 500 })
        : txt(0, b.head, name, { color: ink, size: 12, weight: 500 }));
      parts.push(`<rect x="${L}" y="${b.top}" width="${W - L - R}" height="${BAND}" rx="4" fill="${grid}" fill-opacity="0.35"/>`);
      const active = b.segs.filter((g) => g.mode !== "IDLE");
      if (!active.length) {
        parts.push(txt(L + 8, b.top + 14, esc(b.vehicle ? t.noCharging : t.modes.IDLE)));
        continue;
      }
      for (const g of active) {
        const x0 = x(g.from) + 1, x1 = x(g.to) - 1;
        const color = MODE_COLORS[g.mode] || MODE_COLORS.NON_EXPORT;
        const caption = t.modes[g.mode] || g.mode;
        parts.push(`<rect x="${x0}" y="${b.top}" width="${Math.max(2, x1 - x0)}" height="${BAND}" rx="4" fill="${color}" fill-opacity="0.3"/>`,
          `<rect x="${x0}" y="${b.top}" width="3" height="${BAND}" rx="1.5" fill="${color}"/>`);
        if (x1 - x0 > caption.length * 6.5 + 14) parts.push(txt(x0 + 9, b.top + 14, esc(caption), { color: ink }));
      }
    }

    const top = lay.price.top;
    const bottom = lay.bands.length ? lay.bands[lay.bands.length - 1].top + BAND : (lay.soc || lay.power).bottom;
    const step = (end - start) / 3.6e6 > 12 ? (W < 400 ? 6 : 3) : 1;
    const ticks = [];
    for (const s of slots) {
      const d = new Date(s.start);
      const hour = Number(d.toLocaleString("en-GB", { hour: "2-digit", hour12: false, timeZone: zone(this._hass) }));
      const minute = Number(d.toLocaleString("en-GB", { minute: "2-digit", timeZone: zone(this._hass) }));
      if (minute !== 0 || hour % step !== 0) continue;
      const midnight = hour === 0;
      const label = midnight
        ? d.toLocaleDateString(this._hass?.locale?.language, { weekday: "short", timeZone: zone(this._hass) })
        : fmtTime(this._hass, s.start);
      ticks.push(`<line x1="${xs(s)}" x2="${xs(s)}" y1="${top}" y2="${bottom}" stroke="${grid}" ${midnight ? "" : 'stroke-dasharray="2 3"'}/>`
        + txt(xs(s), lay.axis + 12, esc(label), { anchor: "middle", color: midnight ? ink : muted, weight: midnight ? 500 : 400 }));
    }

    this._geom = { W, L, R, x };
    return `<div class="plot"><svg id="chart" viewBox="0 0 ${W} ${lay.height}" width="${W}" height="${lay.height}">
      ${ticks.join("")}${parts.join("")}
      <line id="cross" y1="${top}" y2="${bottom}" stroke="${ink}" stroke-opacity="0.35" visibility="hidden"/>
      <rect x="${L}" y="0" width="${W - L - R}" height="${lay.height}" fill="transparent"/>
      </svg><div class="box" id="box"></div></div>`;
  }

  _bindTooltip(data, t) {
    const svg = this.shadowRoot.getElementById("chart");
    if (!svg || !data) return;
    const { h, slots, start, end } = this._window(data);
    const box = this.shadowRoot.getElementById("box");
    const cross = svg.querySelector("#cross");
    const { W, L, R, x } = this._geom;
    const plans = this._plans(data, start, end);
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
      const modes = plans.map((p) => {
        const g = p.segs.find((seg) => seg.from <= ms && ms < seg.to);
        if (!g) return "";
        return row(MODE_COLORS[g.mode] || "var(--disabled-text-color, #999)", `${esc(p.device.name)}: ${esc(t.modes[g.mode] || g.mode)}`);
      });
      box.innerHTML = [
        `<div><b>${fmtTime(this._hass, s.start)}–${fmtTime(this._hass, new Date(ms + h * 3.6e6).toISOString())}</b></div>`,
        row(PRICE, `${t.price} <b>${num((s.price ?? 0) * 100, 1)} ct/kWh</b>`),
        row(PV, `${t.pv} <b>${num(kwOf(s.pv_wh, h), 2)} kW</b>`),
        row(LOAD, `${t.load} <b>${num(kwOf(s.load_wh, h), 2)} kW</b>`),
        ...socs,
        ...modes,
      ].join("");
      box.style.display = "block";
      const scale = rect.width / W;
      const left = cx * scale + 14;
      box.style.left = `${left + box.offsetWidth > rect.width ? cx * scale - box.offsetWidth - 14 : left}px`;
      box.style.top = `${this._lay.price.top * scale}px`;
    };
    const hide = () => {
      this._pointerX = undefined;
      box.style.display = "none";
      cross.setAttribute("visibility", "hidden");
    };
    svg.addEventListener("mousemove", (ev) => {
      this._pointerX = ev.clientX;
      show(ev);
    });
    svg.addEventListener("touchstart", show, { passive: true });
    svg.addEventListener("touchmove", show, { passive: true });
    svg.addEventListener("mouseleave", hide);
    this._hideTip = hide;
    if (!this._hostBound) {
      this._hostBound = true;
      this.addEventListener("mouseleave", () => this._hideTip?.());
      this.addEventListener("mousemove", (ev) => {
        if (!ev.composedPath().some((el) => el.id === "chart")) this._hideTip?.();
      });
    }
    if (this._pointerX !== undefined) show({ clientX: this._pointerX });
  }
}
