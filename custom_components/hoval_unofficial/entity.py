"""Base of the integration's entities."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    buffer_module_device_translation,
    buffer_module_key,
    module_model_id,
    solar_device_placeholders,
    solar_module_key,
    ventilation_device_placeholders,
    ventilation_module_key,
)
from .coordinator import HovalModbusCoordinator


MANUFACTURER = "Hoval (Modbus)"
INSTALLATION_MODEL = "Heat Pump Controller"


def installation_device_info(entry: ConfigEntry) -> DeviceInfo:
    """The device of the controller: every entity of an entry belongs to it,
    except those of a module with its own UnitId (see module_device_info)."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer=MANUFACTURER,
        model=INSTALLATION_MODEL,
    )


def module_device_identifier(entry: ConfigEntry, module: str) -> str:
    """The device identifier of a module, e.g. "solar_module_65" or
    "buffer_module_143" (see buffer_module_key)."""
    return f"{entry.entry_id}_{module}"


def installation_device(hass: HomeAssistant, entry: ConfigEntry) -> dr.DeviceEntry:
    """The controller's device, registered if it isn't yet, so a module's
    device can be connected through it and named after it."""
    # The same fields as installation_device_info; a DeviceInfo isn't
    # unpacked, as Home Assistant no longer takes it as a mapping.
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer=MANUFACTURER,
        model=INSTALLATION_MODEL,
    )


def module_device_info(
    hass: HomeAssistant,
    entry: ConfigEntry,
    module: str,
    translation_key: str,
    model: str,
    model_id: str,
    placeholders: dict[str, str] | None = None,
) -> DeviceInfo:
    """The device of a module with its own UnitId on the controller's bus,
    such as a buffer or solar module, connected through the controller. It
    is named after the controller's device, as the user named it, and the
    module, e.g. "<controller's device> Solar module", with further
    `placeholders` of its translation. Home Assistant sets the name again on
    every start, so it follows a renamed controller after a reload; a name
    the user gave the module's device stays. `model_id` tells which module
    it is (see module_model_id)."""
    installation = installation_device(hass, entry)
    return DeviceInfo(
        identifiers={(DOMAIN, module_device_identifier(entry, module))},
        translation_key=translation_key,
        translation_placeholders={
            "installation": installation.name_by_user or installation.name or entry.title,
            **(placeholders or {}),
        },
        manufacturer=MANUFACTURER,
        model=model,
        model_id=model_id,
        via_device_id=installation.id,
    )


def buffer_module_device_info(
    hass: HomeAssistant, entry: ConfigEntry, unit_id: int
) -> DeviceInfo:
    """The device of a buffer module (PS), by its UnitId."""
    return module_device_info(
        hass,
        entry,
        buffer_module_key(unit_id),
        buffer_module_device_translation(entry.options, unit_id),
        "Buffer module",
        module_model_id("PS", unit_id),
    )


def solar_module_device_info(
    hass: HomeAssistant, entry: ConfigEntry, unit_id: int
) -> DeviceInfo:
    """The device of a solar module (SOL), by its UnitId; numbered if there
    are several."""
    return module_device_info(
        hass,
        entry,
        solar_module_key(unit_id),
        "solar_module",
        "Solar module",
        module_model_id("SOL", unit_id),
        solar_device_placeholders(entry.options, unit_id),
    )


def ventilation_device_info(
    hass: HomeAssistant, entry: ConfigEntry, unit_id: int
) -> DeviceInfo:
    """The device of a ventilation module (HV, HomeVent), by its UnitId;
    numbered if there are several."""
    return module_device_info(
        hass,
        entry,
        ventilation_module_key(unit_id),
        "ventilation",
        "Ventilation module",
        module_model_id("HV", unit_id),
        ventilation_device_placeholders(entry.options, unit_id),
    )


class HovalEntity(CoordinatorEntity[HovalModbusCoordinator]):
    """An entity fed by the coordinator, named in the context of its device:
    the installation's, unless another one is given."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        context: Any = None,
        device_info: DeviceInfo | None = None,
    ) -> None:
        super().__init__(coordinator, context=context)
        self._attr_device_info = device_info or installation_device_info(entry)
