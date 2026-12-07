"""Tests of the heating circuits' forms in the options flow."""
from __future__ import annotations

from typing import Any

import pytest
from conftest import (
    defaults,
    mock_entry,
    open_form,
    open_options,
    set_register,
    setup_entry,
    submit,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from modbus_connection import ModbusConnectionError
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hoval_unofficial.config_flow import (
    FIELD_ACCEPT_RISKS,
    FIELD_ENTITY,
    FIELD_RAISE_MAX,
    FIELD_RAISE_MIN,
    FIELD_ROOM_INFLUENCE,
    FIELD_SOURCE,
)
from custom_components.hoval_unofficial.const import (
    CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE,
    CONF_EXPERIMENTAL_ROOM_INFLUENCE,
    CURRENT_TEMP_SOURCE_ENTITY,
    CURRENT_TEMP_SOURCE_ENTITY_WRITE,
    CURRENT_TEMP_SOURCE_MODBUS,
    CURRENT_TEMP_SOURCE_NONE,
    FLOW_SETPOINT_RAISE_REGISTERS,
    HEATING_CIRCUIT_1,
    HEATING_CIRCUIT_2,
    HEATING_CIRCUIT_3,
    circuit_present_key,
    constant_control_key,
    control_strategy_key,
    current_temp_entity_key,
    current_temp_source_key,
    flow_setpoint_raise_bound_keys,
    flow_setpoint_raise_previous_key,
    previous_strategy_key,
)

HC1 = HEATING_CIRCUIT_1
STEP = HC1.key
STRATEGY = HC1.control_strategy_reg.address
ROOM = HC1.room_actual_temp_reg
SOURCE_KEY = current_temp_source_key(HC1)
ENTITY_KEY = current_temp_entity_key(HC1)
PREVIOUS_STRATEGY = previous_strategy_key(HC1)
ROOM_ENTITY = "sensor.room"
ROOM_INFLUENCE = {CONF_EXPERIMENTAL_ROOM_INFLUENCE: True}
SENDING = {
    **ROOM_INFLUENCE,
    SOURCE_KEY: CURRENT_TEMP_SOURCE_ENTITY_WRITE,
    ENTITY_KEY: ROOM_ENTITY,
}
LOST = ModbusConnectionError("lost")


async def open_circuit(
    hass: HomeAssistant, entry: MockConfigEntry, step_id: str = STEP
) -> dict[str, Any]:
    """Opens a heating circuit's form."""
    result = await open_options(hass, entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "circuit"
    assert not result["errors"]
    return result


def source_options(result: dict[str, Any]) -> list[str]:
    """The room temperature sources a circuit's form offers."""
    selector = next(
        value for key, value in result["data_schema"].schema.items()
        if key == FIELD_SOURCE
    )
    return selector.config["options"]


async def test_circuit_not_loaded(hass: HomeAssistant) -> None:
    """A circuit's form needs the running integration."""
    result = await open_options(hass, mock_entry(hass))
    result = await submit(hass, result, {"next_step_id": STEP})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_loaded"


async def test_circuit_cannot_read(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Without the circuit's control strategy the form isn't shown."""
    entry = await setup_entry(hass)
    mock_modbus_unit.fail_read(STRATEGY, LOST)
    result = await open_options(hass, entry)
    result = await submit(hass, result, {"next_step_id": STEP})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_read"


async def test_circuit_source(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A room temperature source and its entity are saved, and the entity
    dropped again with a source that has none."""
    entry = await setup_entry(hass)
    result = await open_circuit(hass, entry)
    assert defaults(result) == {FIELD_SOURCE: CURRENT_TEMP_SOURCE_NONE}
    assert source_options(result) == [
        CURRENT_TEMP_SOURCE_NONE,
        CURRENT_TEMP_SOURCE_MODBUS,
        CURRENT_TEMP_SOURCE_ENTITY,
    ]
    assert result["description_placeholders"] == {
        "circuit": "1",
        "strategy": "Weather-compensated",
        "room_temperature": "0.0",
        "current_raise": "–",
    }

    result = await submit(
        hass,
        result,
        {FIELD_SOURCE: CURRENT_TEMP_SOURCE_ENTITY, FIELD_ENTITY: ROOM_ENTITY},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[SOURCE_KEY] == CURRENT_TEMP_SOURCE_ENTITY
    assert entry.options[ENTITY_KEY] == ROOM_ENTITY

    result = await open_circuit(hass, entry)
    assert defaults(result)[FIELD_SOURCE] == CURRENT_TEMP_SOURCE_ENTITY
    result = await submit(hass, result, {FIELD_SOURCE: CURRENT_TEMP_SOURCE_NONE})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[SOURCE_KEY] == CURRENT_TEMP_SOURCE_NONE
    assert ENTITY_KEY not in entry.options


@pytest.mark.parametrize(
    ("hc", "number"), [(HEATING_CIRCUIT_2, "2"), (HEATING_CIRCUIT_3, "3")]
)
async def test_circuit_2_and_3(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit, hc: Any, number: str
) -> None:
    """Each circuit there has its own form."""
    entry = await setup_entry(hass, {circuit_present_key(hc): True})
    result = await open_circuit(hass, entry, hc.key)
    assert result["description_placeholders"]["circuit"] == number
    result = await submit(hass, result, {FIELD_SOURCE: CURRENT_TEMP_SOURCE_MODBUS})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[current_temp_source_key(hc)] == CURRENT_TEMP_SOURCE_MODBUS


async def test_circuit_german_with_room_sensor(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A room sensor found on the controller is the preselected source; the
    form's values follow the user's language."""
    hass.config.language = "de"
    set_register(mock_modbus_unit, ROOM, 21.5)
    entry = await setup_entry(hass)
    result = await open_circuit(hass, entry)
    assert defaults(result)[FIELD_SOURCE] == CURRENT_TEMP_SOURCE_MODBUS
    assert result["description_placeholders"]["strategy"] == "Reine Witterungsführung"
    assert result["description_placeholders"]["room_temperature"] == "21,5"


async def test_circuit_constant_control(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """With constant control no room temperature source is offered; saving
    stores the strategy found."""
    entry = await setup_entry(hass)
    assert entry.options[constant_control_key(HC1)] is False
    mock_modbus_unit.holding[STRATEGY] = 3
    result = await open_circuit(hass, entry)
    assert defaults(result) == {}
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[constant_control_key(HC1)] is True
    assert entry.options[control_strategy_key(HC1)] == 3


async def test_circuit_raise_bounds(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """The range of the flow setpoint raise is saved, unless its lowest value
    is above its highest."""
    raise_reg = FLOW_SETPOINT_RAISE_REGISTERS[0]
    set_register(mock_modbus_unit, raise_reg, 1.5)
    entry = await setup_entry(hass, {CONF_EXPERIMENTAL_FLOW_SETPOINT_RAISE: True})
    result = await open_circuit(hass, entry)
    assert defaults(result)[FIELD_RAISE_MIN] == 0.0
    assert defaults(result)[FIELD_RAISE_MAX] == 3.0
    assert result["description_placeholders"]["current_raise"] == "1.5"

    user_input = {FIELD_SOURCE: CURRENT_TEMP_SOURCE_NONE}
    result = await submit(
        hass, result, {**user_input, FIELD_RAISE_MIN: 2.0, FIELD_RAISE_MAX: 1.0}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "raise_bounds"}
    assert defaults(result)[FIELD_RAISE_MIN] == 2.0

    result = await submit(
        hass, result, {**user_input, FIELD_RAISE_MIN: 0.5, FIELD_RAISE_MAX: 2.0}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    minimum_key, maximum_key = flow_setpoint_raise_bound_keys(HC1)
    assert entry.options[minimum_key] == 0.5
    assert entry.options[maximum_key] == 2.0
    assert entry.options[flow_setpoint_raise_previous_key(HC1)] == 1.5


async def test_circuit_sending_needs_entity(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Sending a room temperature needs an entity with a usable value."""
    entry = await setup_entry(hass, ROOM_INFLUENCE)
    result = await open_circuit(hass, entry)
    assert source_options(result)[-1] == CURRENT_TEMP_SOURCE_ENTITY_WRITE
    assert defaults(result)[FIELD_ROOM_INFLUENCE] is False

    user_input = {
        FIELD_SOURCE: CURRENT_TEMP_SOURCE_ENTITY_WRITE,
        FIELD_ROOM_INFLUENCE: False,
    }
    result = await submit(hass, result, user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {FIELD_ENTITY: "entity_required"}

    user_input[FIELD_ENTITY] = ROOM_ENTITY
    result = await submit(hass, result, user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {FIELD_ENTITY: "entity_unavailable"}

    hass.states.async_set(ROOM_ENTITY, "21.5")
    result = await submit(hass, result, user_input)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_modbus_unit.holding[ROOM.address] == 215
    assert mock_modbus_unit.holding.get(STRATEGY, 0) == 0
    assert entry.options[SOURCE_KEY] == CURRENT_TEMP_SOURCE_ENTITY_WRITE
    assert entry.options[ENTITY_KEY] == ROOM_ENTITY


async def test_circuit_strategy_no_longer_writable(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Sending is refused if the control strategy changed to one without
    room influence while the form was open."""
    hass.states.async_set(ROOM_ENTITY, "21.5")
    entry = await setup_entry(hass, ROOM_INFLUENCE)
    result = await open_circuit(hass, entry)
    mock_modbus_unit.holding[STRATEGY] = 2
    result = await submit(
        hass,
        result,
        {FIELD_SOURCE: CURRENT_TEMP_SOURCE_ENTITY_WRITE, FIELD_ENTITY: ROOM_ENTITY},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "strategy_not_writable"}
    assert CURRENT_TEMP_SOURCE_ENTITY_WRITE not in source_options(result)

    result = await submit(hass, result, {FIELD_SOURCE: CURRENT_TEMP_SOURCE_NONE})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[SOURCE_KEY] == CURRENT_TEMP_SOURCE_NONE


async def test_circuit_room_influence_needs_temperature(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Room influence is refused without a room temperature on the
    controller; with the controller's room sensor it is switched on."""
    entry = await setup_entry(hass, ROOM_INFLUENCE)
    result = await open_circuit(hass, entry)
    user_input = {FIELD_SOURCE: CURRENT_TEMP_SOURCE_NONE, FIELD_ROOM_INFLUENCE: True}
    result = await submit(hass, result, user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "room_influence_without_temperature"}
    assert mock_modbus_unit.holding.get(STRATEGY, 0) == 0

    set_register(mock_modbus_unit, ROOM, 21.5)
    result = await submit(hass, result, user_input)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_modbus_unit.holding[STRATEGY] == 1
    assert entry.options[PREVIOUS_STRATEGY] == 0
    assert entry.options[control_strategy_key(HC1)] == 1


async def test_circuit_sending_with_room_influence(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Sending a temperature the controller regulates with needs the risks
    accepted first."""
    hass.states.async_set(ROOM_ENTITY, "21.5")
    entry = await setup_entry(hass, ROOM_INFLUENCE)
    result = await open_circuit(hass, entry)
    result = await submit(
        hass,
        result,
        {
            FIELD_SOURCE: CURRENT_TEMP_SOURCE_ENTITY_WRITE,
            FIELD_ENTITY: ROOM_ENTITY,
            FIELD_ROOM_INFLUENCE: True,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm_risks"
    assert result["description_placeholders"] == {"circuit": "1"}
    assert mock_modbus_unit.holding.get(STRATEGY, 0) == 0

    result = await submit(hass, result, {FIELD_ACCEPT_RISKS: False})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm_risks"
    assert result["errors"] == {"base": "risks_not_accepted"}

    result = await submit(hass, result, {FIELD_ACCEPT_RISKS: True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_modbus_unit.holding[ROOM.address] == 215
    assert mock_modbus_unit.holding[STRATEGY] == 1
    assert entry.options[PREVIOUS_STRATEGY] == 0
    assert entry.options[SOURCE_KEY] == CURRENT_TEMP_SOURCE_ENTITY_WRITE
    assert entry.options[ENTITY_KEY] == ROOM_ENTITY


async def sending_entry(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> MockConfigEntry:
    """An entry whose circuit 1 sends a room temperature with room influence
    the integration switched on."""
    hass.states.async_set(ROOM_ENTITY, "21.5")
    mock_modbus_unit.holding[STRATEGY] = 1
    return await setup_entry(hass, {**SENDING, PREVIOUS_STRATEGY: 0})


async def test_circuit_stop_sending(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Stopping to send resets the room register and switches room influence
    off again."""
    entry = await sending_entry(hass, mock_modbus_unit)
    assert mock_modbus_unit.holding[ROOM.address] == 215
    result = await open_circuit(hass, entry)
    assert defaults(result)[FIELD_SOURCE] == CURRENT_TEMP_SOURCE_ENTITY_WRITE
    assert defaults(result)[FIELD_ROOM_INFLUENCE] is True

    result = await submit(
        hass,
        result,
        {FIELD_SOURCE: CURRENT_TEMP_SOURCE_NONE, FIELD_ROOM_INFLUENCE: False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_modbus_unit.holding[ROOM.address] == 0
    assert mock_modbus_unit.holding[STRATEGY] == 0
    assert PREVIOUS_STRATEGY not in entry.options
    assert entry.options[SOURCE_KEY] == CURRENT_TEMP_SOURCE_NONE
    assert ENTITY_KEY not in entry.options


async def test_circuit_stop_sending_write_failed(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """If the controller can't be written, sending goes on and nothing is
    saved until it works."""
    entry = await sending_entry(hass, mock_modbus_unit)
    result = await open_circuit(hass, entry)
    user_input = {FIELD_SOURCE: CURRENT_TEMP_SOURCE_NONE, FIELD_ROOM_INFLUENCE: False}

    mock_modbus_unit.fail_write(STRATEGY, LOST)
    result = await submit(hass, result, user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "write_failed"}
    assert entry.options[SOURCE_KEY] == CURRENT_TEMP_SOURCE_ENTITY_WRITE
    assert HC1.key in entry.runtime_data.room_temp_writers

    mock_modbus_unit.fail_write(STRATEGY, None)
    result = await submit(hass, result, user_input)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_modbus_unit.holding[STRATEGY] == 0
    assert entry.options[SOURCE_KEY] == CURRENT_TEMP_SOURCE_NONE
