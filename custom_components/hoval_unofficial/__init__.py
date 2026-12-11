"""Hoval Heat Pump Integration (unofficial)."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_TIMEOUT,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import (
    CIRCUIT_FLOW_TEMP_REGISTERS,
    COOLING_SENSOR_KEYS,
    CONF_DHW_BOTTOM_SENSOR,
    CONF_DHW_PRESENT,
    CONF_DISABLED_METER_SENSORS,
    CONF_HEAT_PUMP_CONTROLLER,
    CONF_SOLAR_MODULES,
    CONF_SOLAR_SENSORS,
    SOLAR_MODULES,
    SolarSensor,
    found_solar_modules,
    solar_module_key,
    solar_sensor_plausible,
    CONF_VENTILATION_MODULES,
    CONF_VENTILATION_SENSORS,
    VENTILATION_MODULES,
    found_ventilation_modules,
    ventilation_module_key,
    ventilation_sensor_plausible,
    DHW_BOTTOM_TEMP_REGISTER,
    DHW_CURRENT_TEMP_REGISTER,
    HEATING_CIRCUIT_1,
    dhw_present,
    circuit_present_key,
    present_circuits,
    BUFFER_MODULE_TEMP_REGISTERS,
    BUFFER_SENSOR_REGISTER,
    CONF_BUFFER_MODULE,
    CONF_BUFFER_SENSOR,
    CONF_DEVICE_ID,
    CONTROL_STRATEGIES_COOLING,
    CONTROL_STRATEGY_CONSTANT,
    CURRENT_TEMP_SOURCE_ENTITY_WRITE,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TIMEOUT,
    CONF_MESSAGE_SPACING,
    DEFAULT_MESSAGE_SPACING,
    DOMAIN,
    HEATING_CIRCUITS,
    METER_SENSOR_KEYS,
    SENSOR_REGISTERS,
    HeatingCircuit,
    RegisterDef,
    buffer_module_key,
    buffer_sensor_found_key,
    temp_sensor_plausible,
    found_buffer_modules,
    constant_control_enabled,
    cooling_enabled,
    constant_control_key,
    control_strategy_key,
    cooling_flow_min_key,
    cooling_supported_key,
    current_temp_entity_key,
    current_temp_source_key,
    flow_max_key,
    flow_setpoint_raise_learning,
    flow_setpoint_raise_offered,
    meters_present,
    suggest_heat_pump_controller,
)
from .constant_control import ConstantFlowControl
from .coordinator import HovalConfigEntry, HovalModbusCoordinator
from .entity import module_device_identifier
from .raise_control import (
    CoolingRaiseGuard,
    FlowSetpointRaiseControl,
    async_sync_flow_setpoint_raise,
    heating_raise_store,
    suggestion_store,
)
from .room_temp import RoomTempWriter, async_cleanup_removed_entry
from .websocket import async_register_websocket

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# The system diagram card and the dashboard strategy, served by the
# integration and loaded on every dashboard, so they need no resource of
# their own.
FRONTEND_URL = f"/{DOMAIN}"
FRONTEND_PATH = Path(__file__).parent / "frontend"
FRONTEND_SCRIPTS = ("hoval-schema-card.js", "hoval-dashboard-strategy.js")

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.FAN,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.WATER_HEATER,
    Platform.CLIMATE,
    Platform.SWITCH,
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serves the system diagram card, the dashboard strategy and their
    WebSocket command."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_URL, str(FRONTEND_PATH), cache_headers=False)]
    )
    # The version makes browsers load the scripts again after an update.
    integration = await async_get_integration(hass, DOMAIN)
    for script in FRONTEND_SCRIPTS:
        add_extra_js_url(hass, f"{FRONTEND_URL}/{script}?v={integration.version}")
    async_register_websocket(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HovalConfigEntry) -> bool:
    """Sets up the integration from a config entry."""
    started = dt_util.utcnow()
    name = entry.data.get(CONF_NAME, entry.title)
    host = entry.data[CONF_HOST]
    port = entry.data[CONF_PORT]
    device_id = entry.data[CONF_DEVICE_ID]
    scan_interval = entry.options.get(
        CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )

    coordinator = HovalModbusCoordinator(
        hass,
        entry,
        name,
        host,
        port,
        device_id,
        scan_interval,
        entry.options.get(CONF_TIMEOUT, DEFAULT_TIMEOUT),
        entry.options.get(CONF_MESSAGE_SPACING, DEFAULT_MESSAGE_SPACING),
    )
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    # Before the update listener is added, so storing these doesn't reload.
    circuit_options = await _async_detect_present(hass, coordinator, entry)
    present = present_circuits({**entry.options, **circuit_options})
    circuit_options.update(
        await async_read_circuit_options(
            coordinator,
            [
                hc
                for hc in present
                if cooling_supported_key(hc) not in entry.options
                or control_strategy_key(hc) not in entry.options
            ],
        )
    )
    if CONF_BUFFER_SENSOR not in entry.options or any(
        buffer_sensor_found_key(reg) not in entry.options
        for regs in BUFFER_MODULE_TEMP_REGISTERS.values()
        for reg in regs
    ):
        try:
            circuit_options.update(
                await async_read_buffers(coordinator, entry.options)
            )
        except UpdateFailed:
            pass
    if CONF_SOLAR_MODULES not in entry.options:
        try:
            circuit_options.update(
                await async_read_solar_modules(coordinator, entry.options)
            )
        except UpdateFailed:
            pass
    if CONF_VENTILATION_MODULES not in entry.options:
        try:
            circuit_options.update(
                await async_read_ventilation_modules(coordinator, entry.options)
            )
        except UpdateFailed:
            pass
    if CONF_HEAT_PUMP_CONTROLLER not in entry.options:
        try:
            controller = await async_suggest_heat_pump_controller(
                coordinator.async_read_value
            )
        except UpdateFailed:
            pass
        else:
            circuit_options[CONF_HEAT_PUMP_CONTROLLER] = controller
            update_meter_sensors(hass, entry, circuit_options)
    if CONF_DHW_BOTTOM_SENSOR not in entry.options and dhw_present(
        {**entry.options, **circuit_options}
    ):
        try:
            circuit_options.update(
                await async_read_dhw_bottom_sensor(coordinator, entry.options)
            )
        except UpdateFailed:
            pass
    options = {**entry.options, **circuit_options}
    # Remembers or writes back raises, e.g. when a strategy read above no
    # longer allows one; tried again on the next start if this fails.
    try:
        await async_sync_flow_setpoint_raise(coordinator, options)
    except UpdateFailed as err:
        _LOGGER.warning("Could not update the flow setpoint raise: %s", err)
    if options != entry.options:
        hass.config_entries.async_update_entry(entry, options=options)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    if flow_setpoint_raise_learning(entry.options):
        control = FlowSetpointRaiseControl(hass, coordinator, entry)
        await control.async_start()
        coordinator.flow_setpoint_raise = control
    if any(flow_setpoint_raise_offered(entry.options, hc) for hc in HEATING_CIRCUITS):
        guard = CoolingRaiseGuard(hass, coordinator, entry, coordinator.flow_setpoint_raise)
        await guard.async_start()
        coordinator.raise_guard = guard

    for hc in present_circuits(entry.options):
        if constant_control_enabled(entry.options, hc):
            constant = ConstantFlowControl(hass, coordinator, entry, hc)
            constant.async_start()
            coordinator.constant_controls[hc.key] = constant

    if cooling_enabled(entry.options) and meters_present(entry.options):
        _enable_sensors(hass, entry, COOLING_SENSOR_KEYS)
    # A buffer sensor offered without a value before, once it shows one.
    _enable_sensors(
        hass,
        entry,
        [
            reg.key
            for unit_id in found_buffer_modules(entry.options)
            for reg in BUFFER_MODULE_TEMP_REGISTERS[unit_id]
            if entry.options.get(buffer_sensor_found_key(reg))
        ],
    )
    # The same for the solar modules' sensors.
    _enable_sensors(
        hass,
        entry,
        [
            sensor.reg.key
            for module in found_solar_modules(entry.options)
            for sensor in module.sensors
            if sensor.enabled and sensor.reg.key in entry.options.get(CONF_SOLAR_SENSORS, ())
        ],
    )
    # And for the ventilation modules' CO2 and VOC sensors.
    _enable_sensors(
        hass,
        entry,
        [
            sensor.reg.key
            for module in found_ventilation_modules(entry.options)
            for sensor in module.sensors
            if sensor.enabled
            and sensor.reg.key in entry.options.get(CONF_VENTILATION_SENSORS, ())
        ],
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _give_new_module_devices_area(hass, entry, started)
    _remove_stale_entities(hass, coordinator, entry)
    _remove_stale_devices(hass, entry)
    # The first refresh only read the registers of the entities enabled by
    # default; now the entities and functions have told what they need.
    await coordinator.async_refresh()

    for hc in present_circuits(entry.options):
        entity_id = entry.options.get(current_temp_entity_key(hc))
        if (
            entry.options.get(current_temp_source_key(hc))
            == CURRENT_TEMP_SOURCE_ENTITY_WRITE
            and entity_id
        ):
            writer = RoomTempWriter(hass, coordinator, entry, hc, entity_id)
            coordinator.room_temp_writers[hc.key] = writer
            writer.async_start()

    return True


async def async_read_circuit_options(
    coordinator: HovalModbusCoordinator, circuits: list[HeatingCircuit]
) -> dict[str, Any]:
    """Reads what the circuits' control strategies allow, as options to
    store: cooling, constant control, and the flow temperature limits.

    A circuit whose values can't be read is left out, so it is read again on
    the next start.
    """
    options: dict[str, Any] = {}
    for hc in circuits:
        try:
            strategy = int(await coordinator.async_read_value(hc.control_strategy_reg))
            minimum = await coordinator.async_read_value(hc.cooling_flow_min_reg)
            maximum = await coordinator.async_read_value(hc.flow_max_reg)
        except UpdateFailed:
            continue
        options[cooling_supported_key(hc)] = strategy in CONTROL_STRATEGIES_COOLING
        options[cooling_flow_min_key(hc)] = round(minimum, 1)
        options[control_strategy_key(hc)] = strategy
        options[constant_control_key(hc)] = strategy == CONTROL_STRATEGY_CONSTANT
        options[flow_max_key(hc)] = round(maximum, 1)
    return options


_SENSORS_BY_KEY = {reg.key: reg for reg in SENSOR_REGISTERS}


async def async_suggest_heat_pump_controller(
    read: Callable[[RegisterDef], Awaitable[float]],
) -> str:
    """The heat pump's controller suggested by its operating hours and
    energy meters (see suggest_heat_pump_controller). Raises what `read`
    raises."""
    return suggest_heat_pump_controller(
        *[
            await read(_SENSORS_BY_KEY[key])
            for key in (
                "operating_hours_heat_generator",
                "heat_quantity_heat_generator",
                "total_electrical_energy_heat_generator",
            )
        ]
    )


def update_meter_sensors(
    hass: HomeAssistant, entry: ConfigEntry, options: dict[str, Any]
) -> None:
    """After the heat pump's controller was set in `options`, the options
    about to be stored: without energy meters, disables their sensors, which
    only read 0, and remembers which ones in `options`; with meters, enables
    those the integration disabled again (the remembered ones and the ones
    enabled by default)."""
    registry = er.async_get(hass)
    if meters_present(options):
        remembered = options.pop(CONF_DISABLED_METER_SENSORS, [])
        _enable_sensors(
            hass,
            entry,
            [
                key
                for key in METER_SENSOR_KEYS
                if key in remembered or _SENSORS_BY_KEY[key].enabled_default
            ],
        )
        return
    disabled: list[str] = list(options.get(CONF_DISABLED_METER_SENSORS, []))
    for key in METER_SENSOR_KEYS:
        entity_id = registry.async_get_entity_id(
            Platform.SENSOR, DOMAIN, f"{entry.entry_id}_{key}"
        )
        if entity_id is None:
            continue
        reg_entry = registry.async_get(entity_id)
        if reg_entry and not reg_entry.disabled:
            registry.async_update_entity(
                entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION
            )
            if key not in disabled:
                disabled.append(key)
    options[CONF_DISABLED_METER_SENSORS] = disabled


def _enable_sensors(
    hass: HomeAssistant, entry: ConfigEntry, keys: Iterable[str]
) -> None:
    """Enables sensors the integration created disabled, e.g. the cooling
    sensors once cooling is turned on, unless the user disabled them;
    created before, they keep being disabled otherwise."""
    registry = er.async_get(hass)
    for key in keys:
        entity_id = registry.async_get_entity_id(
            Platform.SENSOR, DOMAIN, f"{entry.entry_id}_{key}"
        )
        if entity_id is None:
            continue
        reg_entry = registry.async_get(entity_id)
        if reg_entry and reg_entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION:
            registry.async_update_entity(entity_id, disabled_by=None)


def _remove_stale_entities(
    hass: HomeAssistant, coordinator: HovalModbusCoordinator, entry: ConfigEntry
) -> None:
    """Removes the entry's disabled entities the integration no longer
    creates, e.g. of a heating circuit that isn't there. Home Assistant
    can't tell whether a disabled entity is still provided, so it doesn't
    offer to delete them. Enabled ones are kept, with their settings, in case
    they come back."""
    registry = er.async_get(hass)
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            reg_entry.disabled
            and reg_entry.unique_id not in coordinator.provided_unique_ids
        ):
            registry.async_remove(reg_entry.entity_id)


def _give_new_module_devices_area(
    hass: HomeAssistant, entry: ConfigEntry, since: datetime
) -> None:
    """Puts the devices of modules first found on this start into the
    controller's device's area, where the modules usually are too; one the
    user moved or took out of an area later stays as it is."""
    registry = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(registry, entry.entry_id)
    installation = next(
        (device for device in devices if (DOMAIN, entry.entry_id) in device.identifiers),
        None,
    )
    if installation is None or installation.area_id is None:
        return
    for device in devices:
        if device.id != installation.id and device.area_id is None and device.created_at >= since:
            registry.async_update_device(device.id, area_id=installation.area_id)


def _found_module_devices(entry: ConfigEntry) -> set[tuple[str, str]]:
    """The device identifiers of the modules found (see module_device_info)."""
    modules = [buffer_module_key(unit_id) for unit_id in found_buffer_modules(entry.options)]
    modules.extend(
        solar_module_key(module.unit_id) for module in found_solar_modules(entry.options)
    )
    modules.extend(
        ventilation_module_key(module.unit_id)
        for module in found_ventilation_modules(entry.options)
    )
    return {(DOMAIN, module_device_identifier(entry, module)) for module in modules}


def _is_stale_device(entry: ConfigEntry, device: dr.DeviceEntry) -> bool:
    """Whether a device is that of a module no longer found; the
    controller's device never is."""
    return (DOMAIN, entry.entry_id) not in device.identifiers and not (
        device.identifiers & _found_module_devices(entry)
    )


def _remove_stale_devices(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Removes the devices of modules no longer found once they have no
    entities left (see _remove_stale_entities). One that still has enabled
    entities can be deleted by the user (async_remove_config_entry_device)."""
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if _is_stale_device(entry, device) and not er.async_entries_for_device(
            entity_registry, device.id, include_disabled_entities=True
        ):
            device_registry.async_remove_device(device.id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Lets the user delete the device of a module no longer found, with its
    entities."""
    return _is_stale_device(entry, device)


async def _async_detect_present(
    hass: HomeAssistant, coordinator: HovalModbusCoordinator, entry: ConfigEntry
) -> dict[str, bool]:
    """Whether heating circuits 2/3 and domestic hot water are there, for
    those not stored yet: a circuit with an entity enabled before, or whose
    flow temperature isn't 0; domestic hot water always for an entry set up
    before (one that already has options), otherwise if its temperature
    isn't 0. One whose register can't be read is left out, so it is detected
    again on the next start."""
    registry = er.async_get(hass)
    enabled = [
        reg_entry.unique_id
        for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id)
        if not reg_entry.disabled
    ]

    async def nonzero(reg: RegisterDef) -> bool | None:
        try:
            return bool(await coordinator.async_read_value_if_present(reg))
        except UpdateFailed:
            return None

    options: dict[str, bool] = {}
    for number, hc in enumerate(HEATING_CIRCUITS, start=1):
        if hc is HEATING_CIRCUIT_1 or circuit_present_key(hc) in entry.options:
            continue
        if any(
            unique_id.endswith((f"_hc{number}", f"_{hc.key}")) for unique_id in enabled
        ):
            options[circuit_present_key(hc)] = True
        elif (present := await nonzero(CIRCUIT_FLOW_TEMP_REGISTERS[hc.key])) is not None:
            options[circuit_present_key(hc)] = present
    if CONF_DHW_PRESENT not in entry.options:
        # The controller is chosen when the entry is created.
        if set(entry.options) - {CONF_HEAT_PUMP_CONTROLLER}:
            options[CONF_DHW_PRESENT] = True
        elif (present := await nonzero(DHW_CURRENT_TEMP_REGISTER)) is not None:
            options[CONF_DHW_PRESENT] = present
    return options


async def async_read_buffers(
    coordinator: HovalModbusCoordinator, stored: Mapping[str, Any]
) -> dict[str, bool]:
    """Which buffer modules (PS) the heat pump has, and whether it has a
    buffer sensor (WPF), as options to store. A register the controller
    doesn't answer for counts as missing; what `stored`, the options stored
    so far, tells about a register decides how it is asked (see
    async_read_value_if_present). Raises UpdateFailed."""
    options: dict[str, bool] = {}
    for unit_id, regs in BUFFER_MODULE_TEMP_REGISTERS.items():
        found = [
            temp_sensor_plausible(
                await coordinator.async_read_value_if_present(
                    reg,
                    unanswered_absent=True,
                    found_before=stored.get(buffer_sensor_found_key(reg)),
                )
            )
            for reg in regs
        ]
        options.update(
            (buffer_sensor_found_key(reg), sensor_found)
            for reg, sensor_found in zip(regs, found)
        )
        options[buffer_module_key(unit_id)] = any(found)
    options[CONF_BUFFER_MODULE] = any(
        options[buffer_module_key(unit_id)] for unit_id in BUFFER_MODULE_TEMP_REGISTERS
    )
    options[CONF_BUFFER_SENSOR] = bool(
        await coordinator.async_read_value_if_present(
            BUFFER_SENSOR_REGISTER,
            unanswered_absent=True,
            found_before=stored.get(CONF_BUFFER_SENSOR),
        )
    )
    return options


async def async_read_solar_modules(
    coordinator: HovalModbusCoordinator, stored: Mapping[str, Any]
) -> dict[str, Any]:
    """Which solar modules (SOL) the installation has, by a plausible value
    of the first collector's sensor or the first storage tank's bottom one,
    and which of their optional temperature sensors are fitted, as options
    to store. A module's other sensors are only looked for once it is
    found. Registers are asked as in async_read_ventilation_modules. Raises
    UpdateFailed."""
    modules_before = set(stored.get(CONF_SOLAR_MODULES, ()))
    sensors_before = set(stored.get(CONF_SOLAR_SENSORS, ()))

    async def value(sensor: SolarSensor) -> float | None:
        return await coordinator.async_read_value_if_present(
            sensor.reg,
            unanswered_absent=True,
            found_before=sensor.reg.key in sensors_before,
        )

    modules: list[int] = []
    sensors: list[str] = []
    for module in SOLAR_MODULES.values():
        found: list[str] = []
        for probe in module.probes:
            probe_value = await value(probe)
            if solar_sensor_plausible(probe, probe_value):
                found.append(probe.reg.key)
            elif probe_value is None and module.unit_id not in modules_before:
                # The controller doesn't have the module's registers.
                break
        if not found:
            continue
        modules.append(module.unit_id)
        sensors += found
        for sensor in module.sensors:
            if (
                sensor.plausible_range is not None
                and sensor not in module.probes
                and solar_sensor_plausible(sensor, await value(sensor))
            ):
                sensors.append(sensor.reg.key)
    return {CONF_SOLAR_MODULES: modules, CONF_SOLAR_SENSORS: sensors}


async def async_read_ventilation_modules(
    coordinator: HovalModbusCoordinator, stored: Mapping[str, Any]
) -> dict[str, Any]:
    """Which ventilation modules (HV) the installation has, by a plausible
    extract air temperature, and which of their CO2 and VOC sensors are
    fitted, as options to store. Registers are asked as in
    async_read_buffers, except that one not found before is asked with a
    single attempt from the start, so looking at all 16 modules stays quick
    on a controller that doesn't answer for missing ones. Raises
    UpdateFailed."""
    modules_before = set(stored.get(CONF_VENTILATION_MODULES, ()))
    sensors_before = set(stored.get(CONF_VENTILATION_SENSORS, ()))
    modules: list[int] = []
    sensors: list[str] = []
    for module in VENTILATION_MODULES.values():
        if not temp_sensor_plausible(
            await coordinator.async_read_value_if_present(
                module.probe_reg,
                unanswered_absent=True,
                found_before=module.unit_id in modules_before,
            )
        ):
            continue
        modules.append(module.unit_id)
        for sensor in module.sensors:
            if sensor.plausible_range is not None and ventilation_sensor_plausible(
                sensor,
                await coordinator.async_read_value_if_present(
                    sensor.reg,
                    unanswered_absent=True,
                    found_before=sensor.reg.key in sensors_before,
                ),
            ):
                sensors.append(sensor.reg.key)
    return {CONF_VENTILATION_MODULES: modules, CONF_VENTILATION_SENSORS: sensors}


async def async_read_dhw_bottom_sensor(
    coordinator: HovalModbusCoordinator, stored: Mapping[str, Any]
) -> dict[str, bool]:
    """Whether the hot water tank has a sensor at the bottom (SF2), as an
    option to store. A register the controller doesn't answer for counts as
    missing; `stored` as in async_read_buffers. Raises UpdateFailed."""
    return {
        CONF_DHW_BOTTOM_SENSOR: temp_sensor_plausible(
            await coordinator.async_read_value_if_present(
                DHW_BOTTOM_TEMP_REGISTER,
                unanswered_absent=True,
                found_before=stored.get(CONF_DHW_BOTTOM_SENSOR),
            )
        )
    }


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options change (e.g. polling interval, or a
    heating circuit's current-temperature source)."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: HovalConfigEntry) -> bool:
    """Unloads the integration."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator = entry.runtime_data
        for writer in coordinator.room_temp_writers.values():
            writer.async_stop()
        for constant in coordinator.constant_controls.values():
            constant.async_stop()
        if coordinator.raise_guard is not None:
            coordinator.raise_guard.async_stop()
        if coordinator.flow_setpoint_raise is not None:
            await coordinator.flow_setpoint_raise.async_stop()
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Resets what the integration changed on the controller and removes
    what it stored."""
    await async_cleanup_removed_entry(hass, entry)
    await suggestion_store(hass, entry.entry_id).async_remove()
    await heating_raise_store(hass, entry.entry_id).async_remove()
