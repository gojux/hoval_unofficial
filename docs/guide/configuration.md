# Options, removal and troubleshooting

Part of the documentation of the
[Hoval Heat Pump Integration (unofficial)](../../README.md).

## Options

Available under the entry's cog icon (**Configure**) under **Settings →
Devices & Services → Hoval Heat Pump Integration (unofficial)**. The
form **Installation** holds the first two:

- **Heat pump controller** — WFA200 or ECR461, see
  [Supported heat pumps](../../README.md#supported-heat-pumps) for the
  models. The status codes of the heat pump mean different things on each; the **Status** sensor shows the same text for
  the same state on both. Switching to ECR461 disables the sensors for
  energy, power, COP and SPF, as it has no energy meters; switching back
  to WFA200 enables them again. An installation set up before this option
  existed gets the suggestion on its next start. The error codes mean the
  same on both.
- **Heating circuit 2 / 3 present, Domestic hot water present** — without
  them, the integration neither creates their entities nor reads or writes
  their values, and the options menu doesn't list them. Heating circuit 1 is
  always there. When the integration is set up, or first starts without these
  options, they are detected: a heating circuit whose flow temperature isn't
  0 (or with an entity you had enabled), domestic hot water whose
  temperature isn't 0 (always for an installation set up before). Turning
  off a circuit that sends a room temperature is refused; change its source
  first.
- **Room temperature source** — configurable per heating circuit, see
  [Room temperature source](heating-circuits.md#room-temperature-source-per-circuit).

Changing any option takes effect immediately, without needing to remove
and re-add the integration.

Entities the integration no longer creates (a circuit or function turned
off, a strategy that doesn't allow them) are handled on the next start:
enabled ones stay, listed by Home Assistant as no longer provided, and come
back with their settings and history if they are created again; disabled
ones are removed.

### Connection

Name, IP address, port and Modbus device ID are changed under the entry's
three-dot menu → **Reconfigure**, which tests the connection before saving.
Its collapsed section **Advanced** holds settings the defaults suit for most
installations; an emptied field goes back to its default:

- **Polling interval** (seconds, 5-300, default 20) — how often the integration
  reads data from the controller. Keep it at 20 seconds or less: the
  gateway drops connections that are idle for longer (after about 20-30
  seconds). The integration then reconnects on its own, but each such
  poll takes several seconds longer.
- **Modbus request timeout** (seconds, Home Assistant 2026.10 or newer)
  — how long to wait for the gateway to answer (default: 3 seconds; on
  Home Assistant 2026.9 its fixed 10 seconds apply). If other
  integrations use the same gateway, the longest timeout any of them
  asks for applies.
  <!-- HA-COMPAT(2026.10): drop the version note. -->
- **Gap between Modbus requests** (milliseconds, 0-2000, default 0) — a
  pause Home Assistant's shared Modbus connection keeps around each request
  to the controller's device ID. Can help if the gateway sometimes doesn't
  answer requests sent right after each other. It applies to every request
  to this device ID, also those of other integrations, and each poll takes
  longer by about the gap times the number of requests.

## Removal

1. **Settings → Devices & Services** → open the integration → three-dot
   menu of the entry → **Delete**.
2. Remove the integration's files:
   <!-- HA-COMPAT(2026.11): drop HACS, the Marketplace is always there. -->
   - **Marketplace:** open the integration's page → three-dot menu →
     **Uninstall**. Home Assistant also offers this when you delete the
     entry.
   - **HACS:** remove the integration there.
   - **Manual installation:** delete
     `config/custom_components/hoval_unofficial`.
3. Restart Home Assistant if it asks for it (always with HACS or a manual
   installation).

Deleting the entry resets what the integration changed on the controller:

- The room temperature register of each circuit a Home Assistant entity
  was sent to is set to 0, and the control strategy is restored if the
  integration changed it, see
  [Room temperature source](heating-circuits.md#room-temperature-source-per-circuit).
- The flow setpoint raise of each circuit is written back to the value
  from before the integration provided it, see
  [Flow setpoint raise](experimental.md#flow-setpoint-raise).

The controller must be reachable for this. If it isn't, the entry is
deleted anyway, the settings stay as they are, and a warning is written
to the log.

Left as they are: operating modes and setpoints, cooling and the flow
setpoints of constant control, e.g. for another system taking over the
heat pump.

Dashboards and cards aren't removed with the integration. A
[Hoval dashboard](dashboard.md#hoval-dashboard) and each
[system diagram card](dashboard.md#system-diagram-card) show an error once the
integration's files are gone; delete them by hand.

## Troubleshooting

**Some text still shows in English after switching Home Assistant to a
different language, or vice versa.** Custom integration translations are
cached by Home Assistant. Try, in order:

1. **Settings → System → Restart** (not just reloading the integration).
2. A hard refresh in your browser (Ctrl/Cmd+Shift+R), or fully closing
   and reopening the mobile app.

**Connection fails during setup.** Double-check the IP address, port,
and that the controller's Modbus interface is enabled and reachable from
your Home Assistant instance (same network / no firewall blocking the
port).

**Connection fails, or works intermittently, when something else is also
talking Modbus to the heat pump** (e.g. you also have the heat pump set
up via Home Assistant's built-in `modbus:` YAML integration, or any other
tool/script polling it). **The Hoval controller's Modbus server only
accepts a single client connection at a time** — a second connection
attempt will fail as long as the first one is still open. Symptoms
include this integration failing to connect, or connections dropping and
reconnecting unpredictably.

The fix is to put a **Modbus TCP proxy** in front of the controller, so
multiple consumers can share a single real connection to it:
[ha-modbusproxy](https://github.com/TCzerny/ha-modbusproxy). Point the
proxy at the heat pump's real IP address, then point *both* this
integration *and* any YAML-based `modbus:` config (if you still need it)
at the proxy's IP address/port instead of the heat pump directly.

**Security note:** since the proxy forwards whatever it receives to the
heat pump's Modbus interface, restrict access to it with firewall rules
(e.g. only allow your Home Assistant server's IP) so it doesn't become an
open, unauthenticated gateway to your heat pump's Modbus interface for
anyone else on your network.
