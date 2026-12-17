"""Writes the site to EOS, pushes measurements and triggers optimization runs."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    PERCENTAGE,
    STATE_ON,
    UnitOfEnergy,
)
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import EnergyConverter

from eos_client import EosClient, EosError

from .const import DOMAIN, LOGGER
from .coordinator import EosCoordinator
from .site import Site, Vehicle

ISSUE_RUNS_FAILING = "runs_failing"
FAILED_RUNS_ISSUE_AFTER = 3
RUN_DELAY = timedelta(seconds=5)

ENERGY_UNITS = {
    UnitOfEnergy.WATT_HOUR,
    UnitOfEnergy.KILO_WATT_HOUR,
    UnitOfEnergy.MEGA_WATT_HOUR,
}


@dataclass(slots=True)
class VehicleTargets:
    """User targets of a vehicle; departure is a daily time of day."""

    charge_target: float = 0.0
    charge_limit: float = 100.0
    departure: time | None = None


def slot_start(at: datetime, interval: timedelta) -> datetime:
    """Start of the interval containing ``at``, counted from the Unix epoch."""
    seconds = interval.total_seconds()
    return dt_util.utc_from_timestamp(at.timestamp() // seconds * seconds)


def next_run_time(now: datetime, interval: timedelta) -> datetime:
    """Shortly after the next interval start, so each run plans a fresh slot."""
    return slot_start(now - RUN_DELAY, interval) + interval + RUN_DELAY


def next_departure(departure: time | None, now: datetime) -> datetime | None:
    if departure is None:
        return None
    at = datetime.combine(now.date(), departure, tzinfo=now.tzinfo)
    return at if at > now else at + timedelta(days=1)


def target_config(targets: VehicleTargets, now: datetime) -> dict[str, Any]:
    """EOS settings of a vehicle's targets; the target never exceeds the limit."""
    limit = round(targets.charge_limit)
    deadline = next_departure(targets.departure, now)
    return {
        "min_soc_percentage": min(round(targets.charge_target), limit),
        "max_soc_percentage": limit,
        "min_soc_deadline_datetime": deadline.isoformat() if deadline else None,
    }


@dataclass(frozen=True, slots=True)
class RunResult:
    at: datetime
    error: str | None = None
    reason: str | None = None


def _number(hass: HomeAssistant, entity_id: str | None) -> tuple[float, str | None] | None:
    if entity_id is None or (state := hass.states.get(entity_id)) is None:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    return value, state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)


def read_soc(hass: HomeAssistant, entity_id: str | None) -> float | None:
    reading = _number(hass, entity_id)
    if reading is None:
        return None
    value, unit = reading
    if unit not in (PERCENTAGE, None) or not 0 <= value <= 100:
        LOGGER.warning("Ignoring SoC of %s: %s %s", entity_id, value, unit or "")
        return None
    return value


def read_energy_kwh(hass: HomeAssistant, entity_id: str) -> float | None:
    reading = _number(hass, entity_id)
    if reading is None:
        return None
    value, unit = reading
    if unit not in ENERGY_UNITS:
        LOGGER.warning("Ignoring meter %s: unit %s is not an energy unit", entity_id, unit)
        return None
    return EnergyConverter.convert(value, unit, UnitOfEnergy.KILO_WATT_HOUR)


def is_plugged_in(hass: HomeAssistant, entity_id: str | None) -> bool | None:
    if entity_id is None or (state := hass.states.get(entity_id)) is None:
        return None
    if state.state in ("unavailable", "unknown"):
        return None
    return state.state == STATE_ON


def plug_entities(site: Site, vehicle: Vehicle) -> list[str]:
    """Entities telling whether a vehicle is plugged in, the live wallbox state first."""
    wallbox = site.wallbox_of(vehicle.device_id)
    candidates = (wallbox.connected_entity if wallbox else None, vehicle.plugged_entity)
    return [entity_id for entity_id in candidates if entity_id]


def vehicle_plugged_in(hass: HomeAssistant, site: Site, vehicle: Vehicle) -> bool | None:
    for entity_id in plug_entities(site, vehicle):
        if (plugged := is_plugged_in(hass, entity_id)) is not None:
            return plugged
    return None


@dataclass(frozen=True, slots=True)
class SocCorrection:
    """A SoC set by hand; ``sensor_value`` is what the SoC sensor showed at that time."""

    value: float
    sensor_value: float | None


def build_run_request(
    hass: HomeAssistant,
    site: Site,
    control_slots: int,
    corrections: dict[str, SocCorrection] | None = None,
) -> dict[str, Any]:
    soc: dict[str, float] = {}
    for device in site.storages:
        if (correction := (corrections or {}).get(device.device_id)) is not None:
            soc[device.device_id] = correction.value
        elif (value := read_soc(hass, device.soc_entity)) is not None:
            soc[device.device_id] = value
    unplugged = {
        vehicle.device_id: [False] * control_slots
        for vehicle in site.vehicles
        if vehicle_plugged_in(hass, site, vehicle) is False
    }
    request: dict[str, Any] = {"soc": soc}
    if unplugged:
        request["vehicle_available"] = unplugged
    return request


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
        self.soc_corrections: dict[str, SocCorrection] = {}
        self._written_targets: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        self._unsubscribe: list[CALLBACK_TYPE] = []
        self._cancel_interval: CALLBACK_TYPE | None = None
        self._listeners: list[CALLBACK_TYPE] = []

    async def async_sync_config(self) -> None:
        """Write the devices and meters owned by the integration to EOS."""
        self._written_targets.clear()
        for kind, devices in self.site.eos_devices().items():
            await self.client.set_config_value(["devices", kind], devices)
        await self.client.set_config_value(
            "devices/grid_connection/import_limit_w", self.site.import_limit_w
        )
        await self.client.set_config_value(
            "devices/grid_connection/export_limit_w", self.site.export_limit_w
        )
        for name, keys in self.site.eos_meter_keys().items():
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
                if old is None or new is None or old.state == new.state:
                    return
                if new.state != STATE_ON:
                    self.async_correct_soc(plugged[event.data["entity_id"]], None, run=False)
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
        for vehicle_id, targets in self.targets.items():
            config = target_config(targets, now)
            written = self._written_targets.setdefault(vehicle_id, {})
            for key, value in config.items():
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
        self.hass.async_create_task(self.async_run("target", [vehicle_id]))

    @callback
    def async_correct_soc(self, vehicle_id: str, value: float | None, run: bool = True) -> None:
        """Use ``value`` as the vehicle's SoC until its sensor reports a new one."""
        if value is None:
            if self.soc_corrections.pop(vehicle_id, None) is None:
                return
        else:
            vehicle = self.site.vehicle(vehicle_id)
            sensor = read_soc(self.hass, vehicle.soc_entity) if vehicle else None
            self.soc_corrections[vehicle_id] = SocCorrection(value, sensor)
        self._notify()
        if run:
            self.hass.async_create_task(self.async_run("soc", [vehicle_id]))

    def _expire_soc_corrections(self) -> None:
        for vehicle in self.site.vehicles:
            correction = self.soc_corrections.get(vehicle.device_id)
            if correction is None:
                continue
            sensor = read_soc(self.hass, vehicle.soc_entity)
            if sensor is not None and sensor != correction.sensor_value:
                del self.soc_corrections[vehicle.device_id]
                self._notify()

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
                self._expire_soc_corrections()
                request = build_run_request(
                    self.hass, self.site, control_slots, self.soc_corrections
                )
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
