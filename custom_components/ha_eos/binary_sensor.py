"""Binary sensors for the commands of the active plan."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .bridge.coordinator import DeviceKind, EosCoordinator, EosData
from .bridge.executor import EosExecutor
from .bridge.runtime import EosConfigEntry
from .domain.commands import battery_command, wallbox_command
from .domain.site import Battery, Wallbox
from .entities.base import EosDeviceEntity, EosEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    site = entry.runtime_data.site
    async_add_entities([EosFallbackSensor(coordinator, entry.runtime_data.executor)])

    for battery in site.batteries:

        def pv_charge(data: EosData, now: datetime, battery: Battery = battery) -> bool | None:
            command = battery_command(data.plan, site, battery, now)
            return None if command is None else command.pv_charge

        async_add_entities(
            [
                EosCommandBinarySensor(
                    coordinator,
                    battery.device_id,
                    battery.name,
                    DeviceKind.BATTERY,
                    "planned_pv_charging",
                    pv_charge,
                )
            ],
            config_subentry_id=battery.subentry_id,
        )
    for wallbox in site.wallboxes:

        def charging(data: EosData, now: datetime, wallbox: Wallbox = wallbox) -> bool | None:
            command = wallbox_command(data.plan, site, wallbox, now)
            return None if command is None else command.enabled

        async_add_entities(
            [
                EosCommandBinarySensor(
                    coordinator,
                    wallbox.device_id,
                    wallbox.name,
                    DeviceKind.WALLBOX,
                    "planned_charging",
                    charging,
                )
            ],
            config_subentry_id=wallbox.subentry_id,
        )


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
