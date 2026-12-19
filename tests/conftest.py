from __future__ import annotations

from collections.abc import Iterator
from dataclasses import fields
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_URL
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.const import DOMAIN
from eos_client import EnergyManagementPlan, EosClient, Health, NativeSolution, OptimizationSolution
from tests.common import OPTIONS, SUBENTRIES, URL, MockEos, load_fixture


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    return None


@pytest.fixture
def mock_eos() -> Iterator[MockEos]:
    health = Health.from_json(load_fixture("health"))
    plan = EnergyManagementPlan.from_json(load_fixture("plan"))
    mocks = MockEos(
        health=AsyncMock(return_value=health),
        check_version=AsyncMock(return_value=health),
        get_plan=AsyncMock(return_value=plan),
        get_solution=AsyncMock(
            return_value=OptimizationSolution.from_json(load_fixture("solution"))
        ),
        get_native_solution=AsyncMock(
            return_value=NativeSolution.from_json(load_fixture("native_solution"))
        ),
        get_config_value=AsyncMock(return_value={"horizon_hours": 24, "interval_sec": 900}),
        set_config_value=AsyncMock(return_value={}),
        put_measurement_value=AsyncMock(return_value=None),
        run_energy_management=AsyncMock(return_value=plan),
        get_profile_names=AsyncMock(return_value=["generic-ev", "generic-lfp", "legacy-flat"]),
    )
    with patch.multiple(EosClient, **{f.name: getattr(mocks, f.name) for f in fields(MockEos)}):
        yield mocks


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="EOS (eos.local)",
        data={CONF_URL: URL},
        options=OPTIONS,
        subentries_data=SUBENTRIES,
    )


@pytest.fixture
def empty_entry() -> MockConfigEntry:
    return MockConfigEntry(domain=DOMAIN, title="EOS (eos.local)", data={CONF_URL: URL})
