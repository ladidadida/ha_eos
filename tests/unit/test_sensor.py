from __future__ import annotations

from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.ha_eos.const import DOMAIN, UPDATE_INTERVAL
from tests.common import NOW, MockEos, load_fixture


@pytest.fixture
async def setup_entry(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> MockConfigEntry:
    freezer.move_to(NOW)
    hass.config.currency = "EUR"
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry


def entity_id(hass: HomeAssistant, entry: MockConfigEntry, key: str, domain: str = "sensor") -> str:
    registry = er.async_get(hass)
    found = registry.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
    assert found is not None, key
    return found


def state(hass: HomeAssistant, entry: MockConfigEntry, key: str) -> str:
    current = hass.states.get(entity_id(hass, entry, key))
    assert current is not None
    return current.state


async def test_hub_sensors(hass: HomeAssistant, setup_entry: MockConfigEntry) -> None:
    plan = load_fixture("plan")
    solution = load_fixture("solution")
    last = hass.states.get(entity_id(hass, setup_entry, "last_optimization"))
    assert last is not None
    generated_at = dt_util.parse_datetime(plan["generated_at"])
    assert generated_at is not None
    assert dt_util.parse_datetime(last.state) == generated_at.replace(microsecond=0)
    costs = hass.states.get(entity_id(hass, setup_entry, "planned_revenues"))
    assert costs is not None
    assert costs.attributes["unit_of_measurement"] == "EUR"
    assert float(costs.state) == pytest.approx(solution["total_revenues_amt"])
    assert float(state(hass, setup_entry, "feed_in_tariff")) == pytest.approx(0.08)
    assert state(hass, setup_entry, "version") == load_fixture("health")["version"]

    warnings = hass.states.get(entity_id(hass, setup_entry, "warnings"))
    assert warnings is not None
    assert warnings.state == "1"
    assert warnings.attributes["warnings"][0]["devices"] == ["ev2"]


async def test_device_sensors(hass: HomeAssistant, setup_entry: MockConfigEntry) -> None:
    assert state(hass, setup_entry, "ev1_operation_mode") == "GRID_SUPPORT_IMPORT"
    assert float(state(hass, setup_entry, "ev1_operation_mode_factor")) == 100.0
    assert state(hass, setup_entry, "bat2_operation_mode") == "SELF_CONSUMPTION"
    assert state(hass, setup_entry, "ev2_operation_mode") == "IDLE"
    assert 0 <= float(state(hass, setup_entry, "bat1_planned_soc")) <= 100

    next_change = hass.states.get(entity_id(hass, setup_entry, "bat2_next_change"))
    assert next_change is not None
    assert next_change.attributes["operation_mode"] == "NON_EXPORT"
    assert next_change.attributes["schedule"]


async def test_command_sensors(hass: HomeAssistant, setup_entry: MockConfigEntry) -> None:
    assert float(state(hass, setup_entry, "bat1_planned_discharge_limit")) == 5000
    assert float(state(hass, setup_entry, "bat1_planned_grid_charge_power")) == 0
    assert float(state(hass, setup_entry, "bat2_planned_export_power")) == 0
    assert float(state(hass, setup_entry, "ev1_planned_charge_power")) == 11000
    assert float(state(hass, setup_entry, "ev2_planned_charge_power")) == 0
    pv = hass.states.get(
        er.async_get(hass).async_get_entity_id(
            "binary_sensor", DOMAIN, f"{setup_entry.entry_id}_bat1_planned_pv_charging"
        )
        or ""
    )
    assert pv is not None and pv.state == "on"

    assert float(state(hass, setup_entry, "wb1_planned_charge_power")) == 11000
    assert float(state(hass, setup_entry, "wb1_planned_charging_current")) == 16
    assert float(state(hass, setup_entry, "wb1_planned_phases")) == 3
    charging = hass.states.get(
        er.async_get(hass).async_get_entity_id(
            "binary_sensor", DOMAIN, f"{setup_entry.entry_id}_wb1_planned_charging"
        )
        or ""
    )
    assert charging is not None and charging.state == "on"


async def test_devices_are_linked_to_hub(hass: HomeAssistant, setup_entry: MockConfigEntry) -> None:
    registry = dr.async_get(hass)
    hub = registry.async_get_device_by_identifier(
        (DOMAIN, setup_entry.entry_id), setup_entry.entry_id
    )
    assert hub is not None and hub.model == "EOS"
    devices = dr.async_entries_for_config_entry(registry, setup_entry.entry_id)
    by_name = {d.name: d for d in devices}
    assert {"bat1", "bat2", "ev1", "ev2"} <= by_name.keys()
    assert by_name["bat1"].via_device_id == hub.id
    assert by_name["ev1"].model == "Electric vehicle"


async def test_expired_plan(
    hass: HomeAssistant, setup_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    valid_until = dt_util.parse_datetime(load_fixture("plan")["valid_until"])
    assert valid_until is not None
    freezer.move_to(valid_until + timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert state(hass, setup_entry, "ev1_operation_mode") == STATE_UNKNOWN
    assert state(hass, setup_entry, "ev1_planned_soc") == STATE_UNKNOWN
    assert state(hass, setup_entry, "ev1_planned_charge_power") == STATE_UNKNOWN


async def test_no_plan_yet(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(NOW)
    mock_eos.get_plan.return_value = None
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, config_entry, "last_optimization") == STATE_UNKNOWN
    assert state(hass, config_entry, "warnings") == STATE_UNKNOWN
    fallback = hass.states.get(entity_id(hass, config_entry, "fallback_active", "binary_sensor"))
    assert fallback is not None
    assert fallback.state == "on"
    assert fallback.attributes["controlled"] == []
    assert state(hass, config_entry, "ev1_operation_mode") == STATE_UNKNOWN
    mock_eos.get_solution.assert_not_called()


async def test_entities_belong_to_their_subentry(
    hass: HomeAssistant, setup_entry: MockConfigEntry
) -> None:
    registry = er.async_get(hass)
    subentry_of = {s.unique_id: s.subentry_id for s in setup_entry.subentries.values()}
    entry = registry.async_get(entity_id(hass, setup_entry, "bat1_planned_soc"))
    assert entry is not None
    assert entry.config_subentry_id == subentry_of["bat1"]
    hub_entry = registry.async_get(entity_id(hass, setup_entry, "warnings"))
    assert hub_entry is not None and hub_entry.config_subentry_id is None


async def test_inverters_have_no_plan_sensors(
    hass: HomeAssistant, setup_entry: MockConfigEntry
) -> None:
    registry = er.async_get(hass)
    unique_id = f"{setup_entry.entry_id}_inv1_operation_mode"
    assert registry.async_get_entity_id("sensor", DOMAIN, unique_id) is None


async def test_solution_is_fetched_once_per_plan(
    hass: HomeAssistant,
    setup_entry: MockConfigEntry,
    mock_eos: MockEos,
    freezer: FrozenDateTimeFactory,
) -> None:
    plan_calls = mock_eos.get_plan.call_count
    assert mock_eos.get_solution.call_count == 1
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert mock_eos.get_plan.call_count > plan_calls
    assert mock_eos.get_solution.call_count == 1


async def test_unavailable_when_eos_is_down(
    hass: HomeAssistant,
    setup_entry: MockConfigEntry,
    mock_eos: MockEos,
    freezer: FrozenDateTimeFactory,
) -> None:
    from eos_client import EosConnectionError

    mock_eos.health.side_effect = EosConnectionError("down")
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert state(hass, setup_entry, "ev1_operation_mode") == STATE_UNAVAILABLE
