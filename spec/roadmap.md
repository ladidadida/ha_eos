# Roadmap

## Phase 0 – Foundations

- [x] Project from copier template, uv workspace with client + integration
- [x] EOS reference: `main`
- [x] Local EOS instance for testing (`scripts/eos-dev.sh`)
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
- [ ] Publish `eos-client` to PyPI and add it to the manifest `requirements`
- [ ] HACS release

## Later

- Home appliances, heat pumps
- Graphical site editor, custom visualization
- Historical import from the HA recorder
- Dynamic vehicle ↔ wallbox assignment (e.g. RFID tag)
- Charge target as energy (kWh) for vehicles without a reliable SoC: the SoC passed to EOS is the
  energy charged since plug-in (wallbox energy meter) over the capacity, the target the energy over
  the capacity
- Phase switching controlled by the integration
- Parameters of further providers (time-of-use windows, Solcast, VRM, …) from HA
- Apply instructions exactly at slot boundaries
- Additional operating modes (instant charging, PV surplus only, manual override)
