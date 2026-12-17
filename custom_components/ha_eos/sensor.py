"""Sensors for plan, solution and status of EOS."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .bridge.coordinator import DeviceKind
from .bridge.runtime import EosConfigEntry
from .bridge.statistics import GRID
from .domain.commands import battery_command, vehicle_command, wallbox_command
from .entities.hub import HUB_SENSORS, EosRunSensor, EosSensor
from .entities.plan import (
    BATTERY_COMMAND_SENSORS,
    DEVICE_SENSORS,
    VEHICLE_COMMAND_SENSORS,
    WALLBOX_COMMAND_SENSORS,
    EosCommandSensor,
    EosDeviceSensor,
)
from .entities.statistics import (
    FEED_IN_STATISTICS,
    GRID_STATISTICS,
    VEHICLE_STATISTICS,
    EosStatisticSensor,
    EosVehicleStatisticSensor,
)
from .entities.vehicle import EosNextTargetSensor

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    site = entry.runtime_data.site
    async_add_entities(EosSensor(coordinator, description) for description in HUB_SENSORS)
    async_add_entities([EosRunSensor(entry)])
    statistics = entry.runtime_data.statistics
    if GRID in statistics.counted:
        async_add_entities(EosStatisticSensor(coordinator, statistics, d) for d in GRID_STATISTICS)
    if statistics.has_feed_in:
        async_add_entities(
            EosStatisticSensor(coordinator, statistics, d) for d in FEED_IN_STATISTICS
        )
    for device, kind in (
        *((b, DeviceKind.BATTERY) for b in site.batteries),
        *((v, DeviceKind.VEHICLE) for v in site.vehicles),
    ):
        async_add_entities(
            (
                EosDeviceSensor(coordinator, device.device_id, device.name, kind, description)
                for description in DEVICE_SENSORS
                if description.kinds is None or kind in description.kinds
            ),
            config_subentry_id=device.subentry_id,
        )
    for battery in site.batteries:
        async_add_entities(
            (
                EosCommandSensor(
                    coordinator,
                    battery.device_id,
                    battery.name,
                    DeviceKind.BATTERY,
                    description,
                    lambda data, now, battery=battery: battery_command(
                        data.plan, site, battery, now
                    ),
                )
                for description in BATTERY_COMMAND_SENSORS
            ),
            config_subentry_id=battery.subentry_id,
        )
    for vehicle in site.vehicles:
        async_add_entities(
            [EosNextTargetSensor(coordinator, entry.runtime_data.runner, vehicle)],
            config_subentry_id=vehicle.subentry_id,
        )
        if vehicle.device_id in statistics.counted:
            async_add_entities(
                (
                    EosVehicleStatisticSensor(coordinator, statistics, vehicle, d)
                    for d in VEHICLE_STATISTICS
                ),
                config_subentry_id=vehicle.subentry_id,
            )
        async_add_entities(
            (
                EosCommandSensor(
                    coordinator,
                    vehicle.device_id,
                    vehicle.name,
                    DeviceKind.VEHICLE,
                    description,
                    lambda data, now, vehicle=vehicle: vehicle_command(
                        data.plan, site, vehicle, now
                    ),
                )
                for description in VEHICLE_COMMAND_SENSORS
            ),
            config_subentry_id=vehicle.subentry_id,
        )
    for wallbox in site.wallboxes:
        async_add_entities(
            (
                EosCommandSensor(
                    coordinator,
                    wallbox.device_id,
                    wallbox.name,
                    DeviceKind.WALLBOX,
                    description,
                    lambda data, now, wallbox=wallbox: wallbox_command(
                        data.plan, site, wallbox, now
                    ),
                )
                for description in WALLBOX_COMMAND_SENSORS
            ),
            config_subentry_id=wallbox.subentry_id,
        )
