"""Typed async client for the Akkudoktor EOS REST API."""

from __future__ import annotations

from ._version import __version__
from .client import MIN_EOS_VERSION, EosClient, config_path
from .exceptions import (
    EosApiError,
    EosConnectionError,
    EosError,
    EosResponseError,
    EosUnsupportedVersionError,
)
from .models import (
    BatteryControls,
    EnergyManagementPlan,
    Health,
    Instruction,
    NativeSolution,
    OptimizationSolution,
    PlanningWarning,
    SolutionSlot,
    TailSlot,
)

__all__ = [
    "MIN_EOS_VERSION",
    "BatteryControls",
    "EnergyManagementPlan",
    "EosApiError",
    "EosClient",
    "EosConnectionError",
    "EosError",
    "EosResponseError",
    "EosUnsupportedVersionError",
    "Health",
    "Instruction",
    "NativeSolution",
    "TailSlot",
    "OptimizationSolution",
    "PlanningWarning",
    "SolutionSlot",
    "__version__",
    "config_path",
]
