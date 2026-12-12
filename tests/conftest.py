from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_URL
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.const import DOMAIN
from eos_client import (
    EnergyManagementPlan,
    EosClient,
    Health,
    NativeSolution,
    OptimizationSolution,
)
from tests.common import URL, MockEos, load_fixture


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    return None


@pytest.fixture
def mock_eos() -> Iterator[MockEos]:
    health = Health.from_json(load_fixture("health"))
    mocks = MockEos(
        health=AsyncMock(return_value=health),
        check_version=AsyncMock(return_value=health),
        get_plan=AsyncMock(return_value=EnergyManagementPlan.from_json(load_fixture("plan"))),
        get_solution=AsyncMock(
            return_value=OptimizationSolution.from_json(load_fixture("solution"))
        ),
        get_native_solution=AsyncMock(
            return_value=NativeSolution.from_json(load_fixture("native_solution"))
        ),
    )
    with (
        patch.object(EosClient, "health", mocks.health),
        patch.object(EosClient, "check_version", mocks.check_version),
        patch.object(EosClient, "get_plan", mocks.get_plan),
        patch.object(EosClient, "get_solution", mocks.get_solution),
        patch.object(EosClient, "get_native_solution", mocks.get_native_solution),
    ):
        yield mocks


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(domain=DOMAIN, title="EOS (eos.local)", data={CONF_URL: URL})
