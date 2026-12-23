# Roadmap

## Phase 0 – Foundations

- [x] Project from copier template, uv workspace with client + integration
- [x] EOS reference: `main`
- [x] Local EOS instance for testing (`scripts/eos-dev.sh`, Docker)
- [x] EOS client: health, version check, read/write config

## Phase 1 – Read and observe

- [x] Config flow: connection to EOS
- [x] Fetch plan and solution, expose as HA entities
- [x] Optimization status, plan age, EOS warnings

## Phase 2 – Site model and measurements

- [x] Subentries for inverters, batteries and vehicles, options for grid and meters
- [x] Write static device parameters to EOS (integration owns the devices)
- [x] Push meter readings, pass SoC and plug state with each run
- [x] Trigger energy management runs (interval, plug change, button)

## Phase 3 – Execution

- [x] Shadow mode: show planned actuator commands
- [x] Wallbox subentry (vehicle assignment, actuators)
- [x] Battery and wallbox control
- [x] Validation, plan expiry, fallback

## Phase 4 – Operation

- [x] User targets: charge target, departure time
- [x] EOS settings from HA (horizon, slot size, forecast providers)
- [x] PV planes, tariff, feed-in tariff and yearly consumption from HA
- [x] Publish `eos-client` to PyPI and add it to the manifest `requirements`
- [x] HACS release

## Next

- [x] Review event-triggered runs (plug, target, SoC correction, button): the interval run should
  nearly suffice; keep immediate runs only where a user waits for a reaction
- [x] Remove the built-in vehicle SoC correction in favor of a documented HA helper recipe
  (manual SoC, base SoC and energy set by automations, template sensor adding wallbox energy)
- [x] EOS upstream issues found in operation: a failing forecast provider no longer aborts the
  run, failed runs report their cause and the log API filters work (all fixed in EOS v0.4.1)
- [ ] Report to EOS: Forecast.Solar is asked again on every run after HTTP 429 (failures not
  cached, `Retry-After` ignored)
- [x] Rewrite a wallbox's setpoints when a vehicle is plugged in (go-e resets its force state on
  unplugging)
- [ ] Vehicle preconditioning: release the wallbox for a configurable time before each departure
  of the weekly plan and the one-off target, so the car heats or cools from the grid instead of
  its battery; plan that energy as load, not as charge
- [x] Change the EOS address after setup (reconfigure), e.g. to the app's internal host name
- [ ] Relative cheap charging instead of a fixed price: charge beyond the targets when power is at
  least X % cheaper than the average price of the last days (from the statistics), so the setting
  survives seasons and tariff changes; with its own on/off switch
- [x] Select the EOS battery profile for batteries and vehicles (`generic-ev` from EOS 0.4.2)
- [ ] Report to EOS: cost per battery mode switch, like the start cost of heat sources
- [x] Charge now: full power up to a target SoC, bypassing the plan, optionally without
  discharging the house batteries; ends at the target, on unplugging or when turned off

## Phase 5 – Vehicle charge plans

The bridge passes EOS one target per vehicle (SoC by a deadline) and, optionally, a value for
energy above it; all plans below reduce to these two.

- [x] Cheap charging: energy up to the charge limit is worth X ct/kWh (`soc_value_steps`), so EOS
  also charges whenever grid power (with losses) or PV surplus costs less
- [x] Weekly plan in the vehicle configuration: per weekday an optional time and target SoC; the
  next upcoming entry becomes `min_soc_percentage` and `min_soc_deadline_datetime` (a daily target
  is the same entry on every day; no entry means no target)
- [x] One-off target (date, time, SoC) with an on/off switch; the earliest upcoming target of the
  weekly plan and the one-off target is planned; the switch turns off once its time has passed
- [x] Weekly plan switch: pause the whole weekly plan (e.g. during a holiday) without losing it
- [x] Sensor showing the target currently passed to EOS (e.g. "Wed 07:30 → 100 %")
- [x] Replace the current charge target number and daily departure time

## Phase 6 – User interface

Settings stay in the configuration forms; everyday control and insight move into the HA frontend.
Everything adjustable stays an entity, so standard cards and automations keep working.

- [ ] EOS PV forecast in the HA Energy dashboard (energy platform `async_get_solar_forecast`)
- [x] Statistics sensors: grid energy cost, feed-in revenue, savings by timing, vehicle charging
  cost and price (long-term statistics)
- [x] Lovelace cards shipped with the integration (served and registered by it, no separate
  install): vehicle (weekly plan, one-off target, price limit, planned charging; optional extra
  entities such as the user's own SoC helpers), plan (prices, PV, SoC and modes for the horizon)
- [x] Statistics card (costs and savings per day and month)
- [x] Dashboard template in the README
- [x] Plan card: EOS's forecast after the plan (scrollable, faded) and what the battery keeps for
  it
- [x] Uniform inputs on the cards: percentages as slider plus number field, prices and times as
  fields
- [ ] Sidebar panel as a native web component (`panel_custom`, no iframe) built from these cards;
  can be turned off in the options

## Later

- Home appliances, heat pumps
- Graphical site editor
- Historical import from the HA recorder
- Dynamic vehicle ↔ wallbox assignment (e.g. RFID tag)
- Phase switching controlled by the integration
- Parameters of further providers (time-of-use windows, VRM, …) from HA
- Additional operating modes (PV surplus only, manual override)
- Integrate device-specific battery profiles once EOS ships them (e.g. sonnenBatterie), e.g.
  suggest the profile matching a device
- Library of known devices (e.g. go-e, sonnenBatterie) with ready-made actuator mappings and
  their quirks, optional next to the generic entity mapping
