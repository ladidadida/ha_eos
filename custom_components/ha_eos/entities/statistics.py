"""Costs, revenues and savings."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)

from ..bridge.coordinator import DeviceKind, EosCoordinator
from ..bridge.statistics import GRID, EosStatistics
from ..domain.pricing import Counter
from ..domain.site import Vehicle
from .base import EosDeviceEntity, EosEntity


@dataclass(frozen=True, kw_only=True)
class EosStatisticDescription(SensorEntityDescription):
    value_fn: Callable[[EosStatistics, Counter | None], float | None]
    per_kwh: bool = False


def _rounded(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


GRID_STATISTICS: tuple[EosStatisticDescription, ...] = (
    EosStatisticDescription(
        key="grid_cost",
        translation_key="grid_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda s, c: _rounded(c.total_cost + c.cost) if c else None,
    ),
    EosStatisticDescription(
        key="savings",
        translation_key="savings",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda s, c: _rounded(c.savings(s.market_price_today)) if c else None,
    ),
    EosStatisticDescription(
        key="savings_today",
        translation_key="savings_today",
        device_class=SensorDeviceClass.MONETARY,
        value_fn=lambda s, c: _rounded(c.savings_today(s.market_price_today)) if c else None,
    ),
    EosStatisticDescription(
        key="price_paid_today",
        translation_key="price_paid_today",
        per_kwh=True,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s, c: _rounded(c.average_price_today, 4) if c else None,
    ),
    EosStatisticDescription(
        key="market_price_today",
        translation_key="market_price_today",
        per_kwh=True,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s, c: _rounded(s.market_price_today, 4),
    ),
)


FEED_IN_STATISTICS = (
    EosStatisticDescription(
        key="feed_in_revenue",
        translation_key="feed_in_revenue",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda s, c: _rounded(s.state.feed_in_revenue),
    ),
)


VEHICLE_STATISTICS: tuple[EosStatisticDescription, ...] = (
    EosStatisticDescription(
        key="charging_cost",
        translation_key="charging_cost",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda s, c: _rounded(c.total_cost + c.cost) if c else None,
    ),
    EosStatisticDescription(
        key="charging_savings",
        translation_key="charging_savings",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda s, c: _rounded(c.savings(s.market_price_today)) if c else None,
    ),
    EosStatisticDescription(
        key="average_charging_price",
        translation_key="average_charging_price",
        per_kwh=True,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s, c: _rounded(c.average_price, 4) if c else None,
    ),
)


class _StatisticMixin(SensorEntity):
    entity_description: EosStatisticDescription
    _statistics: EosStatistics
    _counter: str | None

    def _setup_statistic(
        self, statistics: EosStatistics, description: EosStatisticDescription, counter: str | None
    ) -> None:
        self.entity_description = description
        self._statistics = statistics
        self._counter = counter
        currency = statistics.hass.config.currency
        self._attr_native_unit_of_measurement = (
            f"{currency}/kWh" if description.per_kwh else currency
        )

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> float | None:
        counter = self._statistics.state.counters.get(self._counter) if self._counter else None
        return self.entity_description.value_fn(self._statistics, counter)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._statistics.async_add_listener(self.async_write_ha_state))


class EosStatisticSensor(_StatisticMixin, EosEntity):
    def __init__(
        self,
        coordinator: EosCoordinator,
        statistics: EosStatistics,
        description: EosStatisticDescription,
    ) -> None:
        EosEntity.__init__(self, coordinator, description.key)
        self._setup_statistic(statistics, description, GRID)


class EosVehicleStatisticSensor(_StatisticMixin, EosDeviceEntity):
    def __init__(
        self,
        coordinator: EosCoordinator,
        statistics: EosStatistics,
        vehicle: Vehicle,
        description: EosStatisticDescription,
    ) -> None:
        EosDeviceEntity.__init__(
            self, coordinator, vehicle.device_id, vehicle.name, DeviceKind.VEHICLE, description.key
        )
        self._setup_statistic(statistics, description, vehicle.device_id)
