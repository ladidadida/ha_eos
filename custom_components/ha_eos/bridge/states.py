"""Measurements read from Home Assistant states."""

from __future__ import annotations

from typing import Any

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, PERCENTAGE, STATE_ON, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_conversion import EnergyConverter

from ..const import LOGGER
from ..domain.site import Site, Vehicle

ENERGY_UNITS = {
    UnitOfEnergy.WATT_HOUR,
    UnitOfEnergy.KILO_WATT_HOUR,
    UnitOfEnergy.MEGA_WATT_HOUR,
}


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


def build_run_request(
    hass: HomeAssistant,
    site: Site,
    control_slots: int,
) -> dict[str, Any]:
    soc: dict[str, float] = {}
    for device in site.storages:
        if (value := read_soc(hass, device.soc_entity)) is not None:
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
