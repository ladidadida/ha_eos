"""Charge targets of vehicles and charging now."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.components.number import NumberEntityDescription, NumberMode, RestoreNumber
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import PERCENTAGE, STATE_ON
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from ..bridge.coordinator import DeviceKind, EosCoordinator
from ..bridge.executor import EosExecutor
from ..bridge.runner import EosRunner
from ..domain.site import Vehicle
from ..domain.targets import ChargeTarget, VehicleTargets, next_target
from .base import EosDeviceEntity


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


class EosTargetSwitch(EosDeviceEntity, SwitchEntity, RestoreEntity):
    """One-off target (turns off once its time has passed) or weekly plan (off pauses it)."""

    def __init__(
        self,
        coordinator: EosCoordinator,
        runner: EosRunner,
        device_id: str,
        name: str,
        key: str,
        attribute: str,
    ) -> None:
        super().__init__(coordinator, device_id, name, DeviceKind.VEHICLE, key)
        self._attr_translation_key = key
        self._runner = runner
        self._attribute = attribute

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return bool(getattr(self._runner.targets[self.device_id], self._attribute))

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            setattr(self._runner.targets[self.device_id], self._attribute, last.state == STATE_ON)
        self.async_on_remove(self._runner.async_add_listener(self.async_write_ha_state))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._runner.async_update_targets(self.device_id, **{self._attribute: True})
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._runner.async_update_targets(self.device_id, **{self._attribute: False})
        self.async_write_ha_state()


@dataclass(frozen=True, kw_only=True)
class EosTargetDescription(NumberEntityDescription):
    attribute: str
    default: float
    value_fn: Callable[[VehicleTargets], float]


TARGETS: tuple[EosTargetDescription, ...] = (
    EosTargetDescription(
        key="charge_limit",
        translation_key="charge_limit",
        attribute="charge_limit",
        default=100.0,
        value_fn=lambda targets: targets.charge_limit,
    ),
    EosTargetDescription(
        key="one_off_soc",
        translation_key="one_off_soc",
        attribute="one_off_soc",
        default=100.0,
        value_fn=lambda targets: targets.one_off_soc,
    ),
)


class EosTargetNumber(EosDeviceEntity, RestoreNumber):
    entity_description: EosTargetDescription
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self,
        coordinator: EosCoordinator,
        runner: EosRunner,
        device_id: str,
        name: str,
        description: EosTargetDescription,
    ) -> None:
        super().__init__(coordinator, device_id, name, DeviceKind.VEHICLE, description.key)
        self.entity_description = description
        self._runner = runner

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> float:
        return self.entity_description.value_fn(self._runner.targets[self.device_id])

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        value = last.native_value if last and last.native_value is not None else None
        targets = self._runner.targets[self.device_id]
        setattr(
            targets,
            self.entity_description.attribute,
            self.entity_description.default if value is None else value,
        )

    async def async_set_native_value(self, value: float) -> None:
        self._runner.async_update_targets(
            self.device_id, **{self.entity_description.attribute: value}
        )
        self.async_write_ha_state()


class EosOneOffDeparture(EosDeviceEntity, DateTimeEntity, RestoreEntity):
    _attr_translation_key = "one_off_departure"

    def __init__(
        self, coordinator: EosCoordinator, runner: EosRunner, device_id: str, name: str
    ) -> None:
        super().__init__(coordinator, device_id, name, DeviceKind.VEHICLE, "one_off_departure")
        self._runner = runner

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> datetime | None:
        return self._runner.targets[self.device_id].one_off_at

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._runner.targets[self.device_id].one_off_at = dt_util.parse_datetime(last.state)

    async def async_set_value(self, value: datetime) -> None:
        self._runner.async_update_targets(self.device_id, one_off_at=value)
        self.async_write_ha_state()


class EosChargeNowSwitch(EosDeviceEntity, SwitchEntity, RestoreEntity):
    """Charge now: on bypasses the plan for the vehicle; or whether it may use the batteries."""

    def __init__(
        self,
        coordinator: EosCoordinator,
        executor: EosExecutor,
        device_id: str,
        name: str,
        key: str,
        attribute: str,
    ) -> None:
        super().__init__(coordinator, device_id, name, DeviceKind.VEHICLE, key)
        self._attr_translation_key = key
        self._executor = executor
        self._attribute = attribute

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return bool(getattr(self._executor.charge_now[self.device_id], self._attribute))

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            setattr(
                self._executor.charge_now[self.device_id], self._attribute, last.state == STATE_ON
            )
        self.async_on_remove(self._executor.async_add_listener(self.async_write_ha_state))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._executor.async_set_charge_now(self.device_id, **{self._attribute: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._executor.async_set_charge_now(self.device_id, **{self._attribute: False})


class EosChargeNowNumber(EosDeviceEntity, RestoreNumber):
    """Target of charge now; the charge limit still applies."""

    _attr_translation_key = "charge_now_soc"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self, coordinator: EosCoordinator, executor: EosExecutor, device_id: str, name: str
    ) -> None:
        super().__init__(coordinator, device_id, name, DeviceKind.VEHICLE, "charge_now_soc")
        self._executor = executor

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> float:
        return self._executor.charge_now[self.device_id].soc

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._executor.charge_now[self.device_id].soc = last.native_value
        self.async_on_remove(self._executor.async_add_listener(self.async_write_ha_state))

    async def async_set_native_value(self, value: float) -> None:
        self._executor.async_set_charge_now(self.device_id, soc=value)
