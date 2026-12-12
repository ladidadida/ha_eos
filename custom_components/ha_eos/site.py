"""Site model: devices and meters configured in Home Assistant, and their EOS representation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry

from .const import (
    CONF_CAPACITY_WH,
    CONF_DEVICE_ID,
    CONF_EXPORT_LIMIT_W,
    CONF_GRID_EXPORT_ENTITY,
    CONF_GRID_IMPORT_ENTITY,
    CONF_IMPORT_LIMIT_W,
    CONF_INVERTER,
    CONF_LOAD_ENTITY,
    CONF_MAX_AC_CHARGE_POWER_W,
    CONF_MAX_CHARGE_POWER_W,
    CONF_MAX_DISCHARGE_POWER_W,
    CONF_MAX_SOC,
    CONF_MIN_SOC,
    CONF_NOMINAL_POWER_W,
    CONF_PLUGGED_ENTITY,
    CONF_PV_ENERGY_ENTITY,
    CONF_SOC_ENTITY,
    DOMAIN,
    LOGGER,
    SUBENTRY_BATTERY,
    SUBENTRY_INVERTER,
    SUBENTRY_VEHICLE,
)

METER_GRID_IMPORT: Final = f"{DOMAIN}-grid-import-emr"
METER_GRID_EXPORT: Final = f"{DOMAIN}-grid-export-emr"
METER_LOAD: Final = f"{DOMAIN}-load-emr"


def pv_meter_key(inverter_id: str) -> str:
    return f"{DOMAIN}-{inverter_id}-pv-emr"


@dataclass(frozen=True, slots=True)
class Inverter:
    device_id: str
    name: str
    subentry_id: str
    nominal_power_w: float
    max_ac_charge_power_w: float | None = None
    pv_energy_entity: str | None = None


@dataclass(frozen=True, slots=True)
class Battery:
    device_id: str
    name: str
    subentry_id: str
    inverter_id: str
    capacity_wh: float
    max_charge_power_w: float
    max_discharge_power_w: float
    min_soc: float
    max_soc: float
    soc_entity: str | None


@dataclass(frozen=True, slots=True)
class Vehicle:
    device_id: str
    name: str
    subentry_id: str
    capacity_wh: float
    max_charge_power_w: float
    soc_entity: str | None = None
    plugged_entity: str | None = None


@dataclass(frozen=True, slots=True)
class Site:
    inverters: tuple[Inverter, ...] = ()
    batteries: tuple[Battery, ...] = ()
    vehicles: tuple[Vehicle, ...] = ()
    import_limit_w: float | None = None
    export_limit_w: float | None = None
    meters: Mapping[str, str] = field(default_factory=dict)

    @property
    def storages(self) -> tuple[Battery | Vehicle, ...]:
        return (*self.batteries, *self.vehicles)

    def device_name(self, device_id: str) -> str | None:
        for device in (*self.inverters, *self.storages):
            if device.device_id == device_id:
                return device.name
        return None

    def eos_devices(self) -> dict[str, dict[str, Any]]:
        """Device maps as written to ``devices/<kind>`` in EOS."""
        inverter_ids = {inverter.device_id for inverter in self.inverters}
        batteries = [b for b in self.batteries if b.inverter_id in inverter_ids]
        for battery in self.batteries:
            if battery.inverter_id not in inverter_ids:
                LOGGER.warning(
                    "Battery %s is not synchronized: its inverter %s does not exist",
                    battery.device_id,
                    battery.inverter_id,
                )
        battery_of = {b.inverter_id: b.device_id for b in batteries}
        return {
            "inverters": {
                inverter.device_id: {
                    "device_id": inverter.device_id,
                    "battery_id": battery_of.get(inverter.device_id),
                    "profile_adjustment": {
                        "nominal_power_w": inverter.nominal_power_w,
                        "max_ac_charge_power_w": inverter.max_ac_charge_power_w,
                    },
                }
                for inverter in self.inverters
            },
            "batteries": {
                battery.device_id: {
                    "device_id": battery.device_id,
                    "min_soc_percentage": battery.min_soc,
                    "max_soc_percentage": battery.max_soc,
                    "profile_adjustment": {
                        "nominal_capacity_wh": battery.capacity_wh,
                        "max_charge_power_w": battery.max_charge_power_w,
                        "max_discharge_power_w": battery.max_discharge_power_w,
                    },
                }
                for battery in batteries
            },
            "electric_vehicles": {
                vehicle.device_id: {
                    "device_id": vehicle.device_id,
                    "profile_adjustment": {
                        "nominal_capacity_wh": vehicle.capacity_wh,
                        "max_charge_power_w": vehicle.max_charge_power_w,
                    },
                }
                for vehicle in self.vehicles
            },
        }

    def eos_meter_keys(self) -> dict[str, list[str] | None]:
        """Measurement key lists as written to ``measurement/<name>`` in EOS."""

        def keys(*candidates: str) -> list[str] | None:
            present = [key for key in candidates if key in self.meters]
            return present or None

        return {
            "grid_import_emr_keys": keys(METER_GRID_IMPORT),
            "grid_export_emr_keys": keys(METER_GRID_EXPORT),
            "load_emr_keys": keys(METER_LOAD),
            "pv_production_emr_keys": keys(*(pv_meter_key(i.device_id) for i in self.inverters)),
        }


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def build_site(entry: ConfigEntry) -> Site:
    inverters: list[Inverter] = []
    batteries: list[Battery] = []
    vehicles: list[Vehicle] = []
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
                )
            )

    options = entry.options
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

    return Site(
        inverters=tuple(sorted(inverters, key=lambda d: d.device_id)),
        batteries=tuple(sorted(batteries, key=lambda d: d.device_id)),
        vehicles=tuple(sorted(vehicles, key=lambda d: d.device_id)),
        import_limit_w=_float(options.get(CONF_IMPORT_LIMIT_W)),
        export_limit_w=_float(options.get(CONF_EXPORT_LIMIT_W)),
        meters=meters,
    )
