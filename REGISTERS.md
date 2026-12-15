# Register map and verification status

All registers the integration uses, checked against Hoval's Modbus
datapoint list (V2-11-12, gateway software TTE-GW >= V2.38) and Hoval's
Modbus guideline. All registers belong to the heat generator module (WEZ,
UnitId 1) unless noted otherwise, are read as holding registers (function
code 3) at the address given in the datapoint list, and are written with
function code 6 (single register). 32-bit values occupy two registers, the
high word first.

## Columns

- **Datapoint (Hoval):** the name in the German sheet of the datapoint
  list. The list's English sheet has the same addresses, but its names are
  partly untranslated.
- **Access:** as stated in the datapoint list. `R` = read only, `R/W` =
  readable and writable. Every register in the list is readable; there are
  no write-only registers.
- **Verified:** whether the register has been checked on a real
  installation the way the integration uses it (reading it and, where the
  integration writes it, writing it).
  `y` = checked and works, `–` = not checked yet, `n` = checked and doesn't
  work as documented.

One installation (TopTronic E with a heat pump) has been used for
verification, and a second one for the solar module. Reports from other
installations, especially ones that
cool, have a buffer module (PS) or heating circuits on an extension module
(HKWW), are welcome.

## Sensors

| Address | Key | Datapoint (Hoval) | Type | Scale | Access | Verified |
|---|---|---|---|---|---|---|
| 1477 | `outdoor_temp` | AF1 Aussenfühler 1 | S16 | 0.1 | R | y |
| 1505 | `heat_quantity_heat_generator` | Wärmemenge Heizen (Wärmeerz.) | U32 | 0.001 MWh | R | y |
| 1507 | `operating_hours_heat_generator` | Betriebsstunden Wärmeerzeuger | U32 | 1 h | R | y |
| 1513 | `flow_temp_hc1` | Vorlauf-Ist HK1 | S16 | 0.1 | R | y |
| 1518 | `switching_cycles_heat_generator` | Schaltzyklen Wärmeerzeuger | U32 | 1 | R | y |
| 1534 | `controller_error_code` | Fehlercode vom Automaten | U8 | enum | R | y |
| 1539 | `heat_pump_status_code` | WEZ-Status | U8 | enum | R | y |
| 18724 | `heat_generator_target_temp` | Wärmeerzeuger-Soll | S16 | 0.1 | R | y |
| 18725 | `heat_generator_actual_temp` | Wärmeerzeuger-Ist | S16 | 0.1 | R | y |
| 18726 | `modulation` | Modulation | U8 | 1 % | R | y |
| 18727 | `operating_hours_heat_generator_above_50` | Betriebsstunden Wärmeerzeuger >50% | U32 | 1 h | R | y |
| 18729 | `switching_cycles_heat_generator_above_50` | Schaltzyklen Wärmeerzeuger >50% | U32 | 1 | R | y |
| 18731 | `current_power_output` | Aktuelle Leistung Heizen | U32 | 0.1 kW | R | y |
| 18733 | `cooling_energy` | Kältemenge Kühlen | U32 | 0.001 MWh | R | – |
| 18735 | `current_cooling_power` | Aktuelle Leistung Kühlen | U32 | 0.1 kW | R | – |
| 18742 | `return_temp_heat_generator` | Rücklauftemperatur Wärmeerzeuger | S16 | 0.1 | R | y |
| 19562 | `supply_target_temp_hc1` | Vorlauf-Soll HK1 | S16 | 0.1 | R | y |
| 19658 | `mixing_valve_hc1` | Mischer HK1 | S8 | 1 % | R | y |
| 25611 | `electrical_power_input_heat_generator` | Aktuelle elektr. Leistungsaufnahme WEZ | S16 | 0.01 kW | R | y |
| 25613 | `total_electrical_energy_heat_generator` | Elektrische Gesamtenergie WEZ | U32 | 0.001 MWh | R | y |
| 27484 | `heat_quantity_heating` | Wärmemenge Heizen (FA) | U32 | 0.001 MWh | R | y |
| 27488 | `heat_quantity_hot_water` | Wärmemenge WW | U32 | 0.001 MWh | R | y |
| 27490 | `cop` | Coefficient of Performance | U8 | 0.1 | R | y |
| 27467 | `seasonal_performance_factor` | JAZ Jahresarbeitszahl WEZ | U8 | 0.1 | R | y |
| 27493 | `buffer_temp` | WPF Wärmepumpenpufferfühler (only with a buffer sensor) | S32 | 0.1 | R | y |
| 27495 | `heat_pump_circulation_pump_speed` | Drehzahl CP | S32 | 1 % | R | y |
| 27537 | `smart_grid_status` | Status Smart Grid | U8 | enum | R | y |
| 31707 | `heat_pump_flow_rate` | Volumenstrom gemittelt | S32 | 0.1 L/min | R | y |

## Heating circuits

Addresses for heating circuits 1 / 2 / 3.

| Addresses | Purpose | Datapoint (Hoval) | Type | Scale | Access | Verified HC1 | Verified HC2/HC3 |
|---|---|---|---|---|---|---|---|
| 1478 / 1479 / 1480 | Operating mode | Betriebswahl Heizung | LIST | – | R/W | y | – |
| 1481 / 1483 / 1485 | Normal room setpoint | Normal-Raumtemperatur Heizbetrieb | S16 | 0.1 | R/W | y | – |
| 1482 / 1484 / 1486 | Eco room setpoint | Spar-Raumtemperatur Heizbetrieb | S16 | 0.1 | R/W | y | – |
| 1490 / 1491 / 1492 | Constant flow setpoint heating | Vorlauf Soll Konstantanf. Heizen | S16 | 0.1 | R/W | –¹ | – |
| 1493 / 1494 / 1495 | Current room setpoint | Raum-Soll | S16 | 0.1 | R | y | – |
| 1501 / 1502 / 1503 | Status of the circuit's control | Status Heizkreisregelung | U8 | enum | R | y | – |
| 1510 / 1511 / 1512 | Room temperature (read and sent) | Raum-Ist | S16 | 0.1 | R/W | y | – |
| 19706 / 19707 / 19708 | Pump runs (`pump_hc1`–`3`, 0 = off, 1 = on) | Pumpe | U8 | – | R | – | – |
| 19482 / 23755 / 23756 | Constant flow setpoint cooling | Vorlauf Soll Konstantanf. Kühlen | S16 | 0.1 | R/W | – | – |
| 27510 / 27511 / 27512 | Control strategy | Regelstrategie | U8 | enum | R/W | y | – |
| 27528 / 27529 / 27530 | Smart Grid offset heating | SmartGrid Offset Raum-Sollw. Heizen | S16 | 0.1 K | R/W | –¹ | – |
| 27531 / 27532 / 27533 | Smart Grid offset cooling | SmartGrid Offset Raum-Sollw. Kühlen | S16 | 0.1 K | R/W | – | – |
| 29435 / 29436 / 29437 | Minimum cooling flow temperature | Vorlaufminimaltemp. Kühlen | S16 | 0.1 | R/W | y | – |
| 30684 / 30685 / 30686 | Flow setpoint raise (`flow_setpoint_raise_hc1`–`3`) | WEZ Überhöhung/Abschlag VL-Sollwert | S16 | 0.1 K | R/W | y | – |
| 30690 / 30691 / 30692 | Maximum flow temperature (upper bound of the constant heating flow setpoint) | Vorlauf Maximaltemp. | S16 | 0.1 | R/W | y² | – |
| 31796 / 31797 / 31798 | Normal room setpoint cooling (weather-compensated cooling) | Normal-Raumtemperatur Kühlbetrieb | S16 | 0.1 | R/W | –³ | – |
| 31799 / 31800 / 31801 | Eco room setpoint cooling (weather-compensated cooling) | Spar-Raumtemperatur Kühlbetrieb | S16 | 0.1 | R/W | –³ | – |

¹ Reading checked, writing not yet.
² Not written by the integration.
³ HovalConnect gateway firmware 2.39 and later. Used while the circuit's status (1501–1503)
shows cooling at strategy 0, 1 or 2.

## Domestic hot water

| Address | Key | Datapoint (Hoval) | Type | Scale | Access | Verified |
|---|---|---|---|---|---|---|
| 1496 | `dhw_mode` | Betriebswahl Warmwasser | LIST | – | R/W | y |
| 1497 | `dhw_normal_target_temp` | Normal-Warmwassertemperatur | S16 | 0.1 | R/W | y |
| 1498 | `dhw_eco_target_temp` | Spar-Warmwassertemperatur | U8 | 1 | R/W | y |
| 1499 | `dhw_actual_target_temp` | Warmwasser-Soll | S16 | 0.1 | R | y |
| 1500 | `dhw_current_temp` | Warmwasser-Ist SF | S16 | 0.1 | R | y |
| 27483 | `dhw_bottom_temp` | Warmwasser - Isttemperatur Unten (SF2) (only with this sensor) | S16 | 0.1 | R | – ¹ |
| 1504 | `dhw_status` | Status Warmwasserregelung | U8 | enum | R | – ² |
| 27509 | `smart_grid_offset_dhw` | Smart-Grid (Offset) WW-Sollwert | S16 | 0.1 K | R/W | y |

¹ From the Modbus guideline (example sheet), which lists it as U16. Not every
tank has this sensor; on an installation without it the controller reads 0,
which the integration takes as "no sensor". Not checked yet with the sensor
fitted.

² The datapoint list documents codes 0–8, 12 and 13; the guideline
additionally lists 9 (frost protection). The integration uses the
guideline's list.

## Smart Grid

| Address | Key | Datapoint (Hoval) | Type | Scale | Access | Verified |
|---|---|---|---|---|---|---|
| 27545 | `smart_grid_mode` | Smart Grid über Systembus | U8 | enum | R/W | y |
| 27546 | `smart_grid_trigger` | Auslöser Smart Grid Funktion | U8 | enum | R/W | y |
| 28837 | `smart_grid_offset_buffer_142_heating` | Smart-Grid (Offset) Puffer-Soll.Heizen (PS UnitId 142) | S16 | 0.1 K | R/W | – |
| 28838 | `smart_grid_offset_buffer_142_cooling` | Smart-Grid (Offset) Puffer-Soll.Kühlen (PS UnitId 142) | S16 | 0.1 K | R/W | – |
| 28839 | `smart_grid_offset_buffer_heating` | Smart-Grid (Offset) Puffer-Soll.Heizen (PS UnitId 143) | S16 | 0.1 K | R/W | n³ |
| 28840 | `smart_grid_offset_buffer_cooling` | Smart-Grid (Offset) Puffer-Soll.Kühlen (PS UnitId 143) | S16 | 0.1 K | R/W | – |

³ On an installation without a buffer module (PS), the controller answers
with "illegal data address" (Modbus exception 0x02), see
[Differences from Hoval's documentation](#differences-from-hovals-documentation).
The buffer offsets are therefore only offered while their module is found
(see [Buffer module detection](#buffer-module-detection)).

## Buffer module detection

Read when the integration starts and when the experimental functions are
opened. A value other than 0 within -20 to 110 °C at either buffer sensor
means the heat pump has a buffer module (PS); then the flow setpoint raise
isn't offered (Hoval), and the module's buffer sensors and setpoint are
shown as sensors (a buffer sensor without such a value disabled). An error
response or 0 at both means there is none. These registers belong to the
buffer modules PS UnitId 142 and 143, not to the heat generator.

Hoval's constellations: a heating buffer, or a combined heating/cooling
buffer, is module 143 (heating buffer: top sensor only; combined: both).
A separate heating and cooling buffer uses 143 for the heating buffer (top
sensor) and 142 for the cooling buffer (bottom sensor KPF); with both
modules found, the entities are named heating / cooling buffer.

| Address | Key | Datapoint (Hoval) | Type | Scale | Access | Verified |
|---|---|---|---|---|---|---|
| 17324 / 17386 | `buffer_module_temp_142` / `_143` | Puffer PF/KPF2 Ist (PS UnitId 142 / 143), top | S16 | 0.1 | R | y (143) |
| 17325 / 17387 | `buffer_module_temp2_142` / `_143` | Puffer PF2/KPF Ist, bottom | S16 | 0.1 | R | y (143) |
| 17323 / 17385 | `buffer_module_setpoint_142` / `_143` | Puffer-Soll | S16 | 0.1 | R | y (143) |
| 17322 / 17384 | `buffer_module_status_142` / `_143` | Status Puffer | U8 | enum | R | – |

The datapoint list gives the buffer status codes for the charging and for
the discharging control, with different texts for 2 and 3 (charging:
"charging", "setpoint reached, run-on"; discharging: "setpoint not reached",
"switching delay"). The integration names them so that they hold for both:
"demand, setpoint not reached" and "demand, switching delay / run-on".

## Solar modules

Up to 16 solar modules (SOL UnitId 65–80), each with collectors 1 / 2 and
solar storage tanks 1–4. The table lists the addresses of the first module
(UnitId 65); each following module has the same datapoints 86 addresses
higher for 1–86 and 23 higher for 29067–29089, e.g. the first collector's
temperature at 87 for UnitId 66 and at 1291 for UnitId 80. Which UnitId a
solar module has depends on the installation, so the integration looks at
all 16. It is 64 plus the number the controller's display shows for the
module under "Service", e.g. 80 for "TTE-SOL (16)", the solar module's
default according to Hoval.

`y (1)` = checked by a user on an installation with a solar module at
UnitId 80, for collector 1 and storage tank 1 only; of the status values,
only "charging" has been seen. The flow rate read 0 there while the pump was
running, so its scale is still open. The flow sensor is optional according
to Hoval, so the flow rate is created disabled.

Read when the integration starts and when the experimental functions are
opened, for each of the 16 modules: a value other than 0 within -30 to
300 °C at the first collector's sensor (1), or within -20 to 110 °C at the
first storage tank's bottom sensor (71), means the installation has this
solar module. An error response or 0 at both means it hasn't; an
installation without the module answers with "illegal data address"
(Modbus exception 0x02, checked), and the second sensor is then not asked.
The other temperature sensors are looked for the same way once the module
is found: a second collector or a further storage tank gets entities if one
of its sensors is found, and a temperature sensor without such a value is
created disabled.

The keys contain the module's UnitId, e.g. `solar_collector_temp_80_1` for
the first collector of UnitId 80.

| Addresses | Key | Datapoint (Hoval) | Type | Scale | Access | Verified |
|---|---|---|---|---|---|---|
| 1 / 2 | `solar_collector_temp_65_1` / `_2` | TKO1 / TKO2 Kollektor Temperatur | S16 | 0.1 | R | y (1) |
| 80 / 84 | `solar_collector_flow_temp_65_1` / `_2` | TKV Kollektorvorlauf Temp. | S16 | 0.1 | R | – |
| 81 / 85 | `solar_collector_return_temp_65_1` / `_2` | TKR Kollektorruecklauf Temp. | S16 | 0.1 | R | – |
| 29083 / 29084 | `solar_collector_target_temp_65_1` / `_2` | Akt. Soll Kollektor Temp. | S16 | 0.1 | R | y (1) |
| 10 / 5 | `solar_collector_power_65_1` / `_2` | Kollektorleistung aktuell | S16 | 0.1 kW | R | y (1) |
| 8 / 3 | `solar_yield_total_65_1` / `_2` | Gesamtertrag Kollektor | S32 | 1 kWh | R | y (1) |
| 29088 / 29089 | `solar_yield_partial_65_1` / `_2` | Teilertrag Kollektor | U16 | 1 kWh | R | – |
| 6 / 7 | `solar_pump_operating_hours_65_1` / `_2` | Betriebsstunden PS Pumpe Solar | U16 | 1 h | R | – |
| 82 / 86 | `solar_pump_speed_65_1` / `_2` | PS akt. Drehzahl Pumpe Solar | U8 | 1 % | R | y (1) |
| 79 / 83 | `solar_flow_rate_65_1` / `_2` | VSol Volumenstrom Solarkreis | S16 | 0.01 L/min | R | – |
| 69 / 70 | `solar_status_65_1` / `_2` | Status Solarregelung | U8 | enum | R | y (1) |
| 71 / 73 / 75 / 77 | `solar_storage_bottom_65_1` … `_4` | TU Speicher unten Temp. | S16 | 0.1 | R | y (1) |
| 72 / 74 / 76 / 78 | `solar_storage_top_65_1` … `_4` | TO Speicher oben Temp. | S16 | 0.1 | R | – |
| 29079–29082 | `solar_storage_setpoint_65_1` … `_4` | Solltemperatur Speicher | S16 | 0.1 | R/W (only read) | y (1) |

Status of the solar control: 0 = off, 1 = charging, 2 = fault, 3 = warning
/ info.

## Ventilation modules

Ventilation units (HomeVent) on a ventilation module (HV, UnitId 513–528).
Which UnitId a unit has depends on the installation, so the integration
looks at all 16. None of these registers has been checked on a real
installation yet; the addresses and value lists come from the datapoint
list and match a configuration of an installation with UnitId 520.

Read when the integration starts and when the experimental functions are
opened: a value other than 0 within -20 to 110 °C at the extract air
temperature means the module is there. Its CO2 and VOC sensors (ppm) are
looked for once the module is found: a value from 1 to 10000 means the
sensor is fitted; one without such a value is created disabled.

Each module has two blocks of 13 registers. The first starts at 23531 for
UnitId 513, the second at 28843; both are 13 higher for each further
module. The table gives the offset within the block and, as an example, the
address for UnitId 520.

| Block offset | Address (520) | Key (with the UnitId) | Datapoint (Hoval) | Type | Scale | Access | Verified |
|---|---|---|---|---|---|---|---|
| 1st + 0 | 23622 | `ventilation_mode` | Betriebswahl Lüftung | LIST | – | R/W | – |
| 1st + 1 | 23623 | `ventilation_normal_modulation` | Normal-Lüftungsmodulation (15–100 %) | U8 | 1 % | R/W | – |
| 1st + 2 | 23624 | `ventilation_eco_modulation` | Spar-Lüftungsmodulation (15–100 %) | U8 | 1 % | R/W | – |
| 1st + 3 | 23625 | `ventilation_airflow_setpoint` | Lüftungsmodulation (Luftmenge Soll) | U8 | 1 % | R | – |
| 1st + 4 | 23626 | `ventilation_humidity_setpoint` | Feuchte Sollwert (30–65 %) | U8 | 1 % | R/W | – |
| 1st + 5 | 23627 | `ventilation_extract_air_humidity` | Feuchtigkeit Abluft | U8 | 1 % | R | – |
| 1st + 6 | 23628 | `ventilation_voc_extract_air_percent` | VOC Abluft | U8 | 1 % | R | – |
| 1st + 7 | 23629 | `ventilation_voc_outdoor_air_percent` | VOC Aussenluft | U8 | 1 % | R | – |
| 1st + 9 | 23631 | `ventilation_status` | Status Lüftungsregelung | U8 | enum | R | – |
| 1st + 10 | 23632 | `ventilation_outdoor_air_temp` | Temperatur Aussenluft | S16 | 0.1 | R | – |
| 1st + 11 | 23633 | `ventilation_extract_air_temp` | Temperatur Abluft | S16 | 0.1 | R | – |
| 1st + 12 | 23634 | `ventilation_airflow` | Ventilator Fortluft soll (Luftmenge Ist) | U8 | 1 % | R | – |
| 2nd + 3 | 28937 | `ventilation_maintenance_remaining` | Restlaufzeit Wartungszähler (weeks) | S32 | 7 d | R | – |
| 2nd + 6 | 28940 | `ventilation_co2_extract_air_percent` | CO2 Abluft | U8 | 1 % | R | – |
| 2nd + 7 | 28941 | `ventilation_co2_extract_air` | CO2 Abluft Rohwert | U16 | 1 ppm | R | – |
| 2nd + 8 | 28942 | `ventilation_voc_extract_air` | VOC Abluft Rohwert | U16 | 1 ppm | R | – |
| 2nd + 9 | 28943 | `ventilation_voc_outdoor_air` | VOC Aussenluft Rohwert | S16 | 1 ppm | R | – |

Operating mode: 0 = standby, 1 = week 1, 2 = week 2, 4 = constant (airflow
of 1st + 1), 5 = eco (airflow of 1st + 2). Status of the ventilation
control: 0 = off (standby), 1 = normal, 2 = VOC mode, 3 = humidity mode,
4 = frost protection, 5 = CoolVent, 6 = fault, 7 = summer humidity, 8 =
switch-off delay.

Not used: 1st + 8 (air quality control, writable, without a value list),
the maintenance and cleaning settings and acknowledgement in the 2nd block,
and the commands (32132 for UnitId 513, 1 higher per module: processor
reset, fault reset).

## Other registers checked on a real installation

Not used by the integration (yet), but checked on a real installation.

| Address | Datapoint (Hoval) | Type | Scale | Access | Verified |
|---|---|---|---|---|---|
| 23739 | Temperatur Überhöhung/Abschlag WEZ | S16 | 0.1 K | R/W | y (read) |
| 31920 | Drehzahl Ist (compressor speed) | S32 | 0.1 % | R | y |

- **23739** raises the heat generator's setpoint for every demand.
- **31920** matches the modulation (18726), e.g. 300 = 30.0 %.

## Differences from Hoval's documentation

Where the documentation and a real installation disagree, the integration
follows the installation.

- **18724** (heat generator target temperature): the datapoint list gives
  0 decimals, the guideline /10. The raw values are tenths of a degree
  (e.g. 400 = 40.0 °C), as in the guideline.
- **1505**: named "Wärmemenge Heizen" in the list, but holds heating plus
  hot water (the sum of 27484 and 27488).
- **1539**: the list describes it as "WEZ-Status" (burner status). It
  reports the status codes of the heat pump's controller (WFA200) that the
  guideline lists for 18723, e.g. 8 = defrost, 51 = condenser pump lead
  time. With the ECR461 controller (older Thermalia and Belaria models,
  see the README) the codes have other
  meanings (list from Hoval, e.g. 1 = frost protection, 10 = heating with
  the heat pump); the integration picks the list by the option "Heat pump
  controller". The ECR461 has no energy meters, so 1505, 18731, 18733,
  18735, 25611, 25613, 27467, 27484, 27488 and 27490 read 0 there.
- **1534**: 255 means "no error". Hoval's lists for the WFA200 and the
  ECR461 encode the other codes the same way: 64–127 = W01–W64, 128–191 =
  B01–B64, 192–254 = E01–E63 (e.g. 74 = W11, 128 = B01, 192 = E01); they
  differ only in which codes occur.
- **1501–1503** (status of the circuit's control): the datapoint list
  documents codes 0–19, 22, 23 and 26; the guideline additionally lists
  24/25 (away, heating/cooling) and 27 (Smart Grid preferred operation,
  cooling). The integration uses the guideline's list.
- **19658** (mixing valve, S8): the gateway sign-extends the value to
  16 bits, so negative positions read correctly as signed 16-bit values.
- **1490–1492** (constant flow setpoint heating): the list gives a range of
  10.0–110.0 °C, but according to Hoval the value must be 0 while a circuit
  cools with control strategy 4 or 5. With constant control (strategy 3),
  1490–1492 and 19482/23755/23756 decide the mode: heating while only the
  heating setpoint is above 0, cooling while only the cooling setpoint is,
  off while both are 0 (Hoval).
- **28839/28840** (Smart Grid offset buffer): the guideline names these
  addresses, while the datapoint list assigns them to buffer module PS
  UnitId 143. On an installation without a PS module (buffer sensor WPF on
  the heat generator), 28839 doesn't exist: the controller answers with
  Modbus exception 0x02. Ranges: list 0–90 K / −30–0 K, guideline 0–30 K. The same
  difference exists for 27509 (list 0–80 K, guideline 0–30 K). The
  integration uses the list's ranges.
- **18740/18741** (speed of the main pump, flow rate): read 0 on a heat
  pump, even while the pumps run. The integration uses the heat pump
  controller's registers 27495 (speed of the circulation pump) and 31707
  (averaged flow rate) instead.
- **31908** ("Drehzahl CP"): the datapoint list gives the unit l/min, but
  the value is the pump speed in tenths of a percent (400 = 40 %, the same
  as 27495).
- **18724** (heat generator target temperature) is rounded down to 0.5 K,
  e.g. a circuit setpoint of 36.3 °C plus 1.0 K gives 37.0 °C.
- **30684** (raise of the flow setpoint, HC1): the datapoint list gives a
  step of 1.0 K, but the controller accepts and applies 0.1 K steps. Only
  the resulting 18724 is rounded down to 0.5 K: with a circuit setpoint of
  36.3 °C, 1.5 K gives 37.5 °C and 1.7 K gives 38.0 °C. A finer raise
  therefore shifts the circuit setpoint at which 18724 moves up a step; on
  average, 18724 is about 0.25 K below circuit setpoint plus raise.
- **HC2/HC3**: the guideline notes that heating circuits 2 and 3 are often
  connected to an HKWW extension module, which uses different addresses.
  The integration uses the heat generator module's circuits 2 and 3.
