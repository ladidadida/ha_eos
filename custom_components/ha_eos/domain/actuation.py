"""Which actuator entity gets which value for a command."""

from __future__ import annotations

from dataclasses import dataclass

from .commands import BatteryCommand, WallboxCommand
from .site import Battery, Wallbox

WATT = "W"


@dataclass(frozen=True, slots=True)
class Target:
    entity_id: str
    value: float | bool
    unit: str | None = None


def battery_targets(battery: Battery, command: BatteryCommand) -> list[Target]:
    """Switches turning off first and on last, so setpoints are written in the controlled mode."""
    targets = [
        (battery.grid_charge_power_entity, command.grid_charge_power_w, WATT),
        (battery.discharge_limit_entity, command.discharge_limit_w, WATT),
        (battery.discharge_enable_entity, command.discharge_limit_w > 0, None),
        (battery.pv_charge_enable_entity, command.pv_charge, None),
        (battery.export_power_entity, command.export_power_w, WATT),
    ]
    result = [Target(e, v, u) for e, v, u in targets if e]
    return sorted(result, key=lambda t: 0 if t.value is False else 2 if t.value is True else 1)


def wallbox_targets(wallbox: Wallbox, command: WallboxCommand) -> list[Target]:
    """Without an enable switch a setpoint of 0 stops charging."""
    targets: list[Target] = []
    if wallbox.enable_entity:
        targets.append(Target(wallbox.enable_entity, command.enabled))
    if command.enabled or not wallbox.enable_entity:
        if wallbox.current_setpoint_entity:
            current = command.current_a if command.enabled else 0
            targets.append(Target(wallbox.current_setpoint_entity, float(current or 0)))
        if wallbox.power_setpoint_entity:
            targets.append(Target(wallbox.power_setpoint_entity, command.power_w, WATT))
    return targets
