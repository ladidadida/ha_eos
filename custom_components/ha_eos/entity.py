"""Base entity for the Akkudoktor EOS integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DeviceKind, EosCoordinator

DEVICE_MODELS = {
    DeviceKind.BATTERY: "Battery",
    DeviceKind.VEHICLE: "Electric vehicle",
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
    """Entity of one device planned by EOS, identified by its EOS device ID."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: EosCoordinator, device_id: str, kind: DeviceKind, key: str
    ) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.device_id = device_id
        self.kind = kind
        self._attr_unique_id = f"{entry.entry_id}_{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{device_id}")},
            name=device_id,
            model=DEVICE_MODELS[kind],
        )
        if coordinator.hub_device_id is not None:
            self._attr_device_info["via_device_id"] = coordinator.hub_device_id

    @property
    def available(self) -> bool:
        return super().available and self.device_id in self.coordinator.data.devices
