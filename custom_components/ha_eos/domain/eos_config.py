"""The site and the options as EOS configuration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from ..const import (
    CONF_BIDDING_ZONE,
    CONF_FEED_IN_CT_KWH,
    CONF_FEES_CT_KWH,
    CONF_HORIZON_HOURS,
    CONF_INTERVAL_SEC,
    CONF_LOAD_ENTITY,
    CONF_PRICE_CT_KWH,
    CONF_PRICE_FORECAST,
    CONF_PV_API_KEY,
    CONF_PV_SITE_ID,
    CONF_TARIFF,
    CONF_TIBBER_TOKEN,
    CONF_VAT_PERCENT,
    CONF_YEAR_ENERGY_KWH,
    DEFAULT_BIDDING_ZONE,
    LOGGER,
    PROVIDER_SECTIONS,
    provider_option,
)
from .site import (
    METER_GRID_EXPORT,
    METER_GRID_IMPORT,
    METER_LOAD,
    Inverter,
    PriceForecast,
    PvPlane,
    Site,
    Tariff,
    pv_meter_key,
)

DEFAULT_PV_PROVIDER: Final = "PVForecastAkkudoktor"
PRICE_PROVIDERS: Final = {
    PriceForecast.SEASONAL: "ElecPriceEnergyCharts",
    PriceForecast.WEATHER: "ElecPriceResidualLoad",
}
PV_KEY_SETTINGS: Final = {
    "PVForecastForecastSolar": ("forecastsolar", False),
    "PVForecastSolcast": ("solcast", True),
    "PVForecastPVNode": ("pvnode", True),
}


def eos_devices(site: Site) -> dict[str, dict[str, Any]]:
    """Device maps as written to ``devices/<kind>`` in EOS."""
    inverter_ids = {inverter.device_id for inverter in site.inverters}
    batteries = [b for b in site.batteries if b.inverter_id in inverter_ids]
    for battery in site.batteries:
        if battery.inverter_id not in inverter_ids:
            LOGGER.warning(
                "Battery %s is not synchronized: its inverter %s does not exist",
                battery.device_id,
                battery.inverter_id,
            )
    battery_of = {b.inverter_id: b for b in batteries}

    def ac_charge_limit(inverter: Inverter) -> float | None:
        battery = battery_of.get(inverter.device_id)
        if battery is not None and battery.grid_charge_power_entity is None:
            return 0.0
        return inverter.max_ac_charge_power_w

    return {
        "inverters": {
            inverter.device_id: {
                "device_id": inverter.device_id,
                "battery_id": battery.device_id
                if (battery := battery_of.get(inverter.device_id))
                else None,
                "profile_adjustment": {
                    "nominal_power_w": inverter.nominal_power_w,
                    "max_ac_charge_power_w": ac_charge_limit(inverter),
                },
            }
            for inverter in site.inverters
        },
        "batteries": {
            battery.device_id: {
                "device_id": battery.device_id,
                "min_soc_percentage": battery.min_soc,
                "max_soc_percentage": battery.max_soc,
                "adapter_supports_discharge_limit": battery.discharge_limit_entity is not None,
                "pv_charge_switchable": battery.pv_charge_enable_entity is not None,
                "grid_export_rates": None if battery.export_power_entity else [],
                "levelized_cost_of_storage_amt_kwh": battery.storage_cost_ct_kwh / 100,
                **_profile(battery.battery_profile),
                "profile_adjustment": {
                    "nominal_capacity_wh": battery.capacity_wh,
                    "max_charge_power_w": battery.max_charge_power_w,
                    "max_discharge_power_w": battery.max_discharge_power_w,
                },
            }
            for battery in batteries
        },
        "electric_vehicles": {
            vehicle.device_id: {
                "device_id": vehicle.device_id,
                "charge_rates": site.vehicle_charge_rates(vehicle),
                **_profile(vehicle.battery_profile),
                "profile_adjustment": {
                    "nominal_capacity_wh": vehicle.capacity_wh,
                    "max_charge_power_w": site.vehicle_rated_power_w(vehicle),
                },
            }
            for vehicle in site.vehicles
        },
    }


def _profile(name: str | None) -> dict[str, str]:
    """Without a choice the profile is left to EOS."""
    return {"battery_profile": name} if name else {}


def eos_meter_keys(site: Site) -> dict[str, list[str] | None]:
    """Measurement key lists as written to ``measurement/<name>`` in EOS."""

    def keys(*candidates: str) -> list[str] | None:
        present = [key for key in candidates if key in site.meters]
        return present or None

    return {
        "grid_import_emr_keys": keys(METER_GRID_IMPORT),
        "grid_export_emr_keys": keys(METER_GRID_EXPORT),
        "load_emr_keys": keys(METER_LOAD),
        "pv_production_emr_keys": keys(*(pv_meter_key(i.device_id) for i in site.inverters)),
    }


def _all_day(value: float) -> dict[str, Any]:
    return {"windows": [{"start_time": "00:00", "duration": "24 hours", "value": value}]}


def _cents(options: Mapping[str, Any], key: str) -> float:
    return float(options.get(key) or 0) / 100


def tariff_settings(options: Mapping[str, Any]) -> dict[str, Any]:
    """Price, feed-in and load settings; parameters before the provider that needs them."""
    settings: dict[str, Any] = {}
    tariff = Tariff(options.get(CONF_TARIFF, Tariff.EOS))
    if tariff is Tariff.FIXED:
        settings["elecprice/elecpricefixed/elecprice_marketprice_amt_kwh"] = _all_day(
            _cents(options, CONF_PRICE_CT_KWH)
        )
        settings["elecprice/provider"] = "ElecPriceFixed"
        settings["elecfee/provider"] = None
    elif tariff is Tariff.DYNAMIC:
        settings["elecprice/energycharts/bidding_zone"] = options.get(
            CONF_BIDDING_ZONE, DEFAULT_BIDDING_ZONE
        )
        forecast = PriceForecast(options.get(CONF_PRICE_FORECAST, PriceForecast.SEASONAL))
        settings["elecprice/provider"] = PRICE_PROVIDERS[forecast]
        settings["elecfee/elecfeefixed/consumption_amt_kwh"] = _all_day(
            _cents(options, CONF_FEES_CT_KWH)
        )
        settings["elecfee/elecfeefixed/consumption_percent_amt"] = _all_day(
            float(options.get(CONF_VAT_PERCENT) or 0)
        )
        settings["elecfee/elecfeefixed/feedin_amt_kwh"] = _all_day(0.0)
        settings["elecfee/elecfeefixed/feedin_percent_amt"] = _all_day(0.0)
        settings["elecfee/provider"] = "ElecFeeFixed"
    elif tariff is Tariff.TIBBER:
        settings["elecprice/tibber/access_token"] = options.get(CONF_TIBBER_TOKEN)
        settings["elecprice/provider"] = "ElecPriceTibber"
        settings["elecfee/provider"] = None
    if options.get(CONF_FEED_IN_CT_KWH) is not None:
        settings["feedintariff/feedintarifffixed/feed_in_tariff_amt_kwh"] = _all_day(
            _cents(options, CONF_FEED_IN_CT_KWH)
        )
        settings["feedintariff/provider"] = "FeedInTariffFixed"
    if options.get(CONF_YEAR_ENERGY_KWH):
        settings["load/loadakkudoktor/loadakkudoktor_year_energy_kwh"] = float(
            options[CONF_YEAR_ENERGY_KWH]
        )
        settings["load/provider"] = (
            "LoadAkkudoktorAdjusted" if options.get(CONF_LOAD_ENTITY) else "LoadAkkudoktor"
        )
    return settings


def pv_settings(
    options: Mapping[str, Any],
    planes: tuple[PvPlane, ...] = (),
    inverters: tuple[Inverter, ...] = (),
) -> dict[str, Any]:
    settings: dict[str, Any] = {}
    if planes:
        nominal = {i.device_id: i.nominal_power_w for i in inverters}
        settings["pvforecast/planes"] = [
            {
                "name": plane.name,
                "peakpower": plane.peak_power_kwp,
                "surface_tilt": plane.tilt,
                "surface_azimuth": plane.azimuth,
                "inverter_paco": int(nominal[plane.inverter_id])
                if plane.inverter_id in nominal
                else None,
            }
            for plane in planes
        ]
    provider = options.get(provider_option("pvforecast")) or (
        DEFAULT_PV_PROVIDER if planes else None
    )
    if provider == "PVForecastAkkudoktor":
        settings["pvforecast/akkudoktor/backend"] = "local"
        settings["pvforecast/akkudoktor/calibration_enabled"] = any(
            i.pv_energy_entity for i in inverters
        )
    if (key := options.get(CONF_PV_API_KEY)) and provider in PV_KEY_SETTINGS:
        section, with_site = PV_KEY_SETTINGS[provider]
        settings[f"pvforecast/{section}/api_key"] = key
        if with_site:
            settings[f"pvforecast/{section}/site_id"] = options.get(CONF_PV_SITE_ID)
    if provider:
        settings["pvforecast/provider"] = provider
    return settings


def eos_settings(
    options: Mapping[str, Any],
    planes: tuple[PvPlane, ...] = (),
    inverters: tuple[Inverter, ...] = (),
) -> dict[str, Any]:
    """EOS settings chosen in Home Assistant, by configuration path; unset ones are left out."""
    settings: dict[str, Any] = {}
    if options.get(CONF_HORIZON_HOURS):
        settings["optimization/horizon_hours"] = int(options[CONF_HORIZON_HOURS])
    if options.get(CONF_INTERVAL_SEC):
        settings["optimization/interval_sec"] = int(options[CONF_INTERVAL_SEC])
    settings.update(pv_settings(options, planes, inverters))
    for section in PROVIDER_SECTIONS:
        if section != "pvforecast" and (provider := options.get(provider_option(section))):
            settings[f"{section}/provider"] = provider
    settings.update(tariff_settings(options))
    return settings
