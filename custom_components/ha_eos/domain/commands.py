"""Device commands derived from the active plan instructions."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from eos_client import EnergyManagementPlan

from ..const import PHASE_VOLTAGE_V
from .site import Battery, Fallback, Site, Vehicle, Wallbox


@dataclass(frozen=True, slots=True)
class BatteryCommand:
    grid_charge_power_w: float
    discharge_limit_w: float
    pv_charge: bool
    export_power_w: float


@dataclass(frozen=True, slots=True)
class VehicleCommand:
    charge_power_w: float


@dataclass(frozen=True, slots=True)
class WallboxCommand:
    enabled: bool
    power_w: float
    phases: int | None = None
    current_a: int | None = None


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


def planned_run(
    plan: EnergyManagementPlan, resource_id: str, at: datetime
) -> tuple[str | None, timedelta | None] | None:
    """Mode in force at ``at`` and how long the plan keeps it; None length if open-ended."""
    instructions = [i for i in plan.instructions if i.resource_id == resource_id]
    active = [n for n, i in enumerate(instructions) if i.execution_time <= at]
    if not active:
        return None
    mode = instructions[active[-1]].operation_mode_id
    start = end = active[-1]
    while start > 0 and instructions[start - 1].operation_mode_id == mode:
        start -= 1
    while end + 1 < len(instructions) and instructions[end + 1].operation_mode_id == mode:
        end += 1
    if end + 1 == len(instructions):
        return mode, None
    return mode, instructions[end + 1].execution_time - instructions[start].execution_time


def vehicle_command(
    plan: EnergyManagementPlan | None, site: Site, vehicle: Vehicle, at: datetime
) -> VehicleCommand | None:
    """Command in force for a vehicle; None without a valid instruction."""
    instruction = plan.active_instructions(at).get(vehicle.device_id) if plan else None
    level = instruction.vehicle_charge_level() if instruction else None
    if level is None:
        return None
    return VehicleCommand(charge_power_w=level * site.vehicle_rated_power_w(vehicle))


def wallbox_command(
    plan: EnergyManagementPlan | None, site: Site, wallbox: Wallbox, at: datetime
) -> WallboxCommand | None:
    """Charge command of the wallbox's vehicle as phases and whole amperes."""
    vehicle = site.vehicle(wallbox.vehicle_id)
    if vehicle is None or (command := vehicle_command(plan, site, vehicle, at)) is None:
        return None
    power_w = command.charge_power_w
    if power_w <= 0:
        return WallboxCommand(enabled=False, power_w=0.0)
    if power_w >= site.vehicle_rated_power_w(vehicle) - 1e-6:
        phases = max(wallbox.phase_counts)
        return WallboxCommand(True, power_w, phases, wallbox.max_current_a)
    single_phase_max_w = wallbox.max_current_a * PHASE_VOLTAGE_V
    phases = max(wallbox.phase_counts)
    if len(wallbox.phase_counts) > 1 and power_w <= single_phase_max_w:
        phases = 1
    current = math.floor(power_w / (phases * PHASE_VOLTAGE_V) + 1e-6)
    current = min(max(current, wallbox.min_current_a), wallbox.max_current_a)
    return WallboxCommand(enabled=True, power_w=power_w, phases=phases, current_a=current)


def battery_fallback(battery: Battery) -> BatteryCommand:
    """Self-consumption: the usual behavior of a hybrid inverter on its own."""
    return BatteryCommand(0.0, battery.max_discharge_power_w, True, 0.0)


def wallbox_fallback(wallbox: Wallbox) -> WallboxCommand:
    if wallbox.fallback is Fallback.MAX:
        phases = max(wallbox.phase_counts)
        return WallboxCommand(True, wallbox.max_power_w, phases, wallbox.max_current_a)
    return WallboxCommand(False, 0.0)
