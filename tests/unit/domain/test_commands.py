from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.bridge.config import build_site
from custom_components.ha_eos.domain.commands import (
    BatteryCommand,
    VehicleCommand,
    WallboxCommand,
    battery_command,
    planned_run,
    vehicle_command,
    wallbox_command,
)
from custom_components.ha_eos.domain.site import Phases, Site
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
    assert vehicle_command(plan(("ev1", "IDLE", 1.0)), site, site.vehicles[0], EXPIRY) is None


def test_vehicle_command(site: Site) -> None:
    ev1 = site.vehicles[0]
    command = vehicle_command(plan(("ev1", "GRID_SUPPORT_IMPORT", 0.25)), site, ev1, AT)
    assert command == VehicleCommand(2750)
    assert vehicle_command(plan(("ev1", "FORCED_CHARGE", 1.0)), site, ev1, AT) is None


@pytest.mark.parametrize(
    ("phases", "level", "expected"),
    [
        (Phases.THREE, 0.0, WallboxCommand(False, 0.0)),
        (Phases.THREE, 1.0, WallboxCommand(True, 11000, 3, 16)),
        (Phases.THREE, 4140 / 11000, WallboxCommand(True, 4140, 3, 6)),
        (Phases.THREE, 0.1, WallboxCommand(True, 1100, 3, 6)),
        (Phases.ONE, 2300 / 3680, WallboxCommand(True, 2300, 1, 10)),
        (Phases.AUTO, 2300 / 11000, WallboxCommand(True, 2300, 1, 10)),
        (Phases.AUTO, 6900 / 11000, WallboxCommand(True, 6900, 3, 10)),
    ],
)
def test_wallbox_command(
    site: Site, phases: Phases, level: float, expected: WallboxCommand
) -> None:
    wallbox = replace(site.wallboxes[0], phases=phases)
    site = replace(site, wallboxes=(wallbox,))
    mode = "GRID_SUPPORT_IMPORT" if level else "IDLE"
    command = wallbox_command(plan(("ev1", mode, level or 1.0)), site, wallbox, AT)
    assert command is not None
    assert command.power_w == pytest.approx(expected.power_w)
    assert replace(command, power_w=expected.power_w) == expected


def test_wallbox_without_vehicle_has_no_command(site: Site) -> None:
    wallbox = replace(site.wallboxes[0], vehicle_id="gone")
    assert wallbox_command(plan(("ev1", "IDLE", 1.0)), site, wallbox, AT) is None


def timed_plan(*runs: tuple[str, str]) -> EnergyManagementPlan:
    return EnergyManagementPlan.from_json(
        {
            "id": "p",
            "generated_at": "2026-12-12T20:30:00+01:00",
            "instructions": [
                {
                    "resource_id": "bat1",
                    "execution_time": f"2026-12-12T{time}:00+01:00",
                    "operation_mode_id": mode,
                    "operation_mode_factor": 1.0,
                }
                for time, mode in runs
            ],
        }
    )


def test_planned_run() -> None:
    runs = timed_plan(
        ("20:30", "NON_EXPORT"),
        ("21:00", "FORCED_CHARGE"),
        ("21:15", "FORCED_CHARGE"),
        ("21:30", "NON_EXPORT"),
    )
    at = datetime.fromisoformat("2026-12-12T21:20:00+01:00")
    assert planned_run(runs, "bat1", at) == ("FORCED_CHARGE", timedelta(minutes=30))
    assert planned_run(runs, "bat1", AT.replace(hour=22)) == ("NON_EXPORT", None)
    assert planned_run(runs, "bat2", at) is None
    assert planned_run(runs, "bat1", AT.replace(hour=20, minute=0)) is None
