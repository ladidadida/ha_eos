"""What the active plan gives each device: modes, states of charge and setpoints."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import PERCENTAGE, UnitOfElectricCurrent, UnitOfPower
from homeassistant.util import dt as dt_util

from eos_client import Instruction

from ..bridge.coordinator import DeviceKind, EosCoordinator, EosData
from ..domain.commands import BatteryCommand, VehicleCommand, WallboxCommand
from .base import EosDeviceEntity, StateType


@dataclass(frozen=True, kw_only=True)
class EosDeviceSensorDescription(SensorEntityDescription):
    value_fn: Callable[[EosData, str, datetime], StateType]
    attrs_fn: Callable[[EosData, str, datetime], Mapping[str, Any] | None] = (
        lambda data, device_id, now: None
    )
    kinds: frozenset[DeviceKind] | None = None


def _active(data: EosData, device_id: str, now: datetime) -> Instruction | None:
    return data.plan.active_instructions(now).get(device_id) if data.plan else None


def _mode(data: EosData, device_id: str, now: datetime) -> str | None:
    instruction = _active(data, device_id, now)
    return instruction.operation_mode_id if instruction else None


def _factor(data: EosData, device_id: str, now: datetime) -> float | None:
    instruction = _active(data, device_id, now)
    if instruction is None or instruction.operation_mode_factor is None:
        return None
    return round(instruction.operation_mode_factor * 100, 1)


def _soc(data: EosData, device_id: str, now: datetime) -> float | None:
    slot = data.solution.solution_at(now) if data.solution else None
    value = slot.values.get(f"{device_id}_soc_factor") if slot else None
    return None if value is None else round(value * 100, 1)


def _next_change(data: EosData, device_id: str, now: datetime) -> datetime | None:
    upcoming = data.plan.upcoming_instructions(device_id, now) if data.plan else []
    return upcoming[0].execution_time if upcoming else None


def _next_change_attrs(data: EosData, device_id: str, now: datetime) -> Mapping[str, Any]:
    upcoming = data.plan.upcoming_instructions(device_id, now) if data.plan else []
    return {
        "operation_mode": upcoming[0].operation_mode_id if upcoming else None,
        "operation_mode_factor": upcoming[0].operation_mode_factor if upcoming else None,
        "schedule": [
            {
                "start": i.execution_time.isoformat(),
                "operation_mode": i.operation_mode_id,
                "operation_mode_factor": i.operation_mode_factor,
            }
            for i in upcoming
        ],
    }


DEVICE_SENSORS: tuple[EosDeviceSensorDescription, ...] = (
    EosDeviceSensorDescription(
        key="operation_mode",
        translation_key="operation_mode",
        value_fn=_mode,
    ),
    EosDeviceSensorDescription(
        key="operation_mode_factor",
        translation_key="operation_mode_factor",
        native_unit_of_measurement=PERCENTAGE,
        value_fn=_factor,
    ),
    EosDeviceSensorDescription(
        key="planned_soc",
        translation_key="planned_soc",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        kinds=frozenset({DeviceKind.BATTERY, DeviceKind.VEHICLE}),
        value_fn=_soc,
    ),
    EosDeviceSensorDescription(
        key="next_change",
        translation_key="next_change",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_next_change,
        attrs_fn=_next_change_attrs,
    ),
)


type CommandFn[T] = Callable[[EosData, datetime], T | None]


@dataclass(frozen=True, kw_only=True)
class EosCommandSensorDescription[T](SensorEntityDescription):
    value_fn: Callable[[T], float | None]
    device_class: SensorDeviceClass | None = SensorDeviceClass.POWER
    native_unit_of_measurement: str | None = UnitOfPower.WATT


BATTERY_COMMAND_SENSORS: tuple[EosCommandSensorDescription[BatteryCommand], ...] = (
    EosCommandSensorDescription(
        key="planned_grid_charge_power",
        translation_key="planned_grid_charge_power",
        value_fn=lambda command: command.grid_charge_power_w,
    ),
    EosCommandSensorDescription(
        key="planned_discharge_limit",
        translation_key="planned_discharge_limit",
        value_fn=lambda command: command.discharge_limit_w,
    ),
    EosCommandSensorDescription(
        key="planned_export_power",
        translation_key="planned_export_power",
        value_fn=lambda command: command.export_power_w,
    ),
)


VEHICLE_COMMAND_SENSORS: tuple[EosCommandSensorDescription[VehicleCommand], ...] = (
    EosCommandSensorDescription(
        key="planned_charge_power",
        translation_key="planned_charge_power",
        value_fn=lambda command: command.charge_power_w,
    ),
)


WALLBOX_COMMAND_SENSORS: tuple[EosCommandSensorDescription[WallboxCommand], ...] = (
    EosCommandSensorDescription(
        key="planned_charge_power",
        translation_key="planned_charge_power",
        value_fn=lambda command: command.power_w,
    ),
    EosCommandSensorDescription(
        key="planned_charging_current",
        translation_key="planned_charging_current",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        value_fn=lambda command: command.current_a,
    ),
    EosCommandSensorDescription(
        key="planned_phases",
        translation_key="planned_phases",
        device_class=None,
        native_unit_of_measurement=None,
        value_fn=lambda command: command.phases,
    ),
)


class EosDeviceSensor(EosDeviceEntity, SensorEntity):
    entity_description: EosDeviceSensorDescription
    _unrecorded_attributes = frozenset({"schedule"})

    def __init__(
        self,
        coordinator: EosCoordinator,
        device_id: str,
        name: str,
        kind: DeviceKind,
        description: EosDeviceSensorDescription,
    ) -> None:
        super().__init__(coordinator, device_id, name, kind, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        return self.entity_description.value_fn(
            self.coordinator.data, self.device_id, dt_util.now()
        )

    @property
    def extra_state_attributes(self) -> Mapping[str, Any] | None:
        return self.entity_description.attrs_fn(
            self.coordinator.data, self.device_id, dt_util.now()
        )


class EosCommandSensor[T](EosDeviceEntity, SensorEntity):
    """A setpoint of the command the active plan gives a device."""

    entity_description: EosCommandSensorDescription[T]

    def __init__(
        self,
        coordinator: EosCoordinator,
        device_id: str,
        name: str,
        kind: DeviceKind,
        description: EosCommandSensorDescription[T],
        command_fn: CommandFn[T],
    ) -> None:
        super().__init__(coordinator, device_id, name, kind, description.key)
        self.entity_description = description
        self._command_fn = command_fn

    @property
    def native_value(self) -> float | None:
        command = self._command_fn(self.coordinator.data, dt_util.now())
        return None if command is None else self.entity_description.value_fn(command)


class EosCommandBinarySensor(EosDeviceEntity, BinarySensorEntity):
    """A switch state of the command the active plan gives a device."""

    def __init__(
        self,
        coordinator: EosCoordinator,
        device_id: str,
        name: str,
        kind: DeviceKind,
        key: str,
        value_fn: Callable[[EosData, datetime], bool | None],
    ) -> None:
        super().__init__(coordinator, device_id, name, kind, key)
        self._attr_translation_key = key
        self._value_fn = value_fn

    @property
    def is_on(self) -> bool | None:
        return self._value_fn(self.coordinator.data, dt_util.now())
