"""Tests of the options flow."""
from __future__ import annotations

from typing import Any

import pytest
from conftest import (
    defaults,
    mock_entry,
    open_form,
    open_options,
    setup_entry,
    submit,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from modbus_connection import ModbusConnectionError
from modbus_connection.mock import MockModbusUnit, WriteEvent
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hoval_unofficial.const import (
    BUFFER_MODULE_TEMP_REGISTERS,
    CONF_BUFFER_MODULE,
    CONF_DHW_BOTTOM_SENSOR,
    CONF_DHW_PRESENT,
    CONF_DISABLED_METER_SENSORS,
    CONF_EXPERIMENTAL_CONSTANT_CONTROL,
    CONF_EXPERIMENTAL_COOLING,
    CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE,
    CONF_EXPERIMENTAL_ROOM_INFLUENCE,
    CONF_HEAT_PUMP_CONTROLLER,
    CURRENT_TEMP_SOURCE_ENTITY_WRITE,
    DHW_BOTTOM_TEMP_REGISTER,
    DOMAIN,
    HEAT_PUMP_CONTROLLER_ECR461,
    HEAT_PUMP_CONTROLLER_WFA,
    FLOW_SETPOINT_RAISE_REGISTERS,
    HEATING_CIRCUIT_1,
    HEATING_CIRCUIT_2,
    HEATING_CIRCUIT_3,
    circuit_present_key,
    control_strategy_key,
    current_temp_entity_key,
    current_temp_source_key,
    flow_setpoint_raise_previous_key,
    previous_strategy_key,
)

HC2_PRESENT = circuit_present_key(HEATING_CIRCUIT_2)
HC3_PRESENT = circuit_present_key(HEATING_CIRCUIT_3)
GENERAL_INPUT = {
    CONF_HEAT_PUMP_CONTROLLER: HEAT_PUMP_CONTROLLER_WFA,
    HC2_PRESENT: False,
    HC3_PRESENT: False,
    CONF_DHW_PRESENT: True,
}


def meter_sensor_disabled_by(
    hass: HomeAssistant, entry: MockConfigEntry
) -> er.RegistryEntryDisabler | None:
    """What disabled the COP sensor, one of those needing energy meters."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        Platform.SENSOR, DOMAIN, f"{entry.entry_id}_cop"
    )
    assert entity_id is not None
    return registry.async_get(entity_id).disabled_by


@pytest.mark.parametrize(
    ("options", "menu"),
    [
        ({}, ["general", "heating_circuit_1", "experimental"]),
        (
            {HC2_PRESENT: True, HC3_PRESENT: True},
            [
                "general",
                "heating_circuit_1",
                "heating_circuit_2",
                "heating_circuit_3",
                "experimental",
            ],
        ),
    ],
)
async def test_menu(
    hass: HomeAssistant, options: dict[str, Any], menu: list[str]
) -> None:
    """The menu lists the installation, the circuits there and the
    experimental functions."""
    result = await open_options(hass, mock_entry(hass, options))
    assert result["menu_options"] == menu


async def test_general(hass: HomeAssistant, mock_modbus_unit: MockModbusUnit) -> None:
    """The installation is saved and the hot water tank's bottom sensor
    looked for again."""
    entry = await setup_entry(hass, {CONF_DHW_PRESENT: True})
    assert entry.options[CONF_DHW_BOTTOM_SENSOR] is False
    mock_modbus_unit.holding[DHW_BOTTOM_TEMP_REGISTER.address] = 450

    result = await open_form(hass, entry, "general")
    assert defaults(result) == GENERAL_INPUT
    result = await submit(hass, result, {**GENERAL_INPUT, HC2_PRESENT: True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[HC2_PRESENT] is True
    assert entry.options[CONF_DHW_BOTTOM_SENSOR] is True
    assert entry.state is ConfigEntryState.LOADED


async def test_general_bottom_sensor_unreadable(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """What is stored about the bottom sensor is kept if it can't be read."""
    mock_modbus_unit.holding[DHW_BOTTOM_TEMP_REGISTER.address] = 450
    entry = await setup_entry(hass, {CONF_DHW_PRESENT: True})
    assert entry.options[CONF_DHW_BOTTOM_SENSOR] is True
    mock_modbus_unit.fail_read(
        DHW_BOTTOM_TEMP_REGISTER.address, ModbusConnectionError("lost")
    )

    result = await open_form(hass, entry, "general")
    result = await submit(hass, result, GENERAL_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_DHW_BOTTOM_SENSOR] is True


async def test_general_without_hot_water(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Without domestic hot water its bottom sensor isn't looked for."""
    entry = await setup_entry(hass, {CONF_DHW_PRESENT: True})
    mock_modbus_unit.holding[DHW_BOTTOM_TEMP_REGISTER.address] = 450

    result = await open_form(hass, entry, "general")
    result = await submit(hass, result, {**GENERAL_INPUT, CONF_DHW_PRESENT: False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_DHW_PRESENT] is False
    assert entry.options[CONF_DHW_BOTTOM_SENSOR] is False


async def test_general_not_loaded(hass: HomeAssistant) -> None:
    """The installation can be changed while the integration isn't running."""
    entry = mock_entry(hass)
    result = await open_form(hass, entry, "general")
    result = await submit(hass, result, {**GENERAL_INPUT, HC3_PRESENT: True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[HC3_PRESENT] is True
    assert CONF_DHW_BOTTOM_SENSOR not in entry.options


async def test_general_controller_change(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Without energy meters their sensors are disabled, and enabled again
    with a controller that has them."""
    entry = await setup_entry(hass, {CONF_DHW_PRESENT: True})
    assert meter_sensor_disabled_by(hass, entry) is None

    result = await open_form(hass, entry, "general")
    result = await submit(
        hass,
        result,
        {**GENERAL_INPUT, CONF_HEAT_PUMP_CONTROLLER: HEAT_PUMP_CONTROLLER_ECR461},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "cop" in entry.options[CONF_DISABLED_METER_SENSORS]
    assert (
        meter_sensor_disabled_by(hass, entry) is er.RegistryEntryDisabler.INTEGRATION
    )

    result = await open_form(hass, entry, "general")
    assert defaults(result)[CONF_HEAT_PUMP_CONTROLLER] == HEAT_PUMP_CONTROLLER_ECR461
    result = await submit(hass, result, GENERAL_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_DISABLED_METER_SENSORS not in entry.options
    assert meter_sensor_disabled_by(hass, entry) is None


async def test_general_circuit_sending(hass: HomeAssistant) -> None:
    """A circuit that sends a room temperature can't be turned off; it can
    once it stays."""
    entry = mock_entry(
        hass,
        {
            HC2_PRESENT: True,
            current_temp_source_key(HEATING_CIRCUIT_2): CURRENT_TEMP_SOURCE_ENTITY_WRITE,
        },
    )
    result = await open_form(hass, entry, "general")
    result = await submit(hass, result, GENERAL_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "room_influence_sending"}
    assert result["description_placeholders"] == {"circuits": "2"}
    assert entry.options[HC2_PRESENT] is True

    result = await submit(hass, result, {**GENERAL_INPUT, HC2_PRESENT: True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[HC2_PRESENT] is True


EXPERIMENTAL_OFF = {
    CONF_EXPERIMENTAL_COOLING: False,
    CONF_EXPERIMENTAL_ROOM_INFLUENCE: False,
    CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE: False,
    CONF_EXPERIMENTAL_CONSTANT_CONTROL: False,
}
EXPERIMENTAL_ON = dict.fromkeys(EXPERIMENTAL_OFF, True)
STRATEGY_HC1 = HEATING_CIRCUIT_1.control_strategy_reg.address
COOLING_FLOW_HC1 = HEATING_CIRCUIT_1.cooling_flow_setpoint_reg.address
RAISE_HC1 = FLOW_SETPOINT_RAISE_REGISTERS[0].address
PREVIOUS_STRATEGY_HC1 = previous_strategy_key(HEATING_CIRCUIT_1)
PREVIOUS_RAISE_HC1 = flow_setpoint_raise_previous_key(HEATING_CIRCUIT_1)
LOST = ModbusConnectionError("lost")


def undo_writes(unit: MockModbusUnit, address: int, value: int):
    """Makes the controller keep a register's value whatever is written;
    returns what turns that off."""

    def restore(event: WriteEvent) -> None:
        if event.address == address:
            unit.holding[address] = value

    return unit.on_write(restore)


async def test_experimental_not_loaded(hass: HomeAssistant) -> None:
    """The experimental functions need the running integration."""
    result = await open_options(hass, mock_entry(hass))
    result = await submit(hass, result, {"next_step_id": "experimental"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_loaded"


async def test_experimental_cannot_read(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Without an answer about the buffer modules the form isn't shown."""
    entry = await setup_entry(hass)
    mock_modbus_unit.fail_requests(LOST)
    result = await open_options(hass, entry)
    result = await submit(hass, result, {"next_step_id": "experimental"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_read"


async def test_experimental_turned_on(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """All functions are offered and turned on; the raise on the controller
    is remembered."""
    mock_modbus_unit.holding[RAISE_HC1] = 15
    entry = await setup_entry(hass)
    result = await open_form(hass, entry, "experimental")
    assert defaults(result) == EXPERIMENTAL_OFF

    result = await submit(hass, result, EXPERIMENTAL_ON)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert EXPERIMENTAL_ON.items() <= entry.options.items()
    assert entry.options[PREVIOUS_RAISE_HC1] == 1.5
    assert entry.state is ConfigEntryState.LOADED


async def test_experimental_with_buffer_module(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """With a buffer module the flow setpoint raise isn't offered and is
    turned off."""
    entry = await setup_entry(hass, {CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE: True})
    module_temp = next(iter(BUFFER_MODULE_TEMP_REGISTERS.values()))[0]
    mock_modbus_unit.holding[module_temp.address] = 450

    result = await open_form(hass, entry, "experimental")
    assert CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE not in defaults(result)
    result = await submit(
        hass,
        result,
        {
            key: False
            for key in EXPERIMENTAL_OFF
            if key != CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_BUFFER_MODULE] is True
    assert entry.options[CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE] is False


async def test_experimental_raise_written_back(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Turning the flow setpoint raise off writes the remembered raise back;
    if that fails, nothing is saved until it works."""
    mock_modbus_unit.holding[RAISE_HC1] = 15
    entry = await setup_entry(hass, {CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE: True})
    assert entry.options[PREVIOUS_RAISE_HC1] == 1.5
    mock_modbus_unit.holding[RAISE_HC1] = 30

    mock_modbus_unit.fail_write(RAISE_HC1, LOST)
    result = await open_form(hass, entry, "experimental")
    result = await submit(hass, result, EXPERIMENTAL_OFF)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "experimental"
    assert result["errors"] == {"base": "write_failed"}
    assert entry.options[CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE] is True

    mock_modbus_unit.fail_write(RAISE_HC1, None)
    result = await submit(hass, result, EXPERIMENTAL_OFF)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_modbus_unit.holding[RAISE_HC1] == 15
    assert PREVIOUS_RAISE_HC1 not in entry.options
    assert entry.options[CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE] is False


async def test_experimental_room_influence_sending(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Room influence can't be turned off while a circuit sends a room
    temperature; it can stay on."""
    hass.states.async_set("sensor.room", "21.0")
    entry = await setup_entry(
        hass,
        {
            CONF_EXPERIMENTAL_ROOM_INFLUENCE: True,
            current_temp_source_key(HEATING_CIRCUIT_1): CURRENT_TEMP_SOURCE_ENTITY_WRITE,
            current_temp_entity_key(HEATING_CIRCUIT_1): "sensor.room",
        },
    )
    result = await open_form(hass, entry, "experimental")
    result = await submit(hass, result, EXPERIMENTAL_OFF)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "experimental"
    assert result["errors"] == {"base": "room_influence_sending"}
    assert result["description_placeholders"] == {"circuits": "1"}

    result = await submit(
        hass, result, {**EXPERIMENTAL_OFF, CONF_EXPERIMENTAL_ROOM_INFLUENCE: True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_EXPERIMENTAL_ROOM_INFLUENCE] is True


async def room_influence_off_confirmation(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> tuple[MockConfigEntry, dict[str, Any]]:
    """An entry whose circuit 1 the integration moved from strategy 0 to 1,
    and the confirmation shown when room influence is turned off."""
    mock_modbus_unit.holding[STRATEGY_HC1] = 1
    entry = await setup_entry(
        hass, {CONF_EXPERIMENTAL_ROOM_INFLUENCE: True, PREVIOUS_STRATEGY_HC1: 0}
    )
    result = await open_form(hass, entry, "experimental")
    result = await submit(hass, result, EXPERIMENTAL_OFF)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm_room_influence_off"
    assert result["description_placeholders"] == {"circuits": "1"}
    assert entry.options[CONF_EXPERIMENTAL_ROOM_INFLUENCE] is True
    return entry, result


async def test_room_influence_off(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Once confirmed, the strategy the integration changed is set back and
    room influence turned off."""
    entry, result = await room_influence_off_confirmation(hass, mock_modbus_unit)
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_modbus_unit.holding[STRATEGY_HC1] == 0
    assert PREVIOUS_STRATEGY_HC1 not in entry.options
    assert entry.options[control_strategy_key(HEATING_CIRCUIT_1)] == 0
    assert entry.options[CONF_EXPERIMENTAL_ROOM_INFLUENCE] is False


async def test_room_influence_off_write_failed(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A strategy that can't be written, or doesn't read as written, keeps
    room influence on until it works."""
    entry, result = await room_influence_off_confirmation(hass, mock_modbus_unit)

    mock_modbus_unit.fail_write(STRATEGY_HC1, LOST)
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm_room_influence_off"
    assert result["errors"] == {"base": "write_failed"}
    mock_modbus_unit.fail_write(STRATEGY_HC1, None)

    stop = undo_writes(mock_modbus_unit, STRATEGY_HC1, 1)
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "write_failed"}
    assert entry.options[CONF_EXPERIMENTAL_ROOM_INFLUENCE] is True
    stop()

    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_EXPERIMENTAL_ROOM_INFLUENCE] is False


async def test_room_influence_off_not_loaded(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """The confirmation needs the running integration."""
    entry, result = await room_influence_off_confirmation(hass, mock_modbus_unit)
    assert await hass.config_entries.async_unload(entry.entry_id)
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_loaded"


async def cooling_off_confirmation(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> tuple[MockConfigEntry, dict[str, Any]]:
    """An entry whose circuit 1 cools, and the confirmation shown when
    cooling is turned off."""
    mock_modbus_unit.holding[COOLING_FLOW_HC1] = 200
    entry = await setup_entry(hass, {CONF_EXPERIMENTAL_COOLING: True})
    result = await open_form(hass, entry, "experimental")
    result = await submit(hass, result, EXPERIMENTAL_OFF)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm_cooling_off"
    assert result["description_placeholders"] == {"circuits": "1"}
    assert entry.options[CONF_EXPERIMENTAL_COOLING] is True
    return entry, result


async def test_cooling_off(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Once confirmed, the circuit stops cooling and cooling is turned off."""
    entry, result = await cooling_off_confirmation(hass, mock_modbus_unit)
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_modbus_unit.holding[COOLING_FLOW_HC1] == 0
    assert entry.options[CONF_EXPERIMENTAL_COOLING] is False


async def test_cooling_off_without_cooling_circuit(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Nothing needs confirming if no circuit cools."""
    entry = await setup_entry(hass, {CONF_EXPERIMENTAL_COOLING: True})
    result = await open_form(hass, entry, "experimental")
    result = await submit(hass, result, EXPERIMENTAL_OFF)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_EXPERIMENTAL_COOLING] is False


async def test_cooling_off_cannot_read(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Cooling stays on if it can't be read whether a circuit cools."""
    entry = await setup_entry(hass, {CONF_EXPERIMENTAL_COOLING: True})
    result = await open_form(hass, entry, "experimental")
    mock_modbus_unit.fail_read(COOLING_FLOW_HC1, LOST)
    result = await submit(hass, result, EXPERIMENTAL_OFF)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_read"
    assert entry.options[CONF_EXPERIMENTAL_COOLING] is True


async def test_cooling_off_write_failed(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A setpoint that can't be written, or doesn't read 0 afterwards, keeps
    cooling on until it works."""
    entry, result = await cooling_off_confirmation(hass, mock_modbus_unit)

    mock_modbus_unit.fail_write(COOLING_FLOW_HC1, LOST)
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm_cooling_off"
    assert result["errors"] == {"base": "write_failed"}
    mock_modbus_unit.fail_write(COOLING_FLOW_HC1, None)

    stop = undo_writes(mock_modbus_unit, COOLING_FLOW_HC1, 200)
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "write_failed"}
    assert entry.options[CONF_EXPERIMENTAL_COOLING] is True
    stop()

    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_EXPERIMENTAL_COOLING] is False


async def test_cooling_off_not_loaded(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """The confirmation needs the running integration."""
    entry, result = await cooling_off_confirmation(hass, mock_modbus_unit)
    assert await hass.config_entries.async_unload(entry.entry_id)
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_loaded"


async def test_room_influence_and_cooling_off(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Both confirmations are asked for, one after the other."""
    mock_modbus_unit.holding[STRATEGY_HC1] = 5
    mock_modbus_unit.holding[COOLING_FLOW_HC1] = 200
    entry = await setup_entry(
        hass,
        {
            CONF_EXPERIMENTAL_ROOM_INFLUENCE: True,
            CONF_EXPERIMENTAL_COOLING: True,
            PREVIOUS_STRATEGY_HC1: 4,
        },
    )
    result = await open_form(hass, entry, "experimental")
    result = await submit(hass, result, EXPERIMENTAL_OFF)
    assert result["step_id"] == "confirm_room_influence_off"
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm_cooling_off"
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_modbus_unit.holding[STRATEGY_HC1] == 4
    assert mock_modbus_unit.holding[COOLING_FLOW_HC1] == 0
    assert entry.options[CONF_EXPERIMENTAL_ROOM_INFLUENCE] is False
    assert entry.options[CONF_EXPERIMENTAL_COOLING] is False
