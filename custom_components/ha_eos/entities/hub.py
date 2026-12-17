"""Entities of the EOS hub: plan status, prices, runs and fallback."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.components.button import ButtonEntity
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.util import dt as dt_util

from ..bridge.coordinator import EosCoordinator, EosData
from ..bridge.executor import EosExecutor
from ..bridge.runtime import EosConfigEntry
from .base import EosEntity, StateType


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
        value_fn=lambda data, now: len(data.native.warnings) if data.native else None,
        attrs_fn=_warnings_attrs,
    ),
    EosSensorDescription(
        key="version",
        translation_key="version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data, now: data.health.version,
    ),
)


class EosRunSensor(EosEntity, SensorEntity):
    """Time of the last optimization run triggered by the integration and its outcome."""

    _attr_translation_key = "last_run"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, entry: EosConfigEntry) -> None:
        super().__init__(entry.runtime_data.coordinator, "last_run")
        self._runner = entry.runtime_data.runner

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runner.async_add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> datetime | None:
        result = self._runner.last_result
        return result.at if result else None

    @property
    def extra_state_attributes(self) -> Mapping[str, Any]:
        result = self._runner.last_result
        return {
            "success": None if result is None else result.error is None,
            "error": result.error if result else None,
            "reason": result.reason if result else None,
        }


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


class EosFallbackSensor(EosEntity, BinarySensorEntity):
    """On while a device has no valid command and runs, or would run, its fallback."""

    _attr_translation_key = "fallback_active"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: EosCoordinator, executor: EosExecutor) -> None:
        super().__init__(coordinator, "fallback_active")
        self._executor = executor

    @property
    def available(self) -> bool:
        return True

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._executor.async_add_listener(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        return bool(self._executor.without_plan)

    @property
    def extra_state_attributes(self) -> Mapping[str, Any]:
        return {
            "devices": sorted(self._executor.without_plan),
            "controlled": sorted(self._executor.fallback_names),
        }


class OptimizeButton(EosEntity, ButtonEntity):
    _attr_translation_key = "optimize"

    def __init__(self, entry: EosConfigEntry) -> None:
        super().__init__(entry.runtime_data.coordinator, "optimize")
        self._runner = entry.runtime_data.runner

    async def async_press(self) -> None:
        await self._runner.async_run("button")
