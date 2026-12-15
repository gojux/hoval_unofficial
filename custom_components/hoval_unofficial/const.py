"""Constants for the Hoval Heat Pump Integration (unofficial)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from homeassistant.components.water_heater import STATE_ECO
from homeassistant.components.climate import HVACMode, PRESET_ECO
from homeassistant.const import STATE_OFF

DOMAIN = "hoval_unofficial"

CONF_DEVICE_ID = "device_id"

DEFAULT_NAME = "Heat Pump"
DEFAULT_PORT = 502
DEFAULT_DEVICE_ID = 1
# The Hoval gateway stops answering on a connection that has been idle for
# about 20-30 seconds; a shorter interval keeps the connection alive.
DEFAULT_SCAN_INTERVAL = 20  # seconds
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 300
# Modbus request timeout, in seconds. A short timeout lets the retries
# (coordinator.py) get past a dead connection quickly; the gateway answers
# well within it.
DEFAULT_TIMEOUT = 3.0
MIN_TIMEOUT = 1.0
MAX_TIMEOUT = 60.0
# Minimum gap around each request to the controller, in milliseconds, kept by
# Home Assistant's shared Modbus connection for this device ID. 0 = no gap.
CONF_MESSAGE_SPACING = "message_spacing"
DEFAULT_MESSAGE_SPACING = 0
MAX_MESSAGE_SPACING = 2000

RegisterType = Literal["holding", "input"]
DataType = Literal["int16", "uint16", "int32", "uint32", "float32"]


@dataclass(frozen=True)
class RegisterDef:
    """Describes a single Modbus register."""

    key: str                     # unique internal key
    name: str                    # display name in HA
    address: int                 # Modbus register address (0-based)
    register_type: RegisterType = "holding"  # "holding" or "input"
    data_type: DataType = "int16"
    scale: float = 1.0           # raw_value * scale = displayed value
    unit: str | None = None
    device_class: str | None = None
    state_class: str | None = "measurement"
    writable: bool = False       # only relevant for number/switch
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None
    precision: int | None = None  # suggested number of displayed decimals
    enabled_default: bool = True
    # Listed under "Diagnostic" on the device page.
    diagnostic: bool = False
    # A temperature a sensor measures. It doesn't jump to exactly 0, so
    # such a reading is held back (see ZERO_JUMP_KELVIN in coordinator.py).
    measured_temp: bool = False

    @property
    def register_count(self) -> int:
        """Number of 16-bit registers this value occupies."""
        return 2 if self.data_type in ("int32", "uint32", "float32") else 1

    def clamp(self, value: float) -> float:
        """Limits a value to the register's range, where it has one."""
        if self.min_value is not None:
            value = max(value, self.min_value)
        if self.max_value is not None:
            value = min(value, self.max_value)
        return value


# --------------------------------------------------------------------------
# HOVAL SENSOR REGISTERS
#
# Real register map confirmed for a Hoval heat pump controller. If you're
# adapting this to a different Hoval model, double-check these against
# your own controller's Modbus documentation -- addresses can still vary
# by firmware/model.
# --------------------------------------------------------------------------

SENSOR_REGISTERS: list[RegisterDef] = [
    # --- Key temperatures (most commonly relevant at a glance) ---
    RegisterDef(
        key="outdoor_temp",
        name="Outdoor temperature",
        address=1477,
        data_type="int16",
        scale=0.1,
        unit="°C",
        device_class="temperature",
        measured_temp=True,
    ),
    RegisterDef(
        key="heat_generator_actual_temp",
        name="Heat generator actual temperature",
        address=18725,  # same register as 1525
        data_type="int16",
        scale=0.1,
        precision=1,
        unit="°C",
        device_class="temperature",
        measured_temp=True,
    ),
    RegisterDef(
        key="heat_generator_target_temp",
        name="Heat generator target temperature",
        address=18724,  # same register as 1531
        data_type="int16",
        scale=0.1,
        unit="°C",
        device_class="temperature",
    ),
    RegisterDef(
        key="return_temp_heat_generator",
        name="Return temperature heat generator",
        address=18742,  # same register as 1535
        data_type="int16",
        scale=0.1,
        precision=1,
        unit="°C",
        device_class="temperature",
        measured_temp=True,
    ),
    # Only polled with a buffer sensor (CONF_BUFFER_SENSOR): without one, some
    # controllers don't answer for it, so the first refresh doesn't read it;
    # the sensor is created and enabled once a buffer sensor is found.
    RegisterDef(
        key="buffer_temp",
        name="Buffer temperature",
        address=27493,
        data_type="int32",
        scale=0.1,
        unit="°C",
        device_class="temperature",
        measured_temp=True,
        enabled_default=False,
    ),

    # --- Efficiency / live power ---
    RegisterDef(
        key="cop",
        name="Coefficient of Performance (COP)",
        address=27490,
        data_type="uint16",
        scale=0.1,
        precision=1,
    ),
    RegisterDef(
        key="seasonal_performance_factor",
        name="Seasonal performance factor (SPF)",
        address=27467,
        data_type="uint16",
        scale=0.1,
        precision=1,
    ),
    RegisterDef(
        key="current_power_output",
        name="Current power output",
        address=18731,
        data_type="uint32",
        scale=0.1,
        precision=1,
        unit="kW",
        device_class="power",
    ),
    RegisterDef(
        key="current_cooling_power",
        name="Current cooling power",
        address=18735,
        data_type="uint32",
        scale=0.1,
        precision=1,
        unit="kW",
        device_class="power",
        enabled_default=False,
    ),
    RegisterDef(
        key="electrical_power_input_heat_generator",
        name="Current electrical power input heat generator",
        address=25611,
        data_type="int16",
        scale=0.01,
        precision=2,
        unit="kW",
        device_class="power",
    ),
    RegisterDef(
        key="modulation",
        name="Modulation",
        address=18726,
        data_type="uint16",
        precision=0,
        unit="%",
    ),
    # Registers of the heat pump's controller (WFA). The heat generator's own
    # flow rate and pump speed registers (18741, 18740) read 0 on a heat pump.
    RegisterDef(
        key="heat_pump_flow_rate",
        name="Heat pump flow rate",
        address=31707,  # averaged
        data_type="int32",
        scale=0.1,
        precision=1,
        unit="L/min",
        device_class="volume_flow_rate",
        enabled_default=False,
    ),
    RegisterDef(
        key="heat_pump_circulation_pump_speed",
        name="Heat pump circulation pump speed",
        address=27495,
        data_type="int32",
        precision=0,
        unit="%",
        enabled_default=False,
    ),

    # --- Heating circuit 1 diagnostics ---
    RegisterDef(
        key="flow_temp_hc1",
        name="Current flow temperature HC1",
        address=1513,
        data_type="int16",
        scale=0.1,
        unit="°C",
        device_class="temperature",
        measured_temp=True,
    ),
    RegisterDef(
        key="supply_target_temp_hc1",
        name="Supply target temperature HC1",
        address=19562,
        data_type="int16",
        scale=0.1,
        precision=1,
        unit="°C",
        device_class="temperature",
    ),
    RegisterDef(
        key="mixing_valve_hc1",
        name="Mixing valve HC1",
        address=19658,
        data_type="int16",
        precision=0,
        unit="%",
    ),
    # --- Heating circuits 2 and 3, the same as heating circuit 1 ---
    *(
        reg
        for circuit, flow, target, mixer in (
            (2, 1514, 19563, 19659),
            (3, 1515, 19564, 19660),
        )
        for reg in (
            RegisterDef(
                key=f"flow_temp_hc{circuit}",
                name=f"Current flow temperature HC{circuit}",
                address=flow,
                data_type="int16",
                scale=0.1,
                unit="°C",
                device_class="temperature",
                measured_temp=True,
            ),
            RegisterDef(
                key=f"supply_target_temp_hc{circuit}",
                name=f"Supply target temperature HC{circuit}",
                address=target,
                data_type="int16",
                scale=0.1,
                precision=1,
                unit="°C",
                device_class="temperature",
            ),
            RegisterDef(
                key=f"mixing_valve_hc{circuit}",
                name=f"Mixing valve HC{circuit}",
                address=mixer,
                data_type="int16",
                precision=0,
                unit="%",
            ),
        )
    ),

    # --- Cumulative energy meters ---
    RegisterDef(
        key="heat_quantity_heat_generator",
        name="Heat quantity heat generator",
        address=1505,
        data_type="uint32",
        scale=0.001,
        precision=3,
        unit="MWh",
        state_class="total_increasing",
        device_class="energy",
    ),
    RegisterDef(
        key="heat_quantity_heating",
        name="Heat quantity heating",
        address=27484,
        data_type="uint32",
        scale=0.001,
        precision=3,
        unit="MWh",
        state_class="total_increasing",
        device_class="energy",
    ),
    RegisterDef(
        key="heat_quantity_hot_water",
        name="Heat quantity hot water",
        address=27488,
        data_type="uint32",
        scale=0.001,
        precision=3,
        unit="MWh",
        state_class="total_increasing",
        device_class="energy",
    ),
    RegisterDef(
        key="cooling_energy",
        name="Cooling energy",
        address=18733,
        data_type="uint32",
        scale=0.001,
        precision=3,
        unit="MWh",
        state_class="total_increasing",
        device_class="energy",
        enabled_default=False,
    ),
    RegisterDef(
        key="total_electrical_energy_heat_generator",
        name="Total electrical energy heat generator",
        address=25613,
        data_type="uint32",
        scale=0.001,
        precision=3,
        unit="MWh",
        state_class="total_increasing",
        device_class="energy",
    ),

    # --- Usage counters (operating hours / switching cycles) ---
    RegisterDef(
        key="switching_cycles_heat_generator",
        name="Switching cycles heat generator",
        address=1518,
        data_type="uint32",
        precision=0,
        state_class="total_increasing",
        diagnostic=True,
    ),
    RegisterDef(
        key="switching_cycles_heat_generator_above_50",
        name="Switching cycles heat generator >50%",
        address=18729,
        data_type="uint32",
        precision=0,
        state_class="total_increasing",
        diagnostic=True,
    ),
    RegisterDef(
        key="operating_hours_heat_generator",
        name="Operating hours heat generator",
        address=1507,  # same as 1516
        data_type="uint32",
        precision=0,
        unit="h",
        state_class="total_increasing",
        device_class="duration",
        diagnostic=True,
    ),
    RegisterDef(
        key="operating_hours_heat_generator_above_50",
        name="Operating hours heat generator >50%",
        address=18727,
        data_type="uint32",
        precision=0,
        unit="h",
        state_class="total_increasing",
        device_class="duration",
        diagnostic=True,
    ),

    # --- Diagnostics / status codes (least everyday-relevant) ---
    RegisterDef(
        key="heat_generator_status_code",
        name="Heat generator status code",
        address=1539,  # same register as 18723 FA status
        data_type="uint16",
        enabled_default=False,
        diagnostic=True,
    ),
]

# The buffer sensor (WPF); 0 without one.
BUFFER_SENSOR_REGISTER = next(reg for reg in SENSOR_REGISTERS if reg.key == "buffer_temp")

# Writable registers (e.g. setpoints) beyond the DHW/heating-circuit
# setpoints already handled by water_heater.py/climate.py, exposed as
# "number" entities. Assembled at the end of this file, once the Smart Grid
# offset registers below are defined.
NUMBER_REGISTERS: list[RegisterDef] = []

# --------------------------------------------------------------------------
# DHW (Domestic Hot Water) REGISTERS
#
# Used by the "water_heater" entity in water_heater.py.
# --------------------------------------------------------------------------

DHW_CURRENT_TEMP_REGISTER = RegisterDef(
    key="dhw_current_temp",
    name="DHW Temperature",
    address=1500,
    data_type="int16",
    scale=0.1,
    unit="°C",
    device_class="temperature",
    measured_temp=True,
)

DHW_NORMAL_TARGET_TEMP_REGISTER = RegisterDef(
    key="dhw_normal_target_temp",
    name="DHW Normal Target Temperature",
    address=1497,
    data_type="int16",
    scale=0.1,
    unit="°C",
    device_class="temperature",
    writable=True,
    min_value=10.0,
    max_value=70.0,
    step=1.0,
)

DHW_ECO_TARGET_TEMP_REGISTER = RegisterDef(
    key="dhw_eco_target_temp",
    name="DHW Eco Target Temperature",
    address=1498,
    data_type="int16",
    scale=1.0,
    unit="°C",
    device_class="temperature",
    writable=True,
    min_value=10.0,
    max_value=70.0,
    step=1.0,
)

# We have to use a different read register for actual target temperature because
# it can be different from constant target temperature when set to other mode than contanst.
DHW_ACTUAL_TARGET_TEMP_REGISTER = RegisterDef(
    key="dhw_actual_target_temp",
    name="DHW Actual Target Temperature",
    address=1499,
    data_type="int16",
    scale=0.1,
    unit="°C",
    device_class="temperature",
)

DHW_MODE_REGISTER = RegisterDef(
    key="dhw_mode",
    name="DHW Mode",
    address=1496,
    data_type="uint16",
    scale=1.0,
    writable=True,
)

# Second tank sensor (SF2) at the bottom of the tank; DHW_CURRENT_TEMP_REGISTER
# is then the one at the top. Not every tank has it, and without it the
# controller reads 0. Only polled once found (CONF_DHW_BOTTOM_SENSOR), so the
# first refresh doesn't read it.
DHW_BOTTOM_TEMP_REGISTER = RegisterDef(
    key="dhw_bottom_temp",
    name="DHW temperature bottom",
    address=27483,
    data_type="int16",
    scale=0.1,
    unit="°C",
    device_class="temperature",
    measured_temp=True,
    enabled_default=False,
)

# State of the hot water control ("Status Warmwasserregelung"), as a
# translated diagnostic enum (see DHW_STATUS_MAP).
DHW_STATUS_REGISTER = RegisterDef(
    key="dhw_status",
    name="Status hot water",
    address=1504,
    data_type="uint16",
    enabled_default=False,
)
DHW_STATUS_UNKNOWN = "unknown"
# Raw register value -> enum sensor state, as listed in Hoval's Modbus
# guideline. Unlisted values fall back to DHW_STATUS_UNKNOWN.
DHW_STATUS_MAP: dict[int, str] = {
    0: "switched_off",
    1: "normal_charging",
    2: "comfort_charging",
    3: "forced_reduction",
    4: "forced_charging",
    5: "fault",
    6: "draw_off",
    7: "warning",
    8: "reduced_charging",
    9: "frost_protection",
    12: "smart_grid_preferred",
    13: "smart_grid_forced_consumption",
}
DHW_STATUS_OPTIONS: list[str] = [*DHW_STATUS_MAP.values(), DHW_STATUS_UNKNOWN]

# All DHW registers, polled together with SENSOR_REGISTERS/NUMBER_REGISTERS
# by the coordinator.
DHW_REGISTERS: list[RegisterDef] = [
    DHW_CURRENT_TEMP_REGISTER,
    DHW_NORMAL_TARGET_TEMP_REGISTER,
    DHW_ECO_TARGET_TEMP_REGISTER,
    DHW_ACTUAL_TARGET_TEMP_REGISTER,
    DHW_MODE_REGISTER,
    DHW_BOTTOM_TEMP_REGISTER,
    DHW_STATUS_REGISTER,
]

# Raw values expected in DHW_MODE_REGISTER. Adjust these to match your heat
# pump's actual Modbus map (e.g. some controllers use 0/1/2, others use bit
# flags or different codes entirely).
DHW_MODE_OFF = 0
DHW_MODE_CONSTANT = 4
DHW_MODE_WEEK1 = 1
DHW_MODE_WEEK2 = 2
DHW_MODE_ECO = 6

DHW_STATE_CONSTANT = "constant"
DHW_STATE_WEEK1 = "week_1"
DHW_STATE_WEEK2 = "week_2"


# DHW operating mode <-> Home Assistant water_heater operation mode mapping.
# "Aus" -> STATE_OFF, "Ein" -> STATE_PERFORMANCE (forced/continuous heating),
# "Zeitsteuerung" -> STATE_ECO (efficient, schedule-driven operation).
# These are standard HA water_heater states, so the frontend shows sensible
# translated labels and icons out of the box.
DHW_MODE_TO_OPERATION: dict[int, str] = {
    DHW_MODE_OFF: STATE_OFF,
    DHW_MODE_CONSTANT: DHW_STATE_CONSTANT,
    DHW_MODE_WEEK1: DHW_STATE_WEEK1,
    DHW_MODE_WEEK2: DHW_STATE_WEEK2,
    DHW_MODE_ECO: STATE_ECO,
}
OPERATION_TO_DHW_MODE: dict[str, int] = {
    operation: raw_value for raw_value, operation in DHW_MODE_TO_OPERATION.items()
}

# Room climate
CLIMATE_MODE_OFF = 0
CLIMATE_MODE_CONSTANT = 4
CLIMATE_MODE_WEEK1 = 1
CLIMATE_MODE_WEEK2 = 2
CLIMATE_MODE_ECO = 5

# HVACMode is a closed enum (unlike water_heater's free-form operation_list),
# so WEEK1/WEEK2/ECO can't each get their own hvac_mode -- they all collapse
# into HVACMode.AUTO ("the controller decides based on a schedule/program").
# Which specific program is active (week1 / week2 / eco) is exposed
# separately via preset_mode (see CLIMATE_PRESET_* below), the same way a
# real thermostat's "Auto" mode can still have "Eco"/"Away" presets.
CLIMATE_MODE_TO_HVAC: dict[int, str] = {
    CLIMATE_MODE_OFF: HVACMode.OFF,
    CLIMATE_MODE_CONSTANT: HVACMode.HEAT,
    CLIMATE_MODE_WEEK1: HVACMode.AUTO,
    CLIMATE_MODE_WEEK2: HVACMode.AUTO,
    CLIMATE_MODE_ECO: HVACMode.AUTO,
}
# Note: HVAC_TO_CLIMATE_MODE is intentionally NOT built by inverting
# CLIMATE_MODE_TO_HVAC anymore (that would be lossy: 3 raw codes map to the
# single HVACMode.AUTO, so inverting the dict would silently drop 2 of the
# 3). async_set_hvac_mode only ever needs to send OFF or CONSTANT directly;
# selecting a specific AUTO variant (week1/week2/eco) goes through
# async_set_preset_mode instead -- see climate.py.
HVAC_TO_CLIMATE_MODE: dict[str, int] = {
    HVACMode.OFF: CLIMATE_MODE_OFF,
    HVACMode.HEAT: CLIMATE_MODE_CONSTANT,
    HVACMode.AUTO: CLIMATE_MODE_WEEK1,  # default AUTO variant if none was selected yet
}

# Preset modes, only meaningful/selectable while hvac_mode == AUTO. PRESET_ECO
# is HA's own built-in preset constant (gets a translated label + icon for
# free); "week1"/"week2" are specific to this controller and need their own
# translation (see translations/en.json / translations/de.json / icons.json).
CLIMATE_PRESET_WEEK1 = "week1"
CLIMATE_PRESET_WEEK2 = "week2"

CLIMATE_MODE_TO_PRESET: dict[int, str] = {
    CLIMATE_MODE_WEEK1: CLIMATE_PRESET_WEEK1,
    CLIMATE_MODE_WEEK2: CLIMATE_PRESET_WEEK2,
    CLIMATE_MODE_ECO: PRESET_ECO,
}
PRESET_TO_CLIMATE_MODE: dict[str, int] = {
    preset: raw_value for raw_value, preset in CLIMATE_MODE_TO_PRESET.items()
}
# Presets are only ever shown while hvac_mode == HVACMode.AUTO (see
# HovalRoomClimate.preset_modes in climate.py, which returns this list only
# in that case, and None otherwise). Since presets are never selectable
# outside of AUTO, there's no need for a "None" placeholder option --
# whenever the picker is shown at all, a real program (week1/week2/eco) is
# always active and selectable.
CLIMATE_PRESET_OPTIONS: list[str] = list(CLIMATE_MODE_TO_PRESET.values())

# Smart Grid offset (in Kelvin), applied on top of a heating circuit's own
# setpoint while Smart Grid is in preferred operation -- see
# SMART_GRID_MODE_REGISTER further below. Exposed as a writable "number"
# entity per circuit (see HeatingCircuit.smart_grid_offset_reg,
# NUMBER_REGISTERS), disabled by default.
SMART_GRID_OFFSET_HC1_REGISTER = RegisterDef(
    key="smart_grid_offset_hc1",
    name="Smart Grid Offset Heating Circuit 1",
    address=27528,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=0,
    max_value=12,
    step=0.5,
    enabled_default=False,
)
SMART_GRID_OFFSET_HC2_REGISTER = RegisterDef(
    key="smart_grid_offset_hc2",
    name="Smart Grid Offset Heating Circuit 2",
    address=27529,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=0,
    max_value=12,
    step=0.5,
    enabled_default=False,
)
SMART_GRID_OFFSET_HC3_REGISTER = RegisterDef(
    key="smart_grid_offset_hc3",
    name="Smart Grid Offset Heating Circuit 3",
    address=27530,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=0,
    max_value=12,
    step=0.5,
    enabled_default=False,
)
SMART_GRID_OFFSET_COOLING_HC1_REGISTER = RegisterDef(
    key="smart_grid_offset_cooling_hc1",
    name="Smart Grid Offset Cooling Heating Circuit 1",
    address=27531,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=-60,
    max_value=0,
    step=0.5,
    enabled_default=False,
)
SMART_GRID_OFFSET_COOLING_HC2_REGISTER = RegisterDef(
    key="smart_grid_offset_cooling_hc2",
    name="Smart Grid Offset Cooling Heating Circuit 2",
    address=27532,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=-60,
    max_value=0,
    step=0.5,
    enabled_default=False,
)
SMART_GRID_OFFSET_COOLING_HC3_REGISTER = RegisterDef(
    key="smart_grid_offset_cooling_hc3",
    name="Smart Grid Offset Cooling Heating Circuit 3",
    address=27533,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=-60,
    max_value=0,
    step=0.5,
    enabled_default=False,
)

# Control strategy of a heating circuit (how the controller determines the
# flow setpoint). Exposed as a disabled-by-default diagnostic enum sensor
# per circuit, see HeatingCircuit.control_strategy_reg.
CONTROL_STRATEGY_HC1_REGISTER = RegisterDef(
    key="control_strategy_hc1",
    name="Control Strategy Heating Circuit 1",
    address=27510,
    data_type="uint16",
    enabled_default=False,
)
CONTROL_STRATEGY_HC2_REGISTER = RegisterDef(
    key="control_strategy_hc2",
    name="Control Strategy Heating Circuit 2",
    address=27511,
    data_type="uint16",
    enabled_default=False,
)
CONTROL_STRATEGY_HC3_REGISTER = RegisterDef(
    key="control_strategy_hc3",
    name="Control Strategy Heating Circuit 3",
    address=27512,
    data_type="uint16",
    enabled_default=False,
)

CONTROL_STRATEGY_UNKNOWN = "unknown"

CONTROL_STRATEGY_WEATHER_COMPENSATED = 0
CONTROL_STRATEGY_ROOM_INFLUENCE = 1
# The strategy pairs without and with room influence: weather-compensated
# (0 <-> 1) and weather-compensated heating + constant cooling (4 <-> 5).
# Switching room influence on or off moves within a pair. The keys of each
# dict are the strategies it starts from: `strategy in
# WITH_INFLUENCE_TO_WITHOUT` means room influence is on.
WITHOUT_INFLUENCE_TO_WITH: dict[int, int] = {
    CONTROL_STRATEGY_WEATHER_COMPENSATED: CONTROL_STRATEGY_ROOM_INFLUENCE,
    4: 5,
}
WITH_INFLUENCE_TO_WITHOUT: dict[int, int] = {
    with_influence: without
    for without, with_influence in WITHOUT_INFLUENCE_TO_WITH.items()
}
# The only strategies the integration may write, and the only ones under
# which it sends a room temperature to the controller.
CONTROL_STRATEGY_WRITABLE: tuple[int, ...] = (
    *WITHOUT_INFLUENCE_TO_WITH,
    *WITH_INFLUENCE_TO_WITHOUT,
)
# Strategies with constant flow cooling; only these offer cooling.
CONTROL_STRATEGIES_COOLING: tuple[int, ...] = (4, 5)

# Range of the cooling flow setpoint offered to the user, in °C. The lower
# bound is raised to the circuit's minimum cooling flow temperature, which the
# installer sets to prevent condensation. Above the upper bound, the flow is
# about as warm as the room and doesn't cool any more.
COOLING_FLOW_MIN = 15.0
COOLING_FLOW_MAX = 25.0
COOLING_FLOW_DEFAULT = 18.0

# Raw register value -> enum sensor state. Unlisted values fall back to
# CONTROL_STRATEGY_UNKNOWN, since HA rejects enum states outside the options.
CONTROL_STRATEGY_MAP: dict[int, str] = {
    0: "weather_compensated",
    1: "weather_compensated_room_influence",
    2: "room_control",
    3: "constant",
    4: "weather_compensated_cooling_constant",
    5: "weather_compensated_room_influence_cooling_constant",
}
CONTROL_STRATEGY_OPTIONS: list[str] = [
    *CONTROL_STRATEGY_MAP.values(),
    CONTROL_STRATEGY_UNKNOWN,
]

# State of a heating circuit's control, e.g. whether Smart Grid preferred
# operation currently acts on it. Exposed as a disabled-by-default
# diagnostic enum sensor per circuit, see HeatingCircuit.status_reg.
HEATING_CIRCUIT_STATUS_UNKNOWN = "unknown"

# Raw register value -> enum sensor state, as listed in Hoval's Modbus
# guideline. Unlisted values fall back to HEATING_CIRCUIT_STATUS_UNKNOWN.
HEATING_CIRCUIT_STATUS_MAP: dict[int, str] = {
    0: "switched_off",
    1: "normal_heating",
    2: "comfort_heating",
    3: "eco_heating",
    4: "frost_protection",
    5: "forced_consumption",
    6: "forced_reduction",
    7: "holiday",
    8: "party",
    9: "normal_cooling",
    10: "comfort_cooling",
    11: "eco_cooling",
    12: "fault",
    13: "manual",
    14: "cooling_protection",
    15: "party_cooling",
    16: "screed_drying_heating_up",
    17: "screed_drying_steady",
    18: "screed_drying_cooling_down",
    19: "screed_drying_final",
    22: "cooling_constant_demand",
    23: "heating_constant_demand",
    24: "away_heating",
    25: "away_cooling",
    26: "smart_grid_preferred_heating",
    27: "smart_grid_preferred_cooling",
}
HEATING_CIRCUIT_STATUS_OPTIONS: list[str] = [
    *HEATING_CIRCUIT_STATUS_MAP.values(),
    HEATING_CIRCUIT_STATUS_UNKNOWN,
]
# Statuses in which the circuit is in cooling or in heating operation, e.g.
# for the climate entity's action. Others (off, frost protection, holiday,
# fault, manual) are neither.
HEATING_CIRCUIT_STATUS_COOLING = frozenset({9, 10, 11, 14, 15, 22, 25, 27})
HEATING_CIRCUIT_STATUS_HEATING = frozenset(
    {1, 2, 3, 5, 6, 8, 16, 17, 18, 19, 23, 24, 26}
)


def circuit_cooling(status: float | None) -> bool:
    """Whether a heating circuit status shows cooling operation."""
    return status is not None and int(status) in HEATING_CIRCUIT_STATUS_COOLING


@dataclass
class HeatingCircuit:
    key: str
    name: str
    mode_reg: RegisterDef
    read_setpoint_reg: RegisterDef
    write_normal_setpoint_reg: RegisterDef
    write_eco_setpoint_reg: RegisterDef
    # Register for the physical room temperature sensor of this circuit. Read
    # via CURRENT_TEMP_SOURCE_MODBUS (see climate.py); without a sensor wired
    # up it yields no usable value.
    room_actual_temp_reg: RegisterDef
    # This circuit's Smart Grid offset register (see
    # SMART_GRID_OFFSET_HC1_REGISTER above) -- used by climate.py to
    # compensate target_temperature writes for an active offset, the same
    # way HovalWaterHeater does for DHW.
    smart_grid_offset_reg: RegisterDef
    # This circuit's control strategy register (see
    # CONTROL_STRATEGY_HC1_REGISTER above), read by the diagnostic
    # control strategy sensor in sensor.py and by room_temp.py.
    control_strategy_reg: RegisterDef
    # This circuit's control status (see HEATING_CIRCUIT_STATUS_MAP), read
    # by the diagnostic heating circuit status sensor in sensor.py.
    status_reg: RegisterDef
    # Constant flow setpoint for cooling; 0 means not cooling. Writing a
    # temperature turns cooling on (see climate.py).
    cooling_flow_setpoint_reg: RegisterDef
    # Minimum cooling flow temperature, set by the installer.
    cooling_flow_min_reg: RegisterDef
    # Constant flow setpoint for heating. With a cooling strategy (4/5) it
    # must be 0 for the circuit to cool; heating then stays weather
    # compensated and doesn't use it, so it is set to 0 when cooling starts
    # and left there. With constant control (strategy 3) it is the flow
    # temperature the circuit heats with (see constant_control.py).
    heating_constant_flow_reg: RegisterDef
    # Highest flow temperature of the circuit, set by the installer.
    flow_max_reg: RegisterDef
    # Room setpoints while the circuit cools weather compensated (strategy
    # 0/1/2): the controller switches between heating and cooling by the
    # outdoor temperature and then uses these instead of the heating ones.
    # Gateway firmware 2.39 and later.
    write_normal_cooling_setpoint_reg: RegisterDef
    write_eco_cooling_setpoint_reg: RegisterDef


def _room_cooling_setpoint_reg(
    circuit: int, eco: bool, address: int
) -> RegisterDef:
    kind = "eco" if eco else "normal"
    return RegisterDef(
        key=f"write_{kind}_cooling_setpoint_hc{circuit}",
        name=f"{kind.capitalize()} cooling setpoint HC{circuit}",
        address=address,
        data_type="int16",
        scale=0.1,
        step=0.5,
        min_value=20 if eco else 10,
        max_value=35 if eco else 30,
        # Read by the climate entity of a circuit that can cool weather
        # compensated, not by the first refresh.
        enabled_default=False,
    )


HEATING_CIRCUIT_1 = HeatingCircuit(
    key="heating_circuit_1",
    name="Heating circuit 1",
    mode_reg=RegisterDef(
        key="hc1_mode",
        name="HC1 Mode",
        address=1478,
    ),
    read_setpoint_reg=RegisterDef(
        key="read_setpoint_hc1",
        name="Current setpoint HC1",
        address=1493,
        scale=0.1,
    ),
    write_normal_setpoint_reg=RegisterDef(
        key="write_normal_setpoint_hc1",
        name="Normal Setpoint HC1",
        address=1481,
        scale=0.1,
        step=0.5,
        min_value=10,
        max_value=30,
    ),
    write_eco_setpoint_reg=RegisterDef(
        key="write_eco_setpoint_hc1",
        name="Eco Setpoint HC1",
        address=1482,
        scale=0.1,
        step=0.5,
        min_value=5,
        max_value=20,
    ),
    room_actual_temp_reg=RegisterDef(
        key="current_room_temp_hc1",
        name="Current room temperature HC1",
        address=1510,
        scale=0.1,
    ),
    smart_grid_offset_reg=SMART_GRID_OFFSET_HC1_REGISTER,
    control_strategy_reg=CONTROL_STRATEGY_HC1_REGISTER,
    status_reg=RegisterDef(
        key="status_hc1",
        name="Status heating circuit 1",
        address=1501,
        data_type="uint16",
        enabled_default=False,
    ),
    cooling_flow_setpoint_reg=RegisterDef(
        key="cooling_flow_setpoint_hc1",
        name="Cooling flow setpoint HC1",
        address=19482,
        scale=0.1,
    ),
    cooling_flow_min_reg=RegisterDef(
        key="cooling_flow_min_hc1",
        name="Minimum cooling flow temperature HC1",
        address=29435,
        scale=0.1,
    ),
    heating_constant_flow_reg=RegisterDef(
        key="heating_constant_flow_hc1",
        name="Constant heating flow setpoint HC1",
        address=1490,
        scale=0.1,
    ),
    flow_max_reg=RegisterDef(
        key="flow_max_hc1",
        name="Maximum flow temperature HC1",
        address=30690,
        scale=0.1,
    ),
    write_normal_cooling_setpoint_reg=_room_cooling_setpoint_reg(1, False, 31796),
    write_eco_cooling_setpoint_reg=_room_cooling_setpoint_reg(1, True, 31799),
)
HEATING_CIRCUIT_2 = HeatingCircuit(
    key="heating_circuit_2",
    name="Heating circuit 2",
    mode_reg=RegisterDef(
        key="hc2_mode",
        name="HC2 Mode",
        address=1479,
    ),
    read_setpoint_reg=RegisterDef(
        key="read_setpoint_hc2",
        name="Current setpoint HC2",
        address=1494,
        scale=0.1,
    ),
    write_normal_setpoint_reg=RegisterDef(
        key="write_normal_setpoint_hc2",
        name="Normal Setpoint HC2",
        address=1483,
        scale=0.1,
        step=0.5,
        min_value=10,
        max_value=30,
    ),
    write_eco_setpoint_reg=RegisterDef(
        key="write_eco_setpoint_hc2",
        name="Eco Setpoint HC2",
        address=1484,
        scale=0.1,
        step=0.5,
        min_value=5,
        max_value=20,
    ),
    room_actual_temp_reg=RegisterDef(
        key="current_room_temp_hc2",
        name="Current room temperature HC2",
        address=1511,
        scale=0.1,
    ),
    smart_grid_offset_reg=SMART_GRID_OFFSET_HC2_REGISTER,
    control_strategy_reg=CONTROL_STRATEGY_HC2_REGISTER,
    status_reg=RegisterDef(
        key="status_hc2",
        name="Status heating circuit 2",
        address=1502,
        data_type="uint16",
        enabled_default=False,
    ),
    cooling_flow_setpoint_reg=RegisterDef(
        key="cooling_flow_setpoint_hc2",
        name="Cooling flow setpoint HC2",
        address=23755,
        scale=0.1,
    ),
    cooling_flow_min_reg=RegisterDef(
        key="cooling_flow_min_hc2",
        name="Minimum cooling flow temperature HC2",
        address=29436,
        scale=0.1,
    ),
    heating_constant_flow_reg=RegisterDef(
        key="heating_constant_flow_hc2",
        name="Constant heating flow setpoint HC2",
        address=1491,
        scale=0.1,
    ),
    flow_max_reg=RegisterDef(
        key="flow_max_hc2",
        name="Maximum flow temperature HC2",
        address=30691,
        scale=0.1,
    ),
    write_normal_cooling_setpoint_reg=_room_cooling_setpoint_reg(2, False, 31797),
    write_eco_cooling_setpoint_reg=_room_cooling_setpoint_reg(2, True, 31800),
)
HEATING_CIRCUIT_3 = HeatingCircuit(
    key="heating_circuit_3",
    name="Heating circuit 3",
    mode_reg=RegisterDef(
        key="hc3_mode",
        name="HC3 Mode",
        address=1480,
    ),
    read_setpoint_reg=RegisterDef(
        key="read_setpoint_hc3",
        name="Current setpoint HC3",
        address=1495,
        scale=0.1,
    ),
    write_normal_setpoint_reg=RegisterDef(
        key="write_normal_setpoint_hc3",
        name="Normal Setpoint HC3",
        address=1485,
        scale=0.1,
        step=0.5,
        min_value=10,
        max_value=30,
    ),
    write_eco_setpoint_reg=RegisterDef(
        key="write_eco_setpoint_hc3",
        name="Eco Setpoint HC3",
        address=1486,
        scale=0.1,
        step=0.5,
        min_value=5,
        max_value=20,
    ),
    room_actual_temp_reg=RegisterDef(
        key="current_room_temp_hc3",
        name="Current room temperature HC3",
        address=1512,
        scale=0.1,
    ),
    smart_grid_offset_reg=SMART_GRID_OFFSET_HC3_REGISTER,
    control_strategy_reg=CONTROL_STRATEGY_HC3_REGISTER,
    status_reg=RegisterDef(
        key="status_hc3",
        name="Status heating circuit 3",
        address=1503,
        data_type="uint16",
        enabled_default=False,
    ),
    cooling_flow_setpoint_reg=RegisterDef(
        key="cooling_flow_setpoint_hc3",
        name="Cooling flow setpoint HC3",
        address=23756,
        scale=0.1,
    ),
    cooling_flow_min_reg=RegisterDef(
        key="cooling_flow_min_hc3",
        name="Minimum cooling flow temperature HC3",
        address=29437,
        scale=0.1,
    ),
    heating_constant_flow_reg=RegisterDef(
        key="heating_constant_flow_hc3",
        name="Constant heating flow setpoint HC3",
        address=1492,
        scale=0.1,
    ),
    flow_max_reg=RegisterDef(
        key="flow_max_hc3",
        name="Maximum flow temperature HC3",
        address=30692,
        scale=0.1,
    ),
    write_normal_cooling_setpoint_reg=_room_cooling_setpoint_reg(3, False, 31798),
    write_eco_cooling_setpoint_reg=_room_cooling_setpoint_reg(3, True, 31801),
)

HEATING_CIRCUITS = [HEATING_CIRCUIT_1, HEATING_CIRCUIT_2, HEATING_CIRCUIT_3]

# Sensor registers of each heating circuit, only created for circuits that
# are present (see circuit_present).
CIRCUIT_SENSOR_KEYS: dict[str, tuple[str, ...]] = {
    hc.key: (
        f"flow_temp_hc{number}",
        f"supply_target_temp_hc{number}",
        f"mixing_valve_hc{number}",
    )
    for number, hc in enumerate(HEATING_CIRCUITS, start=1)
}
# The register telling whether a heating circuit is there: its flow
# temperature, 0 without a circuit.
CIRCUIT_FLOW_TEMP_REGISTERS: dict[str, RegisterDef] = {
    hc.key: next(reg for reg in SENSOR_REGISTERS if reg.key == f"flow_temp_hc{number}")
    for number, hc in enumerate(HEATING_CIRCUITS, start=1)
}

# Whether a heating circuit's pump runs ("Pumpe", 0 = off, 1 = on), for a
# binary sensor of each present circuit, disabled by default.
CIRCUIT_PUMP_REGISTERS: dict[str, RegisterDef] = {
    hc.key: RegisterDef(
        key=f"pump_hc{number}",
        name=f"Pump heating circuit {number}",
        address=19705 + number,
        data_type="uint16",
        enabled_default=False,
    )
    for number, hc in enumerate(HEATING_CIRCUITS, start=1)
}

HEATING_CIRCUIT_REGISTERS = [
    reg
    for hc in HEATING_CIRCUITS
    for reg in (
        hc.mode_reg,
        hc.read_setpoint_reg,
        hc.write_normal_setpoint_reg,
        hc.write_eco_setpoint_reg,
        hc.write_normal_cooling_setpoint_reg,
        hc.write_eco_cooling_setpoint_reg,
    )
] + [
    reg
    for hc in HEATING_CIRCUITS
    for reg in (
        hc.room_actual_temp_reg,
        hc.control_strategy_reg,
        hc.status_reg,
        hc.cooling_flow_setpoint_reg,
        hc.heating_constant_flow_reg,
        CIRCUIT_PUMP_REGISTERS[hc.key],
    )
]

# --------------------------------------------------------------------------
# ROOM CURRENT TEMPERATURE SOURCE (per heating circuit, configurable via the
# options flow -- see config_flow.py / climate.py)
#
# Lets the user pick, per circuit, where `current_temperature` comes from:
#   - "none":   don't show a current temperature at all
#   - "modbus": read it from the heat pump's own room sensor register
#               (HeatingCircuit.room_actual_temp_reg) -- only meaningful if
#               that register is actually configured (not None) and the
#               circuit has a physical sensor wired up
#   - "entity": mirror an existing Home Assistant entity's state (e.g. a
#               separate smart thermostat's temperature sensor)
#   - "entity_write": same as "entity", and also send the value to the
#               controller's room register (see room_temp.py)
# --------------------------------------------------------------------------

CURRENT_TEMP_SOURCE_NONE = "none"
CURRENT_TEMP_SOURCE_MODBUS = "modbus"
CURRENT_TEMP_SOURCE_ENTITY = "entity"
CURRENT_TEMP_SOURCE_ENTITY_WRITE = "entity_write"
DEFAULT_CURRENT_TEMP_SOURCE = CURRENT_TEMP_SOURCE_NONE


def current_temp_source_key(hc: HeatingCircuit) -> str:
    """Options-flow storage key for the chosen current-temperature source."""
    return f"{hc.key}_current_temp_source"


def current_temp_entity_key(hc: HeatingCircuit) -> str:
    """Options-flow storage key for the chosen HA source entity_id."""
    return f"{hc.key}_current_temp_entity_id"


# Whether heating circuits 2/3 and domestic hot water are there, set under
# Options -> General (heating circuit 1 always is). Without them, the
# integration neither creates their entities nor reads or writes their
# registers. Detected when the entry is created, and on the first start
# without the option.
CONF_DHW_PRESENT = "dhw_present"


def circuit_present_key(hc: HeatingCircuit) -> str:
    """Options storage key for whether the circuit is there."""
    return f"{hc.key}_present"


def circuit_present(options: Mapping[str, Any], hc: HeatingCircuit) -> bool:
    """Whether the circuit is there; heating circuit 1 always is."""
    return hc is HEATING_CIRCUIT_1 or bool(options.get(circuit_present_key(hc)))


def present_circuits(options: Mapping[str, Any]) -> list[HeatingCircuit]:
    return [hc for hc in HEATING_CIRCUITS if circuit_present(options, hc)]


def dhw_present(options: Mapping[str, Any]) -> bool:
    """Whether domestic hot water is there."""
    return bool(options.get(CONF_DHW_PRESENT, True))


# Whether the hot water tank has a second sensor at the bottom (SF2, see
# DHW_BOTTOM_TEMP_REGISTER), read when the integration starts (if not stored
# yet) and whenever the general options are saved. Its sensor is only
# created then.
CONF_DHW_BOTTOM_SENSOR = "dhw_bottom_sensor"


def dhw_bottom_sensor(options: Mapping[str, Any]) -> bool:
    """Whether the hot water tank's bottom sensor is there."""
    return dhw_present(options) and bool(options.get(CONF_DHW_BOTTOM_SENSOR))


def cooling_supported_key(hc: HeatingCircuit) -> str:
    """Options storage key for whether the circuit can cool, read from its
    control strategy when the integration is set up or the circuit is saved
    in the options."""
    return f"{hc.key}_cooling_supported"


def cooling_flow_min_key(hc: HeatingCircuit) -> str:
    """Options storage key for the circuit's minimum cooling flow
    temperature, read together with cooling_supported_key."""
    return f"{hc.key}_cooling_flow_min"


def cooling_flow_range(hc: HeatingCircuit, options: Mapping[str, Any]) -> tuple[float, float]:
    """The cooling flow setpoint range offered for a circuit."""
    minimum = max(COOLING_FLOW_MIN, options.get(cooling_flow_min_key(hc)) or 0)
    return minimum, max(COOLING_FLOW_MAX, minimum)


def control_strategy_key(hc: HeatingCircuit) -> str:
    """Options storage key for the circuit's control strategy, read together
    with cooling_supported_key."""
    return f"{hc.key}_control_strategy"


def constant_control_key(hc: HeatingCircuit) -> str:
    """Options storage key for whether the circuit runs on constant control
    (strategy 3), read together with cooling_supported_key."""
    return f"{hc.key}_constant_control"


def flow_max_key(hc: HeatingCircuit) -> str:
    """Options storage key for the circuit's highest flow temperature, read
    together with cooling_supported_key."""
    return f"{hc.key}_flow_max"


def previous_strategy_key(hc: HeatingCircuit) -> str:
    """Options-flow storage key for the control strategy to restore, set only
    while the integration itself has changed the circuit's strategy."""
    return f"{hc.key}_previous_control_strategy"


# Experimental functions, each turned on under Options -> Experimental
# functions before it can be set up.
CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE = "experimental_flow_setpoint_raise"
# Range of a circuit's flow setpoint raise, set in the circuit's options: the
# range of its number entity and of the automatic adjustment.
DEFAULT_FLOW_SETPOINT_RAISE_MIN = 0.0
DEFAULT_FLOW_SETPOINT_RAISE_MAX = 3.0
# Whether the heat pump has a buffer sensor (WPF, 27493 reads 0 without one),
# read when the integration starts (if not stored yet) and whenever the
# experimental functions are opened. The raise suggestion needs it.
CONF_BUFFER_SENSOR = "buffer_sensor"


# Room influence: switching it on/off per heating circuit (strategy 0 <-> 1,
# 4 <-> 5) and sending a Home Assistant temperature to the controller.
# Without it, the integration writes neither, and strategies 1 and 5 are
# handled like 0 and 4.
CONF_EXPERIMENTAL_ROOM_INFLUENCE = "experimental_room_influence"


def room_influence_enabled(options: Mapping[str, Any]) -> bool:
    """Whether room influence is turned on (experimental function)."""
    return bool(options.get(CONF_EXPERIMENTAL_ROOM_INFLUENCE))


# Constant control (strategy 3): a circuit on it gets a select for heating /
# off / cooling and a number entity per flow setpoint (see
# constant_control.py). Without it, such a circuit gets no climate entity,
# since none of its controls would have an effect.
CONF_EXPERIMENTAL_CONSTANT_CONTROL = "experimental_constant_control"
# Cooling: the Cool mode and cooling flow setpoint of circuits on strategy 4
# or 5, cooling with constant control, and writing the cooling room
# setpoints of circuits cooling weather compensated (strategy 0/1/2). Without
# it, the Cool mode of strategies 4 and 5 is only shown while the circuit
# already cools (and can be left, not chosen), and cooling setpoints are only
# shown, never written.
CONF_EXPERIMENTAL_COOLING = "experimental_cooling"
CONTROL_STRATEGY_CONSTANT = 3
CONSTANT_HEATING_MIN = 20.0
# Used when the circuit's highest flow temperature can't be read.
CONSTANT_HEATING_MAX_FALLBACK = 50.0
CONSTANT_HEATING_DEFAULT = 35.0
# Kept well above the dew point.
CONSTANT_COOLING_DEFAULT = 20.0
CONSTANT_MODE_HEAT = "heat"
CONSTANT_MODE_OFF = "off"
CONSTANT_MODE_COOL = "cool"


def on_constant_control(options: Mapping[str, Any], hc: HeatingCircuit) -> bool:
    """Whether the circuit runs on constant control (strategy 3), as read
    when the integration started or the circuit was last saved."""
    return bool(options.get(constant_control_key(hc)))


def constant_control_enabled(options: Mapping[str, Any], hc: HeatingCircuit) -> bool:
    """Whether the circuit gets the entities for constant control."""
    return bool(
        options.get(CONF_EXPERIMENTAL_CONSTANT_CONTROL) and on_constant_control(options, hc)
    )


# Always created, since the controller can also cool without the integration;
# enabled once cooling is turned on.
COOLING_SENSOR_KEYS: tuple[str, ...] = (
    "current_cooling_power",
    "cooling_energy",
    "compressor_runtime_cooling",
)


def cooling_enabled(options: Mapping[str, Any]) -> bool:
    """Whether cooling is turned on (experimental function)."""
    return bool(options.get(CONF_EXPERIMENTAL_COOLING))


def weather_cooling_possible(options: Mapping[str, Any], hc: HeatingCircuit) -> bool:
    """Whether the circuit can cool weather compensated: at strategies 0, 1
    and 2 the controller switches to cooling by the outdoor temperature if
    the installer set it up, which no register tells. Strategies 4 and 5 cool
    with a constant flow setpoint instead."""
    strategy = options.get(control_strategy_key(hc))
    return strategy not in CONTROL_STRATEGIES_COOLING and strategy != CONTROL_STRATEGY_CONSTANT


def constant_heating_range(
    hc: HeatingCircuit, options: Mapping[str, Any]
) -> tuple[float, float]:
    """The constant heating flow setpoint range offered for a circuit: up to
    its highest flow temperature."""
    maximum = options.get(flow_max_key(hc)) or 0
    if maximum <= CONSTANT_HEATING_MIN:
        maximum = CONSTANT_HEATING_MAX_FALLBACK
    return CONSTANT_HEATING_MIN, maximum


# Control strategies the flow setpoint raise is offered for: weather
# compensated, with or without room influence.
FLOW_SETPOINT_RAISE_STRATEGIES: tuple[int, ...] = (0, 1)

def _buffer_module_register(
    key: str, name: str, address: int, measured_temp: bool = True
) -> RegisterDef:
    # Not enabled by default, so the first refresh doesn't read them on
    # installations without a module.
    return RegisterDef(
        key=key,
        name=name,
        address=address,
        scale=0.1,
        unit="°C",
        device_class="temperature",
        enabled_default=False,
        measured_temp=measured_temp,
    )


# Buffer sensors of the buffer modules (PS) a heat pump can have, by UnitId:
# datapoint 15 "Puffer PF/KPF2 Ist" at the top of the buffer and datapoint 17
# "Puffer PF2/KPF Ist" at its bottom. A plausible value of either means the
# module exists: then the flow setpoint raise isn't offered (Hoval), and the
# module's sensors and Smart Grid offsets are. A module doesn't need both:
# a heating buffer alone has only the top one, a separate cooling buffer
# (module 142 next to the heating buffer in 143) only the bottom one.
BUFFER_MODULE_TEMP_REGISTERS: dict[int, tuple[RegisterDef, RegisterDef]] = {
    unit_id: (
        _buffer_module_register(
            f"buffer_module_temp_{unit_id}",
            f"Buffer module {unit_id} temperature top",
            address,
        ),
        _buffer_module_register(
            f"buffer_module_temp2_{unit_id}",
            f"Buffer module {unit_id} temperature bottom",
            address + 1,
        ),
    )
    for unit_id, address in ((142, 17324), (143, 17386))
}
TEMP_SENSOR_RANGE = (-20.0, 110.0)

# The sensors of a found buffer module, by UnitId, with their translation
# key: the two buffer sensors above and the buffer setpoint (datapoint 1015
# "Puffer-Soll"), next to them in the datapoint list.
BUFFER_MODULE_SENSOR_REGISTERS: dict[int, tuple[tuple[RegisterDef, str], ...]] = {
    unit_id: (
        (top, "buffer_top"),
        (bottom, "buffer_bottom"),
        (
            _buffer_module_register(
                f"buffer_module_setpoint_{unit_id}",
                f"Buffer module {unit_id} setpoint",
                top.address - 1,
                measured_temp=False,
            ),
            "buffer_setpoint",
        ),
    )
    for unit_id, (top, bottom) in BUFFER_MODULE_TEMP_REGISTERS.items()
}
# The state of a found buffer module's control ("Status Puffer", datapoint
# 23082), by UnitId, as a translated diagnostic enum (see BUFFER_STATUS_MAP).
BUFFER_MODULE_STATUS_REGISTERS: dict[int, RegisterDef] = {
    unit_id: RegisterDef(
        key=f"buffer_module_status_{unit_id}",
        name=f"Buffer module {unit_id} status",
        address=top.address - 2,
        data_type="uint16",
        enabled_default=False,
    )
    for unit_id, (top, _) in BUFFER_MODULE_TEMP_REGISTERS.items()
}
BUFFER_STATUS_UNKNOWN = "unknown"
# Raw register value -> enum sensor state. Hoval lists the codes for the
# charging and for the discharging control, with different texts for 2 and
# 3; the states here hold for both.
BUFFER_STATUS_MAP: dict[int, str] = {
    0: "no_demand",
    1: "demand_temperature_low",
    2: "demand_setpoint_not_reached",
    3: "demand_switching_delay",
    4: "setpoint_reached",
    6: "forced_energy",
    7: "skimming",
    8: "smart_grid_preferred",
    9: "smart_grid_forced_consumption",
}
BUFFER_STATUS_OPTIONS: list[str] = [*BUFFER_STATUS_MAP.values(), BUFFER_STATUS_UNKNOWN]
# Options storage key for whether any buffer module was found, read when the
# integration starts (if not stored yet) and whenever the experimental
# functions are opened; buffer_module_key() for each module and
# buffer_sensor_found_key() for each of its buffer sensors.
CONF_BUFFER_MODULE = "buffer_module"
# With both modules, the heat pump has a separate heating and cooling buffer
# (Hoval): the heating buffer in module 143, the cooling buffer in 142. Their
# devices are named after it, see buffer_module_device_translation().
BUFFER_MODULE_ROLES: dict[int, str] = {142: "cooling_buffer", 143: "heating_buffer"}


# UnitId of the first module of a type, by Hoval's abbreviation.
MODULE_FIRST_UNIT_IDS: dict[str, int] = {"SOL": 65, "PS": 129, "HV": 513}


def module_model_id(module_type: str, unit_id: int) -> str:
    """A module's abbreviation and number as on the controller's display,
    e.g. "SOL 16" ("TTE-SOL (16)") for UnitId 80."""
    return f"{module_type} {unit_id - MODULE_FIRST_UNIT_IDS[module_type] + 1}"


def buffer_module_key(unit_id: int) -> str:
    """Options storage key for whether the buffer module was found."""
    return f"buffer_module_{unit_id}"


def buffer_sensor_found_key(reg: RegisterDef) -> str:
    """Options storage key for whether a buffer module's buffer sensor shows
    a plausible value; the sensor entity is only enabled then."""
    return f"{reg.key}_found"


def found_buffer_modules(options: Mapping[str, Any]) -> list[int]:
    """The UnitIds of the buffer modules found."""
    return [
        unit_id
        for unit_id in BUFFER_MODULE_TEMP_REGISTERS
        if options.get(buffer_module_key(unit_id))
    ]


def buffer_module_device_translation(options: Mapping[str, Any], unit_id: int) -> str:
    """Translation key of a buffer module's device: "buffer", or with both
    modules found the module's role from BUFFER_MODULE_ROLES."""
    if len(found_buffer_modules(options)) > 1:
        return BUFFER_MODULE_ROLES[unit_id]
    return "buffer"


def temp_sensor_plausible(value: float | None) -> bool:
    """Whether a temperature register of an optional sensor (a buffer
    module's or the hot water tank's bottom one) shows the sensor: a value
    other than 0 within a plausible range."""
    return (
        value is not None
        and value != 0
        and TEMP_SENSOR_RANGE[0] <= value <= TEMP_SENSOR_RANGE[1]
    )


# --------------------------------------------------------------------------
# SOLAR MODULES (SOL)
#
# Up to 16 solar modules (SOL, UnitId 65-80), each with two collectors and
# four solar storage tanks. A module has a block of 86 registers with its
# values (from 1 for UnitId 65, 86 further on for each following one) and a
# block of 23 with its settings (from 29067, 23 further on likewise). Which
# UnitId a solar module has depends on the installation, so all of them are
# looked for. Without the module, the controller answers its registers with
# an error code.
# --------------------------------------------------------------------------

SOLAR_UNIT_IDS: tuple[int, ...] = tuple(range(65, 81))
SOLAR_BLOCK_SIZE = 86
SOLAR_SETTINGS_BLOCK_SIZE = 23
_SOLAR_BLOCK_START = 1
_SOLAR_SETTINGS_BLOCK_START = 29067

SOLAR_COLLECTOR = "collector"
SOLAR_STORAGE = "storage"
SOLAR_COLLECTOR_NUMBERS = (1, 2)
SOLAR_STORAGE_NUMBERS = (1, 2, 3, 4)
# Collector sensors (TKO, TKV) get far hotter and colder than a tank's.
SOLAR_COLLECTOR_TEMP_RANGE = (-30.0, 300.0)

SOLAR_STATUS_TRANSLATION_KEY = "solar_status"
SOLAR_STATUS_UNKNOWN = "unknown"
# "Status Solarregelung": raw register value -> enum sensor state; unlisted
# values fall back to SOLAR_STATUS_UNKNOWN.
SOLAR_STATUS_MAP: dict[int, str] = {
    0: "off",
    1: "charging",
    2: "fault",
    3: "warning",
}
SOLAR_STATUS_OPTIONS: list[str] = [*SOLAR_STATUS_MAP.values(), SOLAR_STATUS_UNKNOWN]

# Addresses of collector 1 / 2 in the first module (UnitId 65), by
# translation key; "solar_status" is the collector's status.
_SOLAR_COLLECTOR_ADDRESSES: dict[str, tuple[int, int]] = {
    "solar_collector_temp": (1, 2),
    "solar_collector_flow_temp": (80, 84),
    "solar_collector_return_temp": (81, 85),
    "solar_collector_target_temp": (29083, 29084),
    "solar_collector_power": (10, 5),
    "solar_yield_total": (8, 3),
    "solar_yield_partial": (29088, 29089),
    "solar_pump_operating_hours": (6, 7),
    "solar_pump_speed": (82, 86),
    "solar_flow_rate": (79, 83),
    SOLAR_STATUS_TRANSLATION_KEY: (69, 70),
}


@dataclass(frozen=True)
class SolarSensor:
    """A sensor of a solar module, of one of its collectors or storage
    tanks."""

    reg: RegisterDef
    translation_key: str
    part: str    # SOLAR_COLLECTOR or SOLAR_STORAGE
    number: int  # of the collector or storage tank, from 1
    # For a temperature sensor that doesn't have to be fitted: the values
    # that show it is. Looked for when the module is (CONF_SOLAR_SENSORS).
    plausible_range: tuple[float, float] | None = None
    # Whether the entity is enabled when first created; an optional
    # temperature sensor only if it was found as well.
    enabled: bool = True


@dataclass(frozen=True)
class SolarModule:
    """The registers of a solar module (SOL), by its UnitId."""

    unit_id: int
    # First register of the module's blocks with its values
    # (SOLAR_BLOCK_SIZE) and its settings (SOLAR_SETTINGS_BLOCK_SIZE).
    block_address: int
    settings_block_address: int
    sensors: tuple[SolarSensor, ...]
    # A collector's status ("Status Solarregelung"), in the order of
    # SOLAR_COLLECTOR_NUMBERS.
    status_regs: tuple[RegisterDef, ...]
    # The first collector's sensor and the first storage tank's bottom one:
    # a plausible value at either means the module is there.
    probes: tuple[SolarSensor, ...]

    @property
    def registers(self) -> list[RegisterDef]:
        return [*(sensor.reg for sensor in self.sensors), *self.status_regs]

    def status_reg(self, collector: int) -> RegisterDef:
        return self.status_regs[SOLAR_COLLECTOR_NUMBERS.index(collector)]


def _solar_module(unit_id: int) -> SolarModule:
    index = SOLAR_UNIT_IDS.index(unit_id)
    block = _SOLAR_BLOCK_START + index * SOLAR_BLOCK_SIZE
    settings = _SOLAR_SETTINGS_BLOCK_START + index * SOLAR_SETTINGS_BLOCK_SIZE

    def address(first_module: int) -> int:
        """The module's address of a register of the first module."""
        if first_module >= _SOLAR_SETTINGS_BLOCK_START:
            return settings + first_module - _SOLAR_SETTINGS_BLOCK_START
        return block + first_module - _SOLAR_BLOCK_START

    # Not enabled by default, so the first refresh doesn't read them on
    # installations without the module.
    def reg(key: str, number: int, first_module: int, **register: Any) -> RegisterDef:
        return RegisterDef(
            key=f"{key}_{unit_id}_{number}",
            name=f"{key} {unit_id} {number}",
            address=address(first_module),
            enabled_default=False,
            **register,
        )

    def temp(
        part: str,
        number: int,
        key: str,
        first_module: int,
        plausible_range: tuple[float, float] | None = None,
    ) -> SolarSensor:
        return SolarSensor(
            reg(
                key,
                number,
                first_module,
                scale=0.1,
                precision=1,
                unit="°C",
                device_class="temperature",
                # The setpoints have no range.
                measured_temp=plausible_range is not None,
            ),
            key,
            part,
            number,
            plausible_range,
        )

    def collector_sensors(number: int) -> list[SolarSensor]:
        def first_module(key: str) -> int:
            return _SOLAR_COLLECTOR_ADDRESSES[key][SOLAR_COLLECTOR_NUMBERS.index(number)]

        def sensor(key: str, enabled: bool = True, **register: Any) -> SolarSensor:
            return SolarSensor(
                reg(key, number, first_module(key), **register),
                key,
                SOLAR_COLLECTOR,
                number,
                enabled=enabled,
            )

        def collector_temp(
            key: str, plausible_range: tuple[float, float] | None = None
        ) -> SolarSensor:
            return temp(SOLAR_COLLECTOR, number, key, first_module(key), plausible_range)

        return [
            collector_temp("solar_collector_temp", SOLAR_COLLECTOR_TEMP_RANGE),
            collector_temp("solar_collector_flow_temp", SOLAR_COLLECTOR_TEMP_RANGE),
            collector_temp("solar_collector_return_temp", TEMP_SENSOR_RANGE),
            collector_temp("solar_collector_target_temp"),
            sensor(
                "solar_collector_power",
                scale=0.1,
                precision=1,
                unit="kW",
                device_class="power",
            ),
            sensor(
                "solar_yield_total",
                data_type="int32",
                precision=0,
                unit="kWh",
                device_class="energy",
                state_class="total_increasing",
            ),
            # Can be reset on the controller.
            sensor(
                "solar_yield_partial",
                enabled=False,
                data_type="uint16",
                precision=0,
                unit="kWh",
                device_class="energy",
                state_class="total_increasing",
            ),
            sensor(
                "solar_pump_operating_hours",
                data_type="uint16",
                precision=0,
                unit="h",
                device_class="duration",
                state_class="total_increasing",
                diagnostic=True,
            ),
            sensor("solar_pump_speed", data_type="uint16", precision=0, unit="%"),
            # The flow sensor is an optional accessory; without one the
            # register reads 0, which a stopped pump does as well.
            sensor(
                "solar_flow_rate",
                scale=0.01,
                precision=2,
                unit="L/min",
                device_class="volume_flow_rate",
                enabled=False,
            ),
        ]

    def storage_sensors(number: int) -> list[SolarSensor]:
        return [
            temp(
                SOLAR_STORAGE,
                number,
                "solar_storage_bottom",
                69 + 2 * number,
                TEMP_SENSOR_RANGE,
            ),
            temp(
                SOLAR_STORAGE,
                number,
                "solar_storage_top",
                70 + 2 * number,
                TEMP_SENSOR_RANGE,
            ),
            temp(SOLAR_STORAGE, number, "solar_storage_setpoint", 29078 + number),
        ]

    collectors = [collector_sensors(number) for number in SOLAR_COLLECTOR_NUMBERS]
    storages = [storage_sensors(number) for number in SOLAR_STORAGE_NUMBERS]
    return SolarModule(
        unit_id=unit_id,
        block_address=block,
        settings_block_address=settings,
        sensors=tuple(sensor for part in (*collectors, *storages) for sensor in part),
        status_regs=tuple(
            reg(
                SOLAR_STATUS_TRANSLATION_KEY,
                number,
                _SOLAR_COLLECTOR_ADDRESSES[SOLAR_STATUS_TRANSLATION_KEY][position],
                data_type="uint16",
            )
            for position, number in enumerate(SOLAR_COLLECTOR_NUMBERS)
        ),
        probes=(collectors[0][0], storages[0][0]),
    )


SOLAR_MODULES: dict[int, SolarModule] = {
    unit_id: _solar_module(unit_id) for unit_id in SOLAR_UNIT_IDS
}
SOLAR_REGISTERS: list[RegisterDef] = [
    reg for module in SOLAR_MODULES.values() for reg in module.registers
]

# Options storage keys: the UnitIds of the solar modules found, and the keys
# of their optional temperature sensors that showed a plausible value. Both
# are read when the integration starts (if not stored yet) and whenever the
# experimental functions are opened.
CONF_SOLAR_MODULES = "solar_modules"
CONF_SOLAR_SENSORS = "solar_sensors"


def solar_module_key(unit_id: int) -> str:
    """The module of a solar thermal system, in its device identifier."""
    return f"solar_module_{unit_id}"


def found_solar_modules(options: Mapping[str, Any]) -> list[SolarModule]:
    """The solar modules found."""
    return [
        SOLAR_MODULES[unit_id]
        for unit_id in options.get(CONF_SOLAR_MODULES, ())
        if unit_id in SOLAR_MODULES
    ]


def solar_device_placeholders(options: Mapping[str, Any], unit_id: int) -> dict[str, str]:
    """Placeholders of a solar module's device name: its number among the
    modules found, only if there are several."""
    found = [module.unit_id for module in found_solar_modules(options)]
    if len(found) > 1 and unit_id in found:
        return {"number": f" {found.index(unit_id) + 1}"}
    return {"number": ""}


def solar_sensor_plausible(sensor: SolarSensor, value: float | None) -> bool:
    """Whether an optional temperature sensor of a solar module is fitted:
    its register shows a value other than 0 within the sensor's range."""
    return (
        sensor.plausible_range is not None
        and value is not None
        and value != 0
        and sensor.plausible_range[0] <= value <= sensor.plausible_range[1]
    )


def found_solar_parts(
    options: Mapping[str, Any], module: SolarModule, part: str
) -> list[int]:
    """The numbers of a found solar module's collectors or storage tanks
    (`part`) that get entities: the first one always, another one if one of
    its temperature sensors was found."""
    found = set(options.get(CONF_SOLAR_SENSORS, ()))
    return sorted(
        {1}
        | {
            sensor.number
            for sensor in module.sensors
            if sensor.part == part and sensor.reg.key in found
        }
    )


def offered_solar_sensors(
    options: Mapping[str, Any], module: SolarModule
) -> list[SolarSensor]:
    """The sensors of a found solar module's collectors and storage tanks
    (see found_solar_parts)."""
    numbers = {
        part: found_solar_parts(options, module, part)
        for part in (SOLAR_COLLECTOR, SOLAR_STORAGE)
    }
    return [sensor for sensor in module.sensors if sensor.number in numbers[sensor.part]]


def solar_sensor_enabled(options: Mapping[str, Any], sensor: SolarSensor) -> bool:
    """Whether a solar sensor's entity is enabled when first created."""
    return sensor.enabled and (
        sensor.plausible_range is None
        or sensor.reg.key in options.get(CONF_SOLAR_SENSORS, ())
    )


def solar_translation(
    options: Mapping[str, Any],
    module: SolarModule,
    part: str,
    number: int,
    translation_key: str,
) -> tuple[str, dict[str, str]]:
    """Translation key and placeholders of a solar entity. Its name only
    tells the collector's or storage tank's number if the module has
    several."""
    several = len(found_solar_parts(options, module, part)) > 1
    return translation_key, {"number": f" {number}" if several else ""}


# --------------------------------------------------------------------------
# VENTILATION MODULES (HV, HomeVent)
#
# Up to 16 ventilation modules (HV, UnitId 513-528). Each has a block of 13
# registers for its ventilation (from 23531 for UnitId 513, 13 further on for
# each following one) and a block of 13 with maintenance and air quality
# values (from 28843, likewise). Which UnitId a ventilation unit has depends
# on the installation, so all of them are looked for. Without the module, the
# controller answers its registers with an error code.
# --------------------------------------------------------------------------

VENTILATION_UNIT_IDS: tuple[int, ...] = tuple(range(513, 529))
VENTILATION_BLOCK_SIZE = 13
_VENTILATION_BLOCK_START = 23531
_VENTILATION_AIR_QUALITY_BLOCK_START = 28843

# "Betriebswahl Lüftung": the operating modes, as presets of the fan entity.
VENTILATION_MODE_STANDBY = 0
VENTILATION_MODE_CONSTANT = 4
VENTILATION_MODE_ECO = 5
VENTILATION_MODE_TO_PRESET: dict[int, str] = {
    1: "week1",
    2: "week2",
    VENTILATION_MODE_CONSTANT: "constant",
    VENTILATION_MODE_ECO: "eco",
}
VENTILATION_PRESET_TO_MODE: dict[str, int] = {
    preset: mode for mode, preset in VENTILATION_MODE_TO_PRESET.items()
}
VENTILATION_PRESETS: list[str] = list(VENTILATION_MODE_TO_PRESET.values())
# The program switched to when the fan is turned on without one, if none was
# active before.
VENTILATION_DEFAULT_PRESET = "week1"
# The lowest airflow the controller takes (15-100 %).
VENTILATION_MODULATION_MIN = 15

# A CO2 or VOC sensor (ppm) not every ventilation unit has: a value in this
# range shows that it is fitted.
VENTILATION_AIR_QUALITY_RANGE = (1.0, 10000.0)

VENTILATION_STATUS_UNKNOWN = "unknown"
# "Status Lüftungsregelung": raw register value -> enum sensor state.
# Unlisted values fall back to VENTILATION_STATUS_UNKNOWN.
VENTILATION_STATUS_MAP: dict[int, str] = {
    0: "off",
    1: "normal",
    2: "voc_mode",
    3: "humidity_mode",
    4: "frost_protection",
    5: "coolvent",
    6: "fault",
    7: "summer_humidity",
    8: "switch_off_delay",
}
VENTILATION_STATUS_OPTIONS: list[str] = [
    *VENTILATION_STATUS_MAP.values(),
    VENTILATION_STATUS_UNKNOWN,
]


@dataclass(frozen=True)
class VentilationSensor:
    """A sensor of a ventilation module."""

    reg: RegisterDef
    translation_key: str
    # For a sensor not every ventilation unit has (CO2, VOC): the values that
    # show it is fitted. Looked for when the module is (CONF_VENTILATION_SENSORS).
    plausible_range: tuple[float, float] | None = None
    # Whether the entity is enabled when first created; a sensor with a
    # plausible_range only if it was found as well.
    enabled: bool = True


@dataclass(frozen=True)
class VentilationModule:
    """The registers of a ventilation module (HV), by its UnitId."""

    unit_id: int
    # First register of the module's two blocks (VENTILATION_BLOCK_SIZE
    # each): its ventilation, and its maintenance and air quality values.
    block_address: int
    air_quality_block_address: int
    # Operating mode ("Betriebswahl Lüftung", see VENTILATION_MODE_TO_PRESET).
    mode_reg: RegisterDef
    # Airflow in the modes "Constant" and "Eco" ("Normal-/Spar-
    # Lüftungsmodulation", 15-100 %).
    normal_modulation_reg: RegisterDef
    eco_modulation_reg: RegisterDef
    # Highest relative humidity ("Feuchte Sollwert", 30-65 %).
    humidity_setpoint_reg: RegisterDef
    status_reg: RegisterDef
    # The extract air temperature: a plausible value means the module is
    # there.
    probe_reg: RegisterDef
    sensors: tuple[VentilationSensor, ...]

    @property
    def registers(self) -> list[RegisterDef]:
        return [
            self.mode_reg,
            self.normal_modulation_reg,
            self.eco_modulation_reg,
            self.humidity_setpoint_reg,
            self.status_reg,
            *(sensor.reg for sensor in self.sensors),
        ]


def _ventilation_module(unit_id: int) -> VentilationModule:
    index = VENTILATION_UNIT_IDS.index(unit_id)
    block = _VENTILATION_BLOCK_START + index * VENTILATION_BLOCK_SIZE
    air_quality = _VENTILATION_AIR_QUALITY_BLOCK_START + index * VENTILATION_BLOCK_SIZE

    # Not enabled by default, so the first refresh doesn't read them on
    # installations without the module.
    def reg(key: str, address: int, **register: Any) -> RegisterDef:
        return RegisterDef(
            key=f"{key}_{unit_id}",
            name=f"{key} {unit_id}",
            address=address,
            data_type=register.pop("data_type", "uint16"),
            enabled_default=False,
            **register,
        )

    def sensor(
        key: str,
        address: int,
        enabled: bool = True,
        plausible_range: tuple[float, float] | None = None,
        **register: Any,
    ) -> VentilationSensor:
        return VentilationSensor(reg(key, address, **register), key, plausible_range, enabled)

    def percent(key: str, address: int, enabled: bool = True) -> VentilationSensor:
        return sensor(key, address, enabled, unit="%", precision=0)

    def temperature(key: str, address: int) -> VentilationSensor:
        return sensor(
            key,
            address,
            data_type="int16",
            scale=0.1,
            precision=1,
            unit="°C",
            device_class="temperature",
            measured_temp=True,
        )

    def ppm(key: str, address: int, device_class: str, **register: Any) -> VentilationSensor:
        return sensor(
            key,
            address,
            plausible_range=VENTILATION_AIR_QUALITY_RANGE,
            unit="ppm",
            device_class=device_class,
            precision=0,
            **register,
        )

    def setting(key: str, address: int, minimum: float, maximum: float) -> RegisterDef:
        return reg(
            key, address, unit="%", min_value=minimum, max_value=maximum, step=1, writable=True
        )

    extract_air_temp = temperature("ventilation_extract_air_temp", block + 11)
    return VentilationModule(
        unit_id=unit_id,
        block_address=block,
        air_quality_block_address=air_quality,
        mode_reg=reg("ventilation_mode", block),
        normal_modulation_reg=setting(
            "ventilation_normal_modulation", block + 1, VENTILATION_MODULATION_MIN, 100
        ),
        eco_modulation_reg=setting(
            "ventilation_eco_modulation", block + 2, VENTILATION_MODULATION_MIN, 100
        ),
        humidity_setpoint_reg=setting("ventilation_humidity_setpoint", block + 4, 30, 65),
        status_reg=reg("ventilation_status", block + 9),
        probe_reg=extract_air_temp.reg,
        sensors=(
            percent("ventilation_airflow_setpoint", block + 3),
            # "Ventilator Fortluft soll", the airflow the unit runs with.
            percent("ventilation_airflow", block + 12),
            sensor(
                "ventilation_extract_air_humidity",
                block + 5,
                unit="%",
                device_class="humidity",
                precision=0,
            ),
            temperature("ventilation_outdoor_air_temp", block + 10),
            extract_air_temp,
            percent("ventilation_voc_extract_air_percent", block + 6, enabled=False),
            percent("ventilation_voc_outdoor_air_percent", block + 7, enabled=False),
            percent("ventilation_co2_extract_air_percent", air_quality + 6, enabled=False),
            ppm("ventilation_co2_extract_air", air_quality + 7, "carbon_dioxide"),
            ppm(
                "ventilation_voc_extract_air",
                air_quality + 8,
                "volatile_organic_compounds_parts",
            ),
            ppm(
                "ventilation_voc_outdoor_air",
                air_quality + 9,
                "volatile_organic_compounds_parts",
                data_type="int16",
            ),
            # In weeks on the controller, shown in days.
            sensor(
                "ventilation_maintenance_remaining",
                air_quality + 3,
                enabled=False,
                data_type="int32",
                scale=7,
                precision=0,
                unit="d",
                device_class="duration",
                state_class=None,
                diagnostic=True,
            ),
        ),
    )


VENTILATION_MODULES: dict[int, VentilationModule] = {
    unit_id: _ventilation_module(unit_id) for unit_id in VENTILATION_UNIT_IDS
}
VENTILATION_REGISTERS: list[RegisterDef] = [
    reg for module in VENTILATION_MODULES.values() for reg in module.registers
]

# Options storage keys: the UnitIds of the ventilation modules found, and the
# keys of their CO2 and VOC sensors that showed a plausible value. Both are
# read when the integration starts (if not stored yet) and whenever the
# experimental functions are opened.
CONF_VENTILATION_MODULES = "ventilation_modules"
CONF_VENTILATION_SENSORS = "ventilation_sensors"


def ventilation_module_key(unit_id: int) -> str:
    """The module of a ventilation unit, in its device identifier."""
    return f"ventilation_module_{unit_id}"


def found_ventilation_modules(options: Mapping[str, Any]) -> list[VentilationModule]:
    """The ventilation modules found."""
    return [
        VENTILATION_MODULES[unit_id]
        for unit_id in options.get(CONF_VENTILATION_MODULES, ())
        if unit_id in VENTILATION_MODULES
    ]


def ventilation_device_placeholders(
    options: Mapping[str, Any], unit_id: int
) -> dict[str, str]:
    """Placeholders of a ventilation module's device name: its number among
    the modules found, only if there are several."""
    found = [module.unit_id for module in found_ventilation_modules(options)]
    if len(found) > 1 and unit_id in found:
        return {"number": f" {found.index(unit_id) + 1}"}
    return {"number": ""}


def ventilation_sensor_plausible(sensor: VentilationSensor, value: float | None) -> bool:
    """Whether an optional sensor of a ventilation unit is fitted: its
    register shows a value within the sensor's range."""
    return (
        sensor.plausible_range is not None
        and value is not None
        and sensor.plausible_range[0] <= value <= sensor.plausible_range[1]
    )


def ventilation_sensor_enabled(options: Mapping[str, Any], sensor: VentilationSensor) -> bool:
    """Whether a ventilation sensor's entity is enabled when first created."""
    return sensor.enabled and (
        sensor.plausible_range is None
        or sensor.reg.key in options.get(CONF_VENTILATION_SENSORS, ())
    )


def flow_setpoint_raise_offered(options: Mapping[str, Any], hc: HeatingCircuit) -> bool:
    """Whether the flow setpoint raise is offered for a circuit: the
    experimental function is on, the heat pump has no buffer module, and the
    circuit's control strategy is 0 or 1."""
    return bool(
        options.get(CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE)
        and not options.get(CONF_BUFFER_MODULE)
        and circuit_present(options, hc)
        and options.get(control_strategy_key(hc)) in FLOW_SETPOINT_RAISE_STRATEGIES
    )


def flow_setpoint_raise_previous_key(hc: HeatingCircuit) -> str:
    """Options storage key for the circuit's raise found on the controller
    when the raise became available for it. Written back once it no longer
    is, or when the entry is removed, and then dropped."""
    return f"{hc.key}_previous_flow_setpoint_raise"


def flow_setpoint_raise_bound_keys(hc: HeatingCircuit) -> tuple[str, str]:
    """Options storage keys for the lowest and highest raise of a circuit."""
    return f"{hc.key}_flow_setpoint_raise_min", f"{hc.key}_flow_setpoint_raise_max"


def flow_setpoint_raise_bounds(
    options: Mapping[str, Any], hc: HeatingCircuit
) -> tuple[float, float]:
    """The lowest and highest raise of a circuit."""
    min_key, max_key = flow_setpoint_raise_bound_keys(hc)
    return (
        options.get(min_key, DEFAULT_FLOW_SETPOINT_RAISE_MIN),
        options.get(max_key, DEFAULT_FLOW_SETPOINT_RAISE_MAX),
    )


def flow_setpoint_raise_learning(options: Mapping[str, Any]) -> bool:
    """Whether heating circuit 1's raise comes with a suggestion and an
    automatic adjustment: it is offered and the heat pump has a buffer
    sensor."""
    return bool(
        flow_setpoint_raise_offered(options, HEATING_CIRCUIT_1)
        and options.get(CONF_BUFFER_SENSOR)
    )


# --------------------------------------------------------------------------
# HEAT PUMP STATUS REGISTER
#
# Raw numeric status code from the controller, translated into German status
# text via HEAT_PUMP_STATUS_MAP. Used by the dedicated "status" sensor
# (device_class ENUM) in sensor.py. Address 1539 ("WEZ-Status") is checked
# against the data point list, see REGISTERS.md.
# --------------------------------------------------------------------------

HEAT_PUMP_STATUS_REGISTER = RegisterDef(
    key="heat_pump_status_code",
    name="Heat Pump Status",
    address=1539,
    data_type="uint16",
    scale=1.0,
)

# Error code of the heat pump's controller (WFA). Shown as an enum sensor in
# sensor.py, since 255 means "no error" and the other codes are warning
# numbers (W..), not quantities.
CONTROLLER_ERROR_REGISTER = RegisterDef(
    key="controller_error_code",
    name="Error code from controller",
    address=1534,
    data_type="uint16",
)

# Polled together with SENSOR_REGISTERS/NUMBER_REGISTERS/DHW_REGISTERS by the
# coordinator, but kept as its own list since these need special handling
# (code -> text translation) instead of the generic numeric sensor.
STATUS_REGISTERS: list[RegisterDef] = [
    HEAT_PUMP_STATUS_REGISTER,
    CONTROLLER_ERROR_REGISTER,
]

CONTROLLER_ERROR_NONE = "no_error"
CONTROLLER_ERROR_UNKNOWN = "unknown_error"

# Error codes each controller reports, as listed by Hoval. Both encode the
# number the same way: 64-127 = W01-W64 (warnings), 128-191 = B01-B64,
# 192-254 = E01-E63; 255 means "no error". So one map serves both.
CONTROLLER_ERROR_CODES_WFA200: tuple[int, ...] = (
    74, 76, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 100, 101, 102, 103,
    104, 106, 121, 122, 126, 128, 129, 130, 131, 132, 134, 135, 136, 137, 138,
    139, 140, 142, 147, 148, 149, 150, 151, 152, 153, 159, 160, 161, 162, 163,
    164, 171, 172, 173, 174, 175, 176, 177, 178, 181, 182, 183, 184, 185, 188,
    189, 190, 192, 193, 194, 195, 198, 199, 200, 202, 203, 204, 206, 207, 213,
    216, 217, 218, 219, 220, 221, 222, 230, 231, 234, 235, 236, 247, 252, 253,
)
CONTROLLER_ERROR_CODES_ECR461: tuple[int, ...] = (
    64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 128, 129, 130, 131, 132, 133, 134,
    135, 136, 137, 138, 139, 140, 142, 144, 145, 146, 147, 148, 149, 150, 151,
    152, 153, 154, 155, 156, 157, 158, 159, 160, 161, 162, 163, 164, 165, 166,
    167, 168, 169, 170, 171, 172, 173, 174, 175, 176, 177, 178, 179, 180, 181,
    182, 183, 184, 185, 186, 187, 188, 191, 192, 193, 194, 195, 196, 197, 198,
    199, 200, 201, 202, 203, 204, 205, 206,
)


def _controller_error_key(code: int) -> str:
    """The enum state of an error code, e.g. 74 -> "w11"."""
    for first, letter in ((192, "e"), (128, "b"), (64, "w")):
        if code >= first:
            return f"{letter}{code - first + 1:02d}"
    raise ValueError(code)


# Raw error code -> enum sensor state. Unlisted codes fall back to
# CONTROLLER_ERROR_UNKNOWN; the raw code is always exposed as an attribute.
CONTROLLER_ERROR_MAP: dict[int, str] = {
    255: CONTROLLER_ERROR_NONE,
    **{
        code: _controller_error_key(code)
        for code in sorted({*CONTROLLER_ERROR_CODES_WFA200, *CONTROLLER_ERROR_CODES_ECR461})
    },
}
CONTROLLER_ERROR_OPTIONS: list[str] = [
    *CONTROLLER_ERROR_MAP.values(),
    CONTROLLER_ERROR_UNKNOWN,
]

# The heat pump's own controller, which decides the meaning of the status
# codes in 1539 and whether energy meters are there: WFA200 (Belaria pro,
# UltraSource, Thermalia 43 series) or ECR461 (Thermalia comfort/twin/dual,
# Belaria compact IR/twin/dual). No register tells them apart; chosen when the
# entry is set up and under Options -> General, suggested by
# suggest_heat_pump_controller.
CONF_HEAT_PUMP_CONTROLLER = "heat_pump_controller"
HEAT_PUMP_CONTROLLER_WFA = "wfa"
HEAT_PUMP_CONTROLLER_ECR461 = "ecr461"
HEAT_PUMP_CONTROLLERS: list[str] = [HEAT_PUMP_CONTROLLER_WFA, HEAT_PUMP_CONTROLLER_ECR461]


def heat_pump_controller(options: Mapping[str, Any]) -> str:
    """The heat pump's controller; WFA unless set otherwise."""
    return options.get(CONF_HEAT_PUMP_CONTROLLER, HEAT_PUMP_CONTROLLER_WFA)


def suggest_heat_pump_controller(
    operating_hours: float | None,
    heat_quantity: float | None,
    electrical_energy: float | None,
) -> str:
    """ECR461 if the heat pump has run but both energy meters read 0, as the
    ECR461 has no meters; WFA otherwise."""
    if operating_hours and heat_quantity == 0 and electrical_energy == 0:
        return HEAT_PUMP_CONTROLLER_ECR461
    return HEAT_PUMP_CONTROLLER_WFA


# Raw status code -> stable, machine-readable key (English, snake_case), per
# controller. A code with the same meaning has the same key on both, so
# automations and the system diagram card work with either. The displayed
# text lives in translations/en.json / translations/de.json.
HEAT_PUMP_STATUS_MAP: dict[int, str] = {
    0: "switched_off",
    1: "heating_mode",
    2: "active_cooling",
    3: "lock",
    4: "hot_water",
    5: "frost_protection",
    6: "hp_temp_too_low",
    7: "hp_flow_too_high",
    8: "defrost",
    9: "passive_cooling",
    11: "hd_fault",
    12: "low_pressure_fault",
    16: "restart_delay",
    17: "energy_ore_block",
    18: "primary_lead_time",
    19: "primary_run_on_time",
    44: "mop",
    49: "unsuccessful_defrost",
    51: "condenser_pump_lead_time",
    55: "inverter_modbus_fault",
    72: "groundwater_frost_protection",
    73: "flow_rate_wq_gw_circuit",
    77: "compressor_limitation",
    96: "electrical_power_limitation",
    97: "preheat_compressor_oil",
    98: "cold_start",
    99: "machine_not_configured",
}

# ECR461 status codes as listed by Hoval.
HEAT_PUMP_STATUS_MAP_ECR461: dict[int, str] = {
    0: "switched_off",
    1: "frost_protection",
    2: "hp_flow_too_high",
    3: "lock",
    4: "hp_temp_too_low",
    5: "free_cooling",
    6: "evaporator_temp_too_low",
    7: "stage_2_delay",
    9: "passive_cooling",
    10: "heating_mode",
    11: "hd_fault",
    12: "low_pressure_fault",
    13: "safety_chain_fault",
    14: "heat_source_fault",
    15: "delay_15s",
    16: "restart_delay",
    17: "energy_ore_block",
    18: "primary_lead_time",
    19: "primary_run_on_time",
    30: "active_cooling",
    31: "active_cooling_passive_cooling_dhw",
    40: "hot_water",
    41: "frost_risk",
    46: "condenser_frost_protection",
    49: "unsuccessful_defrost",
    50: "pool_charging",
    51: "condenser_pump_lead_time",
    52: "condenser_frost_warning",
    54: "hot_gas_fault",
    55: "primary_venting",
    56: "auxiliary_heating_only",
    59: "no_differential_pressure",
    60: "dhw_auxiliary_heating_only",
    62: "evaporator_sensor_fault",
    63: "ecm35x_fault",
    65: "synchronisation",
    66: "crankcase_heating",
    67: "condenser_flow_fault",
    68: "groundwater_flushing",
    69: "groundwater_pump_lead_time",
    71: "groundwater_pump_run_on_time",
    72: "groundwater_frost_protection",
    73: "primary_min_pressure_fault",
    74: "primary_max_pressure_fault",
    75: "condenser_min_pressure_fault",
    76: "condenser_max_pressure_fault",
    78: "primary_max_limiter_cooling",
    79: "primary_cooling_lock_time",
    80: "supply_air_charging",
    81: "hd_sensor_fault",
    82: "starting_current_limiter_fault",
    83: "phase_converter_fault",
    87: "primary_flow_fault",
    88: "hp_return_sensor_fault",
    89: "outputs_inactive",
    91: "flow_return_sensor_calibration",
}

HEAT_PUMP_STATUS_MAPS: dict[str, dict[int, str]] = {
    HEAT_PUMP_CONTROLLER_WFA: HEAT_PUMP_STATUS_MAP,
    HEAT_PUMP_CONTROLLER_ECR461: HEAT_PUMP_STATUS_MAP_ECR461,
}

# The state while the heat pump heats, on either controller.
HEAT_PUMP_STATUS_HEATING = "heating_mode"
# The states of a defrost, and the short steps the heat pump goes through
# around any restart. A pause in heating that shows a defrost and otherwise
# only such steps is a defrost (see AutoRaise).
HEAT_PUMP_STATUS_DEFROST = frozenset({"defrost", "unsuccessful_defrost"})
HEAT_PUMP_STATUS_RESTART_STEPS = frozenset(
    {
        "restart_delay",
        "condenser_pump_lead_time",
        "primary_lead_time",
        "primary_run_on_time",
        "cold_start",
        "delay_15s",
    }
)

# Fallback key for status codes not in the controller's map (e.g. if the
# controller reports an undocumented code). Must be included in the
# sensor's "options" list, since HA raises an error for ENUM sensor values
# that aren't part of the declared options.
HEAT_PUMP_STATUS_UNKNOWN = "unknown_status"


def heat_pump_status(options: Mapping[str, Any], raw_code: float | None) -> str | None:
    """The status key of a raw code, for the entry's controller."""
    if raw_code is None:
        return None
    return HEAT_PUMP_STATUS_MAPS[heat_pump_controller(options)].get(
        int(raw_code), HEAT_PUMP_STATUS_UNKNOWN
    )


# All valid states of the "enum" sensor, for both controllers.
HEAT_PUMP_STATUS_OPTIONS: list[str] = [
    *dict.fromkeys(
        key for status_map in HEAT_PUMP_STATUS_MAPS.values() for key in status_map.values()
    ),
    HEAT_PUMP_STATUS_UNKNOWN,
]

# Counted by the integration from the heat pump status, as no register holds
# them: the defrost cycles (WFA only, the ECR461 has no defrost status) and
# the compressor's runtime per operating mode, by key -> the status keys that
# count as that mode. Lead and run-on times have status codes of their own,
# so these statuses mean the compressor is running.
DEFROST_CYCLES_KEY = "defrost_cycles"
HEAT_PUMP_STATUS_DEFROST = "defrost"
COMPRESSOR_RUNTIME_HEATING_KEY = "compressor_runtime_heating"
COMPRESSOR_RUNTIME_HOT_WATER_KEY = "compressor_runtime_hot_water"
COMPRESSOR_RUNTIME_COOLING_KEY = "compressor_runtime_cooling"
COMPRESSOR_RUNTIME_STATUSES: dict[str, frozenset[str]] = {
    COMPRESSOR_RUNTIME_HEATING_KEY: frozenset({HEAT_PUMP_STATUS_HEATING}),
    COMPRESSOR_RUNTIME_HOT_WATER_KEY: frozenset({"hot_water"}),
    COMPRESSOR_RUNTIME_COOLING_KEY: frozenset(
        {"active_cooling", "active_cooling_passive_cooling_dhw"}
    ),
}


def defrost_status_present(options: Mapping[str, Any]) -> bool:
    """Whether the controller reports defrosting as a status (WFA)."""
    return HEAT_PUMP_STATUS_DEFROST in HEAT_PUMP_STATUS_MAPS[heat_pump_controller(options)].values()

# Sensors whose values come from the heat pump's energy meters. The ECR461
# has none, so they read 0 there and are created disabled.
METER_SENSOR_KEYS: tuple[str, ...] = (
    "cop",
    "seasonal_performance_factor",
    "current_power_output",
    "current_cooling_power",
    "electrical_power_input_heat_generator",
    "heat_quantity_heat_generator",
    "heat_quantity_heating",
    "heat_quantity_hot_water",
    "cooling_energy",
    "total_electrical_energy_heat_generator",
)


def meters_present(options: Mapping[str, Any]) -> bool:
    """Whether the heat pump has energy meters."""
    return heat_pump_controller(options) != HEAT_PUMP_CONTROLLER_ECR461


# Option: keys of the meter sensors the integration disabled for a controller
# without energy meters, to enable them again with one that has them.
CONF_DISABLED_METER_SENSORS = "disabled_meter_sensors"

# --------------------------------------------------------------------------
# SMART GRID REGISTERS
#
# To use Smart Grid, both registers below must be set: first
# SMART_GRID_TRIGGER_REGISTER to "system_bus" (Modbus as the trigger
# source), then SMART_GRID_MODE_REGISTER to "preferred_operation". Disabled
# by default since most installations don't use Smart Grid. Used by the
# "select" entities in select.py.
# --------------------------------------------------------------------------

SMART_GRID_TRIGGER_REGISTER = RegisterDef(
    key="smart_grid_trigger",
    name="Smart Grid Trigger",
    address=27546,
    data_type="uint16",
    writable=True,
    enabled_default=False,
)

SMART_GRID_TRIGGER_OFF = "off"
SMART_GRID_TRIGGER_INPUT_CONTACTS = "input_contacts"
SMART_GRID_TRIGGER_SYSTEM_BUS = "system_bus"
SMART_GRID_TRIGGER_REDUCED_AVAILABLE_POWER = "reduced_available_power"

# Raw register value <-> select entity option key.
SMART_GRID_TRIGGER_MAP: dict[int, str] = {
    0: SMART_GRID_TRIGGER_OFF,
    1: SMART_GRID_TRIGGER_INPUT_CONTACTS,
    2: SMART_GRID_TRIGGER_SYSTEM_BUS,
    3: SMART_GRID_TRIGGER_REDUCED_AVAILABLE_POWER,
}
SMART_GRID_TRIGGER_OPTION_TO_VALUE: dict[str, int] = {
    option: value for value, option in SMART_GRID_TRIGGER_MAP.items()
}
SMART_GRID_TRIGGER_OPTIONS: list[str] = list(SMART_GRID_TRIGGER_MAP.values())

SMART_GRID_MODE_REGISTER = RegisterDef(
    key="smart_grid_mode",
    name="Smart Grid Mode",
    address=27545,
    data_type="uint16",
    writable=True,
    enabled_default=False,
)

SMART_GRID_MODE_NORMAL_OPERATION = "normal_operation"
SMART_GRID_MODE_PREFERRED_OPERATION = "preferred_operation"
SMART_GRID_MODE_LOCKED = "locked"
SMART_GRID_MODE_FORCED_CONSUMPTION = "forced_consumption"

# Raw register value <-> select entity option key.
SMART_GRID_MODE_MAP: dict[int, str] = {
    0: SMART_GRID_MODE_NORMAL_OPERATION,
    1: SMART_GRID_MODE_PREFERRED_OPERATION,
    2: SMART_GRID_MODE_LOCKED,
    3: SMART_GRID_MODE_FORCED_CONSUMPTION,
}
SMART_GRID_MODE_OPTION_TO_VALUE: dict[str, int] = {
    option: value for value, option in SMART_GRID_MODE_MAP.items()
}
SMART_GRID_MODE_OPTIONS: list[str] = list(SMART_GRID_MODE_MAP.values())

SMART_GRID_STATUS_REGISTER = RegisterDef(
    key="smart_grid_status",
    name="Smart Grid Status",
    address=27537,
    data_type="uint16",
    enabled_default=False,
)

SMART_GRID_STATUS_INACTIVE = "inactive"
SMART_GRID_STATUS_UNKNOWN = "unknown"

# Raw register value -> enum sensor state. Unlisted values fall back to
# SMART_GRID_STATUS_UNKNOWN, since HA rejects enum states outside the options.
SMART_GRID_STATUS_MAP: dict[int, str] = {
    0: SMART_GRID_MODE_NORMAL_OPERATION,
    1: SMART_GRID_MODE_PREFERRED_OPERATION,
    2: SMART_GRID_MODE_LOCKED,
    3: SMART_GRID_MODE_FORCED_CONSUMPTION,
    255: SMART_GRID_STATUS_INACTIVE,
}
SMART_GRID_STATUS_OPTIONS: list[str] = [
    *SMART_GRID_STATUS_MAP.values(),
    SMART_GRID_STATUS_UNKNOWN,
]

# Polled together with SENSOR_REGISTERS/NUMBER_REGISTERS/DHW_REGISTERS by the
# coordinator, but kept as its own list since these need the raw-value <->
# option-key mapping above instead of a generic numeric value.
SMART_GRID_REGISTERS: list[RegisterDef] = [
    SMART_GRID_TRIGGER_REGISTER,
    SMART_GRID_MODE_REGISTER,
    SMART_GRID_STATUS_REGISTER,
]

# Offset values (in Kelvin) applied on top of the controller's own setpoints
# while Smart Grid is in preferred operation -- see SMART_GRID_MODE_REGISTER
# above. Exposed as writable "number" entities, disabled by default.
# (The heating-circuit offsets are defined earlier, right before the
# HeatingCircuit dataclass, since each circuit references its own.)
SMART_GRID_OFFSET_DHW_REGISTER = RegisterDef(
    key="smart_grid_offset_dhw",
    name="Smart Grid Offset DHW",
    address=27509,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=0,
    max_value=80,
    step=0.5,
    enabled_default=False,
)
SMART_GRID_OFFSET_BUFFER_142_HEATING_REGISTER = RegisterDef(
    key="smart_grid_offset_buffer_142_heating",
    name="Smart Grid Offset Buffer module 142 (Heating)",
    address=28837,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=0,
    max_value=90,
    step=0.5,
    enabled_default=False,
)
SMART_GRID_OFFSET_BUFFER_142_COOLING_REGISTER = RegisterDef(
    key="smart_grid_offset_buffer_142_cooling",
    name="Smart Grid Offset Buffer module 142 (Cooling)",
    address=28838,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=-30,
    max_value=0,
    step=0.5,
    enabled_default=False,
)
# Buffer module 143's offsets keep their original keys.
SMART_GRID_OFFSET_BUFFER_HEATING_REGISTER = RegisterDef(
    key="smart_grid_offset_buffer_heating",
    name="Smart Grid Offset Buffer (Heating)",
    address=28839,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=0,
    max_value=90,
    step=0.5,
    enabled_default=False,
)
SMART_GRID_OFFSET_BUFFER_COOLING_REGISTER = RegisterDef(
    key="smart_grid_offset_buffer_cooling",
    name="Smart Grid Offset Buffer (Cooling)",
    address=28840,
    data_type="int16",
    scale=0.1,
    unit="K",
    writable=True,
    min_value=-30,
    max_value=0,
    step=0.5,
    enabled_default=False,
)

# How much higher than a heating circuit's flow setpoint the heat generator
# is asked to heat (while cooling: how much lower), to make up for the water
# cooling down or mixing on its way to the circuit, e.g. in a buffer. The
# datapoint list gives 1.0 K steps, but the controller applies 0.1 K. The
# heat generator setpoint that results is rounded down to 0.5 K.
FLOW_SETPOINT_RAISE_REGISTERS: list[RegisterDef] = [
    RegisterDef(
        key=f"flow_setpoint_raise_hc{circuit}",
        name=f"Flow setpoint raise heating circuit {circuit}",
        address=address,
        data_type="int16",
        scale=0.1,
        unit="K",
        writable=True,
        min_value=0,
        max_value=10,
        step=0.1,
        enabled_default=False,
    )
    for circuit, address in ((1, 30684), (2, 30685), (3, 30686))
]

NUMBER_REGISTERS.extend(
    [
        *FLOW_SETPOINT_RAISE_REGISTERS,
        SMART_GRID_OFFSET_HC1_REGISTER,
        SMART_GRID_OFFSET_HC2_REGISTER,
        SMART_GRID_OFFSET_HC3_REGISTER,
        SMART_GRID_OFFSET_COOLING_HC1_REGISTER,
        SMART_GRID_OFFSET_COOLING_HC2_REGISTER,
        SMART_GRID_OFFSET_COOLING_HC3_REGISTER,
        SMART_GRID_OFFSET_DHW_REGISTER,
        SMART_GRID_OFFSET_BUFFER_142_HEATING_REGISTER,
        SMART_GRID_OFFSET_BUFFER_142_COOLING_REGISTER,
        SMART_GRID_OFFSET_BUFFER_HEATING_REGISTER,
        SMART_GRID_OFFSET_BUFFER_COOLING_REGISTER,
    ]
)

# Smart Grid offsets: each buffer module's only while it is found; each
# present circuit's cooling offset at any strategy, since 0/1/2 can cool
# weather compensated too.
SMART_GRID_BUFFER_OFFSET_REGISTERS: dict[int, tuple[tuple[RegisterDef, str], ...]] = {
    142: (
        (SMART_GRID_OFFSET_BUFFER_142_HEATING_REGISTER, "smart_grid_offset_buffer_heating"),
        (SMART_GRID_OFFSET_BUFFER_142_COOLING_REGISTER, "smart_grid_offset_buffer_cooling"),
    ),
    143: (
        (SMART_GRID_OFFSET_BUFFER_HEATING_REGISTER, "smart_grid_offset_buffer_heating"),
        (SMART_GRID_OFFSET_BUFFER_COOLING_REGISTER, "smart_grid_offset_buffer_cooling"),
    ),
}
SMART_GRID_COOLING_OFFSET_REGISTERS: dict[str, RegisterDef] = {
    HEATING_CIRCUIT_1.key: SMART_GRID_OFFSET_COOLING_HC1_REGISTER,
    HEATING_CIRCUIT_2.key: SMART_GRID_OFFSET_COOLING_HC2_REGISTER,
    HEATING_CIRCUIT_3.key: SMART_GRID_OFFSET_COOLING_HC3_REGISTER,
}
SMART_GRID_HEATING_OFFSET_REGISTERS: dict[str, RegisterDef] = {
    HEATING_CIRCUIT_1.key: SMART_GRID_OFFSET_HC1_REGISTER,
    HEATING_CIRCUIT_2.key: SMART_GRID_OFFSET_HC2_REGISTER,
    HEATING_CIRCUIT_3.key: SMART_GRID_OFFSET_HC3_REGISTER,
}
