"""Site model: the devices and meters configured in Home Assistant."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import time
from enum import StrEnum
from typing import Any, Final

from ..const import DOMAIN, PHASE_VOLTAGE_V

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
    storage_cost_ct_kwh: float = 0.0
    battery_profile: str | None = None


@dataclass(frozen=True, slots=True)
class Vehicle:
    device_id: str
    name: str
    subentry_id: str
    capacity_wh: float
    max_charge_power_w: float
    soc_entity: str | None = None
    plugged_entity: str | None = None
    weekly_plan: tuple[PlanEntry, ...] = ()
    cheap_price_ct_kwh: float | None = None
    battery_profile: str | None = None


@dataclass(frozen=True, slots=True)
class PlanEntry:
    """Target SoC by a time of day on a weekday (0 = Monday)."""

    weekday: int
    departure: time
    soc: float


class Fallback(StrEnum):
    STOP = "stop"
    MAX = "max"


class Phases(StrEnum):
    ONE = "1"
    THREE = "3"
    AUTO = "auto"


class Tariff(StrEnum):
    """Electricity price source; EOS keeps the price configuration made in EOS."""

    EOS = "eos"
    FIXED = "fixed"
    DYNAMIC = "dynamic"
    TIBBER = "tibber"


class PriceForecast(StrEnum):
    """How EOS extends a dynamic tariff beyond the published day-ahead prices."""

    SEASONAL = "seasonal"
    WEATHER = "weather"


@dataclass(frozen=True, slots=True)
class PvPlane:
    name: str
    inverter_id: str
    peak_power_kwp: float
    tilt: float
    azimuth: float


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
    current_setpoint_entity: str | None = None
    power_setpoint_entity: str | None = None
    enable_entity: str | None = None
    energy_entity: str | None = None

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
    planes: tuple[PvPlane, ...] = ()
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
