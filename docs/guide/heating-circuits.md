# Using the heating circuits (climate entities)

Part of the documentation of the
[Hoval Heat Pump Integration (unofficial)](../../README.md).

## Control strategies

The installer sets each circuit's control strategy on the controller. The
diagnostic sensor **Control strategy heating circuit …** shows it. What the
integration supports depends on it:

| Value | Control strategy | Modes and room setpoints | Show a room temperature | Send a room temperature | Switch room influence on/off | Cooling |
|---|---|---|---|---|---|---|
| 0 | Weather-compensated | ✓ | ✓ | ✓³ (the controller ignores it) | ✓³ (switches to 1) | ✓⁴ |
| 1 | Weather-compensated with room influence | ✓ | ✓ | ✓³ (corrects the flow temperature) | ✓³ (switches to 0) | ✓⁴ |
| 2 | Room control only | ✓ | ✓ | – | – | ✓⁴ |
| 3 | Constant control | –¹ | – | – | – | –¹ ² |
| 4 | Weather-compensated heating + constant cooling | ✓ | ✓ | ✓³ (the controller ignores it) | ✓³ (switches to 5) | ✓² |
| 5 | Weather-compensated heating with room influence + constant cooling | ✓ | ✓ | ✓³ (corrects the flow temperature) | ✓³ (switches to 4) | ✓² |

- **Modes and room setpoints** — the climate entity's modes and target
  temperatures are written regardless of the strategy; how the controller
  uses the room setpoint depends on the strategy.
- **Show a room temperature** — from the controller's room sensor or a Home
  Assistant entity, see below.
- **Send / room influence** — only at strategies 0, 1, 4 and 5, since the
  integration only writes these; room influence needs a room sensor or a
  value that is sent; see
  [Room temperature source](#room-temperature-source-per-circuit).
- **Cooling** — see [Cooling](#cooling).
- ¹ A circuit on strategy 3 has no climate entity, only its sensors. With
  the experimental function [constant control](experimental.md#constant-control-strategy-3)
  it gets a select for heating / off / cooling and its flow setpoints.
- ² Only with the experimental function **Cooling**; without it, the
  **Cool** mode is only shown while the circuit already cools.
- ⁴ Weather-compensated cooling, if the installer set it up: the
  controller switches between heating and cooling by the outdoor
  temperature. Cooling room setpoints are shown; written only with the
  experimental function **Cooling**.
- ³ Only with the experimental function **Room influence**; without it,
  the integration writes neither, and strategies 1 and 5 are handled like
  0 and 4 (a room influence set by the installer keeps working).
- The [flow setpoint raise](experimental.md#flow-setpoint-raise) is
  only offered at strategies 0 and 1; its automatic adjustment has only been
  tried with strategy 0. While such a circuit cools, the installer's raise
  applies.

Each circuit has 5 operating modes, mapped onto Home Assistant's climate
controls as follows:

| Controller mode | Home Assistant | Target temperature |
|---|---|---|
| Off | **Off** | not settable |
| Constant | **Heat** | settable (Constant setpoint) |
| Eco | **Auto**, preset **Eco** | settable (Eco setpoint) |
| Week 1 / Week 2 | **Auto**, preset **Week 1** / **Week 2** | shown, not settable (the controller's schedule) |
| – (cooling) | **Cool** | not shown; the flow temperature is set on the number entity **Cooling flow setpoint heating circuit …**, see [Cooling](#cooling) |

- The entity's action shows whether the circuit is in heating or cooling
  operation (**Heating** / **Cooling**, from the circuit's status), not
  whether the heat pump runs right now.
- The program in **Auto** is selected via the **preset** dropdown.
- **Switching to Auto** remembers whichever program (Week 1/Week 2/Eco)
  was last active, so you don't need to re-select it every time.
- After changing a mode or temperature, it can take up to ~30 seconds
  for the Hoval controller to actually apply the change — the display
  updates immediately to show what you requested, and a
  `mode_change_pending` / `temperature_change_pending` attribute (visible
  under "Attributes" in the entity's more-info dialog) shows `true` while
  waiting for the controller to confirm it.
- **After changing the mode** (e.g. switching between Constant and Eco),
  the displayed target temperature can take **a few minutes** to catch up
  with the new mode's actual setpoint — longer than the ~30 seconds
  above. This is because the target temperature shown always reflects
  whichever setpoint the controller currently considers "active", and it
  can take the controller a little while internally to switch over to
  the new mode's setpoint after you change modes. This isn't something
  the integration can speed up or track precisely, since it's a side
  effect of the mode change rather than a change you request directly.

## Room temperature source (per circuit)

By default, a heating circuit's current room temperature isn't shown
(only the target temperature). You can change this per circuit: **Settings
→ Devices & Services → Hoval Heat Pump Integration (unofficial)** → the cog
icon (**Configure**) of the entry → the heating circuit. The form shows the
circuit's current control strategy and room temperature register, and
offers what fits them:

- **Don't show a current temperature** (default)
- **Read the controller's room sensor** — preselected if the circuit has no
  source configured yet and a sensor is detected. Without a sensor, no current
  temperature is shown.
- **Home Assistant entity, display in widget only** — pick any existing
  temperature sensor (e.g. a separate smart thermostat in that room)
- **Home Assistant entity, send to the controller** — additionally writes
  the value to the controller. Only offered with the experimental function
  **Room influence**, if no room sensor is connected to the controller and
  its control strategy is weather-compensated, with or without room
  influence, also with constant cooling (strategies 0, 1, 4 and 5).

Independently of the source, the **Include room sensor in control strategy**
checkbox (also only with the experimental function **Room influence**)
switches room influence on or off: on means "Weather-compensated
with room influence" (1), off means "Weather-compensated" (0); with cooling,
on means "Weather-compensated heating with room influence + constant
cooling" (5), off the same without room influence (4). The controller only
takes the room temperature into account when it's on.
Saving with sending and the checkbox both on first shows the risks below and
asks you to confirm them, every time; without room influence, the controller
ignores the value.

Room influence needs a room temperature: saving with the checkbox on is
refused if no room sensor is detected and no value is being sent, since the
controller would then get 0 as its room temperature. This also applies when
you stop sending while the checkbox stays on.

> **Important:** For the room temperature to correct the flow temperature,
> the parameter **Room temperature compensation (03-007)** must also be set
> above 0 on the Hoval operating module (Service → WEZ → HC1/2/3 → Parameters;
> requires service access, it can't be set via Modbus). The correction is this
> value multiplied by the deviation of the room temperature: 1–3 is weak, 4–6
> medium, 7–10 strong; for underfloor heating, Hoval recommends no more than 4.
> With the default of 0, the controller still switches the heating circuit off
> when the room is warmer than its setpoint, but doesn't correct the flow
> temperature.

While sending, the value is written on every change (at most once per
minute) and at least every 10 minutes. Nothing is sent while the control
strategy is anything other than these four.

If the entity has no usable temperature for 5 minutes (unavailable, or
outside 5–40 °C), or hasn't reported for 2 hours, the circuit's room setpoint
is sent instead while room influence is on. With no deviation, the controller
doesn't correct the flow temperature, as with "Weather-compensated". As soon
as the entity is usable again, its temperature is sent again. After 30
minutes, a repair issue appears.

> **Note:** If Home Assistant itself is down, nothing is sent and the
> controller keeps controlling the circuit with the last value it received.
> A value that is too low raises the flow temperature; a value above the
> setpoint can switch the heating circuit off.

When you stop sending, the room temperature register is reset to 0; the
control strategy only changes if you untick the checkbox (with a room sensor
on the controller, it may stay on). Removing the integration resets the
register too, and restores the control strategy if the integration changed
it.

## Cooling

Cooling is an [experimental function](experimental.md): turn on
**Cooling** under the entry's cog icon (**Configure**) →
**Experimental functions**, and only if the installation can cool. Without
it, the integration never writes a cooling setpoint and cooling can't be
chosen; cooling the controller does on its own is still shown (see below).
Turning it off while a circuit cools first
asks for a confirmation, then turns cooling off (flow setpoint 0), checks
that it is off, and only then saves. Removing the integration leaves
cooling as it is, e.g. for another system taking over the heat pump.

Two sensors, **Current cooling power** and **Cooling energy**, are always
created, since the controller can also cool without the integration. They
are enabled once **Cooling** is turned on (unless you disabled them
yourself), otherwise you can enable them under **Settings → Devices &
Services → this integration → Entities**.

A heating circuit cools in one of two ways, depending on its control
strategy set by the installer. The integration reads the strategy when it
is set up; if it changes later, open the entry's cog icon (**Configure**) →
the heating circuit and save once.

### Weather-compensated cooling (strategies 0, 1 and 2)

If the installer set it up, the controller switches between heating and
cooling by the outdoor temperature on its own; no register tells whether
an installation does this. While the circuit's status shows cooling:

- The climate entity keeps its mode (Off / Heat / Auto), and its action
  shows **Cooling**. Note that **Heat** stands for the controller's mode
  Constant, which then cools.
- The target temperature is the cooling room setpoint: in Constant the
  normal one, with the Eco preset the eco one (shown as stored, without a
  Smart Grid offset); in Week 1 / Week 2 the controller's current room
  setpoint. Changing it writes the cooling room setpoint, only with the
  experimental function **Cooling**; without it, the setpoint is shown but
  can't be changed. The cooling room setpoints need gateway firmware 2.39
  or newer; without them, the current room setpoint is shown.
- A [flow setpoint raise](experimental.md#flow-setpoint-raise) set by the integration is
  replaced by the installer's raise, see there.

### Constant cooling (strategies 4 and 5)

"Weather-compensated heating + constant cooling" and "Weather-compensated
heating with room influence + constant cooling": the circuit offers **Cool**
as an additional mode (with the experimental function **Cooling**; without
it, **Cool** is only shown while the circuit already cools, e.g. set on the
controller, and can be left but not chosen again), and a number entity
**Cooling flow setpoint heating circuit …** sets the flow temperature it
cools with (15–25 °C in steps of 1 °C, default 18 °C; the lower bound is raised
to the circuit's minimum cooling flow temperature set by the installer).

- Switching to **Cool** writes that flow temperature to the controller, after
  checking that the control strategy still includes cooling. Before that, the
  circuit's constant heating flow setpoint is set to 0, which cooling
  requires; heating stays weather-compensated and doesn't use that setpoint,
  so it is left at 0. The operating mode is not written: the cooling flow
  setpoint alone turns cooling on. While cooling, no target temperature is
  shown.
- Changing the number entity while cooling sends the new value right away.
- Switching to **Off**, **Heat** or **Auto** first turns cooling off (flow
  setpoint 0) and then writes that operating mode as usual.
