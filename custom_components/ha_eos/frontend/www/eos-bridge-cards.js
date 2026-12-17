// Lovelace cards of EOS Bridge, served by the integration. No build step, no dependencies.
// Modules are loaded with the version of the entry URL, so an update is never served from cache.

const version = new URL(import.meta.url).search;
const CARDS = [
  ["eos-bridge-plan-card", "plan-card.js", "EosBridgePlanCard", "EOS Bridge plan", "Prices, PV, consumption, states of charge and modes planned by EOS."],
  ["eos-bridge-vehicle-card", "vehicle-card.js", "EosBridgeVehicleCard", "EOS Bridge vehicle", "Charge targets, weekly plan and planned charging of a vehicle."],
  ["eos-bridge-statistics-card", "statistics-card.js", "EosBridgeStatisticsCard", "EOS Bridge statistics", "Grid energy cost, savings and charging cost per day or month."],
];

window.customCards = window.customCards || [];
for (const [type, , , name, description] of CARDS) {
  if (!window.customCards.some((c) => c.type === type)) {
    window.customCards.push({ type, name, description, preview: false });
  }
}

await Promise.all(CARDS.map(async ([type, file, className]) => {
  const module = await import(`./${file}${version}`);
  if (!customElements.get(type)) customElements.define(type, module[className]);
}));
