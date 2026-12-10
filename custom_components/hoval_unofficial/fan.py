"""Fan entities: the ventilation units of the ventilation modules (HomeVent)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    VENTILATION_DEFAULT_PRESET,
    VENTILATION_MODE_CONSTANT,
    VENTILATION_MODE_ECO,
    VENTILATION_MODE_STANDBY,
    VENTILATION_MODE_TO_PRESET,
    VENTILATION_MODULATION_MIN,
    VENTILATION_PRESET_TO_MODE,
    VENTILATION_PRESETS,
    RegisterDef,
    VentilationModule,
    found_ventilation_modules,
)
from .coordinator import HovalConfigEntry, HovalModbusCoordinator
from .entity import HovalEntity, ventilation_device_info

_LOGGER = logging.getLogger(__name__)

# A mode or airflow written is shown right away and kept until the
# controller reports it, at most this long (as for the heating circuits).
CHANGE_CONFIRMATION_TIMEOUT = timedelta(seconds=90)
ATTR_MODE_CHANGE_PENDING = "mode_change_pending"
ATTR_PERCENTAGE_CHANGE_PENDING = "percentage_change_pending"
# The program the fan returns to when it is turned on; kept across restarts.
ATTR_LAST_PROGRAM = "last_program"
ATTR_RAW_MODE = "raw_mode"

# The modes with an airflow of their own, by mode.
_SPEED_MODES = (VENTILATION_MODE_CONSTANT, VENTILATION_MODE_ECO)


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
            HovalVentilationFan(coordinator, entry, module)
            for module in found_ventilation_modules(entry.options)
        ],
    )


class HovalVentilationFan(HovalEntity, FanEntity, RestoreEntity):
    """A ventilation unit: off is "Standby", the presets are the controller's
    other operating modes (week 1, week 2, constant, eco).

    The airflow (percentage) can only be set in "Constant" and "Eco", each of
    which has its own (15-100 %); in the other modes the fan doesn't offer
    it. A percentage below 15 is raised to 15, 0 turns the fan off. Turning
    the fan on without a preset returns to the program active before; with a
    percentage, to "Constant" unless that program has an airflow of its own.
    """

    # The device's main entity, named after it.
    _attr_name = None
    _attr_translation_key = "ventilation"
    _attr_preset_modes = VENTILATION_PRESETS

    def __init__(
        self,
        coordinator: HovalModbusCoordinator,
        entry: ConfigEntry,
        module: VentilationModule,
    ) -> None:
        super().__init__(
            coordinator,
            entry,
            context=[
                module.mode_reg.key,
                module.normal_modulation_reg.key,
                module.eco_modulation_reg.key,
            ],
            device_info=ventilation_device_info(coordinator.hass, entry, module.unit_id),
        )
        self._module = module
        self._attr_unique_id = f"{entry.entry_id}_{module.mode_reg.key}"
        self._last_preset = VENTILATION_DEFAULT_PRESET
        self._pending_mode: int | None = None
        self._pending_mode_since: datetime | None = None
        # The airflow register written and the value, until confirmed.
        self._pending_speed: tuple[RegisterDef, int] | None = None
        self._pending_speed_since: datetime | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            last = last_state.attributes.get(ATTR_LAST_PROGRAM)
            if last in VENTILATION_PRESETS:
                self._last_preset = last

    def _speed_reg(self, mode: int | None) -> RegisterDef | None:
        """The airflow register of a mode, if it has one."""
        if mode == VENTILATION_MODE_CONSTANT:
            return self._module.normal_modulation_reg
        if mode == VENTILATION_MODE_ECO:
            return self._module.eco_modulation_reg
        return None

    def _expire_pending(self) -> None:
        now = dt_util.utcnow()
        if (
            self._pending_mode_since is not None
            and now - self._pending_mode_since > CHANGE_CONFIRMATION_TIMEOUT
        ):
            _LOGGER.warning(
                "%s: the controller didn't confirm the mode %s within %s, showing "
                "the mode it reports instead",
                self._module.mode_reg.key,
                self._pending_mode,
                CHANGE_CONFIRMATION_TIMEOUT,
            )
            self._pending_mode = None
            self._pending_mode_since = None
        if (
            self._pending_speed is not None
            and self._pending_speed_since is not None
            and now - self._pending_speed_since > CHANGE_CONFIRMATION_TIMEOUT
        ):
            _LOGGER.warning(
                "%s: the controller didn't confirm %s within %s, showing the "
                "value it reports instead",
                self._pending_speed[0].key,
                self._pending_speed[1],
                CHANGE_CONFIRMATION_TIMEOUT,
            )
            self._pending_speed = None
            self._pending_speed_since = None

    def _mode(self) -> int | None:
        """The mode: the one written until the controller confirms it,
        otherwise the one it reports."""
        self._expire_pending()
        if self._pending_mode is not None:
            return self._pending_mode
        raw_mode = self.coordinator.data.get(self._module.mode_reg.key)
        return None if raw_mode is None else int(raw_mode)

    @callback
    def _handle_coordinator_update(self) -> None:
        raw_mode = self.coordinator.data.get(self._module.mode_reg.key)
        if raw_mode is not None:
            if self._pending_mode == int(raw_mode):
                self._pending_mode = None
                self._pending_mode_since = None
            if self._pending_mode is None and int(raw_mode) in VENTILATION_MODE_TO_PRESET:
                self._last_preset = VENTILATION_MODE_TO_PRESET[int(raw_mode)]
        if self._pending_speed is not None:
            reg, value = self._pending_speed
            if self.coordinator.data.get(reg.key) == value:
                self._pending_speed = None
                self._pending_speed_since = None
        self._expire_pending()
        super()._handle_coordinator_update()

    @property
    def available(self) -> bool:
        return (
            super().available
            and self.coordinator.data.get(self._module.mode_reg.key) is not None
        )

    @property
    def supported_features(self) -> FanEntityFeature:
        """The airflow only in the modes that have one of their own."""
        features = (
            FanEntityFeature.TURN_ON
            | FanEntityFeature.TURN_OFF
            | FanEntityFeature.PRESET_MODE
        )
        if self._speed_reg(self._mode()) is not None:
            features |= FanEntityFeature.SET_SPEED
        return features

    @property
    def is_on(self) -> bool | None:
        mode = self._mode()
        return None if mode is None else mode != VENTILATION_MODE_STANDBY

    @property
    def preset_mode(self) -> str | None:
        mode = self._mode()
        return None if mode is None else VENTILATION_MODE_TO_PRESET.get(mode)

    @property
    def percentage(self) -> int | None:
        reg = self._speed_reg(self._mode())
        if reg is None:
            return None
        if self._pending_speed is not None and self._pending_speed[0] is reg:
            return self._pending_speed[1]
        value = self.coordinator.data.get(reg.key)
        return None if value is None else int(value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        raw_mode = self.coordinator.data.get(self._module.mode_reg.key)
        return {
            ATTR_LAST_PROGRAM: self._last_preset,
            ATTR_MODE_CHANGE_PENDING: self._pending_mode is not None,
            ATTR_PERCENTAGE_CHANGE_PENDING: self._pending_speed is not None,
            ATTR_RAW_MODE: None if raw_mode is None else int(raw_mode),
        }

    async def _async_write_mode(self, mode: int) -> None:
        if mode in VENTILATION_MODE_TO_PRESET:
            self._last_preset = VENTILATION_MODE_TO_PRESET[mode]
        self._pending_mode = mode
        self._pending_mode_since = dt_util.utcnow()
        self.async_write_ha_state()
        try:
            await self.coordinator.async_write_value(self._module.mode_reg, mode)
        except UpdateFailed:
            self._pending_mode = None
            self._pending_mode_since = None
            self.async_write_ha_state()
            raise

    async def _async_write_speed(self, reg: RegisterDef, percentage: int) -> None:
        value = int(reg.clamp(max(percentage, VENTILATION_MODULATION_MIN)))
        self._pending_speed = (reg, value)
        self._pending_speed_since = dt_util.utcnow()
        self.async_write_ha_state()
        try:
            await self.coordinator.async_write_value(reg, value)
        except UpdateFailed:
            self._pending_speed = None
            self._pending_speed_since = None
            self.async_write_ha_state()
            raise

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage == 0:
            await self.async_turn_off()
            return
        reg = self._speed_reg(self._mode())
        if reg is None:
            # Backstop for calls not going through the frontend, which only
            # offers the airflow in these modes.
            raise ServiceValidationError(
                "The airflow can only be set in the presets constant and eco.",
                translation_domain=DOMAIN,
                translation_key="ventilation_airflow_not_settable",
            )
        await self._async_write_speed(reg, percentage)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        await self._async_write_mode(VENTILATION_PRESET_TO_MODE[preset_mode])

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        if percentage == 0:
            await self.async_turn_off()
            return
        if preset_mode is None:
            preset_mode = (self.is_on and self.preset_mode) or self._last_preset
            if (
                percentage is not None
                and VENTILATION_PRESET_TO_MODE[preset_mode] not in _SPEED_MODES
            ):
                preset_mode = VENTILATION_MODE_TO_PRESET[VENTILATION_MODE_CONSTANT]
        mode = VENTILATION_PRESET_TO_MODE[preset_mode]
        if self._mode() != mode:
            await self._async_write_mode(mode)
        if percentage is not None:
            reg = self._speed_reg(mode)
            if reg is None:
                raise ServiceValidationError(
                    "The airflow can only be set in the presets constant and eco.",
                    translation_domain=DOMAIN,
                    translation_key="ventilation_airflow_not_settable",
                )
            await self._async_write_speed(reg, percentage)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_write_mode(VENTILATION_MODE_STANDBY)
