from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import ATTR_ENTITY_ID, ATTR_UNIT_OF_MEASUREMENT, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.ha_eos.bridge.config import build_site
from custom_components.ha_eos.bridge.executor import ISSUE_FALLBACK, _number_value
from custom_components.ha_eos.const import DOMAIN
from custom_components.ha_eos.domain.actuation import Target, battery_targets, wallbox_targets
from custom_components.ha_eos.domain.commands import (
    BatteryCommand,
    WallboxCommand,
    wallbox_fallback,
)
from custom_components.ha_eos.domain.site import Fallback
from tests.common import (
    BAT1_DISCHARGE_ENABLE,
    BAT1_DISCHARGE_LIMIT,
    BAT1_EXPORT,
    BAT1_GRID_CHARGE,
    BAT1_PV_CHARGE,
    CONNECTED_WB1,
    NOW,
    PLUG_EV1,
    SOC_EV1,
    WB1_CURRENT,
    WB1_ENABLE,
    MockEos,
    load_fixture,
)


def number(unit: str, high: float, step: float = 1, low: float = 0) -> dict[str, object]:
    return {ATTR_UNIT_OF_MEASUREMENT: unit, "min": low, "max": high, "step": step}


class Services:
    def __init__(self, hass: HomeAssistant) -> None:
        self.set_value = async_mock_service(hass, "input_number", "set_value")
        self.turn_on = async_mock_service(hass, "input_boolean", "turn_on")
        self.turn_off = async_mock_service(hass, "input_boolean", "turn_off")

    def values(self) -> dict[str, float]:
        return {c.data[ATTR_ENTITY_ID]: c.data["value"] for c in self.set_value}

    @staticmethod
    def entities(calls: list[ServiceCall]) -> set[str]:
        return {c.data[ATTR_ENTITY_ID] for c in calls}


@pytest.fixture
async def services(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> Services:
    freezer.move_to(NOW)
    hass.states.async_set(BAT1_GRID_CHARGE, "100", number("W", 10000))
    hass.states.async_set(BAT1_DISCHARGE_LIMIT, "0", number("kW", 10, 0.1))
    hass.states.async_set(BAT1_DISCHARGE_ENABLE, "off")
    hass.states.async_set(BAT1_PV_CHARGE, "on")
    hass.states.async_set(BAT1_EXPORT, "0", number("W", 10000))
    hass.states.async_set(WB1_CURRENT, "6", number("A", 16, low=6))
    hass.states.async_set(WB1_ENABLE, "off")
    mocked = Services(hass)
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return mocked


async def control(hass: HomeAssistant, entry: MockConfigEntry, device_id: str) -> None:
    entity_id = er.async_get(hass).async_get_entity_id(
        "switch", DOMAIN, f"{entry.entry_id}_{device_id}_control"
    )
    assert entity_id is not None
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    await hass.async_block_till_done()


def fallback_state(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_fallback_active"
    )
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


async def test_shadow_mode_writes_nothing(
    hass: HomeAssistant, services: Services, config_entry: MockConfigEntry
) -> None:
    async_fire_time_changed(hass, dt_util.now() + timedelta(minutes=1))
    await hass.async_block_till_done()
    assert not services.set_value and not services.turn_on and not services.turn_off


async def test_control_writes_changed_values(
    hass: HomeAssistant, services: Services, config_entry: MockConfigEntry
) -> None:
    await control(hass, config_entry, "bat1")
    await control(hass, config_entry, "wb1")
    # bat1 self-consumes at full discharge, ev1 charges at its maximum.
    assert services.values() == {
        BAT1_GRID_CHARGE: 0,
        BAT1_DISCHARGE_LIMIT: pytest.approx(5.0),
        WB1_CURRENT: 16,
    }
    assert Services.entities(services.turn_on) == {BAT1_DISCHARGE_ENABLE, WB1_ENABLE}
    assert not services.turn_off
    assert fallback_state(hass, config_entry) == "off"


async def test_expired_plan_falls_back(
    hass: HomeAssistant,
    services: Services,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await control(hass, config_entry, "bat1")
    await control(hass, config_entry, "wb1")
    hass.states.async_set(WB1_ENABLE, "on")
    valid_until = dt_util.parse_datetime(load_fixture("plan")["valid_until"])
    assert valid_until is not None
    freezer.move_to(valid_until + timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert Services.entities(services.turn_off) == {WB1_ENABLE}
    assert fallback_state(hass, config_entry) == "on"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_FALLBACK)
    assert issue is not None
    assert issue.translation_placeholders == {"devices": "bat1, wb1"}


async def test_unavailable_actuator_is_skipped(
    hass: HomeAssistant, services: Services, config_entry: MockConfigEntry
) -> None:
    hass.states.async_set(BAT1_GRID_CHARGE, STATE_UNAVAILABLE)
    await control(hass, config_entry, "bat1")
    assert BAT1_GRID_CHARGE not in services.values()
    assert BAT1_DISCHARGE_LIMIT in services.values()


def test_wallbox_targets_without_enable_switch(config_entry: MockConfigEntry) -> None:
    wallbox = replace(build_site(config_entry).wallboxes[0], enable_entity=None)
    assert wallbox_targets(wallbox, WallboxCommand(False, 0.0)) == [Target(WB1_CURRENT, 0.0)]
    with_switch = replace(wallbox, enable_entity=WB1_ENABLE)
    assert wallbox_targets(with_switch, WallboxCommand(False, 0.0)) == [Target(WB1_ENABLE, False)]


def test_wallbox_fallback(config_entry: MockConfigEntry) -> None:
    wallbox = build_site(config_entry).wallboxes[0]
    assert wallbox_fallback(wallbox) == WallboxCommand(False, 0.0)
    charge = wallbox_fallback(replace(wallbox, fallback=Fallback.MAX))
    assert (charge.enabled, charge.phases, charge.current_a) == (True, 3, 16)


@pytest.mark.parametrize(
    ("value", "unit", "attributes", "expected"),
    [
        (5000.0, "W", number("kW", 10, 0.1), 5.0),
        (1234.0, "W", number("W", 10000, 100), 1200.0),
        (20000.0, "W", number("W", 10000), 10000.0),
        (0.0, None, number("A", 16, low=6), None),
        (100.0, "W", number("A", 16), None),
    ],
)
def test_number_value(
    value: float, unit: str | None, attributes: dict[str, object], expected: float | None
) -> None:
    assert _number_value(Target("number.x", value, unit), attributes) == expected


def test_battery_switches_off_first_and_on_last(config_entry: MockConfigEntry) -> None:
    battery = build_site(config_entry).batteries[0]
    charge = [t.entity_id for t in battery_targets(battery, BatteryCommand(2000, 0, True, 0))]
    assert charge[0] == BAT1_DISCHARGE_ENABLE
    assert charge[-1] == BAT1_PV_CHARGE
    discharge = [t.entity_id for t in battery_targets(battery, BatteryCommand(0, 5000, False, 0))]
    assert discharge[0] == BAT1_PV_CHARGE
    assert discharge[-1] == BAT1_DISCHARGE_ENABLE


async def test_waits_for_the_plan_of_a_new_interval(
    hass: HomeAssistant,
    services: Services,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    executor = config_entry.runtime_data.executor
    plan = config_entry.runtime_data.coordinator.data.plan
    assert plan is not None
    at = dt_util.parse_datetime("2026-12-12T22:45:30+01:00")
    assert at is not None
    assert executor.awaits_fresh_plan(at)
    assert not executor.awaits_fresh_plan(at + timedelta(minutes=2))
    assert not executor.awaits_fresh_plan(plan.generated_at + timedelta(seconds=1))

    freezer.move_to(at)
    await control(hass, config_entry, "bat1")
    assert not services.set_value


async def test_plugging_in_rewrites_the_wallbox(
    hass: HomeAssistant, services: Services, config_entry: MockConfigEntry
) -> None:
    hass.states.async_set(CONNECTED_WB1, "off")
    hass.states.async_set(WB1_ENABLE, "on")
    hass.states.async_set(WB1_CURRENT, "16", number("A", 16, low=6))
    await control(hass, config_entry, "wb1")
    assert not services.turn_on and not services.set_value

    hass.states.async_set(CONNECTED_WB1, "on", {"friendly_name": "connected"})
    await hass.async_block_till_done()
    assert Services.entities(services.turn_on) == {WB1_ENABLE}
    assert services.values() == {WB1_CURRENT: 16}

    hass.states.async_set(CONNECTED_WB1, "on", {"friendly_name": "still connected"})
    await hass.async_block_till_done()
    assert len(services.turn_on) == 1


async def switch_vehicle(
    hass: HomeAssistant, entry: MockConfigEntry, key: str, on: bool = True
) -> None:
    entity_id = er.async_get(hass).async_get_entity_id(
        "switch", DOMAIN, f"{entry.entry_id}_ev1_{key}"
    )
    assert entity_id is not None
    service = "turn_on" if on else "turn_off"
    await hass.services.async_call("switch", service, {ATTR_ENTITY_ID: entity_id}, blocking=True)
    await hass.async_block_till_done()


def vehicle_state(hass: HomeAssistant, entry: MockConfigEntry, domain: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        domain, DOMAIN, f"{entry.entry_id}_ev1_{key}"
    )
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


async def without_plan(
    hass: HomeAssistant,
    services: Services,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """After the plan's expiry the wallbox is off and the battery self-consumes."""
    await control(hass, entry, "bat1")
    await control(hass, entry, "wb1")
    valid_until = dt_util.parse_datetime(load_fixture("plan")["valid_until"])
    assert valid_until is not None
    freezer.move_to(valid_until + timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    hass.states.async_set(BAT1_GRID_CHARGE, "0", number("W", 10000))
    hass.states.async_set(BAT1_DISCHARGE_ENABLE, "on")
    hass.states.async_set(BAT1_DISCHARGE_LIMIT, "5", number("kW", 10, 0.1))
    hass.states.async_set(WB1_ENABLE, "off")
    for calls in (services.set_value, services.turn_on, services.turn_off):
        calls.clear()


async def test_charge_now_bypasses_the_plan_until_the_target(
    hass: HomeAssistant,
    services: Services,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.states.async_set(PLUG_EV1, "on")
    hass.states.async_set(SOC_EV1, "50", {ATTR_UNIT_OF_MEASUREMENT: "%"})
    await without_plan(hass, services, config_entry, freezer)
    runs = mock_eos.run_energy_management.call_count

    await switch_vehicle(hass, config_entry, "charge_now")
    assert Services.entities(services.turn_on) == {WB1_ENABLE}
    assert services.values() == {WB1_CURRENT: 16, BAT1_DISCHARGE_LIMIT: 0}
    assert Services.entities(services.turn_off) == {BAT1_DISCHARGE_ENABLE}

    hass.states.async_set(SOC_EV1, "100", {ATTR_UNIT_OF_MEASUREMENT: "%"})
    async_fire_time_changed(hass, dt_util.now() + timedelta(minutes=1))
    await hass.async_block_till_done()
    assert vehicle_state(hass, config_entry, "switch", "charge_now") == "off"
    assert mock_eos.run_energy_management.call_count == runs + 1
    assert mock_eos.run_energy_management.call_args.args[0]["changed_devices"] == ["ev1"]


async def test_charge_now_from_the_house_battery_ends_on_unplugging(
    hass: HomeAssistant,
    services: Services,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.states.async_set(PLUG_EV1, "on")
    hass.states.async_set(CONNECTED_WB1, "on")
    await without_plan(hass, services, config_entry, freezer)

    await switch_vehicle(hass, config_entry, "charge_now_battery")
    await switch_vehicle(hass, config_entry, "charge_now")
    assert Services.entities(services.turn_on) == {WB1_ENABLE}
    assert BAT1_DISCHARGE_LIMIT not in services.values()
    assert not services.turn_off

    hass.states.async_set(CONNECTED_WB1, "off")
    await hass.async_block_till_done()
    assert vehicle_state(hass, config_entry, "switch", "charge_now") == "off"
    assert vehicle_state(hass, config_entry, "switch", "charge_now_battery") == "on"
