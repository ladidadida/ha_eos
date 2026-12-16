# EOS Bridge

Home Assistant integration for [Akkudoktor EOS](https://github.com/Akkudoktor-EOS/EOS) (domain
`ha_eos`).
EOS optimizes batteries, electric vehicles and other loads; the integration provides measurements
from Home Assistant and executes the EOS schedules.

Unofficial community project, not developed or endorsed by Akkudoktor or the EOS project.

Status: pre-release, being tested. Design and roadmap are in [`spec/`](spec/).

Requires EOS ≥ v0.4.0 (OHMRAKEL42 optimizer). Development tracks EOS `main`.

## Setup

Everything EOS needs to plan is set in Home Assistant; nothing has to be configured in EOS itself.

1. Add the integration with the URL of EOS. Every form field has a help text.
2. Options of the integration:
   - Grid connection and meters. Meters are cumulative energy sensors (kWh), not power sensors (W).
   - EOS settings: horizon, time step, location, PV forecast and weather provider.
   - Tariff and consumption: fixed, dynamic (exchange price plus fees and VAT) or Tibber, the
     feed-in tariff and the yearly household consumption.
3. Add devices from the integration page:
   - **Inverter** for every PV inverter and every battery inverter. Its nominal power is the AC
     output from the type plate, not the module peak power in kWp.
   - **PV plane** for every roof area with its own orientation: kWp, tilt and orientation. Unless
     another provider is chosen, EOS calculates the PV forecast itself from Open-Meteo weather
     data (free, no account) and calibrates it with the inverter's PV production meter.
   - **Battery**, assigned to its own inverter. An AC coupled battery and a separate PV inverter
     are two inverters.
     Its wear cost per kWh keeps EOS from cycling it for small price differences, and a minimum
     mode duration keeps slow batteries from switching for single quarter hours.
   - **Electric vehicle** and its **wallbox**.
     If the car's state of charge is outdated when you plug in, set the vehicle's Corrected state of
     charge; it applies until the car reports a new value or is unplugged.
4. Nothing is controlled until a device's Control switch is turned on. Until then the Planned …
   sensors show what the integration would do. A wallbox needs a current or power setpoint; it is
   only written once Control is on.

The integration takes over the device configuration in EOS. Keep the EOS Home Assistant adapter
switched off.

## Layout

- `custom_components/ha_eos/`: the Home Assistant integration (domain `ha_eos`)
- `packages/eos-client/`: EOS REST client, independent of Home Assistant

## Development

```bash
uv sync
uv run bam ci-checks   # lint, format check, typecheck, tests
uv run bam format
```

Component tests need a running EOS (`EOS_URL`, default `http://127.0.0.1:8503`):

```bash
scripts/eos-dev.sh                                # EOS from ../EOS (EOS_SRC), data in .eos/
uv run python scripts/eos_demo_site.py --run      # 2 batteries, 2 EVs, offline forecasts
uv run bam test-component
```

The first optimization after an EOS update or with an empty `.eos/` compiles the optimizer with
numba (about 40 s); the compiled code is cached in `.eos/cache/numba`, later runs take seconds.
The live integration test overwrites the devices configured in that EOS.

A second test configures an EOS without prior configuration from Home Assistant alone and needs
internet access (Open-Meteo, Energy-Charts):

```bash
EOS_PORT=8504 EOS_DIR=$(mktemp -d) scripts/eos-dev.sh
EOS_FRESH_URL=http://127.0.0.1:8504 uv run bam --invalidate-cache test-component
```

Component tests are not cached reliably by bam, as they depend on the running EOS; use
`uv run bam --invalidate-cache test-component` to force a rerun.

`scripts/eos_demo_site.py --fixtures packages/eos-client/tests/fixtures` refreshes the recorded
EOS responses (trim `solution.json` afterwards).

After changing `bam.yaml`: `uv run bam --ci-output .github/workflows/ci.yml`.

## Releasing

Client and integration share one version. A tag `vX.Y.Z` publishes `eos-client` to PyPI (trusted
publishing, environment `pypi`) and then creates the GitHub release that HACS installs.

1. Set `version` to `X.Y.Z` and `requirements` to `["eos-client==X.Y.Z"]` in
   `custom_components/ha_eos/manifest.json`; `scripts/check_release.py vX.Y.Z` checks both.
2. Commit, tag `vX.Y.Z`, push the tag.

## Open questions

- Further triggers for re-optimization (after practical testing)
- Power groups beyond the grid connection

## References

- [EOS repository](https://github.com/Akkudoktor-EOS/EOS)
- [EOS server API](https://akkudoktor-eos.readthedocs.io/en/latest/akkudoktoreos/serverapi.html)
- [HA config flow](https://developers.home-assistant.io/docs/config_entries_config_flow_handler/)
- [HA selectors](https://www.home-assistant.io/docs/blueprint/selectors/)
