"""Sensors for plan, solution and status of EOS."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from eos_client import Instruction

from . import EosConfigEntry
from .coordinator import DeviceKind, EosCoordinator, EosData
from .entity import EosDeviceEntity, EosEntity

PARALLEL_UPDATES = 0

StateType = str | int | float | datetime | None


@dataclass(frozen=True, kw_only=True)
class EosSensorDescription(SensorEntityDescription):
    value_fn: Callable[[EosData, datetime], StateType]
    attrs_fn: Callable[[EosData, datetime], Mapping[str, Any] | None] = lambda data, now: None
    currency_unit: str | None = None


def _price(data: EosData, now: datetime, key: str) -> float | None:
    slot = data.solution.prediction_at(now) if data.solution else None
    return slot.values.get(key) if slot else None


def _warnings_attrs(data: EosData, now: datetime) -> Mapping[str, Any]:
    warnings = data.native.warnings if data.native else ()
    return {
        "warnings": [
            {"code": w.code, "message": w.message, "devices": list(w.devices)} for w in warnings
        ]
    }


HUB_SENSORS: tuple[EosSensorDescription, ...] = (
    EosSensorDescription(
        key="last_optimization",
        translation_key="last_optimization",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda data, now: data.plan.generated_at if data.plan else None,
    ),
    EosSensorDescription(
        key="plan_valid_until",
        translation_key="plan_valid_until",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda data, now: data.plan.valid_until if data.plan else None,
    ),
    EosSensorDescription(
        key="planned_costs",
        translation_key="planned_costs",
        device_class=SensorDeviceClass.MONETARY,
        currency_unit="{currency}",
        value_fn=lambda data, now: data.solution.total_costs if data.solution else None,
    ),
    EosSensorDescription(
        key="planned_revenues",
        translation_key="planned_revenues",
        device_class=SensorDeviceClass.MONETARY,
        currency_unit="{currency}",
        value_fn=lambda data, now: data.solution.total_revenues if data.solution else None,
    ),
    EosSensorDescription(
        key="electricity_price",
        translation_key="electricity_price",
        currency_unit="{currency}/kWh",
        suggested_display_precision=4,
        value_fn=lambda data, now: _price(data, now, "elec_price_amt_kwh"),
    ),
    EosSensorDescription(
        key="feed_in_tariff",
        translation_key="feed_in_tariff",
        currency_unit="{currency}/kWh",
        suggested_display_precision=4,
        value_fn=lambda data, now: _price(data, now, "feed_in_tariff_amt_kwh"),
    ),
    EosSensorDescription(
        key="warnings",
        translation_key="warnings",
        value_fn=lambda data, now: len(data.native.warnings) if data.native else 0,
        attrs_fn=_warnings_attrs,
    ),
    EosSensorDescription(
        key="version",
        translation_key="version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data, now: data.health.version,
    ),
)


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


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(EosSensor(coordinator, description) for description in HUB_SENSORS)

    known: set[str] = set()

    @callback
    def add_devices() -> None:
        new = {
            device_id: kind
            for device_id, kind in coordinator.data.devices.items()
            if device_id not in known
        }
        if not new:
            return
        known.update(new)
        async_add_entities(
            EosDeviceSensor(coordinator, device_id, kind, description)
            for device_id, kind in new.items()
            for description in DEVICE_SENSORS
            if description.kinds is None or kind in description.kinds
        )

    add_devices()
    entry.async_on_unload(coordinator.async_add_listener(add_devices))


class EosSensor(EosEntity, SensorEntity):
    entity_description: EosSensorDescription
    _unrecorded_attributes = frozenset({"warnings"})

    def __init__(self, coordinator: EosCoordinator, description: EosSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        if description.currency_unit is not None:
            self._attr_native_unit_of_measurement = description.currency_unit.format(
                currency=coordinator.hass.config.currency
            )

    @property
    def native_value(self) -> StateType:
        return self.entity_description.value_fn(self.coordinator.data, dt_util.now())

    @property
    def extra_state_attributes(self) -> Mapping[str, Any] | None:
        return self.entity_description.attrs_fn(self.coordinator.data, dt_util.now())


class EosDeviceSensor(EosDeviceEntity, SensorEntity):
    entity_description: EosDeviceSensorDescription
    _unrecorded_attributes = frozenset({"schedule"})

    def __init__(
        self,
        coordinator: EosCoordinator,
        device_id: str,
        kind: DeviceKind,
        description: EosDeviceSensorDescription,
    ) -> None:
        super().__init__(coordinator, device_id, kind, description.key)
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
