# Entities and data updates

Part of the documentation of the
[Hoval Heat Pump Integration (unofficial)](../../README.md).

## Overview

- **System diagram card** — a dashboard card that draws the heat pump,
  buffer, hot water tank and heating circuits the integration found, with
  their values; see [System diagram card](dashboard.md#system-diagram-card).
- **Hoval dashboard** — a ready-made dashboard with the diagram, the
  thermostats, history, energy and settings, built from what the
  integration found; see [Hoval dashboard](dashboard.md#hoval-dashboard).
- **Sensors** — outdoor temperature, flow/return temperatures, heat
  quantities, operating hours, COP, seasonal performance factor (SPF) (with
  the ECR461 controller, which has no energy meters, the sensors for energy,
  power, COP and SPF are created disabled), the controller's status as readable text in your HA language (e.g. "Heating
  mode" / "Defrost" / "Frost protection") and its error code ("No error" or
  the code shown on the controller, e.g. "W11", "B01" or "E01"). Buffer temperatures where a buffer
  sensor is found, see [Buffer sensors](#buffer-sensors).
- **Defrost cycles and compressor runtime** — counted by the integration
  from the heat pump's status, as the controller has no counter for them:
  **Defrost cycles** (each change to "Defrost"; not with the ECR461
  controller, which doesn't report defrosting) and the compressor's runtime
  in **heating**, **hot water** and **cooling** (each counted while the
  status is that mode; cooling is enabled once cooling is turned on). They
  only count while Home Assistant runs and are kept across restarts. With
  their long-term statistics they can be used e.g. for a warning after many
  defrosts or for the share of a day the heat pump heats.
- **Room sensors per heating circuit**, disabled by default — the **room
  temperature** measured by the room sensor connected to the controller and
  the **current room setpoint**, the values the thermostat shows, as sensors
  of their own. Unlike the thermostat's attributes they get long-term
  statistics and can be the source of helpers, e.g. an average. The room
  temperature has no value without a room sensor and while a Home Assistant
  entity is [sent to the controller](heating-circuits.md#room-temperature-source-per-circuit).
- **Diagnostic sensors**, disabled by default — per heating circuit its
  control strategy (e.g. "Weather-compensated with room influence") and its
  current status (e.g. "Normal heating" or "Smart Grid preferred operation,
  heating"); the heat pump's flow rate and the speed of its circulation
  pump, which help to check the hydraulics, e.g. whether a heating circuit
  pumps more water than the heat pump; the status of the hot water control
  (e.g. "Normal charging" or "Hot water draw-off") and of each buffer
  module (e.g. "Demand, setpoint reached").
- **Pump per heating circuit**, disabled by default — a binary sensor
  showing whether the circuit's pump runs.
- Counters and codes are listed under **Diagnostic** on the device page:
  operating hours, switching cycles, defrost cycles, compressor runtime,
  the controller's error code and the heat generator's status code.
- **Domestic hot water (DHW)** — a `water_heater` entity showing tank
  temperature, target temperature, and operating mode. A tank with a second
  sensor at the bottom (SF2) also gets the sensor **Hot water temperature
  bottom**; the `water_heater` entity then shows the top sensor. The
  integration looks for it when it is set up and whenever the options
  under Installation are saved.
- **Room heating circuits (HC1/HC2/HC3)** — `climate` entities for up to
  three heating circuits (not for circuits on constant control, see
  [Control strategies](heating-circuits.md#control-strategies)), and sensors for each circuit's
  flow temperature, flow setpoint and mixing valve. Heating circuits 2 and 3
  only if they are there, see [Options](configuration.md#options).
- **Solar thermal system** — the sensors of a solar module, if the
  installation has one; see [Solar module](#solar-module).
- **Ventilation (HomeVent)** — a `fan` entity, sensors and settings for each
  ventilation unit on a ventilation module, if the installation has one;
  see [Ventilation](#ventilation).
- **Flow setpoint raise** (experimental, see
  [Flow setpoint raise](experimental.md#flow-setpoint-raise)) — how much higher than the
  circuit's flow setpoint the heat pump heats.
- **Smart Grid control** — two `select` entities and `number` offset
  entities (only where they can have an effect) to drive the controller's
  Smart Grid ("preferred operation") function. Disabled by default; see
  [Using Smart Grid control](#using-smart-grid-control) below.

A value set on a `number` entity is shown right away; its `change_pending`
attribute is `true` until the next poll reads it back from the controller. If
the controller doesn't report it within 90 seconds, the value it reports is
shown again.

## Devices

The integration's entities belong to the device of the controller, named
as you named the integration. A module with its own address on the
controller's bus gets a device of its own, connected through the
controller's: each buffer module (**… Buffer**), each solar module
(**… Solar module**) and each ventilation module (**… Ventilation**),
the latter two numbered if there are several. The device information shows
which module it is, e.g. "Solar module (SOL 16)" for the one the controller's
display lists as "TTE-SOL (16)". A module's device is named after the
controller's device; if you rename the controller's device, the module's
device follows after the next restart or reload, unless you renamed it
yourself. A module's device is put into the controller's area when it is
created; you can move it elsewhere. A module's device that is no longer
found can be deleted on its device page, with its entities; once none of
its entities is left, it is removed on its own.

## Buffer sensors

Which buffer sensors there are depends on the installation:

- **Buffer temperature WPF** — the heat pump's own buffer sensor.
- **Temperature top / bottom** and **Setpoint** — the two buffer sensors
  and the setpoint of a buffer module (PS, UnitId 142 or 143), on the
  module's device **… Buffer**, together with its Smart Grid offsets.

Each only if the integration finds it: when it is set up and whenever the
experimental functions are opened. A buffer sensor of a found module that
shows no value (e.g. a heating buffer with only the top sensor) is created
disabled, so you can still enable it. With both buffer modules, the heat
pump has a separate heating buffer (143) and cooling buffer (142), and the
devices are named **… Heating buffer** and **… Cooling buffer**.

## Solar module

For an installation with a solar thermal system on a TopTronic E solar
module (SOL, UnitId 65–80), the integration shows the module's values as
sensors on the module's device **… Solar module**:

- per **collector** (up to two): its temperature, flow, return and target
  temperature, current power, total and partial yield, the solar pump's
  operating hours and speed, the solar circuit's flow rate, and the status
  of the solar control ("Off", "Charging", "Fault", "Warning / info"). The
  flow rate is created disabled, because the flow sensor is optional;
  enable it if your installation has one
- per **solar storage tank** (up to four): its temperature at the bottom
  and at the top, and its setpoint

The integration looks for the module at each of its 16 possible addresses
when it is set up and whenever the experimental functions are opened;
without one, there are no solar entities. Several solar modules each get a
device, numbered in the order of their addresses (**… Solar module 1**).
The first collector and storage tank always get their sensors; a
further one only if one of its temperature sensors shows a value, and the
entities are then numbered (**Collector 2 …**). A temperature sensor
that shows no value is created disabled, so you can still enable it, and
so is the partial yield.

Most of these sensors have been checked on an installation with one
collector and one storage tank; which ones haven't is listed in
[REGISTERS.md](../../REGISTERS.md), and reports are welcome. The entry's diagnostics
download (three-dot menu → **Download diagnostics**) contains the module's
raw registers for that.

## Ventilation

For each ventilation unit (HomeVent) on a TopTronic E ventilation module
(HV, UnitId 513–528), the integration creates a device **… Ventilation**
with:

- a **fan** entity for the operating mode and the airflow, see below;
- the sensors **Status** (e.g. "Normal ventilation", "Humidity mode",
  "Frost protection"), **Airflow setpoint**, **Airflow**, **Extract air
  humidity**, **Outdoor air temperature** and **Extract air temperature**;
- **CO2 extract air**, **VOC extract air** and **VOC outdoor air** in ppm,
  enabled if the unit has the sensor; the same values in % as given by the
  controller (**… relative**) and the **Time until maintenance**,
  disabled by default;
- the settings **Humidity setpoint** (the highest relative humidity,
  30–65 %), and, disabled by default, **Airflow constant** and **Airflow
  eco** (15–100 %).

The fan entity maps the controller's operating modes:

| Controller mode | Home Assistant | Airflow (percentage) |
|---|---|---|
| Standby | **Off** | – |
| Week 1 / Week 2 | **On**, preset **Week 1** / **Week 2** | not offered (the controller's schedule) |
| Constant | **On**, preset **Constant** | settable (Airflow constant) |
| Eco | **On**, preset **Eco** | settable (Airflow eco) |

- An airflow below 15 % is raised to 15 %, the lowest the controller
  takes; 0 % turns the fan off.
- **Turning on** returns to the mode the unit had before it was turned off
  (Week 1 if none is known). Turned on with an airflow, it goes to
  Constant, unless that mode was Eco.
- While the mode has no airflow of its own, the fan doesn't offer one; the
  airflow the unit runs with is shown by the sensors.
- A mode or airflow set is shown right away, like the heating circuits'
  modes; the attributes `mode_change_pending` and
  `percentage_change_pending` are `true` until the controller reports it.

The **Airflow constant** and **Airflow eco** numbers set the airflow of a
mode that isn't active, e.g. the eco airflow while the unit runs constant.

The integration looks for ventilation modules when it is set up and
whenever the experimental functions are opened. These entities haven't
been checked on a real installation yet (see
[REGISTERS.md](../../REGISTERS.md)); reports are welcome. The diagnostics
download contains the module's raw registers.

## Using domestic hot water (water_heater entity)

The same 5 modes as the heating circuits, as operation modes:

| Controller mode | Home Assistant | Target temperature |
|---|---|---|
| Off | **Off** | not settable |
| Constant | **Constant** | settable (Constant setpoint) |
| Eco | **Eco** | settable (Eco setpoint) |
| Week 1 / Week 2 | **Schedule week 1** / **Schedule week 2** | shown, not settable (the controller's schedule) |

As with the heating circuits, after switching between Constant and Eco the
displayed target temperature can take a few minutes to catch up with the
new mode's actual setpoint.

## Using Smart Grid control

These entities are disabled by default — enable the ones you need under
**Settings → Devices & Services → this integration → Entities**.

To activate the controller's Smart Grid ("preferred operation") function,
set, in this order:

1. **Smart Grid trigger** → **System bus**
2. **Smart Grid control** → **Preferred operation**

On the device page, the trigger and the offsets are listed under
**Configuration**, Smart Grid control under **Controls**.

While active, the **Smart Grid offset** number entities add a Kelvin offset
on top of the controller's own setpoints — e.g. raising the DHW offset
drives the heat pump toward its maximum DHW temperature without changing
the underlying setpoint itself. They exist only where they can have an
effect:

- heating circuits 1–3 and DHW: always;
- cooling of heating circuit 1–3: always (every strategy can cool);
- buffer heating / cooling: per buffer module (PS, UnitId 142 or 143), on
  the module's device, only while that module is found; with a separate heating and cooling buffer,
  for both.

Set **Smart Grid control** back to **Normal operation** to return to normal
operation.

Whether Smart Grid needs to be pre-configured by your installer or Hoval's
service depends on the installation — some systems accept these registers
without any prior setup, others may not.

## Data updates

The integration polls the controller over Modbus TCP, by default every
20 seconds; see [Connection](configuration.md#connection) for the interval. There is no
push: a change made on the controller or in the HovalConnect app shows up
with the next poll.

- Only the registers of enabled entities are read. Enabling an entity adds
  its registers to the next poll, disabling it drops them.
- After a value is written from Home Assistant, the data is read again, so
  an entity doesn't wait for the next poll to show it.
- A request that isn't answered is tried up to three times. If the
  controller doesn't answer at all, the poll fails and the entities become
  unavailable until a later poll succeeds.
- A register the controller doesn't have, or answers with an error for, is
  left out of the polls and tried again every 10 minutes. Its entity has
  no value meanwhile; the others aren't affected. A register that was
  read before is tried again every minute for the first 10 minutes, as a
  restarting controller answers with an error for a short while.
- A counter that reads lower than before keeps its last value for
  10 minutes. A restarting controller answers with 0 for a short while,
  and Home Assistant's statistics would otherwise count the whole counter
  as that day's consumption. A counter that stays lower, e.g. after the
  controller was replaced, is taken over after that time.
- A measured temperature that jumps to exactly 0 from more than 5 K away
  has no value for up to 10 minutes, for the same reason. If it still
  reads 0 after that, the 0 is shown.
- A room temperature sent to the controller is written when it changes,
  and at least every 10 minutes.
