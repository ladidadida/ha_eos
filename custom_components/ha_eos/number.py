"""Charge limit and one-off charge target of vehicles."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .bridge.coordinator import DeviceKind, EosCoordinator
from .bridge.runner import EosRunner
from .bridge.runtime import EosConfigEntry
from .domain.targets import VehicleTargets
from .entities.base import EosDeviceEntity

PARALLEL_UPDATES = 0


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


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    for vehicle in data.site.vehicles:
        async_add_entities(
            (
                EosTargetNumber(data.coordinator, data.runner, vehicle.device_id, vehicle.name, d)
                for d in TARGETS
            ),
            config_subentry_id=vehicle.subentry_id,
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
