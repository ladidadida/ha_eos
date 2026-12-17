from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.const import DOMAIN
from eos_client import EosConnectionError, EosUnsupportedVersionError
from tests.common import MockEos


async def test_setup_and_unload(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (EosConnectionError("down"), ConfigEntryState.SETUP_RETRY),
        (EosUnsupportedVersionError("0.3.0", "0.4.0"), ConfigEntryState.SETUP_ERROR),
    ],
)
async def test_setup_errors(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    error: Exception,
    state: ConfigEntryState,
) -> None:
    mock_eos.check_version.side_effect = error
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is state


async def test_first_refresh_failure_retries(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    mock_eos.get_plan.side_effect = EosConnectionError("down")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.parametrize(
    ("domain", "key"),
    [("number", "soc_correction"), ("number", "charge_target"), ("time", "departure")],
)
async def test_retired_entities_are_removed(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    domain: str,
    key: str,
) -> None:
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    retired = registry.async_get_or_create(
        domain, DOMAIN, f"{config_entry.entry_id}_ev1_{key}", config_entry=config_entry
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(retired.entity_id) is None
