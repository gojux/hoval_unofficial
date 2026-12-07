"""Tests of what a restarting controller answers: counters that only ever
increase and measured temperatures reading 0, and error codes for registers
it has."""
from __future__ import annotations

from unittest.mock import patch

from conftest import mock_entry, set_register, setup_entry
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from modbus_connection import ModbusExceptionError
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache_with_extra_data,
)

from custom_components.hoval_unofficial.const import SENSOR_REGISTERS, RegisterDef

OUTDOOR_TEMP = next(reg for reg in SENSOR_REGISTERS if reg.key == "outdoor_temp")
HEAT_GENERATOR_TARGET = next(
    reg for reg in SENSOR_REGISTERS if reg.key == "heat_generator_target_temp"
)
ZERO_HOLD_SECONDS = "custom_components.hoval_unofficial.coordinator.ZERO_JUMP_HOLD_SECONDS"
RETRY_SECONDS = "custom_components.hoval_unofficial.coordinator.READ_BEFORE_RETRY_SECONDS"
ELECTRICAL_ENERGY = next(
    reg
    for reg in SENSOR_REGISTERS
    if reg.key == "total_electrical_energy_heat_generator"
)
HOLD_SECONDS = "custom_components.hoval_unofficial.coordinator.COUNTER_DECREASE_HOLD_SECONDS"


def entity_id(
    hass: HomeAssistant, entry: MockConfigEntry, reg: RegisterDef = ELECTRICAL_ENERGY
) -> str:
    found = er.async_get(hass).async_get_entity_id(
        "sensor", entry.domain, f"{entry.entry_id}_{reg.key}"
    )
    assert found is not None
    return found


def value(hass: HomeAssistant, entry: MockConfigEntry) -> float:
    state = hass.states.get(entity_id(hass, entry))
    assert state is not None
    return float(state.state)


async def read(
    hass: HomeAssistant, entry: MockConfigEntry, unit: MockModbusUnit, counter: float
) -> float:
    """The sensor's value after the controller's counter read `counter`."""
    set_register(unit, ELECTRICAL_ENERGY, counter)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    return value(hass, entry)


async def test_lower_reading_is_held_back(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A counter reading 0 for a short while keeps its value."""
    set_register(mock_modbus_unit, ELECTRICAL_ENERGY, 9.168)
    entry = await setup_entry(hass)
    assert value(hass, entry) == 9.168

    assert await read(hass, entry, mock_modbus_unit, 0) == 9.168
    assert await read(hass, entry, mock_modbus_unit, 9.168) == 9.168
    assert await read(hass, entry, mock_modbus_unit, 9.169) == 9.169


async def test_lasting_lower_reading_is_taken_over(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A counter that stays lower, e.g. of a replaced controller, is taken
    over after the hold time."""
    set_register(mock_modbus_unit, ELECTRICAL_ENERGY, 9.168)
    entry = await setup_entry(hass)

    assert await read(hass, entry, mock_modbus_unit, 0.002) == 9.168
    with patch(HOLD_SECONDS, 0):
        assert await read(hass, entry, mock_modbus_unit, 0.003) == 0.003
    assert await read(hass, entry, mock_modbus_unit, 0.004) == 0.004
    assert await read(hass, entry, mock_modbus_unit, 0) == 0.004


async def test_lower_reading_after_restart_is_held_back(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A counter reading 0 when Home Assistant starts keeps the value from
    before the restart."""
    entry = mock_entry(hass)
    # The entity ID a first setup would give the sensor.
    registry = er.async_get(hass)
    sensor = registry.async_get_or_create(
        "sensor",
        entry.domain,
        f"{entry.entry_id}_{ELECTRICAL_ENERGY.key}",
        config_entry=entry,
    )
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(sensor.entity_id, "9.168"),
                {"native_value": 9.168, "native_unit_of_measurement": "MWh"},
            )
        ],
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entity_id(hass, entry) == sensor.entity_id
    assert value(hass, entry) == 9.168

    assert await read(hass, entry, mock_modbus_unit, 0) == 9.168
    assert await read(hass, entry, mock_modbus_unit, 9.17) == 9.17


async def read_state(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    unit: MockModbusUnit,
    reg: RegisterDef,
    reading: float,
) -> str:
    """The state of the register's sensor after it read `reading`."""
    set_register(unit, reg, reading)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(entity_id(hass, entry, reg))
    assert state is not None
    return state.state


async def test_temperature_jumping_to_zero_has_no_value(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A measured temperature reading 0 out of nowhere has no value until it
    reads something else or has read 0 for the hold time."""
    set_register(mock_modbus_unit, OUTDOOR_TEMP, 7.7)
    entry = await setup_entry(hass)

    async def read_temp(reading: float) -> str:
        return await read_state(hass, entry, mock_modbus_unit, OUTDOOR_TEMP, reading)

    assert await read_temp(0) == "unknown"
    assert await read_temp(7.6) == "7.6"
    assert await read_temp(0) == "unknown"
    with patch(ZERO_HOLD_SECONDS, 0):
        assert await read_temp(0) == "0.0"
    assert await read_temp(0) == "0.0"


async def test_temperature_reaching_zero_is_passed_on(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A temperature near 0 may read 0, and so may a setpoint from anywhere."""
    set_register(mock_modbus_unit, OUTDOOR_TEMP, 1.2)
    set_register(mock_modbus_unit, HEAT_GENERATOR_TARGET, 39.5)
    entry = await setup_entry(hass)

    assert await read_state(hass, entry, mock_modbus_unit, OUTDOOR_TEMP, 0) == "0.0"
    assert await read_state(hass, entry, mock_modbus_unit, OUTDOOR_TEMP, -0.4) == "-0.4"
    assert (
        await read_state(hass, entry, mock_modbus_unit, HEAT_GENERATOR_TARGET, 0)
        == "0.0"
    )


async def test_register_read_before_is_tried_again_early(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A register answered with an error code after it was read is tried
    again after the short time."""
    set_register(mock_modbus_unit, OUTDOOR_TEMP, 7.7)
    entry = await setup_entry(hass)

    async def read_temp() -> str:
        return await read_state(hass, entry, mock_modbus_unit, OUTDOOR_TEMP, 7.7)

    mock_modbus_unit.fail_read(OUTDOOR_TEMP.address, ModbusExceptionError(2))
    assert await read_temp() == "unknown"
    mock_modbus_unit.fail_read(OUTDOOR_TEMP.address, None)
    assert await read_temp() == "unknown"
    with patch(RETRY_SECONDS, 0):
        assert await read_temp() == "7.7"


async def test_register_never_read_is_tried_again_late(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A register the controller never answered for waits the long time."""
    set_register(mock_modbus_unit, OUTDOOR_TEMP, 7.7)
    mock_modbus_unit.fail_read(OUTDOOR_TEMP.address, ModbusExceptionError(2))
    entry = await setup_entry(hass)

    mock_modbus_unit.fail_read(OUTDOOR_TEMP.address, None)
    with patch(RETRY_SECONDS, 0):
        assert (
            await read_state(hass, entry, mock_modbus_unit, OUTDOOR_TEMP, 7.7)
            == "unknown"
        )
