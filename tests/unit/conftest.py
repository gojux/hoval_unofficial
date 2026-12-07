"""Fixtures for the unit tests."""
from __future__ import annotations

from collections.abc import Generator
from unittest.mock import AsyncMock, patch

import pytest
from modbus_connection.mock import MockModbusConnection, MockModbusUnit

from custom_components.hoval_unofficial.const import DEFAULT_DEVICE_ID


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Lets Home Assistant load the integration from custom_components."""


@pytest.fixture
def mock_modbus_connection() -> Generator[MockModbusConnection]:
    """An in-memory controller in place of the connection Home Assistant's
    Modbus integration opens."""
    connection = MockModbusConnection()
    with patch(
        "homeassistant.components.modbus.connection.ModbusConnection",
        return_value=connection,
    ):
        yield connection


@pytest.fixture
def mock_modbus_unit(mock_modbus_connection: MockModbusConnection) -> MockModbusUnit:
    """The controller's registers; unset ones read 0."""
    return mock_modbus_connection.for_unit(DEFAULT_DEVICE_ID)


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Keeps a created entry from being set up."""
    with patch(
        "custom_components.hoval_unofficial.async_setup_entry", return_value=True
    ) as setup_entry:
        yield setup_entry
