"""Fixtures for the unit tests."""
from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from modbus_connection.mock import MockModbusConnection, MockModbusUnit

from custom_components.hoval_unofficial.const import DEFAULT_DEVICE_ID


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Lets Home Assistant load the integration from custom_components."""


@pytest.fixture(autouse=True)
def no_retry_delay() -> Generator[None]:
    """Repeats a failed request without waiting."""
    with patch("custom_components.hoval_unofficial.coordinator.RETRY_DELAY", 0):
        yield


class MockController:
    """An in-memory controller that outlives the connections to it.

    Home Assistant closes a connection nobody holds any more, e.g. after a
    config flow's connection test, and opens a new one for the next request.
    The units, with their registers and failures, are handed on to each new
    connection.
    """

    def __init__(self) -> None:
        self._connection = MockModbusConnection()

    def for_unit(self, unit_id: int) -> MockModbusUnit:
        return self._connection.for_unit(unit_id)

    def connect(self, *args: Any, **kwargs: Any) -> MockModbusConnection:
        connection = MockModbusConnection()
        # The mock has no public way to move its units to another connection.
        for unit in self._connection._units.values():
            unit._conn = connection
        connection._units = self._connection._units
        self._connection = connection
        return connection


@pytest.fixture
def mock_controller() -> Generator[MockController]:
    """An in-memory controller in place of the connections Home Assistant's
    Modbus integration opens."""
    controller = MockController()
    with patch(
        "homeassistant.components.modbus.connection.ModbusConnection",
        side_effect=controller.connect,
    ):
        yield controller


@pytest.fixture
def mock_modbus_unit(mock_controller: MockController) -> MockModbusUnit:
    """The controller's registers; unset ones read 0."""
    return mock_controller.for_unit(DEFAULT_DEVICE_ID)


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Keeps a created entry from being set up."""
    with patch(
        "custom_components.hoval_unofficial.async_setup_entry", return_value=True
    ) as setup_entry:
        yield setup_entry
