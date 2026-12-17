from __future__ import annotations

import logging
from dataclasses import replace

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.domain.site import (
    METER_GRID_IMPORT,
    Inverter,
    Phases,
    PvPlane,
    build_site,
    eos_settings,
    pv_meter_key,
    tariff_settings,
)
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
    devices = build_site(config_entry).eos_devices()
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


def test_battery_without_actuators_plans_self_consumption(config_entry: MockConfigEntry) -> None:
    devices = build_site(config_entry).eos_devices()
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


def _day(value: float) -> dict[str, object]:
    return {"windows": [{"start_time": "00:00", "duration": "24 hours", "value": value}]}


def test_tariff_configured_in_eos_is_left_alone() -> None:
    assert tariff_settings({}) == {}
    assert tariff_settings({"tariff": "eos", "price_ct_kwh": 30}) == {}


def test_fixed_tariff() -> None:
    settings = tariff_settings({"tariff": "fixed", "price_ct_kwh": 32.5, "feed_in_ct_kwh": 0})
    assert settings == {
        "elecprice/elecpricefixed/elecprice_marketprice_amt_kwh": _day(0.325),
        "elecprice/provider": "ElecPriceFixed",
        "elecfee/provider": None,
        "feedintariff/feedintarifffixed/feed_in_tariff_amt_kwh": _day(0.0),
        "feedintariff/provider": "FeedInTariffFixed",
    }
    assert list(settings).index("elecprice/provider") > 0


def test_dynamic_tariff() -> None:
    settings = tariff_settings(
        {"tariff": "dynamic", "fees_ct_kwh": 18, "vat_percent": 19, "bidding_zone": "AT"}
    )
    assert settings == {
        "elecprice/energycharts/bidding_zone": "AT",
        "elecprice/provider": "ElecPriceEnergyCharts",
        "elecfee/elecfeefixed/consumption_amt_kwh": _day(0.18),
        "elecfee/elecfeefixed/consumption_percent_amt": _day(19.0),
        "elecfee/provider": "ElecFeeFixed",
    }


def test_yearly_consumption_picks_the_adjusted_load_with_a_meter() -> None:
    settings = tariff_settings({"year_energy_kwh": 3500})
    assert settings["load/loadakkudoktor/loadakkudoktor_year_energy_kwh"] == 3500.0
    assert settings["load/provider"] == "LoadAkkudoktor"
    settings = tariff_settings({"year_energy_kwh": 3500, "load_energy_entity": "sensor.load"})
    assert settings["load/provider"] == "LoadAkkudoktorAdjusted"


def test_pv_planes_keep_a_chosen_provider() -> None:
    inverter = Inverter(device_id="pv", name="PV", subentry_id="x", nominal_power_w=6000)
    planes = (PvPlane("East", "pv", 4.0, 30, 90), PvPlane("West", "gone", 3.9, 30, 270))
    settings = eos_settings({"pvforecast_provider": "PVForecastPVLib"}, planes, (inverter,))
    assert [p["inverter_paco"] for p in settings["pvforecast/planes"]] == [6000, None]
    assert settings["pvforecast/provider"] == "PVForecastPVLib"
    assert "pvforecast/provider" not in eos_settings({}, (), (inverter,))


def test_akkudoktor_pv_forecast_is_calculated_locally() -> None:
    inverter = Inverter(
        device_id="pv",
        name="PV",
        subentry_id="x",
        nominal_power_w=6000,
        pv_energy_entity="sensor.yield",
    )
    planes = (PvPlane("South", "pv", 7.9, 35, 180),)
    settings = eos_settings({}, planes, (inverter,))
    assert settings["pvforecast/planes"][0]["surface_azimuth"] == 180
    assert settings["pvforecast/akkudoktor/backend"] == "local"
    assert settings["pvforecast/akkudoktor/calibration_enabled"] is True
    assert settings["pvforecast/provider"] == "PVForecastAkkudoktor"
    assert list(settings).index("pvforecast/akkudoktor/backend") < list(settings).index(
        "pvforecast/provider"
    )
    chosen = eos_settings({"pvforecast_provider": "PVForecastPVLib"}, planes, (inverter,))
    assert "pvforecast/akkudoktor/backend" not in chosen


@pytest.mark.parametrize(
    ("provider", "expected"),
    [
        ("PVForecastForecastSolar", {"pvforecast/forecastsolar/api_key": "k"}),
        (
            "PVForecastSolcast",
            {"pvforecast/solcast/api_key": "k", "pvforecast/solcast/site_id": "s"},
        ),
        ("PVForecastPVLib", {}),
    ],
)
def test_pv_api_key_goes_to_the_chosen_provider(provider: str, expected: dict[str, str]) -> None:
    options = {"pvforecast_provider": provider, "pv_api_key": "k", "pv_site_id": "s"}
    settings = eos_settings(options)
    assert {k: v for k, v in settings.items() if k.endswith(("api_key", "site_id"))} == expected
