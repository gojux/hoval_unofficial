"""Diagnostics download for the Hoval Heat Pump Integration."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from modbus_connection import ModbusError

from .const import (
    DOMAIN,
    CONF_DEVICE_ID,
    VENTILATION_BLOCK_SIZE,
    VENTILATION_MODULES,
    found_ventilation_modules,
)
from .coordinator import HovalConfigEntry, HovalModbusCoordinator, read_registers

REDACTED = "**REDACTED**"
TO_REDACT = {"host", "name", "title"}


# Address and count of the solar module's (SOL, UnitId 65) register blocks
# with its values and settings. The first one tells whether the module is
# there; the others are only read if it answers.
SOLAR_MODULE_BLOCKS = ((1, 10), (69, 18), (29067, 23))


async def _async_solar_module_registers(
    coordinator: HovalModbusCoordinator,
) -> dict[str, list[int] | str]:
    """The raw registers of the solar module, by the address of each
    block's first register, or the error reading it. Read with a single
    attempt, as a controller without the module may not answer."""
    blocks: dict[str, list[int] | str] = {}
    for address, count in SOLAR_MODULE_BLOCKS:
        try:
            blocks[str(address)] = await read_registers(
                coordinator.unit, "holding", address, count, attempts=1
            )
        except ModbusError as err:
            blocks[str(address)] = f"{type(err).__name__}: {err}"
            if address == SOLAR_MODULE_BLOCKS[0][0]:
                break
    return blocks


async def _async_ventilation_module_registers(
    coordinator: HovalModbusCoordinator, entry: HovalConfigEntry
) -> dict[str, dict[str, list[int] | str]]:
    """The raw registers of the ventilation modules found, by UnitId and
    the address of each block's first register, or the error reading it.
    Without a module found, the extract air temperature of each possible one
    (which the module is found by), to tell why. Read with a single attempt,
    as a controller without the module may not answer."""

    async def read(address: int, count: int) -> list[int] | str:
        try:
            return await read_registers(
                coordinator.unit, "holding", address, count, attempts=1
            )
        except ModbusError as err:
            return f"{type(err).__name__}: {err}"

    found = found_ventilation_modules(entry.options)
    if not found:
        return {
            str(module.unit_id): {
                str(module.probe_reg.address): await read(module.probe_reg.address, 1)
            }
            for module in VENTILATION_MODULES.values()
        }
    blocks: dict[str, dict[str, list[int] | str]] = {}
    for module in found:
        blocks[str(module.unit_id)] = {
            str(address): await read(address, VENTILATION_BLOCK_SIZE)
            for address in (module.block_address, module.air_quality_block_address)
        }
    return blocks


def _redact_entity_ids(options: dict[str, Any]) -> dict[str, Any]:
    return {
        key: (REDACTED if key.endswith("entity_id") and value else value)
        for key, value in options.items()
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: HovalConfigEntry
) -> dict[str, Any]:
    integration = await async_get_integration(hass, DOMAIN)
    coordinator = entry.runtime_data

    return {
        "integration_version": integration.version,
        "home_assistant_version": HA_VERSION,
        "config_entry": {
            "title": REDACTED,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": _redact_entity_ids(dict(entry.options)),
        },
        "device_id": entry.data.get(CONF_DEVICE_ID),
        "last_update_success": coordinator.last_update_success,
        "register_values": dict(coordinator.data or {}),
        "solar_module_registers": await _async_solar_module_registers(coordinator),
        "ventilation_module_registers": await _async_ventilation_module_registers(
            coordinator, entry
        ),
        "room_temp_writers": {
            key: writer.as_diagnostics()
            for key, writer in coordinator.room_temp_writers.items()
        },
    }
