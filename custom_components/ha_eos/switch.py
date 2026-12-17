"""Control switches of devices and the one-off charge target switch of vehicles."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .bridge.coordinator import DeviceKind, EosCoordinator
from .bridge.executor import EosExecutor
from .bridge.runner import EosRunner
from .bridge.runtime import EosConfigEntry
from .entities.base import EosDeviceEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    for device, kind in (
        *((b, DeviceKind.BATTERY) for b in data.site.batteries),
        *((w, DeviceKind.WALLBOX) for w in data.site.wallboxes),
    ):
        async_add_entities(
            [
                EosControlSwitch(
                    data.coordinator, data.executor, device.device_id, device.name, kind
                )
            ],
            config_subentry_id=device.subentry_id,
        )
    for vehicle in data.site.vehicles:
        async_add_entities(
            [EosOneOffSwitch(data.coordinator, data.runner, vehicle.device_id, vehicle.name)],
            config_subentry_id=vehicle.subentry_id,
        )


class EosControlSwitch(EosDeviceEntity, SwitchEntity, RestoreEntity):
    """On: the integration writes the plan's commands to the device. Off: shadow mode."""

    _attr_translation_key = "control"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: EosCoordinator,
        executor: EosExecutor,
        device_id: str,
        name: str,
        kind: DeviceKind,
    ) -> None:
        super().__init__(coordinator, device_id, name, kind, "control")
        self._executor = executor
        self._attr_is_on = False

    @property
    def available(self) -> bool:
        return True

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._attr_is_on = last.state == STATE_ON
        if self._attr_is_on:
            self._executor.async_set_controlled(self.device_id, True)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._attr_is_on = True
        self._executor.async_set_controlled(self.device_id, True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._attr_is_on = False
        self._executor.async_set_controlled(self.device_id, False)
        self.async_write_ha_state()


class EosOneOffSwitch(EosDeviceEntity, SwitchEntity, RestoreEntity):
    """On: the one-off target applies; turns off once its time has passed."""

    _attr_translation_key = "one_off"

    def __init__(
        self, coordinator: EosCoordinator, runner: EosRunner, device_id: str, name: str
    ) -> None:
        super().__init__(coordinator, device_id, name, DeviceKind.VEHICLE, "one_off")
        self._runner = runner

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self._runner.targets[self.device_id].one_off_active

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._runner.targets[self.device_id].one_off_active = last.state == STATE_ON
        self.async_on_remove(self._runner.async_add_listener(self.async_write_ha_state))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._runner.async_update_targets(self.device_id, one_off_active=True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._runner.async_update_targets(self.device_id, one_off_active=False)
        self.async_write_ha_state()
