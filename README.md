# Hoval Heat Pump Integration (unofficial)

![Hoval Heat Pump Integration (unofficial)](images/logo.png)

[GitHub repository](https://github.com/gojux/hoval_unofficial) — please
report issues or feature requests there.

Custom component for Home Assistant that connects to a Hoval heat pump
controller via **Modbus TCP** and exposes it as regular Home Assistant
entities — sensors, a domestic hot water (DHW) control, and climate
entities for up to 3 room heating circuits.

Setup is done entirely through the Home Assistant UI — no YAML required.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/schema-card-dark.png">
  <img alt="System diagram card: heat pump, buffer, hot water tank and two heating circuits with their values" src="images/schema-card-light.png">
</picture>

The included [system diagram card](docs/guide/dashboard.md#system-diagram-card)
shows your installation at a glance: which components there are, what is
running, and which value belongs where (example values). The included
[Hoval dashboard](docs/guide/dashboard.md#hoval-dashboard) adds history,
energy and settings views around it.

**Contents:** [Is this for you?](#is-this-for-you) ·
[What you get](#what-you-get) · [Installation](#installation) ·
[Documentation](#documentation)

## Is this for you?

### Requirements

- **A Hoval heat pump with TopTronic E control.** Older models with
  TopTronic T have no suitable interface and aren't supported.
- **HovalConnect gateway firmware 2.39 or newer:** only from this version
  on does the gateway provide the cooling room setpoints, see
  [Cooling](docs/guide/heating-circuits.md#cooling). Hoval recommends
  keeping the gateway firmware up to date.
- **Home Assistant 2026.10 or newer.** The integration uses Home
  Assistant's built-in Modbus connection, so no extra Python packages are
  needed and no Modbus YAML configuration is required.

### Supported heat pumps

The integration supports two heat pump controllers; you choose yours
during setup:

| Controller | Heat pumps |
|---|---|
| **WFA200** | Belaria pro, UltraSource, Thermalia 43 series |
| **ECR461** | Thermalia comfort/twin/dual (H), Belaria compact IR, Belaria twin A/AR and I/IR, Belaria dual I/IR |

Only the WFA200 has energy meters and reports defrosting, see
[Known limitations](#known-limitations).

### Known limitations

- **One Modbus connection.** The controller's Modbus server accepts a
  single client at a time. Anything else that talks Modbus to it needs a
  proxy, see [Troubleshooting](docs/guide/configuration.md#troubleshooting).
- **TopTronic E only.** Models with TopTronic T have no suitable
  interface.
- **ECR461 controller.** It has no energy meters and doesn't report
  defrosting, so the sensors for energy, power, COP and SPF are created
  disabled and there is no defrost counter.
- **Counters of the integration.** Defrost cycles and compressor runtime
  are counted from the heat pump's status and only while Home Assistant
  runs; what happens during a restart or an outage is missing.
- **Constant control (strategy 3).** Such a heating circuit has no
  thermostat, only its sensors, unless the experimental function is on.
- **Experimental functions.** Cooling, room influence, flow setpoint raise
  and constant control are tried on few installations and are off by
  default, see [Experimental functions](docs/guide/experimental.md).
- **Cooling setpoints** need HovalConnect gateway firmware 2.39 or newer.
- **No time programs.** The week programs are chosen as presets, but they
  are edited on the controller or in the HovalConnect app.

## What you get

- **Sensors** — outdoor, flow and return temperatures, heat quantities,
  energy, power, COP and seasonal performance factor (SPF), operating
  hours, the controller's status as readable text in your HA language and
  its error code. Defrost cycles and the compressor's runtime in heating,
  hot water and cooling are counted by the integration. See
  [Entities](docs/guide/entities.md).
- **Room heating circuits** — a `climate` entity for each of up to three
  heating circuits, with the controller's modes, week programs and room
  setpoints, and sensors for flow temperature, flow setpoint and mixing
  valve. See [Using the heating circuits](docs/guide/heating-circuits.md).
- **Domestic hot water** — a `water_heater` entity with tank temperature,
  target temperature and operating mode. See
  [Using domestic hot water](docs/guide/entities.md#using-domestic-hot-water-water_heater-entity).
- **Buffer and solar thermal system** — the sensors of the buffer and of a
  solar module, where the integration finds them. See
  [Buffer sensors](docs/guide/entities.md#buffer-sensors) and
  [Solar module](docs/guide/entities.md#solar-module).
- **Ventilation (HomeVent)** — a `fan` entity with the ventilation's
  operating modes and airflow, its sensors and settings, for each
  ventilation unit the integration finds. See
  [Ventilation](docs/guide/entities.md#ventilation).
- **Smart Grid control** — entities to drive the controller's Smart Grid
  ("preferred operation") function, disabled by default. See
  [Using Smart Grid control](docs/guide/entities.md#using-smart-grid-control).
- **System diagram card and Hoval dashboard** — a card that draws your
  installation with its values, and a ready-made dashboard with history,
  energy and settings. See
  [System diagram card and Hoval dashboard](docs/guide/dashboard.md).
- **Experimental functions**, off by default — cooling, room influence
  with a room temperature from Home Assistant, flow setpoint raise, and
  constant control. See
  [Experimental functions](docs/guide/experimental.md).

## Disclaimer

This is an **unofficial**, community-developed integration and is **not
affiliated with, endorsed by, or supported by Hoval**. "Hoval" and any
related trademarks are the property of their respective owner.

This software is provided **"as is", without warranty of any kind**, and
is used **entirely at your own risk**. The author(s) assume **no
liability** for any damage, data loss, equipment malfunction, or other
harm resulting from the use of this integration, including but not
limited to unintended interaction with your heat pump's Modbus
interface.

## Installation

<!-- ha-marketplace:exclude-start -->

### Via the Marketplace or HACS

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=gojux&repository=hoval_unofficial&category=integration)

The button opens this repository in the Marketplace (Home Assistant
2026.11 or newer) or in [HACS](https://hacs.xyz) (older versions).
<!-- HA-COMPAT(2026.11): drop HACS, the Marketplace is always there. -->

- **Marketplace:** follow the dialog, then select **Install**. Without
  the button: **Settings → Marketplace → Add from link**, enter
  `gojux/hoval_unofficial` and select **Add**. Adding a repository from a
  link needs a GitHub connection, which the Marketplace asks for the
  first time. No restart is needed.
- **HACS:** confirm the dialog, install the integration from HACS and
  restart Home Assistant.

### Manual

1. Copy `custom_components/hoval_unofficial` into the
   `config/custom_components/` directory of your Home Assistant instance.
2. Restart Home Assistant.

<!-- ha-marketplace:exclude-end -->

### Setup

1. **Settings → Devices & Services → Add Integration** → search for
   "Hoval Heat Pump Integration (unofficial)".
2. Enter in the dialog:
   - **Name** for this heat pump (used as the device name in HA)
   - **IP address** of the controller
   - **Port** (default: 502)
   - **Modbus device ID** (default: 1)

Home Assistant tests the connection directly during setup. If it fails,
an error message is shown in the dialog.

3. Choose the **heat pump controller**, WFA200 or ECR461; see
   [Supported heat pumps](#supported-heat-pumps) for the models.

   It decides what the heat pump's status codes mean and whether it has
   energy meters (only the WFA200 has them); no register tells them apart.
   The dialog suggests ECR461 if the heat pump has operating hours but both
   energy meters read 0. You can change it later under
   [Options](docs/guide/configuration.md#options) → Installation.

You can change the connection later via the entry's three-dot menu →
**Reconfigure**, see [Connection](docs/guide/configuration.md#connection).

### Removal

Delete the entry under **Settings → Devices & Services**, then remove the
integration's files the way you installed them. Deleting the entry resets
what the integration changed on the controller; for the steps and what is
reset, see [Removal](docs/guide/configuration.md#removal).

## Documentation

- [Entities and data updates](docs/guide/entities.md) — all sensors,
  buffer and solar module, ventilation, domestic hot water, Smart Grid control, and how
  the data is polled.
- [Using the heating circuits](docs/guide/heating-circuits.md) — control
  strategies, modes and presets, room temperature source, cooling.
- [Experimental functions](docs/guide/experimental.md) — room influence,
  flow setpoint raise with its automatic adjustment, constant control.
- [System diagram card and Hoval dashboard](docs/guide/dashboard.md) —
  adding them, their settings, and what they show.
- [Options, removal and troubleshooting](docs/guide/configuration.md) —
  options, connection settings, removing the integration, and what to do
  when something doesn't work.
- [Registers](REGISTERS.md) — the Modbus registers the integration uses.
- [Developer documentation](DEVELOPER.md) — architecture, implementation
  notes, and adapting the integration to a different heat pump model.

## Acknowledgements

- **Christian Kropf** — for providing the initial YAML Modbus
  configuration this integration was built from.
- **Max Stoll** — for support and help, especially regarding the heat
  pump and Modbus specifics.

This integration was developed with AI assistance.

## License

[MIT](LICENSE)
