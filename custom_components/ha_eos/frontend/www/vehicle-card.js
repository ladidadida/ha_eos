// Charge targets, weekly plan and planned charging of a vehicle.

const version = new URL(import.meta.url).search;
const { EosBridgeBase, outdated, setRange, WEEKDAYS, STYLE, text, fmtTime, fmtDayTime, localInput, esc, num, stateOf, slotHours, segments, rangeInput, bindRangeInputs } = await import(`./shared.js${version}`);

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
      this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${outdated(this._data, t)}${msg}</ha-card>`;
      return;
    }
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

    if (this._draftFor !== v.id) this._draft = {};
    this._draftFor = v.id;
    const draft = this._draft;
    const plan = v.weekly_plan || {};
    const field = (key, saved) => esc(key in draft ? draft[key] : saved);
    const rows = WEEKDAYS.map((day, i) => `<tr><td>${t.days[i]}</td>
      <td><input type="time" data-day="${day}" data-field="time" value="${field(`${day}_time`, (plan[`${day}_time`] || "").slice(0, 5))}"></td>
      <td>${rangeInput(`data-day="${day}" data-field="soc"`, `${day}_soc` in draft ? draft[`${day}_soc`] : plan[`${day}_soc`])}</td></tr>`).join("");
    const extra = (this._config.extra_entities || []).map((id) => this._extraRow(id)).join("");

    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${outdated(this._data, t)}
      <div class="head"><div class="title">${esc(this._config.title || v.name)}</div>
        <div class="sub" id="plugged"></div></div>
      <div class="row"><div><div class="big" id="soc">–</div><div class="sub">${t.soc}</div></div>
        <div style="text-align:right"><div>${esc(target)}</div><div class="sub">${t.nextTarget}</div></div></div>
      ${extra ? `<div class="section">${extra}</div>` : ""}
      <div class="section"><h3>${t.charging}</h3>${merged}</div>
      <div class="section">
        <div class="row"><label>${t.chargeLimit}</label>
          ${rangeInput(`id="limit"`)}</div>
      </div>
      <div class="section"><h3>${t.chargeNow}</h3><div class="help">${t.chargeNowHelp}</div>
        <div class="row"><label>${t.active}</label><input type="checkbox" id="now"></div>
        <div class="row"><label>${t.target}</label>${rangeInput(`id="nowsoc"`)}</div>
        <div class="row"><label>${t.useBattery}</label><input type="checkbox" id="nowbattery"></div>
      </div>
      <div class="section"><h3>${t.oneOffTarget}</h3>
        <div class="row"><label>${t.active}</label><input type="checkbox" id="oneoff"></div>
        <div class="row"><label>${t.departure}</label><input type="datetime-local" id="oneoffat"></div>
        <div class="row"><label>${t.target}</label>${rangeInput(`id="oneoffsoc"`)}</div>
      </div>
      <div class="section"><h3>${t.weeklyPlan}</h3>
        <div class="row"><label>${t.active}</label><input type="checkbox" id="weekly"></div>
        <div class="help">${t.weeklyHelp}</div>
        <table>${rows}</table>
        <div class="row"><label>${t.cheapPrice}</label><span><input type="number" min="0" max="200" step="0.1" id="cheap" value="${field("cheap", v.cheap_price_ct_kwh ?? "")}"> ct/kWh</span></div>
        <div class="help">${t.cheapHelp}</div>
        <div class="row"><span class="${Object.keys(draft).length ? "error" : "sub"}" id="status">${Object.keys(draft).length ? t.unsaved : ""}</span>
          <button id="save"${Object.keys(draft).length ? "" : " disabled"}>${t.save}</button></div>
        <div class="help">${t.saveHelp}</div>
      </div></ha-card>`;
    this._bind(v, t);
  }

  _live() {
    const v = this._vehicle();
    if (this._error || !v) return;
    const root = this.shadowRoot;
    const hass = this._hass;
    const t = text(hass);
    const e = v.entities;
    const state = (id) => stateOf(hass, id)?.state;
    const plugged = state(v.plugged_entity);
    root.getElementById("plugged").textContent = plugged === undefined ? "" : plugged === "on" ? t.plugged : t.unplugged;
    const soc = parseFloat(state(v.soc_entity));
    root.getElementById("soc").textContent = Number.isNaN(soc) ? "–" : `${num(soc)} %`;
    setRange(root.getElementById("limit"), state(e.charge_limit), this);
    setRange(root.getElementById("oneoffsoc"), state(e.one_off_soc), this);
    root.getElementById("oneoff").checked = state(e.one_off) === "on";
    root.getElementById("weekly").checked = state(e.weekly_plan) !== "off";
    setRange(root.getElementById("nowsoc"), state(e.charge_now_soc), this);
    root.getElementById("now").checked = state(e.charge_now) === "on";
    root.getElementById("nowbattery").checked = state(e.charge_now_battery) === "on";
    const at = root.getElementById("oneoffat");
    if (at !== root.activeElement) {
      const value = state(e.one_off_departure);
      at.value = localInput(hass, value && value !== "unknown" ? value : null);
    }
    root.querySelectorAll("[data-extra]").forEach((box) => setRange(box, state(box.dataset.extra), this));
    root.querySelectorAll("[data-toggle]").forEach((box) => (box.checked = state(box.dataset.toggle) === "on"));
    root.querySelectorAll("[data-text]").forEach((span) => {
      const s = stateOf(hass, span.dataset.text);
      span.textContent = s ? `${s.state} ${s.attributes.unit_of_measurement || ""}`.trim() : "";
    });
  }

  _watched() {
    const v = this._vehicle();
    if (!v) return [];
    const e = v.entities;
    return [v.soc_entity, v.plugged_entity, e.charge_limit, e.one_off, e.one_off_departure, e.one_off_soc, e.weekly_plan,
      e.charge_now, e.charge_now_soc, e.charge_now_battery,
      ...(this._config.extra_entities || [])].filter(Boolean);
  }

  _extraRow(id) {
    const s = stateOf(this._hass, id);
    if (!s) return `<div class="row"><label>${esc(id)}</label><span class="error">?</span></div>`;
    const name = esc(s.attributes.friendly_name || id);
    const domain = id.split(".")[0];
    const unit = esc(s.attributes.unit_of_measurement || "");
    if (["input_number", "number"].includes(domain)) {
      const { min, max, step } = s.attributes;
      if (min === undefined || max === undefined) {
        return `<div class="row"><label>${name}</label><span><input type="number" data-extra="${esc(id)}"
          step="${esc(step ?? "any")}"> ${unit}</span></div>`;
      }
      return `<div class="row"><label>${name}</label>${rangeInput(`data-extra="${esc(id)}"`, null, { min, max, step: step ?? 1, unit: s.attributes.unit_of_measurement || "" })}</div>`;
    }
    if (["input_boolean", "switch"].includes(domain)) {
      return `<div class="row"><label>${name}</label><input type="checkbox" data-toggle="${esc(id)}"></div>`;
    }
    return `<div class="row"><label>${name}</label><span data-text="${esc(id)}"></span></div>`;
  }

  _bind(v, t) {
    const root = this.shadowRoot;
    const call = (domain, service, data) => this._hass.callService(domain, service, data);
    const e = v.entities;
    bindRangeInputs(root, this);
    root.getElementById("limit")?.addEventListener("change", (ev) =>
      call("number", "set_value", { entity_id: e.charge_limit, value: Number(ev.target.value) }));
    root.getElementById("oneoff")?.addEventListener("change", (ev) =>
      call("switch", ev.target.checked ? "turn_on" : "turn_off", { entity_id: e.one_off }));
    root.getElementById("weekly")?.addEventListener("change", (ev) =>
      call("switch", ev.target.checked ? "turn_on" : "turn_off", { entity_id: e.weekly_plan }));
    root.getElementById("oneoffat")?.addEventListener("change", (ev) => {
      if (ev.target.value) call("datetime", "set_value", { entity_id: e.one_off_departure, datetime: ev.target.value.replace("T", " ") + ":00" });
    });
    root.getElementById("oneoffsoc")?.addEventListener("change", (ev) =>
      call("number", "set_value", { entity_id: e.one_off_soc, value: Number(ev.target.value) }));
    root.getElementById("now")?.addEventListener("change", (ev) =>
      call("switch", ev.target.checked ? "turn_on" : "turn_off", { entity_id: e.charge_now }));
    root.getElementById("nowsoc")?.addEventListener("change", (ev) =>
      call("number", "set_value", { entity_id: e.charge_now_soc, value: Number(ev.target.value) }));
    root.getElementById("nowbattery")?.addEventListener("change", (ev) =>
      call("switch", ev.target.checked ? "turn_on" : "turn_off", { entity_id: e.charge_now_battery }));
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
      root.getElementById("save").disabled = false;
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
        root.getElementById("save").disabled = true;
        setTimeout(() => this._load(), 3000);
      } catch (err) {
        status.className = "error";
        status.textContent = err?.message || String(err);
      }
    });
  }

  getCardSize() {
    return 11;
  }
}
