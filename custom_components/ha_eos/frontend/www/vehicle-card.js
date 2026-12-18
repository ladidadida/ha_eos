// Charge targets, weekly plan and planned charging of a vehicle.

const version = new URL(import.meta.url).search;
const { EosBridgeBase, WEEKDAYS, STYLE, text, fmtTime, fmtDayTime, localInput, esc, num, stateOf, slotHours, segments } = await import(`./shared.js${version}`);

export class EosBridgeVehicleCard extends EosBridgeBase {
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
    if (this._draftFor !== v.id) this._draft = {};
    this._draftFor = v.id;
    const draft = this._draft;
    const plan = v.weekly_plan || {};
    const field = (key, saved) => esc(key in draft ? draft[key] : saved);
    const rows = WEEKDAYS.map((day, i) => `<tr><td>${t.days[i]}</td>
      <td><input type="time" data-day="${day}" data-field="time" value="${field(`${day}_time`, (plan[`${day}_time`] || "").slice(0, 5))}" ${admin ? "" : "disabled"}></td>
      <td><input type="number" min="0" max="100" step="1" data-day="${day}" data-field="soc" value="${field(`${day}_soc`, plan[`${day}_soc`] ?? "")}" ${admin ? "" : "disabled"}> %</td></tr>`).join("");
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
          <span id="limitvalue">${esc(num(parseFloat(limit?.state)))} %</span></div>
      </div>
      <div class="section"><h3>${t.oneOffTarget}</h3>
        <div class="row"><label>${t.active}</label><input type="checkbox" id="oneoff" ${oneOff?.state === "on" ? "checked" : ""}></div>
        <div class="row"><label>${t.departure}</label><input type="datetime-local" id="oneoffat" value="${esc(localInput(hass, oneOffAt?.state && oneOffAt.state !== "unknown" ? oneOffAt.state : null))}"></div>
        <div class="row"><label>${t.target}</label><span><input type="number" min="0" max="100" step="1" id="oneoffsoc" value="${esc(oneOffSoc?.state ?? "")}"> %</span></div>
      </div>
      <div class="section"><h3>${t.weeklyPlan}</h3><div class="help">${t.weeklyHelp}</div>
        <table>${rows}</table>
        <div class="row"><label>${t.cheapPrice}</label><span><input type="number" min="0" max="200" step="0.1" id="cheap" value="${field("cheap", v.cheap_price_ct_kwh ?? "")}" ${admin ? "" : "disabled"}> ct/kWh</span></div>
        <div class="help">${t.cheapHelp}</div>
        <div class="row"><span class="${Object.keys(draft).length ? "error" : "sub"}" id="status">${!admin ? t.adminOnly : Object.keys(draft).length ? t.unsaved : ""}</span>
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
    const slider = root.getElementById("limit");
    slider?.addEventListener("pointerdown", () => (this._dragging = true));
    slider?.addEventListener("pointerup", () => (this._dragging = false));
    slider?.addEventListener("pointercancel", () => (this._dragging = false));
    slider?.addEventListener("input", (ev) => {
      root.getElementById("limitvalue").textContent = `${ev.target.value} %`;
    });
    slider?.addEventListener("change", (ev) => {
      this._dragging = false;
      call("number", "set_value", { entity_id: e.charge_limit, value: Number(ev.target.value) });
    });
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
    root.querySelectorAll("[data-day], #cheap").forEach((input) => input.addEventListener("input", (ev) => {
      const key = ev.target.id === "cheap" ? "cheap" : `${ev.target.dataset.day}_${ev.target.dataset.field}`;
      this._draft[key] = ev.target.value;
      const status = root.getElementById("status");
      status.className = "error";
      status.textContent = t.unsaved;
    }));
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
        this._draft = {};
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
