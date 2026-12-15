"""Tests of the solar modules (SOL)."""
from __future__ import annotations

from conftest import set_register, setup_entry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from modbus_connection import ModbusExceptionError
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hoval_unofficial.const import (
    CONF_SOLAR_MODULES,
    CONF_SOLAR_SENSORS,
    DOMAIN,
    SOLAR_MODULES,
    RegisterDef,
    SolarModule,
)

# The last possible solar module, and the first one.
MODULE = SOLAR_MODULES[80]
FIRST_MODULE = SOLAR_MODULES[65]


def sensor_reg(module: SolarModule, key: str, number: int = 1) -> RegisterDef:
    return next(
        s.reg for s in module.sensors if s.translation_key == key and s.number == number
    )


def entity_id(hass: HomeAssistant, entry: MockConfigEntry, reg: RegisterDef) -> str | None:
    return er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_{reg.key}"
    )


def device_of(hass: HomeAssistant, entry: MockConfigEntry, reg: RegisterDef) -> dr.DeviceEntry:
    entity = er.async_get(hass).async_get(entity_id(hass, entry, reg))
    return dr.async_get(hass).async_get(entity.device_id)


def with_module(unit: MockModbusUnit, module: SolarModule) -> None:
    """A solar module with its first collector at 85.3 °C and its first
    storage tank at 41.2 °C at the bottom."""
    set_register(unit, sensor_reg(module, "solar_collector_temp"), 85.3)
    set_register(unit, sensor_reg(module, "solar_storage_bottom"), 41.2)


def test_module_addresses() -> None:
    """Each module's registers follow the previous one's: 86 further on for
    its values, 23 for its settings."""
    assert sensor_reg(FIRST_MODULE, "solar_collector_temp").address == 1
    assert sensor_reg(FIRST_MODULE, "solar_collector_power").address == 10
    assert sensor_reg(FIRST_MODULE, "solar_storage_setpoint", 4).address == 29082
    assert sensor_reg(SOLAR_MODULES[66], "solar_collector_power").address == 96
    assert sensor_reg(MODULE, "solar_collector_temp").address == 1291
    assert sensor_reg(MODULE, "solar_collector_power").address == 1300
    assert sensor_reg(MODULE, "solar_storage_bottom").address == 1361
    assert sensor_reg(MODULE, "solar_pump_speed", 2).address == 1376
    assert sensor_reg(MODULE, "solar_flow_rate").address == 1369
    assert sensor_reg(MODULE, "solar_storage_setpoint").address == 29424
    assert sensor_reg(MODULE, "solar_yield_partial", 2).address == 29434
    assert MODULE.status_reg(1).address == 1359
    keys = [reg.key for module in SOLAR_MODULES.values() for reg in module.registers]
    assert len(keys) == len(set(keys))


async def test_no_solar_module(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Without a plausible temperature no module is found."""
    entry = await setup_entry(hass)
    assert entry.options[CONF_SOLAR_MODULES] == []
    assert entry.options[CONF_SOLAR_SENSORS] == []
    assert entity_id(hass, entry, sensor_reg(MODULE, "solar_collector_temp")) is None


async def test_solar_module_found_at_its_unit_id(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A module is found at its UnitId, with its fitted temperature
    sensors; its entities belong to a device of its own."""
    with_module(mock_modbus_unit, MODULE)
    set_register(mock_modbus_unit, sensor_reg(MODULE, "solar_collector_power"), 2.7)
    set_register(mock_modbus_unit, MODULE.status_reg(1), 1)
    entry = await setup_entry(hass)
    assert entry.options[CONF_SOLAR_MODULES] == [80]
    assert entry.options[CONF_SOLAR_SENSORS] == [
        sensor_reg(MODULE, "solar_collector_temp").key,
        sensor_reg(MODULE, "solar_storage_bottom").key,
    ]

    def state(reg: RegisterDef) -> str:
        return hass.states.get(entity_id(hass, entry, reg)).state

    assert state(sensor_reg(MODULE, "solar_collector_temp")) == "85.3"
    assert state(sensor_reg(MODULE, "solar_storage_bottom")) == "41.2"
    assert state(sensor_reg(MODULE, "solar_collector_power")) == "2.7"
    assert state(MODULE.status_reg(1)) == "charging"

    registry = er.async_get(hass)
    for key in ("solar_storage_top", "solar_flow_rate"):
        disabled = entity_id(hass, entry, sensor_reg(MODULE, key))
        assert registry.async_get(disabled).disabled
    assert entity_id(hass, entry, sensor_reg(MODULE, "solar_collector_temp", 2)) is None
    assert entity_id(hass, entry, sensor_reg(FIRST_MODULE, "solar_collector_temp")) is None

    device = device_of(hass, entry, sensor_reg(MODULE, "solar_collector_temp"))
    assert device.name == "Heat Pump Solar module"
    assert (device.model, device.model_id) == ("Solar module", "SOL 16")
    assert (DOMAIN, f"{entry.entry_id}_solar_module_80") in device.identifiers
    assert device.via_device_id is not None
    assert device_of(hass, entry, MODULE.status_reg(1)).id == device.id
    name = hass.states.get(
        entity_id(hass, entry, sensor_reg(MODULE, "solar_collector_temp"))
    ).attributes["friendly_name"]
    assert name == "Heat Pump Solar module Collector temperature"


async def test_module_found_by_storage_sensor_only(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A module whose first collector shows no value is found by its first
    storage tank; the collector's sensor is offered disabled."""
    set_register(mock_modbus_unit, sensor_reg(MODULE, "solar_storage_bottom"), 41.2)
    entry = await setup_entry(hass)
    assert entry.options[CONF_SOLAR_MODULES] == [80]
    collector = entity_id(hass, entry, sensor_reg(MODULE, "solar_collector_temp"))
    assert er.async_get(hass).async_get(collector).disabled


async def test_missing_modules_answered_with_error(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A controller answers the registers of a module it doesn't have with
    an error code; such a module's second sensor isn't asked."""
    for module in SOLAR_MODULES.values():
        if module is not MODULE:
            mock_modbus_unit.fail_read(
                sensor_reg(module, "solar_collector_temp").address, ModbusExceptionError(2)
            )
    set_register(mock_modbus_unit, sensor_reg(FIRST_MODULE, "solar_storage_bottom"), 41.2)
    with_module(mock_modbus_unit, MODULE)
    entry = await setup_entry(hass)
    assert entry.options[CONF_SOLAR_MODULES] == [80]


async def test_several_modules_and_collectors_numbered(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """With several modules their devices are numbered; a module's
    collectors are numbered if it has two."""
    with_module(mock_modbus_unit, FIRST_MODULE)
    with_module(mock_modbus_unit, MODULE)
    set_register(mock_modbus_unit, sensor_reg(MODULE, "solar_collector_temp", 2), 60.1)
    entry = await setup_entry(hass)
    assert entry.options[CONF_SOLAR_MODULES] == [65, 80]

    first = sensor_reg(FIRST_MODULE, "solar_collector_temp")
    last = sensor_reg(MODULE, "solar_collector_temp")
    assert device_of(hass, entry, first).name == "Heat Pump Solar module 1"
    assert device_of(hass, entry, last).name == "Heat Pump Solar module 2"

    def name(reg: RegisterDef) -> str:
        return hass.states.get(entity_id(hass, entry, reg)).attributes["friendly_name"]

    assert name(first) == "Heat Pump Solar module 1 Collector temperature"
    assert name(last) == "Heat Pump Solar module 2 Collector 1 temperature"
    assert (
        name(sensor_reg(MODULE, "solar_collector_temp", 2))
        == "Heat Pump Solar module 2 Collector 2 temperature"
    )
