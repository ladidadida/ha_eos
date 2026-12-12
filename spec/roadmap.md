# Roadmap

## Phase 0 – Foundations

- [x] Project from copier template, uv workspace with client + integration
- [x] EOS reference: `main`
- [x] Local EOS instance for testing (`scripts/eos-dev.sh`)
- [x] EOS client: health, version check, read/write config

## Phase 1 – Read and observe

- [ ] Config flow: connection to EOS
- [ ] Fetch plan and solution, expose as HA entities
- [ ] Optimization status, plan age, EOS warnings

## Phase 2 – Site model and measurements

- [ ] Options flow: grid, inverters, batteries, vehicles, wallboxes with entity mapping
- [ ] Write static device parameters to EOS
- [ ] Push measurements (SoC, power, meter readings) to EOS
- [ ] Trigger energy management runs

## Phase 3 – Execution

- [ ] Shadow mode: show planned actuator commands
- [ ] Battery and wallbox control
- [ ] Validation, plan expiry, fallback

## Phase 4 – Operation

- [ ] User targets: charge target, departure time
- [ ] EOS settings from HA (horizon, slot size, forecast providers)
- [ ] Publish `eos-client` to PyPI and add it to the manifest `requirements`
- [ ] HACS release

## Later

- Home appliances, heat pumps
- Graphical site editor, custom visualization
- Historical import from the HA recorder
- Additional operating modes (instant charging, PV surplus only, manual override)
