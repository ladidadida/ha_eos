"""Control switches of devices and the one-off charge target switch of vehicles."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .bridge.coordinator import DeviceKind
from .bridge.runtime import EosConfigEntry
from .entities.control import EosControlSwitch
from .entities.vehicle import EosOneOffSwitch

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
