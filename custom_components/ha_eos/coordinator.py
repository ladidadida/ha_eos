"""Polls EOS for health, plan and solution."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from eos_client import (
    EnergyManagementPlan,
    EosClient,
    EosError,
    Health,
    NativeSolution,
    OptimizationSolution,
)

from .const import DOMAIN, LOGGER, UPDATE_INTERVAL

if TYPE_CHECKING:
    from . import EosConfigEntry


class DeviceKind(StrEnum):
    BATTERY = "battery"
    VEHICLE = "vehicle"
    APPLIANCE = "appliance"
    HEAT_SOURCE = "heat_source"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class EosData:
    health: Health
    plan: EnergyManagementPlan | None = None
    solution: OptimizationSolution | None = None
    native: NativeSolution | None = None
    devices: dict[str, DeviceKind] = field(default_factory=dict)


def _devices(
    plan: EnergyManagementPlan | None, native: NativeSolution | None
) -> dict[str, DeviceKind]:
    devices: dict[str, DeviceKind] = {}
    if native is not None:
        for kind, ids in (
            (DeviceKind.BATTERY, native.battery_ids),
            (DeviceKind.VEHICLE, native.vehicle_ids),
            (DeviceKind.APPLIANCE, native.appliance_ids),
            (DeviceKind.HEAT_SOURCE, native.thermal_ids),
        ):
            devices.update(dict.fromkeys(ids, kind))
    if plan is not None:
        for resource_id in plan.resource_ids:
            devices.setdefault(resource_id, DeviceKind.OTHER)
    return devices


class EosCoordinator(DataUpdateCoordinator[EosData]):
    config_entry: EosConfigEntry

    def __init__(self, hass: HomeAssistant, entry: EosConfigEntry, client: EosClient) -> None:
        super().__init__(
            hass, LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL
        )
        self.client = client
        self.hub_device_id: str | None = None

    async def _async_update_data(self) -> EosData:
        try:
            health = await self.client.health()
            plan = await self.client.get_plan()
            solution: OptimizationSolution | None = None
            native: NativeSolution | None = None
            previous = self.data
            if plan is None:
                pass
            elif previous is not None and previous.plan is not None and previous.plan.id == plan.id:
                solution, native = previous.solution, previous.native
            else:
                solution = await self.client.get_solution()
                native = await self.client.get_native_solution()
                if native is not None and native.plan_id != plan.id:
                    LOGGER.debug("Solution of plan %s not yet available", plan.id)
                    plan = previous.plan if previous is not None else None
                    solution = previous.solution if previous is not None else None
                    native = previous.native if previous is not None else None
        except EosError as err:
            raise UpdateFailed(f"Error communicating with EOS: {err}") from err
        return EosData(health, plan, solution, native, _devices(plan, native))
