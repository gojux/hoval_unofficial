"""Tests of the config flow."""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from conftest import MockController
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_TIMEOUT,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from modbus_connection import ModbusConnectionError, ModbusExceptionError
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hoval_unofficial.config_flow import SECTION_ADVANCED
from custom_components.hoval_unofficial.const import (
    CONF_DEVICE_ID,
    CONF_HEAT_PUMP_CONTROLLER,
    CONF_MESSAGE_SPACING,
    DOMAIN,
    HEAT_PUMP_CONTROLLER_ECR461,
    HEAT_PUMP_CONTROLLER_WFA,
    SENSOR_REGISTERS,
)
from custom_components.hoval_unofficial.coordinator import encode_value

USER_INPUT = {
    CONF_NAME: "Heat Pump",
    CONF_HOST: "192.0.2.10",
    CONF_PORT: 502,
    CONF_DEVICE_ID: 1,
}
UNIQUE_ID = "192.0.2.10:502:1"
CONTROLLER_INPUT = {CONF_HEAT_PUMP_CONTROLLER: HEAT_PUMP_CONTROLLER_WFA}

_SENSORS = {reg.key: reg for reg in SENSOR_REGISTERS}
OPERATING_HOURS = _SENSORS["operating_hours_heat_generator"]
HEAT_QUANTITY = _SENSORS["heat_quantity_heat_generator"]
ELECTRICAL_ENERGY = _SENSORS["total_electrical_energy_heat_generator"]


def set_register(unit: MockModbusUnit, reg: Any, value: float) -> None:
    """Stores a value the way the controller holds it."""
    unit.holding[reg.address] = encode_value(value / reg.scale, reg.data_type)


def suggested_controller(result: dict[str, Any]) -> str:
    """The controller preselected in the controller step."""
    return next(
        key.default()
        for key in result["data_schema"].schema
        if key == CONF_HEAT_PUMP_CONTROLLER
    )


def mock_entry(hass: HomeAssistant, **kwargs: Any) -> MockConfigEntry:
    """An entry of the integration that isn't set up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Heat Pump",
        data=dict(USER_INPUT),
        options=dict(CONTROLLER_INPUT),
        unique_id=UNIQUE_ID,
        **kwargs,
    )
    entry.add_to_hass(hass)
    return entry


async def start_user_flow(hass: HomeAssistant) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert not result["errors"]
    return result


async def finish_user_flow(hass: HomeAssistant, result: dict[str, Any]) -> None:
    """From the controller step to the created entry."""
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "controller"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CONTROLLER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Heat Pump"
    assert result["data"] == USER_INPUT
    assert result["options"] == CONTROLLER_INPUT
    assert result["result"].unique_id == UNIQUE_ID


async def test_user_flow(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit, mock_setup_entry: AsyncMock
) -> None:
    """Setting up a reachable controller creates the entry."""
    result = await start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert suggested_controller(result) == HEAT_PUMP_CONTROLLER_WFA
    await finish_user_flow(hass, result)
    assert len(mock_setup_entry.mock_calls) == 1


@pytest.mark.parametrize(
    "error", [ModbusConnectionError("no route"), RuntimeError("unexpected")]
)
async def test_user_flow_cannot_connect(
    hass: HomeAssistant,
    mock_modbus_unit: MockModbusUnit,
    mock_setup_entry: AsyncMock,
    error: Exception,
) -> None:
    """A controller that can't be reached is reported; the flow goes on once
    it answers."""
    mock_modbus_unit.fail_requests(error)
    result = await start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "cannot_connect"}

    mock_modbus_unit.fail_requests(None)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    await finish_user_flow(hass, result)


async def test_user_flow_error_code_counts_as_reachable(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit, mock_setup_entry: AsyncMock
) -> None:
    """A controller answering the test read with an error code is there."""
    mock_modbus_unit.fail_read(0, ModbusExceptionError(2))
    result = await start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    await finish_user_flow(hass, result)


async def test_user_flow_already_configured(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """The same IP address, port and device ID can't be set up twice."""
    mock_entry(hass)
    result = await start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_flow_suggests_ecr461(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit, mock_setup_entry: AsyncMock
) -> None:
    """A heat pump that has run with both energy meters at 0 has none."""
    set_register(mock_modbus_unit, OPERATING_HOURS, 1200)
    result = await start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert suggested_controller(result) == HEAT_PUMP_CONTROLLER_ECR461
    await finish_user_flow(hass, result)


async def test_user_flow_suggests_wfa_with_meters(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit, mock_setup_entry: AsyncMock
) -> None:
    """Energy meters that count belong to the WFA."""
    set_register(mock_modbus_unit, OPERATING_HOURS, 1200)
    set_register(mock_modbus_unit, HEAT_QUANTITY, 5000)
    set_register(mock_modbus_unit, ELECTRICAL_ENERGY, 1500)
    result = await start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert suggested_controller(result) == HEAT_PUMP_CONTROLLER_WFA
    await finish_user_flow(hass, result)


async def test_user_flow_suggests_wfa_without_readable_meters(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit, mock_setup_entry: AsyncMock
) -> None:
    """Meters that can't be read don't stop the setup."""
    mock_modbus_unit.fail_read(OPERATING_HOURS.address, ModbusExceptionError(2))
    result = await start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert suggested_controller(result) == HEAT_PUMP_CONTROLLER_WFA
    await finish_user_flow(hass, result)


RECONFIGURE_INPUT = {
    CONF_NAME: "Heat Pump cellar",
    CONF_HOST: "192.0.2.20",
    CONF_PORT: 1502,
    CONF_DEVICE_ID: 2,
    SECTION_ADVANCED: {CONF_SCAN_INTERVAL: 10, CONF_TIMEOUT: 5, CONF_MESSAGE_SPACING: 50},
}


async def start_reconfigure_flow(
    hass: HomeAssistant, entry: MockConfigEntry
) -> dict[str, Any]:
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert not result["errors"]
    return result


def advanced_fields(result: dict[str, Any]) -> list[str]:
    """The fields the collapsed section of the reconfigure step offers."""
    section = next(
        value for key, value in result["data_schema"].schema.items()
        if key == SECTION_ADVANCED
    )
    return [str(key) for key in section.schema.schema]


async def test_reconfigure(
    hass: HomeAssistant, mock_controller: MockController, mock_setup_entry: AsyncMock
) -> None:
    """The connection and its advanced settings are changed; the other
    options are kept."""
    entry = mock_entry(hass)
    result = await start_reconfigure_flow(hass, entry)
    assert advanced_fields(result) == [
        CONF_SCAN_INTERVAL,
        CONF_TIMEOUT,
        CONF_MESSAGE_SPACING,
    ]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], RECONFIGURE_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.title == "Heat Pump cellar"
    assert entry.unique_id == "192.0.2.20:1502:2"
    assert entry.data == {
        CONF_NAME: "Heat Pump cellar",
        CONF_HOST: "192.0.2.20",
        CONF_PORT: 1502,
        CONF_DEVICE_ID: 2,
    }
    assert entry.options == {
        **CONTROLLER_INPUT,
        CONF_SCAN_INTERVAL: 10,
        CONF_TIMEOUT: 5.0,
        CONF_MESSAGE_SPACING: 50,
    }


async def test_reconfigure_emptied_fields_go_back_to_default(
    hass: HomeAssistant, mock_controller: MockController, mock_setup_entry: AsyncMock
) -> None:
    """An emptied advanced field is no longer stored, nor is the polling
    interval older versions kept in the entry's data."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Heat Pump",
        data={**USER_INPUT, CONF_SCAN_INTERVAL: 30},
        options={**CONTROLLER_INPUT, CONF_TIMEOUT: 5.0, CONF_MESSAGE_SPACING: 50},
        unique_id=UNIQUE_ID,
    )
    entry.add_to_hass(hass)
    result = await start_reconfigure_flow(hass, entry)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, SECTION_ADVANCED: {}}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == USER_INPUT
    assert entry.options == CONTROLLER_INPUT
    assert entry.unique_id == UNIQUE_ID


async def test_reconfigure_cannot_connect(
    hass: HomeAssistant, mock_controller: MockController, mock_setup_entry: AsyncMock
) -> None:
    """Settings the controller can't be reached with aren't stored; the flow
    goes on once it answers."""
    entry = mock_entry(hass)
    unit = mock_controller.for_unit(2)
    unit.fail_requests(ModbusConnectionError("no route"))
    result = await start_reconfigure_flow(hass, entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], RECONFIGURE_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert entry.data == USER_INPUT

    unit.fail_requests(None)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], RECONFIGURE_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "192.0.2.20"


async def test_reconfigure_already_configured(
    hass: HomeAssistant, mock_controller: MockController, mock_setup_entry: AsyncMock
) -> None:
    """The connection of another entry is refused; a free one is taken."""
    entry = mock_entry(hass)
    MockConfigEntry(
        domain=DOMAIN,
        data={**USER_INPUT, CONF_HOST: "192.0.2.20", CONF_PORT: 1502, CONF_DEVICE_ID: 2},
        unique_id="192.0.2.20:1502:2",
    ).add_to_hass(hass)
    result = await start_reconfigure_flow(hass, entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], RECONFIGURE_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "already_configured"}
    assert entry.unique_id == UNIQUE_ID

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**RECONFIGURE_INPUT, CONF_HOST: "192.0.2.30"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.unique_id == "192.0.2.30:1502:2"


# HA-COMPAT(2026.10): drop the test, the field is always offered.
async def test_reconfigure_without_timeout_support(
    hass: HomeAssistant, mock_controller: MockController
) -> None:
    """The timeout isn't offered where Home Assistant's Modbus connection
    doesn't take one."""
    entry = mock_entry(hass)
    with patch(
        "custom_components.hoval_unofficial.config_flow.timeout_supported",
        return_value=False,
    ):
        result = await start_reconfigure_flow(hass, entry)
    assert advanced_fields(result) == [CONF_SCAN_INTERVAL, CONF_MESSAGE_SPACING]
