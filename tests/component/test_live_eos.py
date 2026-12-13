"""Integration against a running dev EOS with demo forecasts (``scripts/eos_demo_site.py``).

The test overwrites the device configuration of that EOS.
"""

from __future__ import annotations

import os

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, CONF_URL, PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.const import DOMAIN
from eos_client import EosClient
from tests.common import PLUG_EV1, SOC_BAT1, SOC_EV1, SUBENTRIES

pytestmark = pytest.mark.component

EOS_URL = os.environ.get("EOS_URL", "http://127.0.0.1:8503")


@pytest.fixture
async def eos(socket_enabled: None) -> None:
    async with aiohttp.ClientSession() as session:
        try:
            await EosClient(session, EOS_URL).health()
        except Exception as err:
            pytest.skip(f"No EOS server at {EOS_URL}: {err}")


async def test_site_is_written_and_planned(hass: HomeAssistant, eos: None) -> None:
    hass.states.async_set(SOC_BAT1, "60", {ATTR_UNIT_OF_MEASUREMENT: PERCENTAGE})
    hass.states.async_set(SOC_EV1, "25", {ATTR_UNIT_OF_MEASUREMENT: PERCENTAGE})
    hass.states.async_set(PLUG_EV1, "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_URL: EOS_URL},
        options={"import_limit_w": 16000},
        subentries_data=SUBENTRIES,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED

    runner = entry.runtime_data.runner
    assert runner.last_result is not None
    assert runner.last_result.error is None, runner.last_result.error

    async with aiohttp.ClientSession() as session:
        client = EosClient(session, EOS_URL)
        devices = await client.get_config_value("devices")
        assert set(devices["batteries"]) == {"bat1", "bat2"}
        assert devices["inverters"]["inv1"]["battery_id"] == "bat1"
        assert await client.get_config_value("ems/mode") == "PREDICTION"
        native = await client.get_native_solution()
    assert native is not None
    assert native.battery_ids == ("bat1", "bat2")
    codes = {(w.code, w.devices) for w in native.warnings}
    assert ("battery_soc_missing", ("bat2",)) in codes

    plan = entry.runtime_data.coordinator.data.plan
    assert plan is not None
    ev1 = [i for i in plan.instructions if i.resource_id == "ev1"]
    assert all(i.operation_mode_id == "IDLE" for i in ev1), "unplugged ev1 must not charge"
    for i in plan.instructions:
        decoded = i.battery_controls() if i.resource_id.startswith("bat") else None
        if i.resource_id.startswith("ev"):
            decoded = i.vehicle_charge_level()
        assert decoded is not None, i

    registry = er.async_get(hass)
    unique_id = f"{entry.entry_id}_bat1_operation_mode"
    assert registry.async_get_entity_id("sensor", DOMAIN, unique_id)
    charge_power = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_ev1_planned_charge_power"
    )
    assert charge_power is not None
    state = hass.states.get(charge_power)
    assert state is not None and float(state.state) == 0

    assert await hass.config_entries.async_unload(entry.entry_id)
