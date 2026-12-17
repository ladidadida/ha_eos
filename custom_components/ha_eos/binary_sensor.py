"""Binary sensors for the commands of the active plan."""

from __future__ import annotations

from datetime import datetime

from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .bridge.coordinator import DeviceKind, EosData
from .bridge.runtime import EosConfigEntry
from .domain.commands import battery_command, wallbox_command
from .domain.site import Battery, Wallbox
from .entities.hub import EosFallbackSensor
from .entities.plan import EosCommandBinarySensor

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
