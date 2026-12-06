"""Base of the integration's entities."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HovalModbusCoordinator


def installation_device_info(entry: ConfigEntry) -> DeviceInfo:
    """The device all entities of an entry belong to."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Hoval (Modbus)",
        model="Heat Pump Controller",
    )


class HovalEntity(CoordinatorEntity[HovalModbusCoordinator]):
    """An entity fed by the coordinator, named in the context of the
    installation's device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        context: Any = None,
    ) -> None:
        super().__init__(coordinator, context=context)
        self._attr_device_info = installation_device_info(entry)
