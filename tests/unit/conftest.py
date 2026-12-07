"""Fixtures for the unit tests."""
from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from modbus_connection.mock import MockModbusConnection, MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hoval_unofficial.const import (
    CONF_DEVICE_ID,
    CONF_HEAT_PUMP_CONTROLLER,
    DEFAULT_DEVICE_ID,
    DOMAIN,
    HEAT_PUMP_CONTROLLER_WFA,
    RegisterDef,
)
from custom_components.hoval_unofficial.coordinator import encode_value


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


def mock_entry(hass: HomeAssistant, options: dict[str, Any] | None = None) -> MockConfigEntry:
    """An entry of the integration that isn't set up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Heat Pump",
        data={
            CONF_NAME: "Heat Pump",
            CONF_HOST: "192.0.2.10",
            CONF_PORT: 502,
            CONF_DEVICE_ID: DEFAULT_DEVICE_ID,
        },
        options={CONF_HEAT_PUMP_CONTROLLER: HEAT_PUMP_CONTROLLER_WFA, **(options or {})},
        unique_id="192.0.2.10:502:1",
    )
    entry.add_to_hass(hass)
    return entry


async def setup_entry(
    hass: HomeAssistant, options: dict[str, Any] | None = None
) -> MockConfigEntry:
    """An entry set up against the in-memory controller, which the test has
    to request as well (mock_modbus_unit or mock_controller)."""
    entry = mock_entry(hass, options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def set_register(unit: MockModbusUnit, reg: RegisterDef, value: float) -> None:
    """Stores a value the way the controller holds it."""
    registers = encode_value(value / reg.scale, reg.data_type)
    unit.holding[reg.address] = registers if len(registers) > 1 else registers[0]


async def open_options(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    """Opens the options, which start with a menu."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "init"
    return result


async def open_form(
    hass: HomeAssistant, entry: MockConfigEntry, step_id: str
) -> dict[str, Any]:
    """Opens one of the menu's forms."""
    result = await open_options(hass, entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == step_id
    assert not result["errors"]
    return result


async def submit(
    hass: HomeAssistant, result: dict[str, Any], user_input: dict[str, Any]
) -> dict[str, Any]:
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )
    await hass.async_block_till_done()
    return result


def defaults(result: dict[str, Any]) -> dict[str, Any]:
    """What a form preselects; fields without a default are left out."""
    return {
        str(key): key.default()
        for key in result["data_schema"].schema
        if callable(key.default)
    }
