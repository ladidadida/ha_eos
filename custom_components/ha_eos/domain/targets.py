"""Charge targets of vehicles: weekly plan, one-off target and charge limit."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .site import Vehicle


@dataclass(slots=True)
class VehicleTargets:
    """Charge limit and one-off target of a vehicle, set through its entities."""

    charge_limit: float = 100.0
    one_off_soc: float = 100.0
    one_off_at: datetime | None = None
    one_off_active: bool = False
    weekly_active: bool = True


@dataclass(slots=True)
class ChargeNow:
    """Charging at full power up to a target, bypassing the plan."""

    active: bool = False
    soc: float = 100.0
    use_battery: bool = False


def charge_now_reached(charge_now: ChargeNow, soc: float | None, charge_limit: float) -> bool:
    return soc is not None and soc >= min(charge_now.soc, charge_limit)


@dataclass(frozen=True, slots=True)
class ChargeTarget:
    at: datetime
    soc: float
    one_off: bool


def next_target(vehicle: Vehicle, targets: VehicleTargets, now: datetime) -> ChargeTarget | None:
    """The earliest upcoming target of the weekly plan (unless paused) and the one-off target."""
    candidates: list[ChargeTarget] = []
    if targets.one_off_active and targets.one_off_at is not None and targets.one_off_at > now:
        candidates.append(ChargeTarget(targets.one_off_at, targets.one_off_soc, True))
    for entry in vehicle.weekly_plan if targets.weekly_active else ():
        day = now.date() + timedelta(days=(entry.weekday - now.weekday()) % 7)
        at = datetime.combine(day, entry.departure, tzinfo=now.tzinfo)
        if at <= now:
            at = datetime.combine(day + timedelta(days=7), entry.departure, tzinfo=now.tzinfo)
        candidates.append(ChargeTarget(at, entry.soc, False))
    return min(candidates, key=lambda t: (t.at, not t.one_off), default=None)


def target_config(vehicle: Vehicle, targets: VehicleTargets, now: datetime) -> dict[str, Any]:
    """EOS settings of a vehicle's targets; the target never exceeds the limit."""
    limit = round(targets.charge_limit)
    target = next_target(vehicle, targets, now)
    price = vehicle.cheap_price_ct_kwh
    return {
        "max_soc_percentage": limit,
        "min_soc_percentage": min(round(target.soc), limit) if target else 0,
        "min_soc_deadline_datetime": target.at.isoformat() if target else None,
        "soc_value_steps": [[limit, price / 100]] if price and limit > 0 else None,
    }
