"""Integration against a running EOS with the demo site (``scripts/eos_demo_site.py --run``)."""

from __future__ import annotations

import os

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.const import DOMAIN
from eos_client import EosClient

pytestmark = pytest.mark.component

EOS_URL = os.environ.get("EOS_URL", "http://127.0.0.1:8503")


@pytest.fixture
async def eos_with_plan(socket_enabled: None) -> None:
    async with aiohttp.ClientSession() as session:
        client = EosClient(session, EOS_URL)
        try:
            await client.health()
            plan = await client.get_plan()
        except Exception as err:
            pytest.skip(f"No EOS server at {EOS_URL}: {err}")
        if plan is None:
            pytest.skip("EOS has no plan, run scripts/eos_demo_site.py --run")


async def test_setup_against_live_eos(hass: HomeAssistant, eos_with_plan: None) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: EOS_URL})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    coordinator = entry.runtime_data
    assert coordinator.data.plan is not None
    assert coordinator.data.devices

    registry = er.async_get(hass)
    for device_id in coordinator.data.devices:
        unique_id = f"{entry.entry_id}_{device_id}_operation_mode"
        assert registry.async_get_entity_id("sensor", DOMAIN, unique_id), device_id

    assert await hass.config_entries.async_unload(entry.entry_id)
