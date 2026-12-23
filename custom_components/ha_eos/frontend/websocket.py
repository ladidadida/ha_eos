"""Websocket commands for the cards: plan overview and vehicle charge plans."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components.websocket_api import async_register_command
from homeassistant.components.websocket_api.connection import ActiveConnection
from homeassistant.components.websocket_api.decorators import websocket_command
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_loaded_integration
from homeassistant.util import dt as dt_util

from eos_client import NativeSolution

from ..const import CONF_CHEAP_PRICE_CT_KWH, CONF_WEEKLY_PLAN, DOMAIN, WEEKDAYS
from ..domain.site import METER_GRID_IMPORT, Vehicle
from ..domain.targets import next_target

if TYPE_CHECKING:
    from ..bridge.runtime import EosConfigEntry

VEHICLE_ENTITIES = (
    ("number", "charge_limit"),
    ("number", "one_off_soc"),
    ("datetime", "one_off_departure"),
    ("switch", "one_off"),
    ("switch", "weekly_plan"),
    ("sensor", "next_target"),
    ("switch", "charge_now"),
    ("number", "charge_now_soc"),
    ("switch", "charge_now_battery"),
)
SLOT_KEYS = {
    "price": "elec_price_amt_kwh",
    "feed_in": "feed_in_tariff_amt_kwh",
    "pv_wh": "pvforecast_ac_energy_wh",
    "load_wh": "loadforecast_energy_wh",
    "grid_import_wh": "grid_consumption_energy_wh",
    "grid_export_wh": "grid_feedin_energy_wh",
}
PLAN_SCHEMA = probatio.Schema(
    {
        probatio.Optional(f"{day}_{field}"): probatio.Any(None, str, probatio.Coerce(float))
        for day in WEEKDAYS
        for field in ("time", "soc")
    }
)


@callback
def async_register(hass: HomeAssistant) -> None:
    async_register_command(hass, ws_overview)
    async_register_command(hass, ws_update_vehicle)


def _entry(hass: HomeAssistant, entry_id: str | None) -> EosConfigEntry | None:
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED and (entry_id is None or e.entry_id == entry_id)
    ]
    return entries[0] if entries else None


def _vehicle(hass: HomeAssistant, entry: EosConfigEntry, vehicle: Vehicle) -> dict[str, Any]:
    registry = er.async_get(hass)
    runtime = entry.runtime_data
    site = runtime.site
    target = next_target(vehicle, runtime.runner.targets[vehicle.device_id], dt_util.now())
    subentry = entry.subentries[vehicle.subentry_id]
    wallbox = site.wallbox_of(vehicle.device_id)
    return {
        "id": vehicle.device_id,
        "name": vehicle.name,
        "soc_entity": vehicle.soc_entity,
        "plugged_entity": wallbox.connected_entity if wallbox else vehicle.plugged_entity,
        "rated_power_w": site.vehicle_rated_power_w(vehicle),
        "capacity_wh": vehicle.capacity_wh,
        "entities": {
            key: registry.async_get_entity_id(
                domain, DOMAIN, f"{entry.entry_id}_{vehicle.device_id}_{key}"
            )
            for domain, key in VEHICLE_ENTITIES
        },
        "weekly_plan": dict(subentry.data.get(CONF_WEEKLY_PLAN) or {}),
        "cheap_price_ct_kwh": vehicle.cheap_price_ct_kwh,
        "next_target": None
        if target is None
        else {"at": target.at.isoformat(), "soc": target.soc, "one_off": target.one_off},
    }


def overview(hass: HomeAssistant, entry: EosConfigEntry) -> dict[str, Any]:
    runtime = entry.runtime_data
    site = runtime.site
    data = runtime.coordinator.data
    solution = data.solution if data else None
    plan = data.plan if data else None
    registry = er.async_get(hass)

    slots: dict[str, dict[str, Any]] = {}
    if solution is not None:
        for frame in (solution.prediction, solution.solution):
            for slot in frame:
                row = slots.setdefault(slot.start.isoformat(), {"start": slot.start.isoformat()})
                for name, key in SLOT_KEYS.items():
                    if key in slot.values:
                        row[name] = slot.values[key]
                row.setdefault("soc", {}).update(
                    {
                        device.device_id: round(value * 100, 1)
                        for device in site.storages
                        if (value := slot.values.get(f"{device.device_id}_soc_factor")) is not None
                    }
                )

    def control(device_id: str) -> str | None:
        return registry.async_get_entity_id(
            "switch", DOMAIN, f"{entry.entry_id}_{device_id}_control"
        )

    devices = [
        {
            "id": device.device_id,
            "name": device.name,
            "kind": kind,
            "soc_entity": device.soc_entity,
            "control": control(device.device_id) if kind == "battery" else None,
            "modes": [
                {
                    "start": i.execution_time.isoformat(),
                    "mode": i.operation_mode_id,
                    "factor": i.operation_mode_factor,
                }
                for i in (plan.instructions if plan else ())
                if i.resource_id == device.device_id
            ],
        }
        for device, kind in (
            *((b, "battery") for b in site.batteries),
            *((v, "vehicle") for v in site.vehicles),
        )
    ]
    return {
        "entry_id": entry.entry_id,
        "version": str(async_get_loaded_integration(hass, DOMAIN).version),
        "now": dt_util.now().isoformat(),
        "currency": hass.config.currency,
        "generated_at": plan.generated_at.isoformat() if plan else None,
        "valid_until": plan.valid_until.isoformat() if plan and plan.valid_until else None,
        "total_costs": solution.total_costs if solution else None,
        "total_revenues": solution.total_revenues if solution else None,
        "slots": sorted(slots.values(), key=lambda row: row["start"]),
        "devices": devices,
        "wallboxes": [
            {
                "id": w.device_id,
                "name": w.name,
                "vehicle": w.vehicle_id,
                "control": control(w.device_id),
            }
            for w in site.wallboxes
        ],
        "vehicles": [_vehicle(hass, entry, v) for v in site.vehicles],
        "statistics": _statistics(hass, entry),
        "tail": _tail(data.native if data else None, [b.device_id for b in site.batteries]),
    }


def _tail(native: NativeSolution | None, batteries: list[str]) -> dict[str, Any] | None:
    """EOS's forecast after the plan, all house batteries combined; None without one."""
    if native is None or not native.tail:
        return None
    return {
        "storage": batteries[0] if len(batteries) == 1 else None,
        "slots": [
            {
                "start": s.start.isoformat(),
                "price": s.price,
                "pv_wh": s.pv_wh,
                "load_wh": s.load_wh,
                "soc": round(s.soc_percentage, 1),
                "discharge_wh": s.discharge_wh,
            }
            for s in native.tail
        ],
    }


def _statistics(hass: HomeAssistant, entry: EosConfigEntry) -> dict[str, Any]:
    """Entities whose long-term statistics the statistics card shows."""
    registry = er.async_get(hass)
    site = entry.runtime_data.site

    def sensor(key: str) -> str | None:
        return registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{key}")

    return {
        "grid_meter": site.meters.get(METER_GRID_IMPORT),
        "grid_cost": sensor("grid_cost"),
        "savings": sensor("savings"),
        "feed_in_revenue": sensor("feed_in_revenue"),
        "vehicles": [
            {
                "id": w.vehicle_id,
                "name": vehicle.name,
                "meter": w.energy_entity,
                "charging_cost": sensor(f"{w.vehicle_id}_charging_cost"),
                "charging_savings": sensor(f"{w.vehicle_id}_charging_savings"),
            }
            for w in site.wallboxes
            if w.energy_entity and (vehicle := site.vehicle(w.vehicle_id))
        ],
    }


@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/overview",
        probatio.Optional("entry_id"): str,
    }
)
@callback
def ws_overview(hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]) -> None:
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "EOS Bridge is not loaded")
        return
    connection.send_result(msg["id"], overview(hass, entry))


@websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/vehicle/update",
        probatio.Optional("entry_id"): str,
        probatio.Required("vehicle"): str,
        probatio.Optional(CONF_WEEKLY_PLAN): PLAN_SCHEMA,
        probatio.Optional(CONF_CHEAP_PRICE_CT_KWH): probatio.Any(
            None, probatio.All(probatio.Coerce(float), probatio.Range(min=0, max=200))
        ),
    }
)
@callback
def ws_update_vehicle(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change a vehicle's weekly plan or cheap charging price; the entry reloads.

    Allowed to every user who may control the vehicle's one-off target.
    """
    entry = _entry(hass, msg.get("entry_id"))
    vehicle = entry.runtime_data.site.vehicle(msg["vehicle"]) if entry else None
    if entry is None or vehicle is None:
        connection.send_error(msg["id"], "not_found", "Vehicle not found")
        return
    one_off = er.async_get(hass).async_get_entity_id(
        "switch", DOMAIN, f"{entry.entry_id}_{vehicle.device_id}_one_off"
    )
    user = connection.user
    if not user.is_admin and (
        one_off is None or not user.permissions.check_entity(one_off, POLICY_CONTROL)
    ):
        raise Unauthorized(entity_id=one_off, permission=POLICY_CONTROL)
    subentry = entry.subentries[vehicle.subentry_id]
    data = dict(subentry.data)
    if CONF_WEEKLY_PLAN in msg:
        plan = {k: v for k, v in msg[CONF_WEEKLY_PLAN].items() if v not in (None, "")}
        for day in WEEKDAYS:
            if (f"{day}_time" in plan) != (f"{day}_soc" in plan):
                connection.send_error(
                    msg["id"], "plan_incomplete", "Each day needs a time and a target, or neither"
                )
                return
            if f"{day}_time" in plan:
                if (departure := dt_util.parse_time(str(plan[f"{day}_time"]))) is None:
                    connection.send_error(msg["id"], "invalid_time", f"Invalid time for {day}")
                    return
                plan[f"{day}_time"] = departure.isoformat()
        data[CONF_WEEKLY_PLAN] = plan
    if CONF_CHEAP_PRICE_CT_KWH in msg:
        data.pop(CONF_CHEAP_PRICE_CT_KWH, None)
        if msg[CONF_CHEAP_PRICE_CT_KWH] is not None:
            data[CONF_CHEAP_PRICE_CT_KWH] = msg[CONF_CHEAP_PRICE_CT_KWH]
    hass.config_entries.async_update_subentry(entry, subentry, data=data)
    connection.send_result(msg["id"])
