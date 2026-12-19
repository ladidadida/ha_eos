"""The site as configured in the config entry and its subentries."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import time
from typing import Any

from homeassistant.config_entries import ConfigEntry

from ..const import (
    CONF_AZIMUTH,
    CONF_BATTERY_PROFILE,
    CONF_CAPACITY_WH,
    CONF_CHEAP_PRICE_CT_KWH,
    CONF_CONNECTED_ENTITY,
    CONF_CURRENT_SETPOINT_ENTITY,
    CONF_DEVICE_ID,
    CONF_DISCHARGE_ENABLE_ENTITY,
    CONF_DISCHARGE_LIMIT_ENTITY,
    CONF_ENABLE_ENTITY,
    CONF_ENERGY_ENTITY,
    CONF_EXPORT_LIMIT_W,
    CONF_EXPORT_POWER_ENTITY,
    CONF_FALLBACK,
    CONF_GRID_CHARGE_POWER_ENTITY,
    CONF_GRID_EXPORT_ENTITY,
    CONF_GRID_IMPORT_ENTITY,
    CONF_IMPORT_LIMIT_W,
    CONF_INVERTER,
    CONF_LOAD_ENTITY,
    CONF_MAX_AC_CHARGE_POWER_W,
    CONF_MAX_CHARGE_POWER_W,
    CONF_MAX_CURRENT_A,
    CONF_MAX_DISCHARGE_POWER_W,
    CONF_MAX_SOC,
    CONF_MIN_CURRENT_A,
    CONF_MIN_SOC,
    CONF_NOMINAL_POWER_W,
    CONF_PEAK_POWER_KWP,
    CONF_PHASES,
    CONF_PLUGGED_ENTITY,
    CONF_POWER_SETPOINT_ENTITY,
    CONF_PV_CHARGE_ENABLE_ENTITY,
    CONF_PV_ENERGY_ENTITY,
    CONF_SOC_ENTITY,
    CONF_STORAGE_COST_CT_KWH,
    CONF_TILT,
    CONF_USE_HA_LOCATION,
    CONF_VEHICLE,
    CONF_WEEKLY_PLAN,
    SUBENTRY_BATTERY,
    SUBENTRY_INVERTER,
    SUBENTRY_PV_PLANE,
    SUBENTRY_VEHICLE,
    SUBENTRY_WALLBOX,
    WEEKDAYS,
)
from ..domain.eos_config import eos_settings
from ..domain.site import (
    METER_GRID_EXPORT,
    METER_GRID_IMPORT,
    METER_LOAD,
    Battery,
    Fallback,
    Inverter,
    Phases,
    PlanEntry,
    PvPlane,
    Site,
    Vehicle,
    Wallbox,
    pv_meter_key,
)


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def weekly_plan(data: Mapping[str, Any]) -> tuple[PlanEntry, ...]:
    """Complete weekday entries of a vehicle's weekly plan section."""
    entries = []
    for weekday, day in enumerate(WEEKDAYS):
        departure, soc = data.get(f"{day}_time"), data.get(f"{day}_soc")
        if departure is not None and soc is not None:
            entries.append(PlanEntry(weekday, time.fromisoformat(departure), float(soc)))
    return tuple(entries)


def site_meters(options: Mapping[str, Any], inverters: list[Inverter]) -> dict[str, str]:
    meters: dict[str, str] = {}
    for key, conf in (
        (METER_GRID_IMPORT, CONF_GRID_IMPORT_ENTITY),
        (METER_GRID_EXPORT, CONF_GRID_EXPORT_ENTITY),
        (METER_LOAD, CONF_LOAD_ENTITY),
    ):
        if options.get(conf):
            meters[key] = options[conf]
    for inverter in inverters:
        if inverter.pv_energy_entity:
            meters[pv_meter_key(inverter.device_id)] = inverter.pv_energy_entity
    return meters


def build_site(entry: ConfigEntry) -> Site:
    inverters: list[Inverter] = []
    batteries: list[Battery] = []
    vehicles: list[Vehicle] = []
    wallboxes: list[Wallbox] = []
    planes: list[PvPlane] = []
    for subentry in entry.subentries.values():
        data = subentry.data
        if subentry.subentry_type == SUBENTRY_INVERTER:
            inverters.append(
                Inverter(
                    device_id=data[CONF_DEVICE_ID],
                    name=subentry.title,
                    subentry_id=subentry.subentry_id,
                    nominal_power_w=float(data[CONF_NOMINAL_POWER_W]),
                    max_ac_charge_power_w=_float(data.get(CONF_MAX_AC_CHARGE_POWER_W)),
                    pv_energy_entity=data.get(CONF_PV_ENERGY_ENTITY),
                )
            )
        elif subentry.subentry_type == SUBENTRY_BATTERY:
            batteries.append(
                Battery(
                    device_id=data[CONF_DEVICE_ID],
                    name=subentry.title,
                    subentry_id=subentry.subentry_id,
                    inverter_id=data[CONF_INVERTER],
                    capacity_wh=float(data[CONF_CAPACITY_WH]),
                    max_charge_power_w=float(data[CONF_MAX_CHARGE_POWER_W]),
                    max_discharge_power_w=float(data[CONF_MAX_DISCHARGE_POWER_W]),
                    min_soc=float(data.get(CONF_MIN_SOC, 0)),
                    max_soc=float(data.get(CONF_MAX_SOC, 100)),
                    soc_entity=data.get(CONF_SOC_ENTITY),
                    grid_charge_power_entity=data.get(CONF_GRID_CHARGE_POWER_ENTITY),
                    discharge_limit_entity=data.get(CONF_DISCHARGE_LIMIT_ENTITY),
                    discharge_enable_entity=data.get(CONF_DISCHARGE_ENABLE_ENTITY),
                    pv_charge_enable_entity=data.get(CONF_PV_CHARGE_ENABLE_ENTITY),
                    export_power_entity=data.get(CONF_EXPORT_POWER_ENTITY),
                    storage_cost_ct_kwh=float(data.get(CONF_STORAGE_COST_CT_KWH) or 0),
                    battery_profile=data.get(CONF_BATTERY_PROFILE) or None,
                )
            )
        elif subentry.subentry_type == SUBENTRY_VEHICLE:
            vehicles.append(
                Vehicle(
                    device_id=data[CONF_DEVICE_ID],
                    name=subentry.title,
                    subentry_id=subentry.subentry_id,
                    capacity_wh=float(data[CONF_CAPACITY_WH]),
                    max_charge_power_w=float(data[CONF_MAX_CHARGE_POWER_W]),
                    soc_entity=data.get(CONF_SOC_ENTITY),
                    plugged_entity=data.get(CONF_PLUGGED_ENTITY),
                    weekly_plan=weekly_plan(data.get(CONF_WEEKLY_PLAN) or {}),
                    cheap_price_ct_kwh=_float(data.get(CONF_CHEAP_PRICE_CT_KWH)),
                    battery_profile=data.get(CONF_BATTERY_PROFILE) or None,
                )
            )
        elif subentry.subentry_type == SUBENTRY_WALLBOX:
            wallboxes.append(
                Wallbox(
                    device_id=data[CONF_DEVICE_ID],
                    name=subentry.title,
                    subentry_id=subentry.subentry_id,
                    vehicle_id=data[CONF_VEHICLE],
                    phases=Phases(data[CONF_PHASES]),
                    min_current_a=int(data[CONF_MIN_CURRENT_A]),
                    max_current_a=int(data[CONF_MAX_CURRENT_A]),
                    fallback=Fallback(data.get(CONF_FALLBACK, Fallback.STOP)),
                    connected_entity=data.get(CONF_CONNECTED_ENTITY),
                    current_setpoint_entity=data.get(CONF_CURRENT_SETPOINT_ENTITY),
                    power_setpoint_entity=data.get(CONF_POWER_SETPOINT_ENTITY),
                    enable_entity=data.get(CONF_ENABLE_ENTITY),
                    energy_entity=data.get(CONF_ENERGY_ENTITY),
                )
            )

        elif subentry.subentry_type == SUBENTRY_PV_PLANE:
            planes.append(
                PvPlane(
                    name=subentry.title,
                    inverter_id=data[CONF_INVERTER],
                    peak_power_kwp=float(data[CONF_PEAK_POWER_KWP]),
                    tilt=float(data[CONF_TILT]),
                    azimuth=float(data[CONF_AZIMUTH]),
                )
            )

    options = entry.options
    sorted_planes = tuple(sorted(planes, key=lambda p: p.name))
    return Site(
        inverters=tuple(sorted(inverters, key=lambda d: d.device_id)),
        batteries=tuple(sorted(batteries, key=lambda d: d.device_id)),
        vehicles=tuple(sorted(vehicles, key=lambda d: d.device_id)),
        wallboxes=tuple(sorted(wallboxes, key=lambda d: d.device_id)),
        import_limit_w=_float(options.get(CONF_IMPORT_LIMIT_W)),
        export_limit_w=_float(options.get(CONF_EXPORT_LIMIT_W)),
        meters=site_meters(options, inverters),
        planes=sorted_planes,
        settings=eos_settings(options, sorted_planes, tuple(inverters)),
        use_ha_location=bool(options.get(CONF_USE_HA_LOCATION, True)),
    )
