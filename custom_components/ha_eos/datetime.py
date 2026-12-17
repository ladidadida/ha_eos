"""Date and time of a vehicle's one-off charge target."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .bridge.coordinator import DeviceKind, EosCoordinator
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
    for vehicle in data.site.vehicles:
        async_add_entities(
            [EosOneOffDeparture(data.coordinator, data.runner, vehicle.device_id, vehicle.name)],
            config_subentry_id=vehicle.subentry_id,
        )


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
