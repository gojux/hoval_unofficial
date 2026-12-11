"""Sensor entities for the Heat Pump Modbus integration."""
from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    BUFFER_MODULE_SENSOR_REGISTERS,
    BUFFER_MODULE_STATUS_REGISTERS,
    BUFFER_STATUS_MAP,
    BUFFER_STATUS_OPTIONS,
    BUFFER_STATUS_UNKNOWN,
    DHW_STATUS_MAP,
    DHW_STATUS_OPTIONS,
    DHW_STATUS_REGISTER,
    DHW_STATUS_UNKNOWN,
    VENTILATION_STATUS_MAP,
    VENTILATION_STATUS_OPTIONS,
    VENTILATION_STATUS_UNKNOWN,
    found_ventilation_modules,
    ventilation_sensor_enabled,
    BUFFER_MODULE_TEMP_REGISTERS,
    BUFFER_SENSOR_REGISTER,
    COMPRESSOR_RUNTIME_COOLING_KEY,
    COMPRESSOR_RUNTIME_HEATING_KEY,
    COMPRESSOR_RUNTIME_HOT_WATER_KEY,
    COMPRESSOR_RUNTIME_STATUSES,
    CONF_BUFFER_SENSOR,
    DEFROST_CYCLES_KEY,
    HEAT_PUMP_STATUS_DEFROST,
    defrost_status_present,
    dhw_present,
    CIRCUIT_SENSOR_KEYS,
    DHW_BOTTOM_TEMP_REGISTER,
    dhw_bottom_sensor,
    COOLING_SENSOR_KEYS,
    CONTROLLER_ERROR_MAP,
    CONTROLLER_ERROR_OPTIONS,
    CONTROLLER_ERROR_REGISTER,
    CONTROLLER_ERROR_UNKNOWN,
    CONTROL_STRATEGY_MAP,
    CONTROL_STRATEGY_OPTIONS,
    CONTROL_STRATEGY_UNKNOWN,
    CURRENT_TEMP_SOURCE_ENTITY_WRITE,
    DEFAULT_CURRENT_TEMP_SOURCE,
    HEATING_CIRCUIT_STATUS_MAP,
    HEATING_CIRCUIT_STATUS_OPTIONS,
    HEATING_CIRCUIT_STATUS_UNKNOWN,
    HEATING_CIRCUITS,
    HeatingCircuit,
    SENSOR_REGISTERS,
    RegisterDef,
    HEAT_PUMP_STATUS_OPTIONS,
    HEAT_PUMP_STATUS_REGISTER,
    METER_SENSOR_KEYS,
    heat_pump_status,
    meters_present,
    SMART_GRID_STATUS_MAP,
    SMART_GRID_STATUS_OPTIONS,
    SMART_GRID_STATUS_REGISTER,
    SMART_GRID_STATUS_UNKNOWN,
    SOLAR_COLLECTOR,
    SOLAR_STATUS_MAP,
    SOLAR_STATUS_OPTIONS,
    SOLAR_STATUS_TRANSLATION_KEY,
    SOLAR_STATUS_UNKNOWN,
    SolarModule,
    found_solar_modules,
    found_solar_parts,
    offered_solar_sensors,
    solar_sensor_enabled,
    solar_translation,
    buffer_sensor_found_key,
    found_buffer_modules,
    cooling_enabled,
    current_temp_source_key,
    present_circuits,
)
from .coordinator import HovalConfigEntry, HovalModbusCoordinator
from .entity import (
    HovalEntity,
    buffer_module_device_info,
    solar_module_device_info,
    ventilation_device_info,
)
from .raise_control import POLLED_KEYS, FlowSetpointRaiseControl
from .room_temp import has_room_sensor


# No limit on updates and actions of this platform running at the same
# time.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HovalConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    circuits = present_circuits(entry.options)
    # The sensors of circuits that aren't there.
    absent = {
        key
        for hc in HEATING_CIRCUITS
        if hc not in circuits
        for key in CIRCUIT_SENSOR_KEYS[hc.key]
    }
    buffer_sensor = bool(entry.options.get(CONF_BUFFER_SENSOR))
    if not buffer_sensor:
        absent.add(BUFFER_SENSOR_REGISTER.key)

    cooling = cooling_enabled(entry.options)
    meters = meters_present(entry.options)

    def enabled(reg: RegisterDef) -> bool | None:
        # Without energy meters, their sensors only read 0.
        if not meters and reg.key in METER_SENSOR_KEYS:
            return False
        if (cooling and reg.key in COOLING_SENSOR_KEYS) or reg is BUFFER_SENSOR_REGISTER:
            return True
        return None

    entities: list[SensorEntity] = [
        register_sensor(coordinator, entry, reg, enabled=enabled(reg))
        for reg in SENSOR_REGISTERS
        if reg.key not in absent
    ]
    # All sensors of a found module; a buffer sensor without a plausible
    # value is offered disabled, so it can still be enabled.
    entities.extend(
        register_sensor(
            coordinator,
            entry,
            reg,
            enabled=(
                reg not in BUFFER_MODULE_TEMP_REGISTERS[unit_id]
                or bool(entry.options.get(buffer_sensor_found_key(reg)))
            ),
            translation=(key, {}),
            device_info=buffer_module_device_info(hass, entry, unit_id),
        )
        for unit_id in found_buffer_modules(entry.options)
        for reg, key in BUFFER_MODULE_SENSOR_REGISTERS[unit_id]
    )
    entities.extend(
        HovalEnumSensor(
            coordinator,
            entry,
            BUFFER_MODULE_STATUS_REGISTERS[unit_id],
            "buffer_status",
            BUFFER_STATUS_MAP,
            BUFFER_STATUS_OPTIONS,
            BUFFER_STATUS_UNKNOWN,
            device_info=buffer_module_device_info(hass, entry, unit_id),
            entity_category=EntityCategory.DIAGNOSTIC,
        )
        for unit_id in found_buffer_modules(entry.options)
    )
    if dhw_present(entry.options):
        entities.append(
            HovalEnumSensor(
                coordinator,
                entry,
                DHW_STATUS_REGISTER,
                DHW_STATUS_REGISTER.key,
                DHW_STATUS_MAP,
                DHW_STATUS_OPTIONS,
                DHW_STATUS_UNKNOWN,
                entity_category=EntityCategory.DIAGNOSTIC,
            )
        )
    if dhw_bottom_sensor(entry.options):
        entities.append(
            register_sensor(coordinator, entry, DHW_BOTTOM_TEMP_REGISTER, enabled=True)
        )
    # The sensors of each found solar module; an optional temperature sensor
    # without a plausible value is offered disabled as well.
    for solar_module in found_solar_modules(entry.options):
        device_info = solar_module_device_info(hass, entry, solar_module.unit_id)
        entities.extend(
            register_sensor(
                coordinator,
                entry,
                sensor.reg,
                enabled=solar_sensor_enabled(entry.options, sensor),
                translation=solar_translation(
                    entry.options,
                    solar_module,
                    sensor.part,
                    sensor.number,
                    sensor.translation_key,
                ),
                device_info=device_info,
            )
            for sensor in offered_solar_sensors(entry.options, solar_module)
        )
        entities.extend(
            HovalSolarStatusSensor(coordinator, entry, solar_module, number)
            for number in found_solar_parts(entry.options, solar_module, SOLAR_COLLECTOR)
        )
    # The sensors of each found ventilation module; a CO2 or VOC sensor
    # without a plausible value is offered disabled.
    for module in found_ventilation_modules(entry.options):
        device_info = ventilation_device_info(hass, entry, module.unit_id)
        entities.append(
            HovalEnumSensor(
                coordinator,
                entry,
                module.status_reg,
                "ventilation_status",
                VENTILATION_STATUS_MAP,
                VENTILATION_STATUS_OPTIONS,
                VENTILATION_STATUS_UNKNOWN,
                device_info=device_info,
                enabled=True,
            )
        )
        entities.extend(
            register_sensor(
                coordinator,
                entry,
                sensor.reg,
                enabled=ventilation_sensor_enabled(entry.options, sensor),
                translation=(sensor.translation_key, {}),
                device_info=device_info,
            )
            for sensor in module.sensors
        )
    entities.append(HovalStatusSensor(coordinator, entry))
    entities.append(HovalControllerErrorSensor(coordinator, entry))
    entities.append(HovalSmartGridStatusSensor(coordinator, entry))
    entities.extend(
        HovalControlStrategySensor(coordinator, entry, hc) for hc in circuits
    )
    entities.extend(
        HovalHeatingCircuitStatusSensor(coordinator, entry, hc) for hc in circuits
    )
    entities.extend(
        HovalRoomTemperatureSensor(coordinator, entry, hc) for hc in circuits
    )
    entities.extend(HovalRoomSetpointSensor(coordinator, entry, hc) for hc in circuits)
    if defrost_status_present(entry.options):
        entities.append(HovalDefrostCyclesSensor(coordinator, entry))
    entities.append(
        HovalCompressorRuntimeSensor(coordinator, entry, COMPRESSOR_RUNTIME_HEATING_KEY)
    )
    if dhw_present(entry.options):
        entities.append(
            HovalCompressorRuntimeSensor(
                coordinator, entry, COMPRESSOR_RUNTIME_HOT_WATER_KEY
            )
        )
    # Always created, as the controller can also cool without the
    # integration; enabled once cooling is turned on.
    entities.append(
        HovalCompressorRuntimeSensor(
            coordinator, entry, COMPRESSOR_RUNTIME_COOLING_KEY, enabled=cooling
        )
    )
    if coordinator.flow_setpoint_raise is not None:
        entities.append(
            HovalFlowSetpointRaiseSuggestionSensor(
                coordinator, entry, coordinator.flow_setpoint_raise
            )
        )
    coordinator.add_entities(async_add_entities, entities)


class HovalSensor(HovalEntity, SensorEntity):
    """A single Modbus value exposed as a HA sensor."""

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        reg: RegisterDef,
        enabled: bool | None = None,
        translation: tuple[str, dict[str, str]] | None = None,
        device_info: DeviceInfo | None = None,
    ) -> None:
        super().__init__(coordinator, entry, context=[reg.key], device_info=device_info)
        self._reg = reg
        self._attr_unique_id = f"{entry.entry_id}_{reg.key}"
        # The register's key, or a translation key with placeholders.
        if translation is None:
            self._attr_translation_key = reg.key
        else:
            self._attr_translation_key, self._attr_translation_placeholders = translation
        self._attr_native_unit_of_measurement = reg.unit
        self._attr_device_class = reg.device_class
        self._attr_state_class = reg.state_class
        if reg.precision is not None:
            self._attr_suggested_display_precision = reg.precision
        self._attr_entity_registry_enabled_default = (
            reg.enabled_default if enabled is None else enabled
        )
        if reg.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.get(self._reg.key)


class HovalCounterSensor(HovalSensor, RestoreSensor):
    """A counter of the controller that only ever increases. Its last value
    is handed to the coordinator after a restart, which holds back a lower
    reading (see COUNTER_DECREASE_HOLD_SECONDS)."""

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_sensor_data()
        if last is not None and isinstance(last.native_value, (int, float, Decimal)):
            self.coordinator.restore_counter(self._reg, float(last.native_value))


def register_sensor(
    coordinator: HovalModbusCoordinator,
    entry: ConfigEntry,
    reg: RegisterDef,
    enabled: bool | None = None,
    translation: tuple[str, dict[str, str]] | None = None,
    device_info: DeviceInfo | None = None,
) -> HovalSensor:
    """The sensor for a register's value, on the installation's device
    unless another one is given."""
    sensor_class = (
        HovalCounterSensor
        if reg.state_class == SensorStateClass.TOTAL_INCREASING
        else HovalSensor
    )
    return sensor_class(coordinator, entry, reg, enabled, translation, device_info)


class HovalStatusSensor(
    HovalEntity, SensorEntity
):
    """Translates the heat pump's raw status code into a stable, localized text.

    Uses SensorDeviceClass.ENUM: Home Assistant requires a fixed `options`
    list of every possible state value for this device class, and raises an
    error if the returned value isn't one of them -- that's why
    HEAT_PUMP_STATUS_UNKNOWN is included as a fallback for undocumented
    codes. The codes' meaning depends on the heat pump's controller (see
    CONF_HEAT_PUMP_CONTROLLER); the options cover both.

    The entity's state is a stable, machine-readable key (e.g. "heating_mode"),
    not display text -- the actual English/German label is resolved by Home
    Assistant via `_attr_translation_key` from translations/en.json /
    translations/de.json (entity.sensor.hp_status.state.*), matching the
    heat pump's own status text in both languages.
    """

    _attr_translation_key = "hp_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = HEAT_PUMP_STATUS_OPTIONS

    def __init__(
        self, coordinator: HovalModbusCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator, entry, context=[HEAT_PUMP_STATUS_REGISTER.key])
        self._options = entry.options
        self._attr_unique_id = f"{entry.entry_id}_heat_pump_status"

    @property
    def native_value(self) -> str | None:
        return heat_pump_status(
            self._options, self.coordinator.data.get(HEAT_PUMP_STATUS_REGISTER.key)
        )

    @property
    def extra_state_attributes(self) -> dict[str, int] | None:
        """Expose the raw numeric status code, e.g. for debugging or
        undocumented codes that fall back to HEAT_PUMP_STATUS_UNKNOWN."""
        raw_code = self.coordinator.data.get(HEAT_PUMP_STATUS_REGISTER.key)
        if raw_code is None:
            return None
        return {"raw_status_code": int(raw_code)}


class HovalControllerErrorSensor(
    HovalEntity, SensorEntity
):
    """The controller's error code as a translated enum: "no error" for 255,
    the warning number (e.g. W11) for listed codes, and "unknown error" for
    codes that aren't documented. The raw code is exposed as an attribute."""

    _attr_translation_key = CONTROLLER_ERROR_REGISTER.key
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = CONTROLLER_ERROR_OPTIONS

    def __init__(
        self, coordinator: HovalModbusCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator, entry, context=[CONTROLLER_ERROR_REGISTER.key])
        self._attr_unique_id = f"{entry.entry_id}_{CONTROLLER_ERROR_REGISTER.key}"
        self._attr_entity_registry_enabled_default = CONTROLLER_ERROR_REGISTER.enabled_default

    @property
    def native_value(self) -> str | None:
        raw_code = self.coordinator.data.get(CONTROLLER_ERROR_REGISTER.key)
        if raw_code is None:
            return None
        return CONTROLLER_ERROR_MAP.get(int(raw_code), CONTROLLER_ERROR_UNKNOWN)

    @property
    def extra_state_attributes(self) -> dict[str, int] | None:
        raw_code = self.coordinator.data.get(CONTROLLER_ERROR_REGISTER.key)
        if raw_code is None:
            return None
        return {"raw_error_code": int(raw_code)}


class HovalSmartGridStatusSensor(
    HovalEntity, SensorEntity
):
    """Smart Grid state reported by the controller, as a translated enum.

    Disabled by default like the other Smart Grid entities. Raw values
    outside SMART_GRID_STATUS_MAP are reported as SMART_GRID_STATUS_UNKNOWN.
    """

    _attr_translation_key = SMART_GRID_STATUS_REGISTER.key
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = SMART_GRID_STATUS_OPTIONS

    def __init__(
        self, coordinator: HovalModbusCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator, entry, context=[SMART_GRID_STATUS_REGISTER.key])
        self._attr_unique_id = f"{entry.entry_id}_{SMART_GRID_STATUS_REGISTER.key}"
        self._attr_entity_registry_enabled_default = SMART_GRID_STATUS_REGISTER.enabled_default

    @property
    def native_value(self) -> str | None:
        raw_value = self.coordinator.data.get(SMART_GRID_STATUS_REGISTER.key)
        if raw_value is None:
            return None
        return SMART_GRID_STATUS_MAP.get(int(raw_value), SMART_GRID_STATUS_UNKNOWN)


class HovalSolarStatusSensor(
    HovalEntity, SensorEntity
):
    """The status of a solar collector's control, as a translated enum. Raw
    values outside SOLAR_STATUS_MAP are reported as SOLAR_STATUS_UNKNOWN; the
    raw value is always exposed as an attribute."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = SOLAR_STATUS_OPTIONS

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        module: SolarModule,
        collector: int,
    ) -> None:
        reg = module.status_reg(collector)
        super().__init__(
            coordinator,
            entry,
            context=[reg.key],
            device_info=solar_module_device_info(coordinator.hass, entry, module.unit_id),
        )
        self._reg = reg
        self._attr_unique_id = f"{entry.entry_id}_{reg.key}"
        self._attr_translation_key, self._attr_translation_placeholders = (
            solar_translation(
                entry.options,
                module,
                SOLAR_COLLECTOR,
                collector,
                SOLAR_STATUS_TRANSLATION_KEY,
            )
        )

    @property
    def native_value(self) -> str | None:
        raw_value = self.coordinator.data.get(self._reg.key)
        if raw_value is None:
            return None
        return SOLAR_STATUS_MAP.get(int(raw_value), SOLAR_STATUS_UNKNOWN)

    @property
    def extra_state_attributes(self) -> dict[str, int] | None:
        raw_value = self.coordinator.data.get(self._reg.key)
        if raw_value is None:
            return None
        return {"raw_status_code": int(raw_value)}


class HovalEnumSensor(HovalEntity, SensorEntity):
    """A register with a list of codes, as a translated enum. Raw values
    outside `value_map` are reported as `unknown`; the raw value is always
    exposed as an attribute."""

    _attr_device_class = SensorDeviceClass.ENUM

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        reg: RegisterDef,
        translation_key: str,
        value_map: dict[int, str],
        options: list[str],
        unknown: str,
        device_info: DeviceInfo | None = None,
        entity_category: EntityCategory | None = None,
        enabled: bool | None = None,
    ) -> None:
        super().__init__(coordinator, entry, context=[reg.key], device_info=device_info)
        self._reg = reg
        self._value_map = value_map
        self._unknown = unknown
        self._attr_unique_id = f"{entry.entry_id}_{reg.key}"
        self._attr_translation_key = translation_key
        self._attr_options = options
        self._attr_entity_category = entity_category
        self._attr_entity_registry_enabled_default = (
            reg.enabled_default if enabled is None else enabled
        )

    @property
    def native_value(self) -> str | None:
        raw_value = self.coordinator.data.get(self._reg.key)
        if raw_value is None:
            return None
        return self._value_map.get(int(raw_value), self._unknown)

    @property
    def extra_state_attributes(self) -> dict[str, int] | None:
        raw_value = self.coordinator.data.get(self._reg.key)
        if raw_value is None:
            return None
        return {"raw_status_code": int(raw_value)}


class HovalControlStrategySensor(
    HovalEntity, SensorEntity
):
    """A heating circuit's control strategy, as a translated diagnostic enum.

    Disabled by default. Raw values outside CONTROL_STRATEGY_MAP are
    reported as CONTROL_STRATEGY_UNKNOWN.
    """

    _attr_translation_key = "control_strategy"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = CONTROL_STRATEGY_OPTIONS
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        heating_circuit: HeatingCircuit,
    ) -> None:
        reg = heating_circuit.control_strategy_reg
        super().__init__(coordinator, entry, context=[reg.key])
        self._reg = reg
        self._attr_unique_id = f"{entry.entry_id}_{reg.key}"
        # "heating_circuit_1" -> "1", used in the translated entity name.
        self._attr_translation_placeholders = {
            "circuit": heating_circuit.key.removeprefix("heating_circuit_")
        }
        self._attr_entity_registry_enabled_default = reg.enabled_default

    @property
    def native_value(self) -> str | None:
        raw_value = self.coordinator.data.get(self._reg.key)
        if raw_value is None:
            return None
        return CONTROL_STRATEGY_MAP.get(int(raw_value), CONTROL_STRATEGY_UNKNOWN)


class HovalHeatingCircuitStatusSensor(
    HovalEntity, SensorEntity
):
    """A heating circuit's control status (e.g. normal heating, frost
    protection, Smart Grid preferred operation), as a translated diagnostic
    enum. Disabled by default. Raw values outside HEATING_CIRCUIT_STATUS_MAP
    are reported as HEATING_CIRCUIT_STATUS_UNKNOWN; the raw value is always
    exposed as an attribute."""

    _attr_translation_key = "heating_circuit_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = HEATING_CIRCUIT_STATUS_OPTIONS
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        heating_circuit: HeatingCircuit,
    ) -> None:
        reg = heating_circuit.status_reg
        super().__init__(coordinator, entry, context=[reg.key])
        self._reg = reg
        self._attr_unique_id = f"{entry.entry_id}_{reg.key}"
        self._attr_translation_placeholders = {
            "circuit": heating_circuit.key.removeprefix("heating_circuit_")
        }
        self._attr_entity_registry_enabled_default = reg.enabled_default

    @property
    def native_value(self) -> str | None:
        raw_value = self.coordinator.data.get(self._reg.key)
        if raw_value is None:
            return None
        return HEATING_CIRCUIT_STATUS_MAP.get(
            int(raw_value), HEATING_CIRCUIT_STATUS_UNKNOWN
        )

    @property
    def extra_state_attributes(self) -> dict[str, int] | None:
        raw_value = self.coordinator.data.get(self._reg.key)
        if raw_value is None:
            return None
        return {"raw_status_code": int(raw_value)}


class _HovalCircuitTemperatureSensor(
    HovalEntity, SensorEntity
):
    """A temperature the climate entity of a heating circuit shows as an
    attribute, as a sensor of its own: with long-term statistics and usable
    as the source of helpers. Disabled by default."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_entity_registry_enabled_default = False

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        heating_circuit: HeatingCircuit,
        reg: RegisterDef,
    ) -> None:
        super().__init__(coordinator, entry, context=[reg.key])
        self._reg = reg
        self._attr_unique_id = f"{entry.entry_id}_{reg.key}"
        self._attr_translation_placeholders = {
            "circuit": heating_circuit.key.removeprefix("heating_circuit_")
        }

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.get(self._reg.key)


class HovalRoomTemperatureSensor(_HovalCircuitTemperatureSensor):
    """The room temperature of a heating circuit, measured by the room
    sensor connected to the controller. Without a sensor the register reads
    0, and while a Home Assistant entity is sent to the controller it holds
    the integration's own value; neither is a measurement, so the sensor has
    no value then."""

    _attr_translation_key = "room_temperature"

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        heating_circuit: HeatingCircuit,
    ) -> None:
        super().__init__(
            coordinator, entry, heating_circuit, heating_circuit.room_actual_temp_reg
        )
        source_key = current_temp_source_key(heating_circuit)
        self._sending = (
            entry.options.get(
                source_key, entry.data.get(source_key, DEFAULT_CURRENT_TEMP_SOURCE)
            )
            == CURRENT_TEMP_SOURCE_ENTITY_WRITE
        )

    @property
    def native_value(self) -> float | None:
        if self._sending:
            return None
        value = super().native_value
        return value if value is not None and has_room_sensor(value) else None


class HovalRoomSetpointSensor(_HovalCircuitTemperatureSensor):
    """The room setpoint a heating circuit currently controls to, as the
    controller reports it."""

    _attr_translation_key = "room_setpoint"

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        heating_circuit: HeatingCircuit,
    ) -> None:
        super().__init__(
            coordinator, entry, heating_circuit, heating_circuit.read_setpoint_reg
        )


class HovalFlowSetpointRaiseSuggestionSensor(
    HovalEntity, SensorEntity
):
    """The flow setpoint raise of heating circuit 1 the integration would
    choose (see flow_setpoint_raise.py), worked out by
    FlowSetpointRaiseControl on every poll. Written to the controller only
    while the automatic adjustment is on."""

    _attr_translation_key = "flow_setpoint_raise_suggestion_hc1"
    _attr_native_unit_of_measurement = "K"
    _attr_state_class = "measurement"
    _attr_suggested_display_precision = 1
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        control: FlowSetpointRaiseControl,
    ) -> None:
        super().__init__(coordinator, entry, context=list(POLLED_KEYS))
        self._control = control
        self._attr_unique_id = f"{entry.entry_id}_flow_setpoint_raise_suggestion_hc1"

    @property
    def native_value(self) -> float | None:
        suggestion = self._control.suggestion
        return None if suggestion is None else suggestion.value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        suggestion = self._control.suggestion
        if suggestion is None:
            return None
        return {"mode": suggestion.mode, **suggestion.attributes}


class _HovalStatusCounter(HovalEntity, RestoreSensor):
    """A value the integration counts from the heat pump status on every
    poll, as no register holds it. Kept across restarts; only counts while
    Home Assistant runs."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(
        self, coordinator: HovalModbusCoordinator, entry: ConfigEntry, key: str
    ) -> None:
        super().__init__(coordinator, entry, context=[HEAT_PUMP_STATUS_REGISTER.key])
        self._options = entry.options
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_sensor_data()
        if last is not None and isinstance(last.native_value, (int, float, Decimal)):
            self._restore(float(last.native_value))

    def _restore(self, value: float) -> None:
        """Continues from the value stored before the restart."""
        raise NotImplementedError

    def _status(self) -> str | None:
        """The heat pump status of the last poll; None if it failed."""
        if not self.coordinator.last_update_success:
            return None
        return heat_pump_status(
            self._options, self.coordinator.data.get(HEAT_PUMP_STATUS_REGISTER.key)
        )


class HovalDefrostCyclesSensor(_HovalStatusCounter):
    """Counts the defrost cycles: each change of the heat pump status to
    defrost. A defrost already going on when Home Assistant starts isn't
    counted, so one isn't counted twice across a restart."""

    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: HovalModbusCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, DEFROST_CYCLES_KEY)
        self._count = 0
        # The last status read; kept while a poll fails, so a defrost going
        # on across a failed poll is counted once.
        self._last_status: str | None = None

    def _restore(self, value: float) -> None:
        self._count = int(value)

    @property
    def native_value(self) -> int:
        return self._count

    @callback
    def _handle_coordinator_update(self) -> None:
        status = self._status()
        if status is not None:
            if (
                status == HEAT_PUMP_STATUS_DEFROST
                and self._last_status is not None
                and self._last_status != HEAT_PUMP_STATUS_DEFROST
            ):
                self._count += 1
            self._last_status = status
        super()._handle_coordinator_update()


class HovalCompressorRuntimeSensor(_HovalStatusCounter):
    """The compressor's runtime in an operating mode (see
    COMPRESSOR_RUNTIME_STATUSES): the time from each poll that read the
    mode's status to the next poll. Counted in seconds, shown in whole
    minutes, so the state changes at most once per minute."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_unit_of_measurement = UnitOfTime.HOURS
    _attr_suggested_display_precision = 1

    # Time between two polls counted at most, in poll intervals, so that a
    # long gap (e.g. polls that failed) isn't counted as runtime.
    MAX_GAP_INTERVALS = 3

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        key: str,
        enabled: bool | None = None,
    ) -> None:
        super().__init__(coordinator, entry, key)
        self._statuses = COMPRESSOR_RUNTIME_STATUSES[key]
        self._seconds = 0.0
        # time.monotonic() of the last poll that read the mode's status.
        self._in_mode_since: float | None = None
        if enabled is not None:
            self._attr_entity_registry_enabled_default = enabled

    def _restore(self, value: float) -> None:
        self._seconds = value * 60

    @property
    def native_value(self) -> int:
        return int(self._seconds // 60)

    @callback
    def _handle_coordinator_update(self) -> None:
        now = time.monotonic()
        if self._in_mode_since is not None:
            max_gap = self.MAX_GAP_INTERVALS * (
                self.coordinator.update_interval.total_seconds()
                if self.coordinator.update_interval
                else 60
            )
            self._seconds += min(now - self._in_mode_since, max_gap)
        self._in_mode_since = now if self._status() in self._statuses else None
        super()._handle_coordinator_update()
