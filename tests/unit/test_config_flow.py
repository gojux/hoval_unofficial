"""Tests of the config flow."""
from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from modbus_connection.mock import MockModbusUnit

from custom_components.hoval_unofficial.const import (
    CONF_DEVICE_ID,
    CONF_HEAT_PUMP_CONTROLLER,
    DOMAIN,
    HEAT_PUMP_CONTROLLER_WFA,
)

USER_INPUT = {
    CONF_NAME: "Heat Pump",
    CONF_HOST: "192.0.2.10",
    CONF_PORT: 502,
    CONF_DEVICE_ID: 1,
}


async def test_user_flow(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit, mock_setup_entry: AsyncMock
) -> None:
    """Setting up a reachable controller creates the entry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert not result["errors"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "controller"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HEAT_PUMP_CONTROLLER: HEAT_PUMP_CONTROLLER_WFA}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Heat Pump"
    assert result["data"] == USER_INPUT
    assert result["options"] == {CONF_HEAT_PUMP_CONTROLLER: HEAT_PUMP_CONTROLLER_WFA}
    assert result["result"].unique_id == "192.0.2.10:502:1"
    assert len(mock_setup_entry.mock_calls) == 1
