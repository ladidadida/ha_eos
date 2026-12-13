"""Site model: devices and meters configured in Home Assistant, and their EOS representation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry

from .const import (
    CONF_CAPACITY_WH,
    CONF_CHARGING_POWER_ENTITY,
    CONF_CONNECTED_ENTITY,
    CONF_CURRENT_SETPOINT_ENTITY,
    CONF_DEVICE_ID,
    CONF_DISCHARGE_ENABLE_ENTITY,
    CONF_DISCHARGE_LIMIT_ENTITY,
    CONF_ENABLE_ENTITY,
    CONF_EXPORT_LIMIT_W,
    CONF_EXPORT_POWER_ENTITY,
    CONF_FALLBACK,
    CONF_GRID_CHARGE_POWER_ENTITY,
    CONF_GRID_EXPORT_ENTITY,
    CONF_GRID_IMPORT_ENTITY,
    CONF_HORIZON_HOURS,
    CONF_IMPORT_LIMIT_W,
    CONF_INTERVAL_SEC,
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
    CONF_PHASES,
    CONF_PLUGGED_ENTITY,
    CONF_POWER_SETPOINT_ENTITY,
    CONF_PV_CHARGE_ENABLE_ENTITY,
    CONF_PV_ENERGY_ENTITY,
    CONF_SOC_ENTITY,
    CONF_USE_HA_LOCATION,
    CONF_VEHICLE,
    DOMAIN,
    LOGGER,
    PHASE_VOLTAGE_V,
    PROVIDER_SECTIONS,
    SUBENTRY_BATTERY,
    SUBENTRY_INVERTER,
    SUBENTRY_VEHICLE,
    SUBENTRY_WALLBOX,
    provider_option,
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
    grid_charge_power_entity: str | None = None
    discharge_limit_entity: str | None = None
    discharge_enable_entity: str | None = None
    pv_charge_enable_entity: str | None = None
    export_power_entity: str | None = None


@dataclass(frozen=True, slots=True)
class Vehicle:
    device_id: str
    name: str
    subentry_id: str
    capacity_wh: float
    max_charge_power_w: float
    soc_entity: str | None = None
    plugged_entity: str | None = None


class Fallback(StrEnum):
    STOP = "stop"
    MAX = "max"


class Phases(StrEnum):
    ONE = "1"
    THREE = "3"
    AUTO = "auto"


@dataclass(frozen=True, slots=True)
class Wallbox:
    device_id: str
    name: str
    subentry_id: str
    vehicle_id: str
    phases: Phases
    min_current_a: int
    max_current_a: int
    fallback: Fallback = Fallback.STOP
    connected_entity: str | None = None
    charging_power_entity: str | None = None
    current_setpoint_entity: str | None = None
    power_setpoint_entity: str | None = None
    enable_entity: str | None = None

    @property
    def phase_counts(self) -> tuple[int, ...]:
        return {Phases.ONE: (1,), Phases.THREE: (3,), Phases.AUTO: (1, 3)}[self.phases]

    @property
    def max_power_w(self) -> float:
        return max(self.phase_counts) * self.max_current_a * PHASE_VOLTAGE_V

    def power_steps_w(self) -> list[float]:
        """Charging powers the wallbox can set, ascending."""
        return sorted(
            {
                phases * current * PHASE_VOLTAGE_V
                for phases in self.phase_counts
                for current in range(self.min_current_a, self.max_current_a + 1)
            }
        )


@dataclass(frozen=True, slots=True)
class Site:
    inverters: tuple[Inverter, ...] = ()
    batteries: tuple[Battery, ...] = ()
    vehicles: tuple[Vehicle, ...] = ()
    wallboxes: tuple[Wallbox, ...] = ()
    import_limit_w: float | None = None
    export_limit_w: float | None = None
    meters: Mapping[str, str] = field(default_factory=dict)
    settings: Mapping[str, Any] = field(default_factory=dict)
    use_ha_location: bool = True

    @property
    def storages(self) -> tuple[Battery | Vehicle, ...]:
        return (*self.batteries, *self.vehicles)

    def device_name(self, device_id: str) -> str | None:
        for device in (*self.inverters, *self.storages, *self.wallboxes):
            if device.device_id == device_id:
                return device.name
        return None

    def vehicle(self, device_id: str) -> Vehicle | None:
        return next((v for v in self.vehicles if v.device_id == device_id), None)

    def wallbox_of(self, vehicle_id: str) -> Wallbox | None:
        return next((w for w in self.wallboxes if w.vehicle_id == vehicle_id), None)

    def vehicle_rated_power_w(self, vehicle: Vehicle) -> float:
        """Rated charge power in EOS: the vehicle's, capped by its wallbox."""
        wallbox = self.wallbox_of(vehicle.device_id)
        if wallbox is None:
            return vehicle.max_charge_power_w
        return min(vehicle.max_charge_power_w, wallbox.max_power_w)

    def vehicle_charge_rates(self, vehicle: Vehicle) -> list[float] | None:
        """Charge levels the wallbox can set; None keeps the EOS default.

        Level 1 is the maximum current, at which a weaker vehicle limits itself.
        """
        wallbox = self.wallbox_of(vehicle.device_id)
        rated = self.vehicle_rated_power_w(vehicle)
        if wallbox is None or rated <= 0:
            return None
        levels = [round(p / rated, 6) for p in wallbox.power_steps_w() if p < rated]
        return [0.0, *levels, 1.0]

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
        battery_of = {b.inverter_id: b for b in batteries}

        def ac_charge_limit(inverter: Inverter) -> float | None:
            battery = battery_of.get(inverter.device_id)
            if battery is not None and battery.grid_charge_power_entity is None:
                return 0.0
            return inverter.max_ac_charge_power_w

        return {
            "inverters": {
                inverter.device_id: {
                    "device_id": inverter.device_id,
                    "battery_id": battery.device_id
                    if (battery := battery_of.get(inverter.device_id))
                    else None,
                    "profile_adjustment": {
                        "nominal_power_w": inverter.nominal_power_w,
                        "max_ac_charge_power_w": ac_charge_limit(inverter),
                    },
                }
                for inverter in self.inverters
            },
            "batteries": {
                battery.device_id: {
                    "device_id": battery.device_id,
                    "min_soc_percentage": battery.min_soc,
                    "max_soc_percentage": battery.max_soc,
                    "adapter_supports_discharge_limit": battery.discharge_limit_entity is not None,
                    "pv_charge_switchable": battery.pv_charge_enable_entity is not None,
                    "grid_export_rates": None if battery.export_power_entity else [],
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
                    "charge_rates": self.vehicle_charge_rates(vehicle),
                    "profile_adjustment": {
                        "nominal_capacity_wh": vehicle.capacity_wh,
                        "max_charge_power_w": self.vehicle_rated_power_w(vehicle),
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


def eos_settings(options: Mapping[str, Any]) -> dict[str, Any]:
    """EOS settings chosen in the options, by configuration path; unset ones are left out."""
    settings: dict[str, Any] = {}
    if options.get(CONF_HORIZON_HOURS):
        settings["optimization/horizon_hours"] = int(options[CONF_HORIZON_HOURS])
    if options.get(CONF_INTERVAL_SEC):
        settings["optimization/interval_sec"] = int(options[CONF_INTERVAL_SEC])
    for section in PROVIDER_SECTIONS:
        if provider := options.get(provider_option(section)):
            settings[f"{section}/provider"] = provider
    return settings


def build_site(entry: ConfigEntry) -> Site:
    inverters: list[Inverter] = []
    batteries: list[Battery] = []
    vehicles: list[Vehicle] = []
    wallboxes: list[Wallbox] = []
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
                    charging_power_entity=data.get(CONF_CHARGING_POWER_ENTITY),
                    current_setpoint_entity=data.get(CONF_CURRENT_SETPOINT_ENTITY),
                    power_setpoint_entity=data.get(CONF_POWER_SETPOINT_ENTITY),
                    enable_entity=data.get(CONF_ENABLE_ENTITY),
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
        wallboxes=tuple(sorted(wallboxes, key=lambda d: d.device_id)),
        import_limit_w=_float(options.get(CONF_IMPORT_LIMIT_W)),
        export_limit_w=_float(options.get(CONF_EXPORT_LIMIT_W)),
        meters=meters,
        settings=eos_settings(options),
        use_ha_location=bool(options.get(CONF_USE_HA_LOCATION, True)),
    )
