"""Switches handing a device's control to the integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON, EntityCategory
from homeassistant.helpers.restore_state import RestoreEntity

from ..bridge.coordinator import DeviceKind, EosCoordinator
from ..bridge.executor import EosExecutor
from .base import EosDeviceEntity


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
