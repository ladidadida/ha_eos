"""Executes the commands of the active plan on the mapped actuator entities."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_UNIT_OF_MEASUREMENT,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfPower,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import PowerConverter

from eos_client import EnergyManagementPlan

from ..const import DOMAIN, LOGGER
from ..domain.commands import (
    BatteryCommand,
    WallboxCommand,
    battery_command,
    planned_run,
    wallbox_command,
)
from ..domain.site import Battery, Fallback, Site, Wallbox
from .coordinator import EosCoordinator
from .runner import slot_start

ISSUE_FALLBACK = "fallback_active"
FRESH_PLAN_WAIT = timedelta(minutes=2)
POWER_UNITS = {str(unit) for unit in UnitOfPower}


@dataclass(frozen=True, slots=True)
class Target:
    entity_id: str
    value: float | bool
    unit: str | None = None


def battery_fallback(battery: Battery) -> BatteryCommand:
    """Self-consumption: the usual behavior of a hybrid inverter on its own."""
    return BatteryCommand(0.0, battery.max_discharge_power_w, True, 0.0)


def wallbox_fallback(wallbox: Wallbox) -> WallboxCommand:
    if wallbox.fallback is Fallback.MAX:
        phases = max(wallbox.phase_counts)
        return WallboxCommand(True, wallbox.max_power_w, phases, wallbox.max_current_a)
    return WallboxCommand(False, 0.0)


def battery_targets(battery: Battery, command: BatteryCommand) -> list[Target]:
    """Switches turning off first and on last, so setpoints are written in the controlled mode."""
    targets = [
        (battery.grid_charge_power_entity, command.grid_charge_power_w, UnitOfPower.WATT),
        (battery.discharge_limit_entity, command.discharge_limit_w, UnitOfPower.WATT),
        (battery.discharge_enable_entity, command.discharge_limit_w > 0, None),
        (battery.pv_charge_enable_entity, command.pv_charge, None),
        (battery.export_power_entity, command.export_power_w, UnitOfPower.WATT),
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
            targets.append(Target(wallbox.power_setpoint_entity, command.power_w, UnitOfPower.WATT))
    return targets


class EosExecutor:
    """Writes commands of controlled devices; falls back without a valid command."""

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: EosCoordinator,
        site: Site,
        interval: timedelta | None = None,
    ) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self.site = site
        self.interval = interval
        self.controlled: set[str] = set()
        self.fallback: set[str] = set()
        self.fallback_names: set[str] = set()
        self.without_plan: set[str] = set()
        self._held: dict[str, tuple[str | None, BatteryCommand]] = {}
        self._lock = asyncio.Lock()
        self._listeners: list[CALLBACK_TYPE] = []

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_set_controlled(self, device_id: str, controlled: bool) -> None:
        if controlled:
            self.controlled.add(device_id)
        else:
            self.controlled.discard(device_id)
        self.async_schedule()

    @callback
    def async_schedule(self) -> None:
        self.hass.async_create_task(self.async_execute(), eager_start=False)

    def commands(self, at: datetime) -> list[tuple[str, str, list[Target], bool]]:
        """Per device: ID, name, targets and whether it falls back."""
        plan = self.coordinator.data.plan if self.coordinator.data else None
        result: list[tuple[str, str, list[Target], bool]] = []
        for battery in self.site.batteries:
            command = battery_command(plan, self.site, battery, at)
            if plan is None or command is None:
                self._held.pop(battery.device_id, None)
            else:
                command = self._hold(plan, battery, at, command)
            fallback = command is None
            command = command or battery_fallback(battery)
            targets = battery_targets(battery, command)
            result.append((battery.device_id, battery.name, targets, fallback))
        for wallbox in self.site.wallboxes:
            command = wallbox_command(plan, self.site, wallbox, at)
            fallback = command is None
            command = command or wallbox_fallback(wallbox)
            targets = wallbox_targets(wallbox, command)
            result.append((wallbox.device_id, wallbox.name, targets, fallback))
        return result

    def _hold(
        self, plan: EnergyManagementPlan, battery: Battery, at: datetime, command: BatteryCommand
    ) -> BatteryCommand:
        """Keep the current mode while the plan switches to one for less than the minimum."""
        run = planned_run(plan, battery.device_id, at)
        if run is None:
            return command
        mode, length = run
        held = self._held.get(battery.device_id)
        minimum = timedelta(minutes=battery.min_mode_minutes)
        if held is not None and held[0] != mode and length is not None and length < minimum:
            return held[1]
        self._held[battery.device_id] = (mode, command)
        return command

    def awaits_fresh_plan(self, at: datetime) -> bool:
        """True early in an interval whose run has not replaced the plan yet."""
        plan = self.coordinator.data.plan if self.coordinator.data else None
        if plan is None or self.interval is None or plan.is_expired(at):
            return False
        start = slot_start(at, self.interval)
        return plan.generated_at < start and at - start < FRESH_PLAN_WAIT

    async def async_execute(self) -> None:
        async with self._lock:
            if self.awaits_fresh_plan(dt_util.now()):
                return
            fallback: dict[str, str] = {}
            without_plan: set[str] = set()
            for device_id, name, targets, falls_back in self.commands(dt_util.now()):
                if falls_back:
                    without_plan.add(name)
                if device_id not in self.controlled:
                    continue
                if falls_back:
                    fallback[device_id] = name
                for target in targets:
                    await self._async_apply(target)
            changed = without_plan != self.without_plan
            self.without_plan = without_plan
            if not self._update_fallback(fallback) and changed:
                self._notify()

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    def _update_fallback(self, fallback: dict[str, str]) -> bool:
        if set(fallback) == self.fallback:
            return False
        self.fallback = set(fallback)
        self.fallback_names = set(fallback.values())
        if fallback:
            LOGGER.warning("No valid EOS plan, fallback for %s", ", ".join(fallback.values()))
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                ISSUE_FALLBACK,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_FALLBACK,
                translation_placeholders={"devices": ", ".join(sorted(fallback.values()))},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_FALLBACK)
        self._notify()
        return True

    async def _async_apply(self, target: Target) -> None:
        state = self.hass.states.get(target.entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            LOGGER.warning("Cannot control %s: it is unavailable", target.entity_id)
            return
        domain = target.entity_id.split(".", 1)[0]
        try:
            if isinstance(target.value, bool):
                if (state.state == STATE_ON) != target.value:
                    service = SERVICE_TURN_ON if target.value else SERVICE_TURN_OFF
                    await self.hass.services.async_call(
                        domain, service, {ATTR_ENTITY_ID: target.entity_id}, blocking=True
                    )
                return
            value = _number_value(target, state.attributes)
            if value is None:
                return
            try:
                current = float(state.state)
            except ValueError:
                current = math.nan
            step = float(state.attributes.get("step") or 0)
            if abs(current - value) <= max(step / 2, 1e-6):
                return
            await self.hass.services.async_call(
                domain,
                "set_value",
                {ATTR_ENTITY_ID: target.entity_id, "value": value},
                blocking=True,
            )
        except HomeAssistantError as err:
            LOGGER.warning("Controlling %s failed: %s", target.entity_id, err)


def _number_value(target: Target, attributes: Mapping[str, Any]) -> float | None:
    """The target in the entity's unit, rounded to its step and limited to its range."""
    value = float(target.value)
    unit = attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if target.unit is not None and unit != target.unit:
        if unit not in POWER_UNITS:
            LOGGER.warning("Cannot control %s: unit %s is not a power unit", target.entity_id, unit)
            return None
        value = PowerConverter.convert(value, target.unit, unit)
    step = attributes.get("step")
    if step:
        value = round(value / step) * step
    low, high = attributes.get("min"), attributes.get("max")
    if low is not None and value < low:
        LOGGER.warning("Cannot set %s to %s: below its minimum %s", target.entity_id, value, low)
        return None
    if high is not None and value > high:
        value = float(high)
    return value
