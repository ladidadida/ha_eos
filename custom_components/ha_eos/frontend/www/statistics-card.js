// Grid energy cost, savings and charging per day or month.

const version = new URL(import.meta.url).search;
const { EosBridgeBase, STYLE, text, zone, esc, num } = await import(`./shared.js${version}`);

export class EosBridgeStatisticsCard extends EosBridgeBase {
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
