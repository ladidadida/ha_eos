from __future__ import annotations

import logging
from dataclasses import replace

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.bridge.config import build_site
from custom_components.ha_eos.domain.eos_config import eos_devices, eos_meter_keys
from custom_components.ha_eos.domain.site import METER_GRID_IMPORT, Phases, pv_meter_key
from tests.common import GRID_IMPORT, PV_INV1


def test_build_site(config_entry: MockConfigEntry) -> None:
    site = build_site(config_entry)
    assert [i.device_id for i in site.inverters] == ["inv1", "inv2"]
    assert [b.device_id for b in site.batteries] == ["bat1", "bat2"]
    assert [v.device_id for v in site.vehicles] == ["ev1", "ev2"]
    assert site.wallboxes[0].vehicle_id == "ev1"
    assert site.wallbox_of("ev1") == site.wallboxes[0]
    assert site.wallbox_of("ev2") is None
    assert site.import_limit_w == 16000
    assert site.export_limit_w is None
    assert site.meters == {METER_GRID_IMPORT: GRID_IMPORT, pv_meter_key("inv1"): PV_INV1}
    assert site.device_name("bat1") == "bat1"


def test_eos_devices(config_entry: MockConfigEntry) -> None:
    devices = eos_devices(build_site(config_entry))
    assert devices["inverters"]["inv1"]["battery_id"] == "bat1"
    assert devices["inverters"]["inv1"]["profile_adjustment"]["nominal_power_w"] == 10000
    assert devices["batteries"]["bat1"] == {
        "device_id": "bat1",
        "min_soc_percentage": 5,
        "max_soc_percentage": 100,
        "adapter_supports_discharge_limit": True,
        "pv_charge_switchable": True,
        "grid_export_rates": None,
        "levelized_cost_of_storage_amt_kwh": 0.125,
        "profile_adjustment": {
            "nominal_capacity_wh": 10000,
            "max_charge_power_w": 5000,
            "max_discharge_power_w": 5000,
        },
    }
    assert devices["electric_vehicles"]["ev1"]["profile_adjustment"] == {
        "nominal_capacity_wh": 60000,
        "max_charge_power_w": 11000,
    }
    assert devices["electric_vehicles"]["ev2"]["charge_rates"] is None


def test_profile_is_written_only_when_chosen(config_entry: MockConfigEntry) -> None:
    site = build_site(config_entry)
    assert "battery_profile" not in eos_devices(site)["electric_vehicles"]["ev1"]
    vehicle = replace(site.vehicles[0], battery_profile="generic-ev")
    battery = replace(site.batteries[0], battery_profile="my-battery")
    devices = eos_devices(replace(site, vehicles=(vehicle,), batteries=(battery,)))
    assert devices["electric_vehicles"]["ev1"]["battery_profile"] == "generic-ev"
    assert devices["batteries"]["bat1"]["battery_profile"] == "my-battery"


def test_battery_without_actuators_plans_self_consumption(config_entry: MockConfigEntry) -> None:
    devices = eos_devices(build_site(config_entry))
    bat2 = devices["batteries"]["bat2"]
    assert bat2["adapter_supports_discharge_limit"] is False
    assert bat2["pv_charge_switchable"] is False
    assert bat2["grid_export_rates"] == []
    assert bat2["levelized_cost_of_storage_amt_kwh"] == 0
    assert devices["inverters"]["inv2"]["profile_adjustment"]["max_ac_charge_power_w"] == 0
    assert devices["inverters"]["inv1"]["profile_adjustment"]["max_ac_charge_power_w"] is None


def test_wallbox_sets_vehicle_charge_levels(config_entry: MockConfigEntry) -> None:
    site = build_site(config_entry)
    ev1 = site.vehicles[0]
    rates = site.vehicle_charge_rates(ev1)
    assert rates is not None
    # 3 phases at 6..15 A stay below the vehicle's 11 kW; 16 A is level 1.
    assert [round(r * 11000 / 690) for r in rates] == [0, *range(6, 16), 16]

    slow = replace(ev1, max_charge_power_w=3000)
    one_phase = replace(site.wallboxes[0], phases=Phases.ONE)
    site = replace(site, vehicles=(slow,), wallboxes=(one_phase,))
    assert site.vehicle_rated_power_w(slow) == 3000
    rates = site.vehicle_charge_rates(slow)
    assert rates is not None
    assert [round(r * 3000 / 230) for r in rates[:-1]] == [0, *range(6, 14)]
    assert rates[-1] == 1.0


def test_auto_phases_cover_both_ranges(config_entry: MockConfigEntry) -> None:
    site = build_site(config_entry)
    wallbox = replace(site.wallboxes[0], phases=Phases.AUTO)
    steps = wallbox.power_steps_w()
    assert steps[0] == 6 * 230 and steps[-1] == 16 * 690
    assert 16 * 230 in steps and 6 * 690 in steps


def test_battery_without_inverter_is_skipped(
    config_entry: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    site = build_site(config_entry)
    orphan = replace(site.batteries[0], inverter_id="gone")
    site = replace(site, batteries=(orphan,))
    with caplog.at_level(logging.WARNING):
        devices = eos_devices(site)
    assert devices["batteries"] == {}
    assert all(i["battery_id"] is None for i in devices["inverters"].values())
    assert "gone" in caplog.text


def test_meter_keys(config_entry: MockConfigEntry, empty_entry: MockConfigEntry) -> None:
    assert eos_meter_keys(build_site(config_entry)) == {
        "grid_import_emr_keys": [METER_GRID_IMPORT],
        "grid_export_emr_keys": None,
        "load_emr_keys": None,
        "pv_production_emr_keys": [pv_meter_key("inv1")],
    }
    assert set(eos_meter_keys(build_site(empty_entry)).values()) == {None}
