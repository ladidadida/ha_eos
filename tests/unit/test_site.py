from __future__ import annotations

import logging
from dataclasses import replace

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.site import (
    METER_GRID_IMPORT,
    build_site,
    pv_meter_key,
)
from tests.common import GRID_IMPORT, PV_INV1


def test_build_site(config_entry: MockConfigEntry) -> None:
    site = build_site(config_entry)
    assert [i.device_id for i in site.inverters] == ["inv1", "inv2"]
    assert [b.device_id for b in site.batteries] == ["bat1", "bat2"]
    assert [v.device_id for v in site.vehicles] == ["ev1", "ev2"]
    assert site.import_limit_w == 16000
    assert site.export_limit_w is None
    assert site.meters == {METER_GRID_IMPORT: GRID_IMPORT, pv_meter_key("inv1"): PV_INV1}
    assert site.device_name("bat1") == "bat1"


def test_eos_devices(config_entry: MockConfigEntry) -> None:
    devices = build_site(config_entry).eos_devices()
    assert devices["inverters"]["inv1"]["battery_id"] == "bat1"
    assert devices["inverters"]["inv1"]["profile_adjustment"]["nominal_power_w"] == 10000
    assert devices["batteries"]["bat1"] == {
        "device_id": "bat1",
        "min_soc_percentage": 5,
        "max_soc_percentage": 100,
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


def test_battery_without_inverter_is_skipped(
    config_entry: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    site = build_site(config_entry)
    orphan = replace(site.batteries[0], inverter_id="gone")
    site = replace(site, batteries=(orphan,))
    with caplog.at_level(logging.WARNING):
        devices = site.eos_devices()
    assert devices["batteries"] == {}
    assert all(i["battery_id"] is None for i in devices["inverters"].values())
    assert "gone" in caplog.text


def test_meter_keys(config_entry: MockConfigEntry, empty_entry: MockConfigEntry) -> None:
    assert build_site(config_entry).eos_meter_keys() == {
        "grid_import_emr_keys": [METER_GRID_IMPORT],
        "grid_export_emr_keys": None,
        "load_emr_keys": None,
        "pv_production_emr_keys": [pv_meter_key("inv1")],
    }
    assert set(build_site(empty_entry).eos_meter_keys().values()) == {None}
