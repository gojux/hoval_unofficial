"""Binary sensor entities: whether the heating circuits' pumps run."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CIRCUIT_PUMP_REGISTERS, HeatingCircuit, present_circuits
from .coordinator import HovalConfigEntry, HovalModbusCoordinator
from .entity import HovalEntity

# No limit on updates and actions of this platform running at the same
# time.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HovalConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    coordinator.add_entities(
        async_add_entities,
        [
            HovalCircuitPumpBinarySensor(coordinator, entry, hc)
            for hc in present_circuits(entry.options)
        ],
    )


class HovalCircuitPumpBinarySensor(HovalEntity, BinarySensorEntity):
    """Whether a heating circuit's pump runs. Disabled by default."""

    _attr_translation_key = "circuit_pump"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        heating_circuit: HeatingCircuit,
    ) -> None:
        reg = CIRCUIT_PUMP_REGISTERS[heating_circuit.key]
        super().__init__(coordinator, entry, context=[reg.key])
        self._reg = reg
        self._attr_unique_id = f"{entry.entry_id}_{reg.key}"
        self._attr_translation_placeholders = {
            "circuit": heating_circuit.key.removeprefix("heating_circuit_")
        }
        self._attr_entity_registry_enabled_default = reg.enabled_default

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.data.get(self._reg.key)
        return None if value is None else bool(value)
