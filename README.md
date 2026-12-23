# EOS Bridge

Home Assistant integration for [Akkudoktor EOS](https://github.com/Akkudoktor-EOS/EOS) (domain
`ha_eos`).
EOS optimizes batteries, electric vehicles and other loads; the integration provides measurements
from Home Assistant and executes the EOS schedules.

Unofficial community project, not developed or endorsed by Akkudoktor or the EOS project.

Status: pre-release, being tested. Design and roadmap are in [`spec/`](spec/).

Requires EOS ≥ v0.4.0 (OHMRAKEL42 optimizer); v0.4.1 is recommended, as it keeps planning when a
forecast provider fails. Development tracks EOS `main`.

## Setup

Everything EOS needs to plan is set in Home Assistant; nothing has to be configured in EOS itself.

1. Add the integration with the URL of EOS. Every form field has a help text. If the EOS app
   (add-on, e.g. from `Duetting/ha_eos_addon`) runs in Home Assistant, its address is filled in.
   The address can be changed later with *Reconfigure*; devices and settings stay. Home Assistant
   reaches the app under its internal host name (e.g. `http://ec9bffb2-eos:8503`), so the app's
   port does not need to be published to your network: clear it in the app's *Network* settings
   to keep the EOS API off the LAN.
2. Options of the integration:
   - Grid connection and meters. Meters are cumulative energy sensors (kWh), not power sensors (W).
   - EOS settings: horizon, time step, location, PV forecast and weather provider.
   - Tariff and consumption: fixed, dynamic (exchange price plus fees and VAT) or Tibber, the
     feed-in tariff and the yearly household consumption. For a dynamic tariff, EOS estimates the
     prices beyond the published day-ahead prices either from the pattern of past weeks or, in
     Germany, from the wind and solar forecast.
3. Add devices from the integration page:
   - **Inverter** for every PV inverter and every battery inverter. Its nominal power is the AC
     output from the type plate, not the module peak power in kWp.
   - **PV plane** for every roof area with its own orientation: kWp, tilt and orientation. Unless
     another provider is chosen, EOS calculates the PV forecast itself from Open-Meteo weather
     data (free, no account) and calibrates it with the inverter's PV production meter.
   - **Battery**, assigned to its own inverter. An AC coupled battery and a separate PV inverter
     are two inverters.
     Its wear cost per kWh keeps EOS from cycling it for small price differences.
     Battery and vehicle each pick one of the battery profiles of your EOS, which describe their
     power by temperature and state of charge and their losses: `generic-lfp` for home
     batteries, `generic-ev` for cars (EOS 0.4.2 and later). Own profiles are added in EOSdash
     under Profiles.
   - **Electric vehicle** and its **wallbox**. The vehicle's weekly plan says by when it needs
     which state of charge, e.g. Wednesday 07:30 and Saturday 09:00 100 %; the optional cheap
     charging price lets EOS charge beyond that whenever power is cheap. The Weekly plan switch
     pauses the plan, e.g. during a holiday, without losing it. For a single trip set
     the vehicle's one-off departure and charge target and turn on One-off target. To charge
     right away, turn on Charge now: the wallbox charges at full power up to Charge now up to
     (and the charge limit), bypassing the plan, and the house batteries do not discharge
     meanwhile unless Charge now from house battery is on. It ends at the target, on unplugging
     or when turned off, and EOS plans again. If the car
     reports its state of charge only now and then (cloud data), see
     [Vehicle state of charge](#vehicle-state-of-charge).
4. Nothing is controlled until a device's Control switch is turned on. Until then the Planned …
   sensors show what the integration would do. A wallbox needs a current or power setpoint; it is
   only written once Control is on.

### Enable switches

The integration reads an enable switch's state to decide whether to write it. A template switch
must therefore be on whenever the device may run, not only in the state the switch sets. Example
for a go-e charger, whose force state falls back to `neutral` (charging allowed) when the car is
unplugged:

```yaml
template:
  - switch:
      - name: "Wallbox charging allowed"
        state: "{{ not is_state('select.go_echarger_XXXXXX_frc', 'dont_charge') }}"
        turn_on:
          - action: select.select_option
            target: { entity_id: select.go_echarger_XXXXXX_frc }
            data: { option: charge }
        turn_off:
          - action: select.select_option
            target: { entity_id: select.go_echarger_XXXXXX_frc }
            data: { option: dont_charge }
```

When a vehicle is plugged in, the integration writes all setpoints of its wallbox again, so a
wallbox that reset itself is corrected right away.

### Batteries without "PV charging only"

EOS assumes a battery charges from PV surplus unless it discharges or charges from the grid
(`NON_EXPORT`, shown as "PV charging only"). Some batteries cannot do this: a sonnenBatterie in
manual mode charges exactly its setpoint and exports the surplus. Let the integration write its
grid charge power to a helper and set the battery's setpoint to whichever is larger, the helper or
the PV surplus:

```yaml
input_number:
  battery_grid_charge_eos:
    name: Battery grid charge EOS
    min: 0
    max: 3400
    step: 50
    unit_of_measurement: W

automation:
  - alias: "Battery: charge PV surplus in manual mode"
    mode: queued
    max: 3
    triggers:
      - trigger: state
        entity_id: [sensor.PRODUCTION, sensor.CONSUMPTION, input_number.battery_grid_charge_eos]
      - trigger: state
        entity_id: select.OPERATING_MODE
        to: manual
    conditions:
      - condition: state
        entity_id: select.OPERATING_MODE
        state: manual
    actions:
      - variables:
          target: >-
            {% set grid = states('input_number.battery_grid_charge_eos') | float(0) %}
            {% set surplus = states('sensor.PRODUCTION') | float(0)
                           - states('sensor.CONSUMPTION') | float(0) %}
            {{ ([[grid, surplus, 0] | max, 3400] | min / 100) | round(0, 'floor') | int * 100 }}
      - condition: template
        value_template: "{{ target != states('number.CHARGE_SETPOINT') | float(0) }}"
      - action: number.set_value
        target: { entity_id: number.CHARGE_SETPOINT }
        data: { value: "{{ target }}" }
```

The integration takes over the device configuration in EOS. Keep the EOS Home Assistant adapter
switched off.

## Dashboard cards

The integration ships its own cards; no separate install is needed. Add them to any dashboard
(Edit dashboard → Add card → search for "EOS Bridge") or in YAML:

```yaml
- type: custom:eos-bridge-plan-card
  hours: 24                      # optional, time span of the plan shown
  preview: true                  # optional, EOS's forecast after the plan (scrolls)
- type: custom:eos-bridge-vehicle-card
  vehicle: keks                  # optional, the vehicle's device ID; default: the first vehicle
  extra_entities:                # optional, e.g. your own SoC helpers
    - input_number.car_soc_manual
    - input_number.car_soc_base
- type: custom:eos-bridge-statistics-card
  period: day                    # optional, day or month
  days: 14                       # optional
  months: 12                     # optional
```

- **Plan**: a summary line (price now, cheapest time, what each device does next), then stacked
  panels on one time axis for the coming hours: price, PV forecast and consumption, planned states
  of charge, and a labelled bar per device with its planned modes. Hover or tap for all values of a
  quarter hour. After the plan, faded and scrollable, follows the forecast EOS used to decide what
  to keep in the battery for later (prices, PV, consumption, battery charge; no controls). When
  the battery keeps energy for that time, the summary says for when, e.g. "Battery keeps 36 % for
  Sun 17:00 · 40 ct".
- **Vehicle**: state of charge, next target and planned charging with its price; charge limit,
  charge now, one-off target and weekly plan can be changed directly on the card by every user
  who may control the vehicle's entities (not read-only users). Everything applies at once
  except the weekly plan's times and targets and the cheap price, which apply with "Save weekly
  plan".
  Percentages have a slider and a number field; extra `input_number` entities get the same.
- **Statistics**: grid energy cost and savings per day or month, with totals for the period and
  per vehicle (see [Statistics](#statistics); needs the meters described there).

## Statistics

With a grid import meter (options) the integration counts what grid energy cost at the price EOS
planned with, and what the timing saved:

- **Grid energy cost**: every kWh bought times the price of that quarter hour.
- **Savings**: per finished day, the energy bought times the day's average market price minus
  what it cost. Positive means you bought cheaper than an evenly spread consumption would have.
  **Savings today** is the running value of the current day; **Average price paid today** and
  **Average market price today** show both sides.
- **Feed-in revenue** with a grid export meter.
- Per vehicle, with the wallbox's charged energy meter: **Charging cost**, **Charging savings**
  and **Average charging price**. PV surplus counts at the grid price as well.

Savings of the current day are included as they accrue, so daily statistics show each day's
savings on that day. The counters are kept across restarts and recorded as long-term statistics, so they fit the
statistics graph and statistic cards.

## Vehicle state of charge

Many cars report their state of charge through a cloud service, often only every 30 minutes and
sometimes outdated when you plug in. The integration uses whatever sensor you give it, so build a
better one with Home Assistant helpers:

1. Helpers (Settings → Devices & services → Helpers):
   - Number `input_number.car_soc_manual`, 0–100 %, to type in the real state of charge.
   - Number `input_number.car_soc_base`, 0–100 %: the last known state of charge, from the car or
     typed in.
   - Number `input_number.car_soc_base_energy`, 0–200000 Wh: the wallbox energy at that moment.
2. Automations. Each one sets the base energy first and the base state of charge second; in
   between the sensor shows the old value without the energy charged since, never a value that is
   too high:
   - When the car's SoC sensor changes (not from or to `unknown`/`unavailable`): set the base
     energy to the wallbox's charged energy, then the base state of charge to the car's value.
   - When `input_number.car_soc_manual` changes: the same with the typed-in value.
   - When the wallbox's charged energy drops (a new charging session starts at 0): set the base
     energy to the new value. Do not use the plug for this: some wallboxes reset the counter only
     seconds after plugging in.
3. Template sensor (helper "Template → Sensor", unit %, device class battery), with the wallbox's
   charged energy in Wh, an assumed charging efficiency of 0.9 and the battery capacity in Wh. It
   reads the car's sensor only through the automations, so a new report never meets an outdated
   base energy:

   ```jinja
   {% set base = states('input_number.car_soc_base') %}
   {% if is_number(base) %}
     {% set charged = [states('sensor.wallbox_charged_energy') | float(0)
          - states('input_number.car_soc_base_energy') | float(0), 0] | max %}
     {{ [base | float + charged * 0.9 / 58000 * 100, 100] | min | round(1) }}
   {% else %}{{ none }}{% endif %}
   ```

   The trigger for a dropping counter, as YAML of the automation:

   ```yaml
   triggers:
     - trigger: state
       entity_id: sensor.wallbox_charged_energy
   conditions:
     - condition: template
       value_template: >-
         {{ trigger.from_state.state | is_number and trigger.to_state.state | is_number
            and trigger.to_state.state | float < trigger.from_state.state | float }}
   actions:
     - action: input_number.set_value
       target:
         entity_id: input_number.car_soc_base_energy
       data:
         value: "{{ trigger.to_state.state | float }}"
   ```

4. Use the template sensor as the vehicle's state of charge sensor. The next run uses a corrected
   value; press Optimize now to plan at once.

A typed-in value applies until the car reports a new one.
While charging, the sensor adds the charged energy, so EOS sees the rising state of charge between
the car's reports.

## Layout

- `custom_components/ha_eos/`: the Home Assistant integration (domain `ha_eos`)
- `packages/eos-client/`: EOS REST client, independent of Home Assistant

## Development

```bash
uv sync
uv run bam ci-checks   # lint, format check, typecheck, tests
uv run bam format
```

Component tests need a running EOS (`EOS_URL`, default `http://127.0.0.1:8503`).
`scripts/eos-dev.sh` runs the official image `akkudoktor/eos` in Docker as an unprivileged user
with a read-only file system, reachable on `127.0.0.1` only; `EOS_VERSION` picks the image tag.

```bash
scripts/eos-dev.sh                                # data in the Docker volume ha-eos-dev
uv run python scripts/eos_demo_site.py --run      # 2 batteries, 2 EVs, offline forecasts
uv run bam test-component
```

The first optimization after an EOS update or with an empty volume compiles the optimizer with
numba (about 40 s); the compiled code is cached in the volume, later runs take seconds.
The live integration test overwrites the devices configured in that EOS.

A second test configures an EOS without prior configuration from Home Assistant alone and needs
internet access (Open-Meteo, Energy-Charts):

```bash
EOS_PORT=8504 EOS_FRESH=1 scripts/eos-dev.sh       # no prior data, removed on stop
EOS_FRESH_URL=http://127.0.0.1:8504 uv run bam --invalidate-cache test-component
```

Component tests are not cached reliably by bam, as they depend on the running EOS; use
`uv run bam --invalidate-cache test-component` to force a rerun.

`scripts/eos_demo_site.py --fixtures packages/eos-client/tests/fixtures` refreshes the recorded
EOS responses (trim `solution.json` afterwards).

Before a beta with card changes, check that the cards stay calm on a real dashboard (headless
Chrome, a long-lived access token):

```bash
HA_TOKEN=... uv run python scripts/probe_cards.py http://homeassistant:8123 /eos-bridge/0 --width 420
```

After changing `bam.yaml`: `uv run bam --ci-output .github/workflows/ci.yml`.

## Releasing

Client and integration share one version. A tag `vX.Y.Z` publishes `eos-client` to PyPI (trusted
publishing, environment `pypi`) and then creates the GitHub release that HACS installs.

1. Set `version` to `X.Y.Z` and `requirements` to `["eos-client==X.Y.Z"]` in
   `custom_components/ha_eos/manifest.json`; `scripts/check_release.py vX.Y.Z` checks both.
2. Commit, tag `vX.Y.Z`, push the tag.

Betas let you try a version in Home Assistant without publishing to PyPI. A tag `vX.Y.ZbN`
creates a GitHub pre-release that carries its own `eos-client` wheel.

1. Set `version` to `X.Y.ZbN` and `requirements` to
   `["eos-client@https://github.com/ladidadida/ha_eos/releases/download/vX.Y.ZbN/eos_client-X.Y.ZbN-py3-none-any.whl"]`;
   `scripts/check_release.py vX.Y.ZbN` checks both.
2. Commit, tag `vX.Y.ZbN`, push the tag.
3. To install it, enable the *Pre-release* switch of the EOS Bridge repository in HACS (an entity
   that is disabled by default); the update entity then offers the beta. Turn it off again to
   get only releases.

## Open questions

- Further triggers for re-optimization (after practical testing)
- Power groups beyond the grid connection

## References

- [EOS repository](https://github.com/Akkudoktor-EOS/EOS)
- [EOS server API](https://akkudoktor-eos.readthedocs.io/en/latest/akkudoktoreos/serverapi.html)
- [HA config flow](https://developers.home-assistant.io/docs/config_entries_config_flow_handler/)
- [HA selectors](https://www.home-assistant.io/docs/blueprint/selectors/)
