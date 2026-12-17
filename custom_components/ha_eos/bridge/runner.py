"""Writes the site to EOS, pushes measurements and triggers optimization runs."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import (
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.util import dt as dt_util

from eos_client import EosClient, EosError

from ..const import DOMAIN, LOGGER
from ..domain.eos_config import eos_devices, eos_meter_keys
from ..domain.schedule import next_run_time
from ..domain.site import Site
from ..domain.targets import VehicleTargets, target_config
from .coordinator import EosCoordinator
from .states import build_run_request, plug_entities, read_energy_kwh

ISSUE_RUNS_FAILING = "runs_failing"
FAILED_RUNS_ISSUE_AFTER = 3


@dataclass(frozen=True, slots=True)
class RunResult:
    at: datetime
    error: str | None = None
    reason: str | None = None


class EosRunner:
    def __init__(
        self,
        hass: HomeAssistant,
        client: EosClient,
        coordinator: EosCoordinator,
        site: Site,
        interval: timedelta,
    ) -> None:
        self.hass = hass
        self.client = client
        self.coordinator = coordinator
        self.site = site
        self.interval = interval
        self.last_result: RunResult | None = None
        self._failures = 0
        self.targets: dict[str, VehicleTargets] = {
            v.device_id: VehicleTargets() for v in site.vehicles
        }
        self._written_targets: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        self._unsubscribe: list[CALLBACK_TYPE] = []
        self._cancel_interval: CALLBACK_TYPE | None = None
        self._listeners: list[CALLBACK_TYPE] = []

    async def async_sync_config(self) -> None:
        """Write the devices and meters owned by the integration to EOS."""
        self._written_targets.clear()
        for kind, devices in eos_devices(self.site).items():
            await self.client.set_config_value(["devices", kind], devices)
        await self.client.set_config_value(
            "devices/grid_connection/import_limit_w", self.site.import_limit_w
        )
        await self.client.set_config_value(
            "devices/grid_connection/export_limit_w", self.site.export_limit_w
        )
        for name, keys in eos_meter_keys(self.site).items():
            await self.client.set_config_value(["measurement", name], keys)
        for path, value in self.site.settings.items():
            await self.client.set_config_value(path, value)
        if self.site.use_ha_location:
            await self.client.set_config_value("general/latitude", self.hass.config.latitude)
            await self.client.set_config_value("general/longitude", self.hass.config.longitude)
        await self.client.set_config_value("ems/mode", "PREDICTION")

    @callback
    def async_start(self) -> None:
        self._schedule_interval()
        plugged = {
            entity_id: v.device_id
            for v in self.site.vehicles
            for entity_id in plug_entities(self.site, v)
        }
        if plugged:

            @callback
            def plug_changed(event: Event[EventStateChangedData]) -> None:
                old, new = event.data["old_state"], event.data["new_state"]
                if old is None or new is None or old.state != STATE_OFF or new.state != STATE_ON:
                    return
                self.hass.async_create_task(
                    self.async_run("plug", [plugged[event.data["entity_id"]]])
                )

            self._unsubscribe.append(
                async_track_state_change_event(self.hass, list(plugged), plug_changed)
            )

    @callback
    def async_stop(self) -> None:
        if self._cancel_interval is not None:
            self._cancel_interval()
            self._cancel_interval = None
        while self._unsubscribe:
            self._unsubscribe.pop()()

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _schedule_interval(self) -> None:
        self._cancel_interval = async_track_point_in_utc_time(
            self.hass, self._async_interval, next_run_time(dt_util.utcnow(), self.interval)
        )

    async def _async_interval(self, now: datetime) -> None:
        self._schedule_interval()
        await self.async_run("interval")

    async def async_push_meters(self, at: datetime) -> None:
        for key, entity_id in self.site.meters.items():
            value = read_energy_kwh(self.hass, entity_id)
            if value is not None:
                await self.client.put_measurement_value(key, value, at)

    async def async_push_targets(self, now: datetime) -> None:
        """EOS rejects a target above the limit: a lowered limit is written last."""
        for vehicle in self.site.vehicles:
            vehicle_id = vehicle.device_id
            targets = self.targets[vehicle_id]
            if targets.one_off_active and (targets.one_off_at is None or targets.one_off_at <= now):
                targets.one_off_active = False
                self._notify()
            config = target_config(vehicle, targets, now)
            written = self._written_targets.setdefault(vehicle_id, {})
            keys = list(config)
            if config["max_soc_percentage"] < written.get("max_soc_percentage", 0):
                keys.append(keys.pop(0))
            for key in keys:
                value = config[key]
                if key in written and written[key] == value:
                    continue
                path = ["devices", "electric_vehicles", vehicle_id, key]
                await self.client.set_config_value(path, value)
                written[key] = value

    @callback
    def async_update_targets(self, vehicle_id: str, **changes: Any) -> None:
        """Change a vehicle's targets and plan it again."""
        targets = self.targets[vehicle_id]
        for key, value in changes.items():
            setattr(targets, key, value)
        self._notify()
        self.hass.async_create_task(self.async_run("target", [vehicle_id]))

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    async def async_run(self, reason: str, changed_devices: list[str] | None = None) -> None:
        async with self._lock:
            now = dt_util.now()
            try:
                optimization = await self.client.get_config_value("optimization")
                control_slots = int(
                    optimization["horizon_hours"] * 3600 // optimization["interval_sec"]
                )
                await self.async_push_meters(now)
                await self.async_push_targets(now)
                request = build_run_request(self.hass, self.site, control_slots)
                if changed_devices:
                    request["changed_devices"] = changed_devices
                await self.client.run_energy_management(request)
            except (EosError, KeyError, TypeError, ZeroDivisionError) as err:
                LOGGER.warning("EOS optimization run (%s) failed: %s", reason, err)
                self.last_result = RunResult(now, str(err), reason)
                self._failures += 1
                if self._failures >= FAILED_RUNS_ISSUE_AFTER:
                    ir.async_create_issue(
                        self.hass,
                        DOMAIN,
                        ISSUE_RUNS_FAILING,
                        is_fixable=False,
                        severity=ir.IssueSeverity.ERROR,
                        translation_key=ISSUE_RUNS_FAILING,
                        translation_placeholders={
                            "count": str(self._failures),
                            "error": str(err),
                        },
                    )
            else:
                LOGGER.debug("EOS optimization run (%s) finished", reason)
                self.last_result = RunResult(now, None, reason)
                if self._failures:
                    self._failures = 0
                    ir.async_delete_issue(self.hass, DOMAIN, ISSUE_RUNS_FAILING)
        self._notify()
        await self.coordinator.async_request_refresh()
