from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from eos_client import (
    BatteryControls,
    EnergyManagementPlan,
    EosResponseError,
    Health,
    Instruction,
    NativeSolution,
    OptimizationSolution,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"


def load(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


@pytest.fixture
def plan() -> EnergyManagementPlan:
    return EnergyManagementPlan.from_json(load("plan"))


def test_health_fixture() -> None:
    assert Health.from_json(load("health")).status == "alive"


def test_plan_is_sorted_and_lists_all_resources(plan: EnergyManagementPlan) -> None:
    times = [i.execution_time for i in plan.instructions]
    assert times == sorted(times)
    assert set(plan.resource_ids) == {"bat1", "bat2", "ev1", "ev2"}


def test_active_instructions_follow_the_last_change(plan: EnergyManagementPlan) -> None:
    assert plan.valid_from is not None
    start = plan.valid_from
    first = plan.active_instructions(start)
    assert set(first) == {"bat1", "bat2", "ev1", "ev2"}

    ev1_changes = [i for i in plan.instructions if i.resource_id == "ev1"]
    charging = next(i for i in ev1_changes if i.operation_mode_id == "GRID_SUPPORT_IMPORT")
    at = charging.execution_time + timedelta(minutes=1)
    assert plan.active_instructions(at)["ev1"] == charging
    assert plan.active_instructions(charging.execution_time)["ev1"] == charging
    before = charging.execution_time - timedelta(seconds=1)
    assert plan.active_instructions(before)["ev1"].operation_mode_id == "IDLE"


def test_nothing_is_active_before_start_or_after_expiry(plan: EnergyManagementPlan) -> None:
    assert plan.valid_from is not None and plan.valid_until is not None
    assert plan.active_instructions(plan.valid_from - timedelta(seconds=1)) == {}
    assert plan.is_expired(plan.valid_until)
    assert plan.active_instructions(plan.valid_until) == {}


def test_upcoming_instructions(plan: EnergyManagementPlan) -> None:
    assert plan.valid_from is not None
    upcoming = plan.upcoming_instructions("ev1", plan.valid_from)
    assert upcoming and all(i.resource_id == "ev1" for i in upcoming)
    assert all(i.execution_time > plan.valid_from for i in upcoming)


def test_instruction_resource_from_id() -> None:
    instruction = Instruction.from_json(
        {"id": "bat1@abc", "execution_time": "2026-12-12T20:30:00+01:00", "type": "X"}
    )
    assert instruction.resource_id == "bat1"
    assert instruction.operation_mode_id is None


@pytest.mark.parametrize(
    "data",
    [
        {"execution_time": "2026-12-12T20:30:00+01:00"},
        {"resource_id": "bat1", "execution_time": "2026-12-12T20:30:00"},
        {"resource_id": "bat1"},
        [],
    ],
)
def test_invalid_instruction(data: Any) -> None:
    with pytest.raises(EosResponseError):
        Instruction.from_json(data)


def instruction(mode: str, factor: float | None = 1.0) -> Instruction:
    return Instruction.from_json(
        {
            "resource_id": "x",
            "execution_time": "2026-12-12T20:30:00+01:00",
            "operation_mode_id": mode,
            "operation_mode_factor": factor,
        }
    )


@pytest.mark.parametrize(
    ("mode", "factor", "expected"),
    [
        ("IDLE", 1.0, BatteryControls(0.0, 0.0, False, 0.0)),
        ("NON_EXPORT", 1.0, BatteryControls(0.0, 0.0, True, 0.0)),
        ("SELF_CONSUMPTION", 0.4, BatteryControls(0.0, 0.4, True, 0.0)),
        ("FORCED_CHARGE", 0.5, BatteryControls(0.5, 0.0, True, 0.0)),
        ("GRID_SUPPORT_EXPORT", 0.3, BatteryControls(0.0, 1.0, False, 0.3)),
        ("PEAK_SHAVING", 1.0, None),
        ("GRID_SUPPORT_IMPORT", 1.0, None),
        ("FORCED_CHARGE", None, None),
        ("FORCED_CHARGE", 1.5, None),
        ("SELF_CONSUMPTION", -0.1, None),
    ],
)
def test_battery_controls(
    mode: str, factor: float | None, expected: BatteryControls | None
) -> None:
    assert instruction(mode, factor).battery_controls() == expected


@pytest.mark.parametrize(
    ("mode", "factor", "expected"),
    [
        ("IDLE", 1.0, 0.0),
        ("GRID_SUPPORT_IMPORT", 0.6, 0.6),
        ("GRID_SUPPORT_IMPORT", None, None),
        ("GRID_SUPPORT_IMPORT", 2.0, None),
        ("FORCED_CHARGE", 1.0, None),
    ],
)
def test_vehicle_charge_level(mode: str, factor: float | None, expected: float | None) -> None:
    assert instruction(mode, factor).vehicle_charge_level() == expected


def test_solution_slots() -> None:
    solution = OptimizationSolution.from_json(load("solution"))
    assert solution.total_revenues is not None
    first = solution.solution[0]
    assert solution.solution_at(first.start + timedelta(minutes=5)) == first
    assert first.values["bat1_soc_factor"] == pytest.approx(0.4)
    assert solution.prediction_at(first.start) is not None
    assert solution.solution_at(first.start - timedelta(seconds=1)) is None
    assert solution.valid_until is not None
    assert solution.solution_at(solution.valid_until) is None


def test_native_solution() -> None:
    native = NativeSolution.from_json(load("native_solution"))
    assert native.battery_ids == ("bat1", "bat2")
    assert native.vehicle_ids == ("ev1", "ev2")
    assert native.plan_id is not None and native.plan_id.startswith("plan-")
    assert native.warnings[0].code == "vehicle_target_unreachable"
    assert native.warnings[0].devices == ("ev2",)
    first, second = native.tail
    assert first.start == datetime.fromisoformat("2026-12-13T20:30:00+01:00")
    assert second.start - first.start == timedelta(minutes=15)
    assert (second.price, second.load_wh, second.discharge_wh) == (0.405, 209.0, 224.0)
    assert second.soc_percentage == 31.5


def test_native_solution_without_tail() -> None:
    data = load("native_solution")
    data["terminal_value"] = None
    assert NativeSolution.from_json(data).tail == ()


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(EosResponseError):
        EnergyManagementPlan.from_json(
            {"id": "p", "generated_at": datetime(2026, 1, 1).isoformat(), "instructions": []}
        )
