"""Response models of the EOS REST API."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .exceptions import EosResponseError


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as err:
        raise EosResponseError(f"Invalid datetime: {value!r}") from err
    if parsed.tzinfo is None:
        raise EosResponseError(f"Datetime without time zone: {value!r}")
    return parsed


def _require_datetime(value: Any) -> datetime:
    parsed = _parse_datetime(value)
    if parsed is None:
        raise EosResponseError("Missing datetime")
    return parsed


def _require_dict(data: Any, what: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise EosResponseError(f"Invalid {what}: expected an object")
    return data


def _float_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


@dataclass(frozen=True, slots=True)
class Health:
    status: str
    version: str
    started_at: datetime | None
    ems_start: datetime | None
    ems_last_run: datetime | None

    @classmethod
    def from_json(cls, data: Any) -> Health:
        if not isinstance(data, dict) or not isinstance(data.get("version"), str):
            raise EosResponseError(f"Invalid health response: {data!r}")
        ems = data.get("energy-management") or {}
        return cls(
            status=str(data.get("status", "")),
            version=data["version"],
            started_at=_parse_datetime(data.get("started_at")),
            ems_start=_parse_datetime(ems.get("start_datetime")),
            ems_last_run=_parse_datetime(ems.get("last_run_datetime")),
        )


@dataclass(frozen=True, slots=True)
class Instruction:
    """One control instruction. It applies from ``execution_time`` until the next one."""

    resource_id: str
    execution_time: datetime
    type: str
    operation_mode_id: str | None
    operation_mode_factor: float | None
    raw: dict[str, Any] = field(repr=False, compare=False)

    @classmethod
    def from_json(cls, data: Any) -> Instruction:
        data = _require_dict(data, "instruction")
        resource_id = data.get("resource_id")
        if not isinstance(resource_id, str) or not resource_id:
            ident = data.get("id")
            resource_id = ident.rsplit("@", 1)[0] if isinstance(ident, str) and "@" in ident else ""
        if not resource_id:
            raise EosResponseError(f"Instruction without resource: {data!r}")
        mode = data.get("operation_mode_id")
        return cls(
            resource_id=resource_id,
            execution_time=_require_datetime(data.get("execution_time")),
            type=str(data.get("type", "")),
            operation_mode_id=mode if isinstance(mode, str) else None,
            operation_mode_factor=_float_or_none(data.get("operation_mode_factor")),
            raw=data,
        )

    def _level(self) -> float | None:
        factor = self.operation_mode_factor
        return factor if factor is not None and 0.0 <= factor <= 1.0 else None

    def battery_controls(self) -> BatteryControls | None:
        """Controls of a stationary battery; None for a mode OHMRAKEL42 does not use."""
        mode, level = self.operation_mode_id, self._level()
        if mode == "IDLE":
            return BatteryControls(0.0, 0.0, False, 0.0)
        if mode == "NON_EXPORT":
            return BatteryControls(0.0, 0.0, True, 0.0)
        if level is None:
            return None
        if mode == "SELF_CONSUMPTION":
            return BatteryControls(0.0, level, True, 0.0)
        if mode == "FORCED_CHARGE":
            return BatteryControls(level, 0.0, True, 0.0)
        if mode == "GRID_SUPPORT_EXPORT":
            return BatteryControls(0.0, 1.0, False, level)
        return None

    def vehicle_charge_level(self) -> float | None:
        """Charge level of a vehicle as factor of its rated charge power; None if unknown."""
        if self.operation_mode_id == "IDLE":
            return 0.0
        if self.operation_mode_id == "GRID_SUPPORT_IMPORT":
            return self._level()
        return None


@dataclass(frozen=True, slots=True)
class BatteryControls:
    """Controls of a battery instruction, levels as factors of the rated power.

    Mirrors ``battery_controls`` in ``akkudoktoreos.optimization.solution``.
    """

    grid_charge: float
    discharge_limit: float
    pv_charge: bool
    export: float


@dataclass(frozen=True, slots=True)
class EnergyManagementPlan:
    id: str
    generated_at: datetime
    valid_from: datetime | None
    valid_until: datetime | None
    instructions: tuple[Instruction, ...]
    comment: str | None = None

    @classmethod
    def from_json(cls, data: Any) -> EnergyManagementPlan:
        data = _require_dict(data, "plan")
        instructions = data.get("instructions") or []
        if not isinstance(instructions, list):
            raise EosResponseError("Invalid plan: instructions is not a list")
        parsed = sorted(
            (Instruction.from_json(item) for item in instructions),
            key=lambda instruction: instruction.execution_time,
        )
        return cls(
            id=str(data.get("id", "")),
            generated_at=_require_datetime(data.get("generated_at")),
            valid_from=_parse_datetime(data.get("valid_from")),
            valid_until=_parse_datetime(data.get("valid_until")),
            instructions=tuple(parsed),
            comment=data.get("comment"),
        )

    @property
    def resource_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(i.resource_id for i in self.instructions))

    def is_expired(self, at: datetime) -> bool:
        return self.valid_until is not None and at >= self.valid_until

    def active_instructions(self, at: datetime) -> dict[str, Instruction]:
        """Instruction in force per resource at ``at``; empty once the plan has expired."""
        if self.is_expired(at):
            return {}
        active: dict[str, Instruction] = {}
        for instruction in self.instructions:
            if instruction.execution_time > at:
                break
            active[instruction.resource_id] = instruction
        return active

    def upcoming_instructions(self, resource_id: str, at: datetime) -> list[Instruction]:
        return [
            i
            for i in self.instructions
            if i.resource_id == resource_id
            and i.execution_time > at
            and (self.valid_until is None or i.execution_time < self.valid_until)
        ]


@dataclass(frozen=True, slots=True)
class SolutionSlot:
    start: datetime
    values: dict[str, float | None]


def _parse_frame(data: Any, what: str) -> tuple[SolutionSlot, ...]:
    if data is None:
        return ()
    frame = _require_dict(data, what)
    rows = _require_dict(frame.get("data") or {}, what)
    slots: list[SolutionSlot] = []
    for key, row in rows.items():
        row = _require_dict(row, what)
        start = _require_datetime(row.get("date_time", key))
        values = {k: _float_or_none(v) for k, v in row.items() if k != "date_time"}
        slots.append(SolutionSlot(start, values))
    slots.sort(key=lambda slot: slot.start)
    return tuple(slots)


def _slot_at(slots: tuple[SolutionSlot, ...], at: datetime) -> SolutionSlot | None:
    current: SolutionSlot | None = None
    for slot in slots:
        if slot.start > at:
            break
        current = slot
    return current


@dataclass(frozen=True, slots=True)
class OptimizationSolution:
    id: str
    generated_at: datetime
    valid_from: datetime | None
    valid_until: datetime | None
    total_costs: float | None
    total_revenues: float | None
    total_losses_wh: float | None
    solution: tuple[SolutionSlot, ...]
    prediction: tuple[SolutionSlot, ...]

    @classmethod
    def from_json(cls, data: Any) -> OptimizationSolution:
        data = _require_dict(data, "solution")
        return cls(
            id=str(data.get("id", "")),
            generated_at=_require_datetime(data.get("generated_at")),
            valid_from=_parse_datetime(data.get("valid_from")),
            valid_until=_parse_datetime(data.get("valid_until")),
            total_costs=_float_or_none(data.get("total_costs_amt")),
            total_revenues=_float_or_none(data.get("total_revenues_amt")),
            total_losses_wh=_float_or_none(data.get("total_losses_energy_wh")),
            solution=_parse_frame(data.get("solution"), "solution frame"),
            prediction=_parse_frame(data.get("prediction"), "prediction frame"),
        )

    def solution_at(self, at: datetime) -> SolutionSlot | None:
        if self.valid_until is not None and at >= self.valid_until:
            return None
        return _slot_at(self.solution, at)

    def prediction_at(self, at: datetime) -> SolutionSlot | None:
        if self.valid_until is not None and at >= self.valid_until:
            return None
        return _slot_at(self.prediction, at)


@dataclass(frozen=True, slots=True)
class PlanningWarning:
    code: str
    message: str
    devices: tuple[str, ...]

    @classmethod
    def from_json(cls, data: Any) -> PlanningWarning:
        data = _require_dict(data, "warning")
        devices = data.get("devices") or []
        return cls(
            code=str(data.get("code", "")),
            message=str(data.get("message", "")),
            devices=tuple(str(d) for d in devices) if isinstance(devices, list) else (),
        )


@dataclass(frozen=True, slots=True)
class TailSlot:
    """One slot of the forecast after the control horizon, for all house batteries combined.

    Diagnostic only: EOS never sends controls for it.
    """

    start: datetime
    price: float
    pv_wh: float
    load_wh: float
    soc_percentage: float
    charge_wh: float
    discharge_wh: float


def _parse_tail(data: dict[str, Any]) -> tuple[TailSlot, ...]:
    report = data.get("terminal_value")
    start = _parse_datetime(data.get("start_datetime"))
    if not isinstance(report, dict) or start is None:
        return ()
    rows = report.get("tail_plan")
    if not isinstance(rows, list):
        return ()
    slots = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        values = {
            key: _float_or_none(row.get(key))
            for key in (
                "hour_from_start",
                "import_price_euro_per_kwh",
                "pv_wh",
                "load_wh",
                "soc_end_percentage",
                "battery_charge_wh",
                "battery_discharge_wh",
            )
        }
        if any(v is None for v in values.values()):
            continue
        slots.append(
            TailSlot(
                start=start + timedelta(hours=values["hour_from_start"] or 0.0),
                price=values["import_price_euro_per_kwh"] or 0.0,
                pv_wh=values["pv_wh"] or 0.0,
                load_wh=values["load_wh"] or 0.0,
                soc_percentage=values["soc_end_percentage"] or 0.0,
                charge_wh=values["battery_charge_wh"] or 0.0,
                discharge_wh=values["battery_discharge_wh"] or 0.0,
            )
        )
    return tuple(slots)


@dataclass(frozen=True, slots=True)
class NativeSolution:
    """The subset of the OHMRAKEL42 native solution the integration uses."""

    id: str
    generated_at: datetime
    plan_id: str | None
    battery_ids: tuple[str, ...]
    vehicle_ids: tuple[str, ...]
    appliance_ids: tuple[str, ...]
    thermal_ids: tuple[str, ...]
    warnings: tuple[PlanningWarning, ...]
    tail: tuple[TailSlot, ...] = ()

    @classmethod
    def from_json(cls, data: Any) -> NativeSolution:
        data = _require_dict(data, "native solution")

        def ids(key: str) -> tuple[str, ...]:
            value = data.get(key) or []
            return tuple(str(v) for v in value) if isinstance(value, list) else ()

        warnings = data.get("warnings") or []
        plan_id = data.get("energy_management_plan_id")
        return cls(
            id=str(data.get("id", "")),
            generated_at=_require_datetime(data.get("generated_at")),
            plan_id=plan_id if isinstance(plan_id, str) else None,
            battery_ids=ids("battery_ids"),
            vehicle_ids=ids("vehicle_ids"),
            appliance_ids=ids("appliance_ids"),
            thermal_ids=ids("thermal_ids"),
            warnings=tuple(PlanningWarning.from_json(w) for w in warnings)
            if isinstance(warnings, list)
            else (),
            tail=_parse_tail(data),
        )
