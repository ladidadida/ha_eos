"""Binary sensors for the commands of the active plan."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import EosConfigEntry
from .commands import battery_command
from .coordinator import DeviceKind, EosCoordinator
from .entity import EosDeviceEntity
from .site import Battery, Site

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    site = entry.runtime_data.site
    for battery in site.batteries:
        async_add_entities(
            [EosPvChargingSensor(coordinator, site, battery)],
            config_subentry_id=battery.subentry_id,
        )


class EosPvChargingSensor(EosDeviceEntity, BinarySensorEntity):
    """Whether the active plan lets the battery charge from PV surplus."""

    _attr_translation_key = "planned_pv_charging"

    def __init__(self, coordinator: EosCoordinator, site: Site, battery: Battery) -> None:
        super().__init__(
            coordinator, battery.device_id, battery.name, DeviceKind.BATTERY, "planned_pv_charging"
        )
        self._site = site
        self._battery = battery

    @property
    def is_on(self) -> bool | None:
        command = battery_command(
            self.coordinator.data.plan, self._site, self._battery, dt_util.now()
        )
        return None if command is None else command.pv_charge
