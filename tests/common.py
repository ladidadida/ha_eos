from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

FIXTURES = Path(__file__).parent.parent / "packages" / "eos-client" / "tests" / "fixtures"
URL = "http://eos.local:8503"
# Inside the fixture plan: ev1 charges at full rate, bat1 and bat2 self-consume.
NOW = "2026-12-12T22:40:00+01:00"


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


@dataclass
class MockEos:
    health: AsyncMock
    check_version: AsyncMock
    get_plan: AsyncMock
    get_solution: AsyncMock
    get_native_solution: AsyncMock
