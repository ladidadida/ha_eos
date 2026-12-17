"""Base entity for the EOS Bridge integration."""

from __future__ import annotations

from datetime import datetime

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from ..bridge.coordinator import DeviceKind, EosCoordinator
from ..const import DOMAIN

StateType = str | int | float | datetime | None

DEVICE_MODELS = {
    DeviceKind.INVERTER: "Inverter",
    DeviceKind.BATTERY: "Battery",
    DeviceKind.VEHICLE: "Electric vehicle",
    DeviceKind.WALLBOX: "Wallbox",
    DeviceKind.APPLIANCE: "Home appliance",
    DeviceKind.HEAT_SOURCE: "Heat source",
    DeviceKind.OTHER: "Device",
}


class EosEntity(CoordinatorEntity[EosCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: EosCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})


class EosDeviceEntity(CoordinatorEntity[EosCoordinator]):
    """Entity of one configured device, identified by its EOS device ID."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: EosCoordinator, device_id: str, name: str, kind: DeviceKind, key: str
    ) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.device_id = device_id
        self.kind = kind
        self._attr_unique_id = f"{entry.entry_id}_{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{device_id}")},
            name=name,
            model=DEVICE_MODELS[kind],
        )
        if coordinator.hub_device_id is not None:
            self._attr_device_info["via_device_id"] = coordinator.hub_device_id
