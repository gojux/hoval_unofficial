# System diagram card and Hoval dashboard

Part of the documentation of the
[Hoval Heat Pump Integration (unofficial)](../../README.md).

## System diagram card

The integration brings a dashboard card that shows your installation as a
symbolic diagram: heat pump, buffer, hot water tank and heating circuits,
each with its values, so you can see at a glance which value belongs where.
It needs no separate download or dashboard resource. Add it to a dashboard
with **Add card → Hoval system diagram**, or in YAML:

```yaml
type: custom:hoval-schema-card
```

### Settings

The card's settings can be set in the card editor's form (or in YAML):

- **Title** (`title`) — default: the name of the integration entry.
- **Installation** (`entry_id`) — only needed with more than one Hoval
  installation; by default the first one is shown.
- **Show buffer without sensor** (`show_buffer: true`) — for an
  installation with a buffer but without a buffer sensor: the buffer is
  drawn without values, and the heating circuits are shown supplied from it
  while the heat pump loads the hot water tank or defrosts.
- **Footer values** (`footer`) — which values the footer shows, in this
  order. Default: `outdoor` (outdoor temperature), `power_input`, `cop` and
  `starts` (compressor starts within the last 24 hours); with the ECR461
  controller, which has no energy meters, `outdoor`, `runtime` and
  `starts`. Also available:
  `spf` (seasonal performance factor) and, each within the last 24 hours,
  `heat` (heat quantity), `electricity` (electrical energy), `runtime`
  (operating hours), `defrosts` (defrost cycles) and `heating_share`,
  `hot_water_share` and `cooling_share` (the share of the 24 hours the
  compressor ran in that mode, in %; see
  [Entities](entities.md#overview)). The values within the last 24 hours come from the
  long-term statistics, which are updated hourly. A value whose entity is
  disabled is left out; an empty list leaves the footer out.
- **Further entities in the footer** (`footer_entities`) — any other
  entities, shown after these values.

```yaml
type: custom:hoval-schema-card
footer:
  - outdoor
  - cop
  - spf
  - heat
  - electricity
footer_entities:
  - sensor.electricity_price
```

### What it shows

- Only components the integration found are drawn. A buffer is drawn only
  with a buffer sensor (WPF or a buffer module), since without one there is
  no value to show, unless **Show buffer without sensor** is set; with a
  separate heating and cooling buffer, both.
- The lines show what runs: red while heating, blue while cooling, yellow
  while defrosting (the water of the buffer and the heating circuits gives
  off the heat for it), grey when idle. While the tank is loaded (heat pump
  status "Hot water"), the diverting valve points to the hot water tank.
  With the ECR461, "Auxiliary heating only" counts as heating and "DHW with
  auxiliary heating only" as loading the tank. A fault of the heat pump
  shows its status in red.
- Values are shown as "actual / target" (hover for a tooltip). A hot water
  tank with two sensors shows its target once for the tank: loading starts
  when the top sensor falls below it and ends when the bottom sensor
  reaches it. Clicking a value opens its more-info dialog with the history.
- While Smart Grid is in preferred operation or forced consumption, a
  green badge shows each Smart Grid offset other than 0 at its component,
  and the card's header shows the Smart Grid mode; without such an offset,
  neither shows. The offset entities have to be enabled for this.
- The card shows entities that are enabled; a disabled one is left out.
  It fits a normal dashboard column, but is easier to read at full width,
  e.g. in a sections view.

## Hoval dashboard

The integration also brings a whole dashboard. Create it under
**Settings → Dashboards → Add dashboard → Hoval heat pump**, or set a
dashboard's raw configuration to:

```yaml
strategy:
  type: custom:hoval
```

It has four views:

- **Overview** — the system diagram card, a thermostat per heating circuit
  and for hot water, and the heat per day of the last 7 days (heating, hot
  water, and cooling if its entity is enabled).
- **History** — the last 24 hours: the status of the heat pump (and of the
  heating circuits and Smart Grid, if enabled), the heat generator and
  buffer temperatures, each heating circuit's flow and room temperatures,
  hot water, and power and modulation.
- **Energy** — heat, electricity, compressor starts, compressor runtime
  (heating, hot water, cooling) and defrosts per day over the last 30 days,
  and the counters (heat quantities, energy, operating hours, switching
  cycles, defrost cycles, compressor runtime, SPF).
- **Settings & diagnostics** — the entities of each heating circuit, Smart
  Grid (trigger, control and status first, then the offsets; a module's
  offset named after the module, e.g. "Buffer Offset Heating"), each
  module, and every other entity of the integration that no other view
  shows. The cards are spread over two columns of about the same height.

The dashboard is built each time it is opened, from the entities that are
enabled; enabling an entity (e.g. the Smart Grid ones) adds it, and a card
without any enabled entity is left out. With more than one Hoval
installation, pick the installation in the dashboard's settings (or set
`entry_id` under `strategy`).

To change the dashboard, open its edit mode and choose **Take control**:
from then on it is a normal dashboard you can edit freely, which no longer
follows the integration.

The energy charts use the unit the entity shows. The heat and energy
counters count in MWh, so a day's value is a small number such as 0.035; to
see 35 kWh instead, set the entity's display unit to kWh (entity settings →
**Unit of measurement**).
