"""Tests of the ventilation modules (HV, HomeVent), of the status entities
of the hot water, the buffer modules and the heating circuits' pumps, and of
the modules' devices."""
from __future__ import annotations

import pytest
from conftest import open_form, set_register, setup_entry, submit
from homeassistant.components.fan import (
    ATTR_PERCENTAGE,
    ATTR_PRESET_MODE,
    DOMAIN as FAN_DOMAIN,
    FanEntityFeature,
)
from homeassistant.const import ATTR_ENTITY_ID, ATTR_SUPPORTED_FEATURES, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hoval_unofficial.const import (
    BUFFER_MODULE_STATUS_REGISTERS,
    BUFFER_MODULE_TEMP_REGISTERS,
    CIRCUIT_PUMP_REGISTERS,
    CONF_VENTILATION_MODULES,
    CONF_VENTILATION_SENSORS,
    DHW_CURRENT_TEMP_REGISTER,
    DHW_STATUS_REGISTER,
    DOMAIN,
    VENTILATION_MODULES,
    VentilationModule,
)

# The ventilation unit of the installation the registers were taken from.
MODULE = VENTILATION_MODULES[520]


def sensor_reg(module: VentilationModule, key: str):
    return next(s.reg for s in module.sensors if s.translation_key == key)


def unique_entity_id(
    hass: HomeAssistant, entry: MockConfigEntry, domain: str, key: str
) -> str | None:
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")


def entry_device(
    hass: HomeAssistant, entry: MockConfigEntry, identifier: str
) -> dr.DeviceEntry:
    """The entry's device with the identifier."""
    return next(
        device
        for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
        if (DOMAIN, identifier) in device.identifiers
    )


def fan_id(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    entity_id = unique_entity_id(hass, entry, "fan", MODULE.mode_reg.key)
    assert entity_id is not None
    return entity_id


def with_module(unit: MockModbusUnit, mode: int = 1) -> None:
    """A ventilation unit at UnitId 520: extract air 21.5 °C, the given mode,
    airflows 60 % (constant) and 30 % (eco), a CO2 sensor."""
    set_register(unit, MODULE.probe_reg, 21.5)
    set_register(unit, MODULE.mode_reg, mode)
    set_register(unit, MODULE.normal_modulation_reg, 60)
    set_register(unit, MODULE.eco_modulation_reg, 30)
    set_register(unit, sensor_reg(MODULE, "ventilation_co2_extract_air"), 820)


async def call(hass: HomeAssistant, service: str, entity_id: str, **data) -> None:
    await hass.services.async_call(
        FAN_DOMAIN, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
    )
    await hass.async_block_till_done()


async def refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_no_ventilation_module(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """Without a plausible extract air temperature no module is found."""
    entry = await setup_entry(hass)
    assert entry.options[CONF_VENTILATION_MODULES] == []
    assert not hass.states.async_entity_ids(FAN_DOMAIN)


async def test_ventilation_module_found(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A module is found at its UnitId, with its fitted CO2 sensor; its
    entities belong to a device of its own."""
    with_module(mock_modbus_unit)
    entry = await setup_entry(hass)
    assert entry.options[CONF_VENTILATION_MODULES] == [520]
    assert entry.options[CONF_VENTILATION_SENSORS] == [
        sensor_reg(MODULE, "ventilation_co2_extract_air").key
    ]

    registry = er.async_get(hass)
    extract_air = unique_entity_id(
        hass, entry, "sensor", sensor_reg(MODULE, "ventilation_extract_air_temp").key
    )
    assert hass.states.get(extract_air).state == "21.5"
    co2 = unique_entity_id(
        hass, entry, "sensor", sensor_reg(MODULE, "ventilation_co2_extract_air").key
    )
    assert float(hass.states.get(co2).state) == 820
    voc = unique_entity_id(
        hass, entry, "sensor", sensor_reg(MODULE, "ventilation_voc_extract_air").key
    )
    assert registry.async_get(voc).disabled
    status = unique_entity_id(hass, entry, "sensor", MODULE.status_reg.key)
    assert hass.states.get(status).state == "off"
    humidity = unique_entity_id(hass, entry, "number", MODULE.humidity_setpoint_reg.key)
    assert not registry.async_get(humidity).disabled
    normal = unique_entity_id(hass, entry, "number", MODULE.normal_modulation_reg.key)
    assert registry.async_get(normal).disabled

    device = dr.async_get(hass).async_get(registry.async_get(fan_id(hass, entry)).device_id)
    assert device.name == "Heat Pump Ventilation"
    assert (device.model, device.model_id) == ("Ventilation module", "HV 8")
    assert device.via_device_id is not None
    assert registry.async_get(extract_air).device_id == device.id


async def test_fan_modes(hass: HomeAssistant, mock_modbus_unit: MockModbusUnit) -> None:
    """The presets are the operating modes; the airflow is only offered in
    "Constant" and "Eco", raised to at least 15 %."""
    with_module(mock_modbus_unit, mode=1)
    entry = await setup_entry(hass)
    fan = fan_id(hass, entry)

    state = hass.states.get(fan)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_PRESET_MODE] == "week1"
    assert not state.attributes[ATTR_SUPPORTED_FEATURES] & FanEntityFeature.SET_SPEED
    with pytest.raises(HomeAssistantError):
        await call(hass, "set_percentage", fan, percentage=50)
    assert mock_modbus_unit.holding[MODULE.normal_modulation_reg.address] == 60

    await call(hass, "set_preset_mode", fan, preset_mode="constant")
    assert mock_modbus_unit.holding[MODULE.mode_reg.address] == 4
    state = hass.states.get(fan)
    assert state.attributes[ATTR_SUPPORTED_FEATURES] & FanEntityFeature.SET_SPEED
    assert state.attributes[ATTR_PERCENTAGE] == 60

    await call(hass, "set_percentage", fan, percentage=10)
    assert mock_modbus_unit.holding[MODULE.normal_modulation_reg.address] == 15
    assert hass.states.get(fan).attributes[ATTR_PERCENTAGE] == 15

    await call(hass, "set_preset_mode", fan, preset_mode="eco")
    assert hass.states.get(fan).attributes[ATTR_PERCENTAGE] == 30
    await call(hass, "set_percentage", fan, percentage=40)
    assert mock_modbus_unit.holding[MODULE.eco_modulation_reg.address] == 40
    assert mock_modbus_unit.holding[MODULE.normal_modulation_reg.address] == 15


async def test_fan_on_off(hass: HomeAssistant, mock_modbus_unit: MockModbusUnit) -> None:
    """Off is standby; on returns to the program active before, with a
    percentage to "Constant" unless that program has an airflow."""
    with_module(mock_modbus_unit, mode=2)
    entry = await setup_entry(hass)
    fan = fan_id(hass, entry)

    await call(hass, "turn_off", fan)
    assert mock_modbus_unit.holding[MODULE.mode_reg.address] == 0
    assert hass.states.get(fan).state == STATE_OFF
    await call(hass, "turn_on", fan)
    assert mock_modbus_unit.holding[MODULE.mode_reg.address] == 2

    await call(hass, "turn_off", fan)
    await call(hass, "turn_on", fan, percentage=70)
    assert mock_modbus_unit.holding[MODULE.mode_reg.address] == 4
    assert mock_modbus_unit.holding[MODULE.normal_modulation_reg.address] == 70

    await call(hass, "set_percentage", fan, percentage=0)
    assert mock_modbus_unit.holding[MODULE.mode_reg.address] == 0


async def test_fan_unknown_mode(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A mode without a preset shows as on without a preset."""
    with_module(mock_modbus_unit, mode=3)
    entry = await setup_entry(hass)
    state = hass.states.get(fan_id(hass, entry))
    assert state.state == STATE_ON
    assert state.attributes[ATTR_PRESET_MODE] is None
    assert state.attributes["raw_mode"] == 3


async def test_status_entities(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """The hot water status and the pump of each present circuit are offered
    disabled; the buffer status only with a buffer module."""
    module_temp = BUFFER_MODULE_TEMP_REGISTERS[143][0]
    set_register(mock_modbus_unit, module_temp, 35)
    # Hot water is found by a temperature other than 0.
    set_register(mock_modbus_unit, DHW_CURRENT_TEMP_REGISTER, 45)
    entry = await setup_entry(hass)
    registry = er.async_get(hass)

    dhw = unique_entity_id(hass, entry, "sensor", DHW_STATUS_REGISTER.key)
    assert registry.async_get(dhw).disabled
    pumps = {
        key: unique_entity_id(hass, entry, "binary_sensor", reg.key)
        for key, reg in CIRCUIT_PUMP_REGISTERS.items()
    }
    assert pumps["heating_circuit_1"] is not None
    assert registry.async_get(pumps["heating_circuit_1"]).disabled
    assert pumps["heating_circuit_2"] is None
    buffer_status = {
        unit_id: unique_entity_id(hass, entry, "sensor", reg.key)
        for unit_id, reg in BUFFER_MODULE_STATUS_REGISTERS.items()
    }
    assert buffer_status[142] is None
    assert registry.async_get(buffer_status[143]).disabled


async def test_status_values(hass: HomeAssistant, mock_modbus_unit: MockModbusUnit) -> None:
    """Enabled, the status entities show the controller's codes."""
    set_register(mock_modbus_unit, DHW_CURRENT_TEMP_REGISTER, 45)
    set_register(mock_modbus_unit, DHW_STATUS_REGISTER, 6)
    set_register(mock_modbus_unit, CIRCUIT_PUMP_REGISTERS["heating_circuit_1"], 1)
    entry = await setup_entry(hass)
    registry = er.async_get(hass)
    dhw = unique_entity_id(hass, entry, "sensor", DHW_STATUS_REGISTER.key)
    pump = unique_entity_id(
        hass, entry, "binary_sensor", CIRCUIT_PUMP_REGISTERS["heating_circuit_1"].key
    )
    for entity_id in (dhw, pump):
        registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(dhw).state == "draw_off"
    assert hass.states.get(pump).state == STATE_ON
    set_register(mock_modbus_unit, DHW_STATUS_REGISTER, 11)
    await refresh(hass, entry)
    assert hass.states.get(dhw).state == "unknown"
    assert hass.states.get(dhw).attributes["raw_status_code"] == 11


async def test_module_device_named_after_controller(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A module's device is named after the controller's device as the user
    named it, once the entry is reloaded."""
    set_register(mock_modbus_unit, BUFFER_MODULE_TEMP_REGISTERS[143][0], 35)
    entry = await setup_entry(hass)
    devices = dr.async_get(hass)
    installation = entry_device(hass, entry, entry.entry_id)
    buffer = entry_device(hass, entry, f"{entry.entry_id}_buffer_module_143")
    assert buffer.name == "Heat Pump Buffer"
    assert (buffer.model, buffer.model_id) == ("Buffer module", "PS 15")

    devices.async_update_device(installation.id, name_by_user="Hoval Twin 22")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert devices.async_get(buffer.id).name == "Hoval Twin 22 Buffer"


async def test_new_module_device_gets_controller_area(
    hass: HomeAssistant, mock_modbus_unit: MockModbusUnit
) -> None:
    """A module found later is put into the controller's area; taken out of
    it, it stays out."""
    entry = await setup_entry(hass)
    devices = dr.async_get(hass)
    area = ar.async_get(hass).async_create("Heizungsraum")
    installation = entry_device(hass, entry, entry.entry_id)
    devices.async_update_device(installation.id, area_id=area.id)

    set_register(mock_modbus_unit, BUFFER_MODULE_TEMP_REGISTERS[143][0], 35)
    result = await open_form(hass, entry, "experimental")
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    buffer = entry_device(hass, entry, f"{entry.entry_id}_buffer_module_143")
    assert buffer.area_id == area.id

    devices.async_update_device(buffer.id, area_id=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert devices.async_get(buffer.id).area_id is None
