from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.commands import (
    BatteryCommand,
    VehicleCommand,
    battery_command,
    vehicle_command,
)
from custom_components.ha_eos.site import Site, build_site
from eos_client import EnergyManagementPlan

AT = datetime.fromisoformat("2026-12-12T21:00:00+01:00")
EXPIRY = datetime.fromisoformat("2026-12-13T20:30:00+01:00")


def plan(*instructions: tuple[str, str, float | None]) -> EnergyManagementPlan:
    return EnergyManagementPlan.from_json(
        {
            "id": "p",
            "generated_at": "2026-12-12T20:30:00+01:00",
            "valid_until": EXPIRY.isoformat(),
            "instructions": [
                {
                    "resource_id": device,
                    "execution_time": "2026-12-12T20:30:00+01:00",
                    "operation_mode_id": mode,
                    "operation_mode_factor": factor,
                }
                for device, mode, factor in instructions
            ],
        }
    )


@pytest.fixture
def site(config_entry: MockConfigEntry) -> Site:
    return build_site(config_entry)


@pytest.mark.parametrize(
    ("mode", "factor", "expected"),
    [
        ("NON_EXPORT", 1.0, BatteryCommand(0, 0, True, 0)),
        ("SELF_CONSUMPTION", 0.4, BatteryCommand(0, 2000, True, 0)),
        ("FORCED_CHARGE", 0.5, BatteryCommand(2500, 0, True, 0)),
        ("GRID_SUPPORT_EXPORT", 0.2, BatteryCommand(0, 5000, False, 1000)),
        ("IDLE", 1.0, BatteryCommand(0, 0, False, 0)),
        ("PEAK_SHAVING", 1.0, None),
    ],
)
def test_battery_command(
    site: Site, mode: str, factor: float, expected: BatteryCommand | None
) -> None:
    battery = site.batteries[0]
    assert battery_command(plan(("bat1", mode, factor)), site, battery, AT) == expected


def test_grid_charge_is_capped_by_the_inverter(site: Site) -> None:
    inverters = (replace(site.inverters[0], max_ac_charge_power_w=3000), *site.inverters[1:])
    site = replace(site, inverters=inverters)
    command = battery_command(plan(("bat1", "FORCED_CHARGE", 1.0)), site, site.batteries[0], AT)
    assert command is not None and command.grid_charge_power_w == 3000


def test_no_command_without_instruction(site: Site) -> None:
    assert battery_command(None, site, site.batteries[0], AT) is None
    assert battery_command(plan(("bat2", "IDLE", 1.0)), site, site.batteries[0], AT) is None
    assert vehicle_command(plan(("ev1", "IDLE", 1.0)), site.vehicles[0], EXPIRY) is None


def test_vehicle_command(site: Site) -> None:
    ev1 = site.vehicles[0]
    command = vehicle_command(plan(("ev1", "GRID_SUPPORT_IMPORT", 0.25)), ev1, AT)
    assert command == VehicleCommand(2750)
    assert vehicle_command(plan(("ev1", "FORCED_CHARGE", 1.0)), ev1, AT) is None
