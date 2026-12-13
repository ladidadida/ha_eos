"""Departure time of vehicles."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from . import EosConfigEntry
from .coordinator import DeviceKind, EosCoordinator
from .entity import EosDeviceEntity
from .runner import EosRunner

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    for vehicle in data.site.vehicles:
        async_add_entities(
            [EosDepartureTime(data.coordinator, data.runner, vehicle.device_id, vehicle.name)],
            config_subentry_id=vehicle.subentry_id,
        )


class EosDepartureTime(EosDeviceEntity, TimeEntity, RestoreEntity):
    """Daily time by which the charge target has to be reached; unset: end of the horizon."""

    _attr_translation_key = "departure"

    def __init__(
        self, coordinator: EosCoordinator, runner: EosRunner, device_id: str, name: str
    ) -> None:
        super().__init__(coordinator, device_id, name, DeviceKind.VEHICLE, "departure")
        self._runner = runner

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> time | None:
        return self._runner.targets[self.device_id].departure

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._runner.targets[self.device_id].departure = dt_util.parse_time(last.state)

    async def async_set_value(self, value: time) -> None:
        self._runner.async_update_targets(self.device_id, departure=value)
        self.async_write_ha_state()
