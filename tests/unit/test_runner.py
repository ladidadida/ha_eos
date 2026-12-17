from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.button.const import SERVICE_PRESS
from homeassistant.const import ATTR_ENTITY_ID, ATTR_UNIT_OF_MEASUREMENT, PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.ha_eos.bridge.runner import (
    FAILED_RUNS_ISSUE_AFTER,
    ISSUE_RUNS_FAILING,
    VehicleTargets,
    next_run_time,
    target_config,
)
from custom_components.ha_eos.const import DOMAIN
from custom_components.ha_eos.domain.site import METER_GRID_IMPORT, PlanEntry, Vehicle, pv_meter_key
from eos_client import EosApiError
from tests.common import (
    CONNECTED_WB1,
    GRID_IMPORT,
    NOW,
    PLUG_EV1,
    PV_INV1,
    SOC_BAT1,
    SOC_EV1,
    MockEos,
)


def set_states(hass: HomeAssistant, *, plugged: str = "on") -> None:
    hass.states.async_set(SOC_BAT1, "55", {ATTR_UNIT_OF_MEASUREMENT: PERCENTAGE})
    hass.states.async_set(SOC_EV1, "30", {ATTR_UNIT_OF_MEASUREMENT: PERCENTAGE})
    hass.states.async_set(PLUG_EV1, plugged)
    hass.states.async_set(GRID_IMPORT, "12345.5", {ATTR_UNIT_OF_MEASUREMENT: "kWh"})
    hass.states.async_set(PV_INV1, "2500000", {ATTR_UNIT_OF_MEASUREMENT: "Wh"})


async def setup(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory, **states: Any
) -> None:
    freezer.move_to(NOW)
    set_states(hass, **states)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def last_request(mock_eos: MockEos) -> dict[str, Any]:
    return mock_eos.run_energy_management.call_args.args[0]


async def test_sync_writes_owned_config(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup(hass, config_entry, freezer)
    written = {
        "/".join(c.args[0]) if isinstance(c.args[0], list) else c.args[0]: c.args[1]
        for c in mock_eos.set_config_value.call_args_list
    }
    assert set(written["devices/batteries"]) == {"bat1", "bat2"}
    assert set(written["devices/inverters"]) == {"inv1", "inv2"}
    assert set(written["devices/electric_vehicles"]) == {"ev1", "ev2"}
    assert written["devices/grid_connection/import_limit_w"] == 16000
    assert written["devices/grid_connection/export_limit_w"] is None
    assert written["measurement/grid_import_emr_keys"] == [METER_GRID_IMPORT]
    assert written["ems/mode"] == "PREDICTION"


async def test_initial_run_passes_soc_and_meters(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup(hass, config_entry, freezer)
    mock_eos.run_energy_management.assert_called_once()
    assert last_request(mock_eos) == {"soc": {"bat1": 55.0, "ev1": 30.0}}
    pushed = {c.args[0]: c.args[1] for c in mock_eos.put_measurement_value.call_args_list}
    assert pushed == {METER_GRID_IMPORT: 12345.5, pv_meter_key("inv1"): 2500.0}


async def test_unplugged_vehicle_is_unavailable(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup(hass, config_entry, freezer, plugged="off")
    assert last_request(mock_eos)["vehicle_available"] == {"ev1": [False] * 96}


async def test_plug_change_triggers_run(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup(hass, config_entry, freezer, plugged="off")
    hass.states.async_set(PLUG_EV1, "on")
    await hass.async_block_till_done()
    assert mock_eos.run_energy_management.call_count == 2
    request = last_request(mock_eos)
    assert request["changed_devices"] == ["ev1"]
    assert "vehicle_available" not in request


async def test_wallbox_connection_takes_precedence(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.states.async_set(CONNECTED_WB1, "on")
    await setup(hass, config_entry, freezer, plugged="off")
    assert "vehicle_available" not in last_request(mock_eos)

    hass.states.async_set(CONNECTED_WB1, "off")
    await hass.async_block_till_done()
    await config_entry.runtime_data.runner.async_run("interval")
    assert last_request(mock_eos)["vehicle_available"] == {"ev1": [False] * 96}


async def test_only_plugging_in_triggers_a_run(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup(hass, config_entry, freezer)
    for state in ("off", "unavailable", "on"):
        hass.states.async_set(PLUG_EV1, state)
        await hass.async_block_till_done()
    assert mock_eos.run_energy_management.call_count == 1


async def test_interval_triggers_run(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup(hass, config_entry, freezer)
    freezer.tick(timedelta(minutes=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert mock_eos.run_energy_management.call_count == 2


@pytest.mark.parametrize(
    ("entity_id", "value", "unit"),
    [
        (SOC_BAT1, "unavailable", PERCENTAGE),
        (SOC_BAT1, "150", PERCENTAGE),
        (SOC_BAT1, "0.5", "kWh"),
    ],
)
async def test_invalid_soc_is_skipped(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    entity_id: str,
    value: str,
    unit: str,
) -> None:
    freezer.move_to(NOW)
    set_states(hass)
    hass.states.async_set(entity_id, value, {ATTR_UNIT_OF_MEASUREMENT: unit})
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert last_request(mock_eos)["soc"] == {"ev1": 30.0}


async def test_meter_with_wrong_unit_is_skipped(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(NOW)
    set_states(hass)
    hass.states.async_set(GRID_IMPORT, "500", {ATTR_UNIT_OF_MEASUREMENT: "W"})
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    keys = [c.args[0] for c in mock_eos.put_measurement_value.call_args_list]
    assert keys == [pv_meter_key("inv1")]


async def test_failed_run_is_reported(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    mock_eos.run_energy_management.side_effect = EosApiError(422, "Planning failed", "no PV")
    await setup(hass, config_entry, freezer)
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{config_entry.entry_id}_last_run")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["success"] is False
    assert "no PV" in state.attributes["error"]
    assert state.attributes["reason"] == "setup"


async def test_repeated_failures_raise_an_issue(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    mock_eos.run_energy_management.side_effect = EosApiError(500, "Internal Server Error", "boom")
    await setup(hass, config_entry, freezer)
    issues = ir.async_get(hass)
    for _ in range(FAILED_RUNS_ISSUE_AFTER - 1):
        assert issues.async_get_issue(DOMAIN, ISSUE_RUNS_FAILING) is None
        await config_entry.runtime_data.runner.async_run("interval")
    issue = issues.async_get_issue(DOMAIN, ISSUE_RUNS_FAILING)
    assert issue is not None
    assert issue.translation_placeholders is not None
    assert issue.translation_placeholders["count"] == str(FAILED_RUNS_ISSUE_AFTER)
    assert "boom" in issue.translation_placeholders["error"]

    mock_eos.run_energy_management.side_effect = None
    await config_entry.runtime_data.runner.async_run("interval")
    assert issues.async_get_issue(DOMAIN, ISSUE_RUNS_FAILING) is None


async def test_button_triggers_run(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup(hass, config_entry, freezer)
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("button", DOMAIN, f"{config_entry.entry_id}_optimize")
    assert entity_id is not None
    await hass.services.async_call(
        "button", SERVICE_PRESS, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )
    assert mock_eos.run_energy_management.call_count == 2


async def test_sync_failure_retries_setup(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    from homeassistant.config_entries import ConfigEntryState

    mock_eos.set_config_value.side_effect = EosApiError(400, "Error on update", "bad")
    freezer.move_to(NOW)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


def test_target_config() -> None:
    saturday = datetime.fromisoformat("2026-12-12T22:40:00+01:00")
    car = Vehicle("ev1", "ev1", "s", 58000, 11000)
    assert target_config(car, VehicleTargets(), saturday) == {
        "max_soc_percentage": 100,
        "min_soc_percentage": 0,
        "min_soc_deadline_datetime": None,
        "soc_value_steps": None,
    }

    car = Vehicle(
        "ev1",
        "ev1",
        "s",
        58000,
        11000,
        weekly_plan=(PlanEntry(2, time(7, 30), 100), PlanEntry(5, time(23, 0), 60)),
        cheap_price_ct_kwh=25,
    )
    config = target_config(car, VehicleTargets(), saturday)
    assert config["min_soc_percentage"] == 60
    assert config["min_soc_deadline_datetime"] == "2026-12-12T23:00:00+01:00"
    assert config["soc_value_steps"] == [[100, 0.25]]

    sunday = saturday + timedelta(hours=2)
    config = target_config(car, VehicleTargets(charge_limit=90), sunday)
    assert config["min_soc_percentage"] == 90
    assert config["min_soc_deadline_datetime"] == "2026-12-16T07:30:00+01:00"
    assert config["soc_value_steps"] == [[90, 0.25]]

    monday = datetime.fromisoformat("2026-12-14T18:00:00+01:00")
    one_off = VehicleTargets(one_off_soc=80, one_off_at=monday, one_off_active=True)
    config = target_config(car, one_off, sunday)
    assert config["min_soc_percentage"] == 80
    assert config["min_soc_deadline_datetime"] == monday.isoformat()
    one_off.one_off_active = False
    assert target_config(car, one_off, sunday)["min_soc_percentage"] == 100


async def test_one_off_target_is_written_and_expires(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup(hass, config_entry, freezer)
    registry = er.async_get(hass)

    def entity(domain: str, key: str) -> str:
        entity_id = registry.async_get_entity_id(
            domain, DOMAIN, f"{config_entry.entry_id}_ev1_{key}"
        )
        assert entity_id
        return entity_id

    departure = dt_util.now() + timedelta(hours=8)
    mock_eos.set_config_value.reset_mock()
    await hass.services.async_call(
        "number",
        "set_value",
        {ATTR_ENTITY_ID: entity("number", "one_off_soc"), "value": 80},
        blocking=True,
    )
    await hass.services.async_call(
        "datetime",
        "set_value",
        {ATTR_ENTITY_ID: entity("datetime", "one_off_departure"), "datetime": departure},
        blocking=True,
    )
    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: entity("switch", "one_off")}, blocking=True
    )
    await hass.async_block_till_done()

    written = {"/".join(c.args[0]): c.args[1] for c in mock_eos.set_config_value.call_args_list}
    assert written["devices/electric_vehicles/ev1/min_soc_percentage"] == 80
    deadline = dt_util.parse_datetime(
        written["devices/electric_vehicles/ev1/min_soc_deadline_datetime"]
    )
    assert deadline == departure.replace(microsecond=0)
    assert last_request(mock_eos)["changed_devices"] == ["ev1"]
    next_target = hass.states.get(entity("sensor", "next_target"))
    assert next_target is not None
    assert next_target.attributes["state_of_charge"] == 80

    freezer.tick(timedelta(hours=9))
    await config_entry.runtime_data.runner.async_run("interval")
    await hass.async_block_till_done()
    assert hass.states.get(entity("switch", "one_off")).state == "off"  # type: ignore[union-attr]
    written = {"/".join(c.args[0]): c.args[1] for c in mock_eos.set_config_value.call_args_list}
    assert written["devices/electric_vehicles/ev1/min_soc_percentage"] == 0


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("07:03:00", "07:15:05"),
        ("07:00:02", "07:00:05"),
        ("07:00:05", "07:15:05"),
        ("07:59:59", "08:00:05"),
    ],
)
def test_runs_start_shortly_after_each_interval(now: str, expected: str) -> None:
    def at(clock: str) -> datetime:
        return datetime.fromisoformat(f"2026-12-17T{clock}+01:00")

    assert next_run_time(at(now), timedelta(minutes=15)) == at(expected)
