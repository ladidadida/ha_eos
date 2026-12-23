# Design

## Goal

EOS Bridge is a native Home Assistant integration that connects Akkudoktor EOS directly via REST
and replaces EVCC. EOS optimizes; Home Assistant provides measurements and configuration and
executes the EOS schedules through existing HA entities. Vendor-independent: no device protocols of our own.

Multiple devices per category (batteries, vehicles, inverters, …) are a core requirement.

## EOS backend

- The optimizer is **OHMRAKEL42**, the sole planner since EOS v0.4.0rc4 (2026-12-08). It plans all
  configured batteries, vehicles, inverters, home appliances and heat pumps together.
- Older versions (v0.3.0, v0.4.0rc3 with GENETIC/GENETIC0) handle only one device per category and
  are not supported. FLEET only existed on a branch that was never merged.
- **Minimum version: v0.4.0.** The client checks the version on connect; a development version
  (`<release>.dev<n>`) counts as its base release, following the EOS convention.
- EOS changes quickly. API assumptions are verified against a fixed reference
  version and re-checked on upgrades.
- EOS runs standalone (HA add-on or separate). The EOS-internal HA adapter is not needed.
- Setup suggests the URL of a started EOS app (add-on slug ending in `eos` or `eos-lb`, port
  8503, host name from the slug) found through the Supervisor, if it answers like EOS; otherwise
  `http://localhost:8503`. The app does not announce itself, so there is no discovery flow.
- The reconfigure flow changes only the URL (checked like at setup, same app suggestion shown);
  subentries and options stay, the entry reloads.

## Architecture

```mermaid
flowchart LR
    S[HA sensors] --> I[EOS integration]
    U[Config/Options flow] --> I
    I -->|configuration, measurements| E[EOS]
    E -->|plan, solution, forecasts| I
    I --> A[HA actuators]
    I --> D[Status and plan entities]
```

Layers, each depending only on the ones above it:

| Layer | Package | Responsibility |
|---|---|---|
| EOS client | `eos_client` | Typed REST client, no HA dependency |
| Domain | `ha_eos/domain/` | Pure logic without Home Assistant: site model, EOS configuration, charge targets, run schedule, commands from the plan, actuator values, pricing |
| Bridge | `ha_eos/bridge/` | Runtime in HA: building the site from the config entry, reading states, coordinator, runner, executor, statistics |
| Entities | `ha_eos/entities/` | Entity classes by topic (hub, plan, control, vehicle, statistics); the platform modules in `ha_eos/` only set them up |
| Flows | `ha_eos/flows/` | Options and device subentry flows with their fields; `config_flow.py` holds the hub flow |
| Frontend | `ha_eos/frontend/` | Websocket commands and the cards (`www/`) |

`domain/` and `const.py` import nothing from Home Assistant, the bridge, entities, flows or
frontend; a test enforces this.

## EOS API

| Purpose | Endpoint |
|---|---|
| Read/write configuration | `GET/PUT /v1/config`, `PUT /v1/config/{path}` |
| Measurements | `PUT /v1/measurement/value`, `…/series`, `…/data` |
| Trigger a run | `POST /v1/energy-management/run` (optional `soc`, `vehicle_available`, `changed_devices`, …) |
| Instructions | `GET /v1/energy-management/plan` |
| Time series, totals | `GET /v1/energy-management/optimization/solution` |
| Native solution | `GET /v1/energy-management/optimization/solution/OHMRAKEL42` |
| Forecasts | `/v1/prediction/*` |
| Health | `GET /v1/health` |

`POST /v1/optimize` and `POST /optimize` are not used (compatibility interfaces, one device per
category only).

Configuration is written per path. EOS settings not managed by the integration stay untouched.
`GET /v1/config` masks secrets, so the full configuration is never written back.

Errors come as RFC 7807 problem details (`title`, `detail`); unknown routes return HTML.

## Site model

| HA component | EOS | Notes |
|---|---|---|
| Grid connection | `devices.grid_connection` | Import/export limits |
| Inverter / PV | `devices.inverters.<id>` | Linked to a battery via `battery_id`; PV only without |
| Battery | `devices.batteries.<id>` | Needs exactly one inverter |
| Electric vehicle | `devices.electric_vehicles.<id>` | Next charge target and deadline, charge limit, value of energy above the target, availability |
| Wallbox | `devices.electric_vehicles.<id>` of its vehicle | Rated power and charge levels of the vehicle |
| Home appliance | `devices.home_appliances.<id>` | Later |
| Heat pump | `devices.heat_sources.<id>` | Later |

- The integration owns the devices in EOS: it writes `devices.inverters`, `devices.batteries`,
  `devices.electric_vehicles` and `devices.grid_connection` as a whole (a PUT on a device map
  replaces it). Devices configured directly in EOS are removed. Home appliances and heat sources
  stay untouched until the integration models them.
- Each device is a config subentry (`inverter`, `battery`, `vehicle`, `wallbox`). Its EOS device ID is derived
  from the name at creation and never changes.
- Device IDs of the integration are identical to the EOS device IDs.
- Vehicle and wallbox, as well as inverter and battery, are modeled separately. Initially a fixed
  vehicle ↔ wallbox assignment; the wallbox determines its vehicle, so a dynamic source (e.g. an
  RFID tag entity) can be added later. A vehicle has at most one wallbox.
- EOS has no wallbox. A wallbox shapes its vehicle in EOS instead: `max_charge_power_w` is the
  smaller of vehicle and wallbox maximum, and `charge_rates` are the powers the wallbox can set
  (whole amperes from minimum to maximum current at 230 V per phase; with automatic phase switching
  both the 1- and 3-phase ranges), so the plan contains only feasible levels. Level 1 is the maximum
  current, at which a weaker vehicle limits itself. A vehicle without wallbox keeps the EOS default
  levels.
- OHMRAKEL42 simulates PV per inverter; the forecast comes from EOS.
- EOS only supports a shared power limit at the grid connection. Arbitrary power groups cannot be
  mapped.
- No device limits of our own beyond what EOS imposes.

## Sensors and actuators

| Component | Inputs | Outputs |
|---|---|---|
| Grid | Grid power, import and export meters | — |
| PV | Production power, production meter | — |
| Household | Consumption meter | — |
| Battery | SoC | Grid charge power, discharge limit, discharge enable, PV charge enable, export power |
| Vehicle | SoC, plugged in | — |
| Wallbox | Connection state, charging power | Charging current and/or power setpoint, charge enable |

- Static parameters via HA configuration, dynamic values from the mapped entities.
- Meter readings go to EOS in kWh (`*_emr_keys`), battery power with EOS sign convention
  (charging negative).
- No transformations or calculations of our own. Deviating signs, units or vendor logic are handled
  with HA template entities, helpers or scripts. Standard unit conversion is done by the integration.

## Measurements and runs

- The integration triggers optimization runs with `POST /v1/energy-management/run`; this is the
  same planner as the EOS automatic run. It sets `ems.mode` to `PREDICTION`, so EOS keeps its
  forecasts fresh but does not plan on its own. Reason: automatic runs cannot know whether a
  vehicle is plugged in and treat every vehicle as always available.
- Runs happen on a configurable interval, when a vehicle is plugged in (its plug entity changes
  from off to on), when a charge target changes, on demand (button) and at setup. Sensor changes
  and unplugging do not trigger runs; the next interval run picks them up. Interval runs start 5 s after each multiple of the interval (counted from the Unix
  epoch, so 15 minutes means :00, :15, :30, :45), so every EOS slot starts with a fresh plan.
- Each run passes the SoC of every battery and vehicle with a mapped SoC entity (`soc`) and, for
  vehicles with a plug entity that are not plugged in, `vehicle_available` with `false` for every
  control slot (`horizon_hours * 3600 / interval_sec` values). Plugged in means available for the
  whole horizon.
- Plugged in comes from the wallbox's connection entity, else from the vehicle's plug entity. The
  wallbox state is live; vehicle cloud data can lag by half an hour.
- Outdated vehicle SoC is not corrected by the integration; the README describes a helper recipe
  (manual value, base SoC and energy set by automations, template sensor adding wallbox energy). The retired `Corrected
  state of charge` number is removed from the entity registry at setup.
- Before each run the meter readings (grid import, grid export, household load, PV production per
  inverter) are pushed as `PUT /v1/measurement/value` in kWh to measurement keys owned by the
  integration (`ha_eos-<meter>` ), which are registered in `measurement.*_emr_keys`.
- An unavailable entity is skipped; EOS then reports e.g. `battery_soc_missing`.
- Vehicle targets. EOS takes one target per vehicle; the integration passes the earliest upcoming
  of: the weekly plan (vehicle configuration, per weekday an optional departure time and target
  SoC; a daily target is the same entry every day; the restored `Weekly plan` switch, on by
  default, pauses it while off) and the one-off target (entities `One-off departure`, `One-off
  charge target`, `One-off target` switch; on a tie the one-off target wins; the switch turns off
  once its time has passed). It becomes `min_soc_percentage` and
  `min_soc_deadline_datetime`; without one both are 0 and None. `Charge limit` (%) is
  `max_soc_percentage`; the target never exceeds it. The optional cheap charging price X becomes
  `soc_value_steps` `[[limit, X]]`: energy up to the limit is worth X per kWh, so EOS also charges
  whenever that costs less. The `Next charge target` sensor shows the deadline and the SoC. The
  settings are written per path before each run when they changed (a raised limit before the
  target, a lowered one after it, as EOS rejects a target above the limit); a change of a target
  entity starts a run with the vehicle in `changed_devices`. The run request has no target
  fields. The retired `Charge target` number and `Departure time` entity are removed at setup.

## Plan execution

EOS delivers timestamped instructions per device (`resource_id`, `execution_time`,
`operation_mode_id`, `operation_mode_factor`). Slots are 15 or 60 minutes; the integration does not
assume a fixed resolution.

| Device | Modes | Factor |
|---|---|---|
| Battery | `IDLE`, `NON_EXPORT`, `SELF_CONSUMPTION`, `FORCED_CHARGE`, `GRID_SUPPORT_EXPORT` | Discharge ceiling, charge level or export level |
| Vehicle | `IDLE`, `GRID_SUPPORT_IMPORT` | Charge level relative to max charge power |
| Home appliance | `RUN`, `OFF` | — |

- The plan is executed as is; no additional optimization or PV surplus control. The one exception
  is Charge now, which the user turns on deliberately (see below).
- Invalid or unsupported instructions are not executed.
- A plan expires at `valid_until`. After that a defined fallback behavior applies; the last setpoint
  is not held.
- Shadow mode: instructions are computed and exposed as entities but not executed. Each battery and
  wallbox has a `Control` switch (restored, off by default); off is shadow mode.
- The active instruction becomes a command per device. Levels are factors of the configured rated
  power (`akkudoktoreos.optimization.solution`):

  | Mode | Grid charge | Discharge limit | PV charging | Export |
  |---|---|---|---|---|
  | `IDLE` | 0 | 0 | off | 0 |
  | `NON_EXPORT` | 0 | 0 | on | 0 |
  | `SELF_CONSUMPTION` | 0 | factor × max discharge | on | 0 |
  | `FORCED_CHARGE` | factor × max charge | 0 | on | 0 |
  | `GRID_SUPPORT_EXPORT` | 0 | max discharge | off | factor × max discharge |

  Grid charging is capped at the inverter's `max_ac_charge_power_w`, as in EOS. A vehicle's charge
  power is its level × its rated power in EOS. Other modes or factors outside 0–1 give no command.
- A wallbox takes its vehicle's charge power: 0 disables charging. Otherwise it charges with 3
  phases (1 for a 1-phase wallbox, or with automatic switching when the power fits one phase) at
  the whole amperes that do not exceed the power, within its current range; level 1 is the maximum
  current. A current setpoint, a power setpoint or both are configured; automatic phase switching
  is left to the wallbox and needs a power setpoint.
- EOS plans only what the configured actuators can execute: without a grid charge setpoint the
  inverter's `max_ac_charge_power_w` is written as 0, without a discharge limit setpoint
  `adapter_supports_discharge_limit` is false, without a PV charge switch `pv_charge_switchable`
  is false and without an export setpoint `grid_export_rates` is empty. Holding the battery
  (discharge 0) cannot be switched off in EOS; it needs a discharge limit or enable actuator.
- Actuators are HA entities only: `number`/`input_number` for setpoints, `switch`/`input_boolean`
  for enables. Vendor logic lives in HA template entities or helpers, not in the integration.
- Execution runs after every coordinator update (every minute; a slot change is applied up to a
  minute late) and when control is switched on. A value is written only when the entity's state
  differs (numbers: by more than half a step), converted to the entity's power unit, rounded to its
  step and capped at its maximum. A value below the entity's minimum or an unavailable entity is
  skipped with a warning. Switching control off leaves the last values in place.
- When a vehicle is plugged in (the wallbox's connected entity or the vehicle's plugged entity
  turns on), the next execution writes all setpoints of its wallbox regardless of their state:
  some wallboxes reset their settings on unplugging while a template entity still shows the old
  state (go-e: force state back to `neutral`).
- Within the first 2 minutes of an interval the executor writes nothing while the plan was
  generated before the interval started; the old plan's next slot may still be the one EOS is
  about to replace. Afterwards, or once a fresh plan arrives, it executes as usual.
- A battery's switches that turn off are written before its setpoints and those that turn on
  after them, so a setpoint reaches a device that only accepts it in a mode the switch selects.
- A wallbox without enable switch is stopped with setpoint 0.
- Charge now (per vehicle: `Charge now` and `Charge now from house battery` switches, `Charge now
  up to` number; restored): while on, the vehicle's wallbox gets full power instead of the plan's
  command. Unless the battery switch is on, every battery gets the plan's command without
  discharging or export (grid and PV charging stay) while the vehicle is plugged in or its plug
  state is unknown. It ends when the vehicle's SoC reaches the target (capped at the charge
  limit), when the vehicle is unplugged or when switched off; then the plan applies again and a
  run starts with the vehicle in `changed_devices`. Control switches still apply; the first two
  minutes of an interval delay it like any command.
- Battery wear: each battery's storage cost (ct/kWh, default 0) is written as
  `levelized_cost_of_storage_amt_kwh`, so EOS only cycles the battery when the price spread pays
  for it. EOS has no penalty for mode switches, and the executor follows every switch: holding a
  mode the plan has left would make the plan and the devices disagree.
- Battery profiles: battery and vehicle subentries select a profile from EOS's profile store
  (`GET /v1/profile/battery`, packaged and user profiles; a name may also be typed). The
  default is `generic-lfp` for a battery and `generic-ev`, else `generic-lfp`, for a vehicle. It
  is written as `battery_profile`; a subentry without a choice writes none, so EOS uses its
  default. The bridge does not create or edit profiles.
- Fallback while a controlled device has no valid command (no plan, plan expired, unsupported
  instruction): batteries self-consume (no grid charging, full discharge, PV charging, no export);
  each wallbox stops or charges at maximum current, as chosen in its configuration. While any
  controlled device falls back, a repair issue names the devices. The hub's `Fallback active`
  problem sensor is on while any device, controlled or not, has no valid command, so shadow mode
  shows a missing plan too; its attributes list all and the controlled devices. Both clear with
  the next valid plan. An unreachable EOS alone does not cause a fallback: the last plan stays
  valid until `valid_until`.
- `Warnings` is unknown without a plan. After three failed optimization runs in a row a repair
  issue shows the error and points to the EOS log, which alone has the cause (EOS answers a
  failed run with a generic 500); the next successful run clears it.
- Hardware protection remains authoritative; the integration does not replace it.

## Polling

The coordinator polls `/v1/health` and `/v1/energy-management/plan` every minute. Solution and
native solution are fetched only when the plan ID changes and kept only if the native solution
references that plan. Device entities are created per EOS device ID as devices appear in the
plan; batteries and vehicles get a planned state of charge.

## Operation

- Configuration via config flow, options flow and entity selectors. No custom frontend.
- HA is meant to be the only UI; EOS settings such as horizon, slot size and forecast providers are
  set from HA where possible.
- The options flow has a second step for EOS settings: horizon (`optimization/horizon_hours`), time
  step (`optimization/interval_sec`, 900 or 3600), the provider of `pvforecast` and `weather`
  (choices read from `<section>/providers` of the running EOS) and whether the HA location is
  written to `general/latitude` and `general/longitude`. Empty fields leave EOS unchanged.
- A third step sets tariff and consumption, written as provider parameters before the provider:
  - Tariff "configured in EOS" leaves `elecprice` and `elecfee` alone. "Fixed" writes one all-day
    window to `ElecPriceFixed` and clears `elecfee/provider`. "Dynamic" uses `ElecFeeFixed` with
    fees per kWh and VAT in percent, and the price provider of the chosen forecast beyond the
    published day-ahead prices: seasonal `ElecPriceEnergyCharts` (bidding zone, ETS) or
    weather-based `ElecPriceResidualLoad` (DE-LU only, ETS until its model is trained). "Tibber"
    writes the access token and clears `elecfee/provider`, as Tibber prices include fees.
  - Feed-in tariff: `FeedInTariffFixed`, one all-day window.
  - Yearly consumption: `LoadAkkudoktor`, or `LoadAkkudoktorAdjusted` when a household
    consumption meter is mapped.
  - Prices are entered in cents and written in currency units per kWh.
- PV planes are subentries (inverter, kWp, tilt, azimuth clockwise from north). They replace
  `pvforecast/planes`, with `inverter_paco` from the inverter's nominal power; without a chosen
  PV provider `PVForecastAkkudoktor` is set. With that provider the integration writes
  `akkudoktor/backend: local`: EOS computes the forecast with pvlib from Open-Meteo weather, needs
  neither api.akkudoktor.net nor an account and keeps the last forecast when an update fails
  (remote services failed in practice: api.akkudoktor.net outages, Forecast.Solar 429 that EOS
  retries on every run). `calibration_enabled` follows whether an inverter has a PV production
  meter. An optional API key (and site ID) is written to the chosen Forecast.Solar, Solcast or
  pvnode provider. No planes: `pvforecast` stays as configured in EOS.
- Status, current setpoints, plan, forecasts and user targets (charge limit, charge now, one-off
  target, next target) as native HA entities with `unique_id`.

- Statistics (`bridge/statistics.py`, pricing in `domain/pricing.py`): meter increments of the grid import meter, the grid export meter
  and each wallbox's energy meter are priced with the EOS price of the current slot
  (`elec_price_amt_kwh`, `feed_in_tariff_amt_kwh` of the solution's prediction). A time-weighted
  average of that price over the day (sampled with every coordinator update) is the market price.
  The savings sensors include the running value of the current day. At the first update of a new
  day each counter adds energy × market price − cost to its savings and moves today's energy and cost to its totals. A decreasing meter only resets the baseline;
  energy without a known price is not counted. State is stored with `Store` (saved delayed and
  on unload). Sensors exist only for configured meters: hub `Grid energy cost`, `Savings`,
  `Savings today`, `Average price paid today`, `Average market price today`, `Feed-in revenue`;
  per vehicle `Charging cost`, `Charging savings`, `Average charging price`.
- Cards: the integration serves `frontend/www/` at `/ha_eos/cards/`
  and registers it as a frontend module (only when `frontend` is loaded; the URL carries the
  version against caching). Plain web components without build step or dependencies:
  `eos-bridge-plan-card`, `eos-bridge-vehicle-card` and `eos-bridge-statistics-card`, one ES
  module each plus `shared.js` and `i18n.js`; the entry module imports them with its own version
  query, so an update is never served from the browser cache. Texts in
  English and German. The statistics card reads `recorder/statistics_during_period` (type
  `change`, period day or month) for the entities named in the overview's `statistics` block. They read
  the websocket command `ha_eos/overview` (plan slots with prices, PV, load, grid and SoC per
  storage; modes per device; vehicles with their entities, weekly plan and next target; the tail
  after the plan from the native solution's `terminal_value.tail_plan`: price, PV, load and the
  SoC of all house batteries combined, attributed to a battery only if there is one) every
  minute and change settings through the entities' services; `ha_eos/vehicle/update` writes the
  weekly plan and cheap charging price into the vehicle subentry, which reloads the entry. It
  needs the same right as the entities: control permission on the vehicle's one-off switch, so
  regular users may use it and read-only users may not.
- Card redraws: a card rebuilds its DOM only when the overview changed (ignoring `now`), the
  locale changed or its width changed, and not while an input has focus (then on the next
  update). Home Assistant's frequent `hass` updates only refresh the vehicle card's live values
  (SoC, plug, charge limit, charge now, one-off target, extra entities) in place, skipping a
  focused or dragged input. The overview carries the integration `version`; a card whose module version
  differs (browser still running old code after an update) shows a reload hint.