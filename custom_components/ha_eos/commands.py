"""Device commands derived from the active plan instructions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from eos_client import EnergyManagementPlan

from .site import Battery, Site, Vehicle


@dataclass(frozen=True, slots=True)
class BatteryCommand:
    grid_charge_power_w: float
    discharge_limit_w: float
    pv_charge: bool
    export_power_w: float


@dataclass(frozen=True, slots=True)
class VehicleCommand:
    charge_power_w: float


def battery_command(
    plan: EnergyManagementPlan | None, site: Site, battery: Battery, at: datetime
) -> BatteryCommand | None:
    """Command in force for a battery; None without a valid instruction."""
    instruction = plan.active_instructions(at).get(battery.device_id) if plan else None
    controls = instruction.battery_controls() if instruction else None
    if controls is None:
        return None
    grid_charge_w = controls.grid_charge * battery.max_charge_power_w
    inverter = next((i for i in site.inverters if i.device_id == battery.inverter_id), None)
    if inverter is not None and inverter.max_ac_charge_power_w is not None:
        grid_charge_w = min(grid_charge_w, inverter.max_ac_charge_power_w)
    return BatteryCommand(
        grid_charge_power_w=grid_charge_w,
        discharge_limit_w=controls.discharge_limit * battery.max_discharge_power_w,
        pv_charge=controls.pv_charge,
        export_power_w=controls.export * battery.max_discharge_power_w,
    )


def vehicle_command(
    plan: EnergyManagementPlan | None, vehicle: Vehicle, at: datetime
) -> VehicleCommand | None:
    """Command in force for a vehicle; None without a valid instruction."""
    instruction = plan.active_instructions(at).get(vehicle.device_id) if plan else None
    level = instruction.vehicle_charge_level() if instruction else None
    if level is None:
        return None
    return VehicleCommand(charge_power_w=level * vehicle.max_charge_power_w)
