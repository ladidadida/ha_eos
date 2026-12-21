"""Charge limit, one-off charge target and charge now target of vehicles."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .bridge.runtime import EosConfigEntry
from .entities.vehicle import TARGETS, EosChargeNowNumber, EosTargetNumber

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    for vehicle in data.site.vehicles:
        async_add_entities(
            (
                *(
                    EosTargetNumber(
                        data.coordinator, data.runner, vehicle.device_id, vehicle.name, d
                    )
                    for d in TARGETS
                ),
                EosChargeNowNumber(
                    data.coordinator, data.executor, vehicle.device_id, vehicle.name
                ),
            ),
            config_subentry_id=vehicle.subentry_id,
        )
