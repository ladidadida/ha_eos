"""Constants for the EOS Bridge integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Final

DOMAIN: Final = "ha_eos"
LOGGER = logging.getLogger(__package__)

DEFAULT_URL: Final = "http://localhost:8503"
UPDATE_INTERVAL: Final = timedelta(seconds=60)

SUBENTRY_INVERTER: Final = "inverter"
SUBENTRY_BATTERY: Final = "battery"
SUBENTRY_VEHICLE: Final = "vehicle"
SUBENTRY_WALLBOX: Final = "wallbox"
SUBENTRY_PV_PLANE: Final = "pv_plane"

CONF_DEVICE_ID: Final = "device_id"
CONF_NOMINAL_POWER_W: Final = "nominal_power_w"
CONF_MAX_AC_CHARGE_POWER_W: Final = "max_ac_charge_power_w"
CONF_PV_ENERGY_ENTITY: Final = "pv_energy_entity"
CONF_PV_API_KEY: Final = "pv_api_key"
CONF_PV_SITE_ID: Final = "pv_site_id"
CONF_INVERTER: Final = "inverter"
CONF_BATTERY_PROFILE: Final = "battery_profile"
CONF_CAPACITY_WH: Final = "capacity_wh"
CONF_MAX_CHARGE_POWER_W: Final = "max_charge_power_w"
CONF_MAX_DISCHARGE_POWER_W: Final = "max_discharge_power_w"
CONF_MIN_SOC: Final = "min_soc"
CONF_MAX_SOC: Final = "max_soc"
CONF_SOC_ENTITY: Final = "soc_entity"
CONF_PLUGGED_ENTITY: Final = "plugged_entity"
CONF_GRID_CHARGE_POWER_ENTITY: Final = "grid_charge_power_entity"
CONF_DISCHARGE_LIMIT_ENTITY: Final = "discharge_limit_entity"
CONF_DISCHARGE_ENABLE_ENTITY: Final = "discharge_enable_entity"
CONF_PV_CHARGE_ENABLE_ENTITY: Final = "pv_charge_enable_entity"
CONF_EXPORT_POWER_ENTITY: Final = "export_power_entity"
CONF_STORAGE_COST_CT_KWH: Final = "storage_cost_ct_kwh"
CONF_WEEKLY_PLAN: Final = "weekly_plan"
CONF_CHEAP_PRICE_CT_KWH: Final = "cheap_price_ct_kwh"
WEEKDAYS: Final = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
CONF_VEHICLE: Final = "vehicle"
CONF_CONNECTED_ENTITY: Final = "connected_entity"
CONF_CURRENT_SETPOINT_ENTITY: Final = "current_setpoint_entity"
CONF_POWER_SETPOINT_ENTITY: Final = "power_setpoint_entity"
CONF_ENABLE_ENTITY: Final = "enable_entity"
CONF_ENERGY_ENTITY: Final = "energy_entity"
CONF_PHASES: Final = "phases"
CONF_MIN_CURRENT_A: Final = "min_current_a"
CONF_MAX_CURRENT_A: Final = "max_current_a"
CONF_FALLBACK: Final = "fallback"
CONF_PEAK_POWER_KWP: Final = "peak_power_kwp"
CONF_TILT: Final = "tilt"
CONF_AZIMUTH: Final = "azimuth"
DEFAULT_MIN_CURRENT_A: Final = 6
DEFAULT_MAX_CURRENT_A: Final = 16
PHASE_VOLTAGE_V: Final = 230.0

CONF_IMPORT_LIMIT_W: Final = "import_limit_w"
CONF_EXPORT_LIMIT_W: Final = "export_limit_w"
CONF_GRID_IMPORT_ENTITY: Final = "grid_import_energy_entity"
CONF_GRID_EXPORT_ENTITY: Final = "grid_export_energy_entity"
CONF_LOAD_ENTITY: Final = "load_energy_entity"
CONF_RUN_INTERVAL_MIN: Final = "run_interval_min"
CONF_HORIZON_HOURS: Final = "horizon_hours"
CONF_INTERVAL_SEC: Final = "interval_sec"
CONF_USE_HA_LOCATION: Final = "use_ha_location"
PROVIDER_SECTIONS: Final = ("pvforecast", "weather")
CONF_TARIFF: Final = "tariff"
CONF_PRICE_CT_KWH: Final = "price_ct_kwh"
CONF_FEES_CT_KWH: Final = "fees_ct_kwh"
CONF_VAT_PERCENT: Final = "vat_percent"
CONF_BIDDING_ZONE: Final = "bidding_zone"
CONF_PRICE_FORECAST: Final = "price_forecast"
CONF_TIBBER_TOKEN: Final = "tibber_token"
CONF_FEED_IN_CT_KWH: Final = "feed_in_ct_kwh"
CONF_YEAR_ENERGY_KWH: Final = "year_energy_kwh"
DEFAULT_BIDDING_ZONE: Final = "DE-LU"
BIDDING_ZONES: Final = (
    "AT",
    "BE",
    "CH",
    "CZ",
    "DE-LU",
    "DE-AT-LU",
    "DK1",
    "DK2",
    "FR",
    "HU",
    "IT-NORTH",
    "NL",
    "NO2",
    "PL",
    "SE4",
    "SI",
)


def provider_option(section: str) -> str:
    return f"{section}_provider"


DEFAULT_RUN_INTERVAL_MIN: Final = 5
