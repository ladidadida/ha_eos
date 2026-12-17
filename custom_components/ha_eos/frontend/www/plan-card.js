// Chart of the plan: prices, PV, consumption, states of charge and modes.

const version = new URL(import.meta.url).search;
const { EosBridgeBase, CHART_LEFT, MODE_COLORS, SERIES_COLORS, STYLE, text, zone, fmtTime, esc, num, slotHours, segments } = await import(`./shared.js${version}`);

export class EosBridgePlanCard extends EosBridgeBase {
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
