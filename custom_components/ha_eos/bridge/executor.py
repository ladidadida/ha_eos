"""Executes the commands of the active plan on the mapped actuator entities."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable, Mapping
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
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import PowerConverter

from ..const import DOMAIN, LOGGER
from ..domain.actuation import Target, battery_targets, wallbox_targets
from ..domain.commands import (
    battery_command,
    battery_fallback,
    battery_hold,
    wallbox_command,
    wallbox_fallback,
    wallbox_full,
)
from ..domain.schedule import slot_start
from ..domain.site import Site
from ..domain.targets import ChargeNow, VehicleTargets, charge_now_reached
from .coordinator import EosCoordinator
from .states import plug_entities, read_soc, vehicle_plugged_in

ISSUE_FALLBACK = "fallback_active"
FRESH_PLAN_WAIT = timedelta(minutes=2)
POWER_UNITS = {str(unit) for unit in UnitOfPower}


class EosExecutor:
    """Writes commands of controlled devices; falls back without a valid command."""

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: EosCoordinator,
        site: Site,
        interval: timedelta | None = None,
        targets: Mapping[str, VehicleTargets] | None = None,
        on_charge_now_end: Callable[[str], object] | None = None,
    ) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self.site = site
        self.interval = interval
        self.targets = targets or {}
        self.on_charge_now_end = on_charge_now_end
        self.charge_now: dict[str, ChargeNow] = {v.device_id: ChargeNow() for v in site.vehicles}
        self.controlled: set[str] = set()
        self.fallback: set[str] = set()
        self.fallback_names: set[str] = set()
        self.without_plan: set[str] = set()
        self._rewrite: set[str] = set()
        self._lock = asyncio.Lock()
        self._listeners: list[CALLBACK_TYPE] = []

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Rewrite a wallbox's setpoints when a vehicle is plugged in; end charge now on unplug.

        Some wallboxes reset their settings when a vehicle is unplugged while their entities
        keep showing the old state.
        """
        wallbox_of: dict[str, tuple[str, str]] = {}
        for wallbox in self.site.wallboxes:
            if (vehicle := self.site.vehicle(wallbox.vehicle_id)) is not None:
                for entity_id in plug_entities(self.site, vehicle):
                    wallbox_of[entity_id] = (wallbox.device_id, vehicle.device_id)
        if not wallbox_of:
            return lambda: None

        @callback
        def plugged(event: Event[EventStateChangedData]) -> None:
            old, new = event.data["old_state"], event.data["new_state"]
            wallbox_id, vehicle_id = wallbox_of[event.data["entity_id"]]
            if new is not None and new.state == STATE_ON and (old is None or old.state != STATE_ON):
                self._rewrite.add(wallbox_id)
                self.async_schedule()
            elif old is not None and old.state == STATE_ON and new is not None:
                if new.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                    self._end_charge_now(vehicle_id)

        return async_track_state_change_event(self.hass, list(wallbox_of), plugged)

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
    def async_set_charge_now(self, vehicle_id: str, **changes: Any) -> None:
        charge_now = self.charge_now[vehicle_id]
        if changes.get("active") is False:
            self._end_charge_now(vehicle_id)
        for key, value in changes.items():
            setattr(charge_now, key, value)
        self._notify()
        self.async_schedule()

    @callback
    def _end_charge_now(self, vehicle_id: str) -> None:
        """Back to the plan, which EOS makes again from the new state of charge."""
        charge_now = self.charge_now[vehicle_id]
        if not charge_now.active:
            return
        charge_now.active = False
        self._notify()
        self.async_schedule()
        if self.on_charge_now_end is not None:
            self.on_charge_now_end(vehicle_id)

    def _check_charge_now(self) -> None:
        for vehicle in self.site.vehicles:
            charge_now = self.charge_now[vehicle.device_id]
            if not charge_now.active:
                continue
            targets = self.targets.get(vehicle.device_id)
            limit = targets.charge_limit if targets else 100.0
            if charge_now_reached(charge_now, read_soc(self.hass, vehicle.soc_entity), limit):
                self._end_charge_now(vehicle.device_id)

    def _holds_batteries(self) -> bool:
        """True while a plugged-in vehicle charges now without the house batteries."""
        for vehicle in self.site.vehicles:
            charge_now = self.charge_now[vehicle.device_id]
            if (
                charge_now.active
                and not charge_now.use_battery
                and vehicle_plugged_in(self.hass, self.site, vehicle) is not False
            ):
                return True
        return False

    @callback
    def async_schedule(self) -> None:
        self.hass.async_create_task(self.async_execute(), eager_start=False)

    def commands(self, at: datetime) -> list[tuple[str, str, list[Target], bool]]:
        """Per device: ID, name, targets and whether it falls back."""
        plan = self.coordinator.data.plan if self.coordinator.data else None
        hold = self._holds_batteries()
        result: list[tuple[str, str, list[Target], bool]] = []
        for battery in self.site.batteries:
            command = battery_command(plan, self.site, battery, at)
            fallback = command is None
            command = command or battery_fallback(battery)
            if hold:
                command = battery_hold(command)
            targets = battery_targets(battery, command)
            result.append((battery.device_id, battery.name, targets, fallback))
        for wallbox in self.site.wallboxes:
            charge_now = self.charge_now.get(wallbox.vehicle_id)
            if charge_now is not None and charge_now.active:
                command, fallback = wallbox_full(wallbox), False
            else:
                command = wallbox_command(plan, self.site, wallbox, at)
                fallback = command is None
                command = command or wallbox_fallback(wallbox)
            targets = wallbox_targets(wallbox, command)
            result.append((wallbox.device_id, wallbox.name, targets, fallback))
        return result

    def awaits_fresh_plan(self, at: datetime) -> bool:
        """True early in an interval whose run has not replaced the plan yet."""
        plan = self.coordinator.data.plan if self.coordinator.data else None
        if plan is None or self.interval is None or plan.is_expired(at):
            return False
        start = slot_start(at, self.interval)
        return plan.generated_at < start and at - start < FRESH_PLAN_WAIT

    async def async_execute(self) -> None:
        async with self._lock:
            self._check_charge_now()
            if self.awaits_fresh_plan(dt_util.now()):
                return
            fallback: dict[str, str] = {}
            without_plan: set[str] = set()
            for device_id, name, targets, falls_back in self.commands(dt_util.now()):
                if falls_back:
                    without_plan.add(name)
                rewrite = device_id in self._rewrite
                self._rewrite.discard(device_id)
                if device_id not in self.controlled:
                    continue
                if falls_back:
                    fallback[device_id] = name
                for target in targets:
                    await self._async_apply(target, rewrite)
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

    async def _async_apply(self, target: Target, rewrite: bool = False) -> None:
        """Write a value that differs from the entity's state; with ``rewrite`` in any case."""
        state = self.hass.states.get(target.entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            LOGGER.warning("Cannot control %s: it is unavailable", target.entity_id)
            return
        domain = target.entity_id.split(".", 1)[0]
        try:
            if isinstance(target.value, bool):
                if rewrite or (state.state == STATE_ON) != target.value:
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
            if not rewrite and abs(current - value) <= max(step / 2, 1e-6):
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
