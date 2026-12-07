# Experimental functions

Part of the documentation of the
[Hoval Heat Pump Integration (unofficial)](../../README.md).

These functions are still being tried on few installations. They are off
until you turn them on under the entry's cog icon (**Configure**) →
**Experimental functions**; some of them are then set up in a heating
circuit's form. Keep an eye on the heating after turning one on: they can
make the heat pump run less efficiently, or rooms get too cold or too warm.

- **Cooling** — choosing cooling and writing cooling setpoints, see
  [Cooling](heating-circuits.md#cooling).
- **Room influence** — switching room influence and sending a room
  temperature, see below.
- **Flow setpoint raise** — see below.
- **Constant control (strategy 3)** — see below.

## Room influence

Switching room influence on or off and sending a Home Assistant temperature
to the controller, see
[Room temperature source](heating-circuits.md#room-temperature-source-per-circuit). Turning the
function off is refused while a heating circuit still sends a room
temperature: change its source in its form first, where leaving room
influence on without a room temperature is refused. Control strategies the
integration switched to room influence are then set back after a
confirmation, checked, and only then is the function turned off.

## Flow setpoint raise

How much higher than a circuit's flow setpoint the heat pump heats (in steps
of 0.1 K; the heat pump's target temperature that results is rounded down to
0.5 K). Raise it if the circuit doesn't reach its flow setpoint because the
water cools down or mixes on the way, e.g. in a buffer. The controller uses
the same value while cooling, then as how much lower the heat pump cools,
which is why the raise is only offered at the control strategies 0 and 1
(weather-compensated, with or without room influence). These can still cool
weather-compensated: once a circuit's status shows cooling (on the next
poll after the controller switched), the integration writes back the raise
it found on the controller, pauses the automatic adjustment and refuses
changes; once the circuit heats again, the raise from before is written
back. It isn't offered at
all if the heat pump has a buffer module (PS): then the function is missing
under **Experimental functions**.

While the function is on, each circuit at strategy 0 or 1 gets a `number`
entity **Flow setpoint raise heating circuit …**, listed under
**Configuration** on the device page. The circuit's form in the options sets its range, **Lowest / Highest flow
setpoint raise** (default 0–3 K, at most 10 K), and shows the raise
currently on the controller.

The raise on the controller at the moment it becomes available for a circuit
is remembered and written back once it no longer is (function off, other
strategy, buffer module) or the integration is removed — also over a raise
set in between. When turning it off in the options, the setting is only
saved once the controller reports the remembered raise again.

### Suggestion and automatic adjustment (heating circuit 1)

If the heat pump has a buffer sensor (WPF), heating circuit 1 additionally
gets:

- **Suggested flow setpoint raise heating circuit 1** (diagnostic sensor) —
  the raise the integration would choose, worked out on every poll while
  the heat pump heats and this circuit sets its target temperature (not
  while another demand, e.g. another heating circuit, sets it higher):
  - While the heat pump runs at its setpoint and the mixing valve is fully
    open but the circuit stays below its flow setpoint, it suggests the raise
    that would close the gap.
  - While the heat pump delivers more than needed (it runs well above its
    setpoint and keeps rising, and the circuit reaches its setpoint), it
    suggests the lowest raise. It only remembers this while the heat pump
    runs at its lowest output (attribute `lasting_surplus`); above that, it
    is still coming down from catching up after a defrost or a start.
  - It remembers its results per outdoor temperature range and suggests the
    remembered value in between. Until it has remembered a value, it shows
    no suggestion. The attribute `mode` shows the state it detected
    (`surplus`, `balance`, `starting`, `transition`, `unclear`,
    `other_demand`, `idle`).
- **Automatic flow setpoint raise heating circuit 1** (`switch`, off at
  first) — while on, regulates the raise within the circuit's range on what
  reaches the circuit, judged on averages over a few minutes and only while
  the heat pump heats and this circuit sets its target temperature:
  - While the circuit stays 0.5 K or more below its flow setpoint, the raise
    goes up by 0.5 K every 10 minutes.
  - While the circuit runs above its flow setpoint (by more than 0.3 K), the
    raise goes down by 0.5 K every 2 minutes, by 1 K if it is 1 K or more
    above. The heat pump switches off once it runs a few K above its
    setpoint, and a lower raise lowers that setpoint, so the raise only goes
    down as far as the heat pump stays less than 2.5 K above its new
    setpoint; meanwhile it reduces its output by itself.
  - At its lowest output the heat pump cannot reduce any further. If the
    circuit has then been 0.5 K or more above its flow setpoint for
    10 minutes, the raise goes down by 0.5 K every 5 minutes, even if the
    heat pump switches off because of it.
  - When the heat pump starts heating (after hot water, a defrost or being
    switched off), the raise goes to its lowest value as soon as it has
    started, so it doesn't ramp up towards a raised setpoint and overshoot.
    It is regulated again once the heat pump is past its peak: 5 minutes
    after its modulation has fallen for 5 minutes without a break (or has
    risen again by 3 % after falling), at the latest after 60 minutes. Up to
    the raise from before the start, it then goes up every 5 minutes instead
    of every 10; the switch's attribute `previous_raise` shows that raise
    meanwhile. Both are kept across a restart of Home Assistant.
  - A value you set on the number entity yourself is overwritten the next
    time the adjustment changes it.

## Constant control (strategy 3)

For heating circuits on the control strategy "Constant control", where the
controller heats or cools with a fixed flow temperature. Whether a circuit
runs on it is read when the integration starts and when the circuit is
saved in the options. Such a circuit never gets a climate entity, since its
modes and room setpoints have no effect, and its form in the options offers
no room temperature source. Without this function it only has its sensors;
with it, it gets:

- **Constant control heating circuit …** (`select`): **Heating**, **Off**
  and, with the experimental function **Cooling** also turned on,
  **Cooling**. Turn that only on if the installation can cool; the
  integration can't read whether it can.
- **Constant heating flow setpoint heating circuit …** (`number`, 20 °C up
  to the circuit's maximum flow temperature set by the installer, default
  35 °C).
- **Constant cooling flow setpoint heating circuit …** (`number`, only with
  cooling, 15–25 °C, at least the circuit's minimum cooling flow
  temperature, default 20 °C to stay clear of condensation).

The controller heats while only the heating flow setpoint is above 0, cools
while only the cooling flow setpoint is, and is off while both are 0:

- **Heating** sets the cooling flow setpoint to 0, checks that it is, waits
  10 seconds and then writes the heating flow setpoint. **Cooling** does the
  same the other way round, **Off** sets both to 0. The chosen mode is shown
  right away; the attribute `change_pending` is `true` until the switch is
  done. If it fails, the circuit stays off.
- A flow setpoint is written right away while its mode is active;
  otherwise it is only kept and written when its mode is chosen.
- Changes made on the controller (e.g. on the operating module) are shown:
  the mode follows the two flow setpoints, and the setpoint of the active
  mode is taken over. If both are above 0, the mode shows as unknown.
- No operating mode is written at strategy 3.

Turning constant control off again leaves the flow setpoints on the
controller as they are.
