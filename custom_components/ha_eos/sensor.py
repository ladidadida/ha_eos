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
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfElectricCurrent, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from eos_client import Instruction

from .bridge.coordinator import DeviceKind, EosCoordinator, EosData
from .bridge.runner import EosRunner
from .bridge.runtime import EosConfigEntry
from .bridge.statistics import GRID, EosStatistics
from .domain.commands import (
    BatteryCommand,
    VehicleCommand,
    WallboxCommand,
    battery_command,
    vehicle_command,
    wallbox_command,
)
from .domain.pricing import Counter
from .domain.site import Vehicle
from .domain.targets import ChargeTarget, next_target
from .entities.base import EosDeviceEntity, EosEntity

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


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    site = entry.runtime_data.site
    async_add_entities(EosSensor(coordinator, description) for description in HUB_SENSORS)
    async_add_entities([EosRunSensor(entry)])
    statistics = entry.runtime_data.statistics
    if GRID in statistics.counted:
        async_add_entities(EosStatisticSensor(coordinator, statistics, d) for d in GRID_STATISTICS)
    if statistics.has_feed_in:
        async_add_entities(
            EosStatisticSensor(coordinator, statistics, d) for d in FEED_IN_STATISTICS
        )
    for device, kind in (
        *((b, DeviceKind.BATTERY) for b in site.batteries),
        *((v, DeviceKind.VEHICLE) for v in site.vehicles),
    ):
        async_add_entities(
            (
                EosDeviceSensor(coordinator, device.device_id, device.name, kind, description)
                for description in DEVICE_SENSORS
                if description.kinds is None or kind in description.kinds
            ),
            config_subentry_id=device.subentry_id,
        )
    for battery in site.batteries:
        async_add_entities(
            (
                EosCommandSensor(
                    coordinator,
                    battery.device_id,
                    battery.name,
                    DeviceKind.BATTERY,
                    description,
                    lambda data, now, battery=battery: battery_command(
                        data.plan, site, battery, now
                    ),
                )
                for description in BATTERY_COMMAND_SENSORS
            ),
            config_subentry_id=battery.subentry_id,
        )
    for vehicle in site.vehicles:
        async_add_entities(
            [EosNextTargetSensor(coordinator, entry.runtime_data.runner, vehicle)],
            config_subentry_id=vehicle.subentry_id,
        )
        if vehicle.device_id in statistics.counted:
            async_add_entities(
                (
                    EosVehicleStatisticSensor(coordinator, statistics, vehicle, d)
                    for d in VEHICLE_STATISTICS
                ),
                config_subentry_id=vehicle.subentry_id,
            )
        async_add_entities(
            (
                EosCommandSensor(
                    coordinator,
                    vehicle.device_id,
                    vehicle.name,
                    DeviceKind.VEHICLE,
                    description,
                    lambda data, now, vehicle=vehicle: vehicle_command(
                        data.plan, site, vehicle, now
                    ),
                )
                for description in VEHICLE_COMMAND_SENSORS
            ),
            config_subentry_id=vehicle.subentry_id,
        )
    for wallbox in site.wallboxes:
        async_add_entities(
            (
                EosCommandSensor(
                    coordinator,
                    wallbox.device_id,
                    wallbox.name,
                    DeviceKind.WALLBOX,
                    description,
                    lambda data, now, wallbox=wallbox: wallbox_command(
                        data.plan, site, wallbox, now
                    ),
                )
                for description in WALLBOX_COMMAND_SENSORS
            ),
            config_subentry_id=wallbox.subentry_id,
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


class EosNextTargetSensor(EosDeviceEntity, SensorEntity):
    """Deadline of the charge target passed to EOS; the target SoC is an attribute."""

    _attr_translation_key = "next_target"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: EosCoordinator, runner: EosRunner, vehicle: Vehicle) -> None:
        super().__init__(
            coordinator, vehicle.device_id, vehicle.name, DeviceKind.VEHICLE, "next_target"
        )
        self._runner = runner
        self._vehicle = vehicle

    @property
    def available(self) -> bool:
        return True

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runner.async_add_listener(self.async_write_ha_state))

    def _target(self) -> ChargeTarget | None:
        targets = self._runner.targets[self.device_id]
        return next_target(self._vehicle, targets, dt_util.now())

    @property
    def native_value(self) -> datetime | None:
        target = self._target()
        return target.at if target else None

    @property
    def extra_state_attributes(self) -> Mapping[str, Any]:
        target = self._target()
        limit = self._runner.targets[self.device_id].charge_limit
        return {
            "state_of_charge": min(target.soc, limit) if target else None,
            "one_off": target.one_off if target else None,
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
