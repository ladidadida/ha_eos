"""Objects a loaded config entry holds."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry

from ..domain.site import Site
from .coordinator import EosCoordinator
from .executor import EosExecutor
from .runner import EosRunner
from .statistics import EosStatistics


@dataclass(slots=True)
class EosRuntimeData:
    coordinator: EosCoordinator
    runner: EosRunner
    executor: EosExecutor
    site: Site
    statistics: EosStatistics


type EosConfigEntry = ConfigEntry[EosRuntimeData]
