from __future__ import annotations

import pytest

from custom_components.ha_eos.domain.eos_config import eos_settings, tariff_settings
from custom_components.ha_eos.domain.site import Inverter, PvPlane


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
        "elecfee/elecfeefixed/feedin_amt_kwh": _day(0.0),
        "elecfee/elecfeefixed/feedin_percent_amt": _day(0.0),
        "elecfee/provider": "ElecFeeFixed",
    }


def test_dynamic_tariff_with_weather_based_price_forecast() -> None:
    settings = tariff_settings({"tariff": "dynamic", "price_forecast": "weather"})
    assert settings["elecprice/energycharts/bidding_zone"] == "DE-LU"
    assert settings["elecprice/provider"] == "ElecPriceResidualLoad"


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
