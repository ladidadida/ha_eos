"""Constants for the Akkudoktor EOS integration."""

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

CONF_DEVICE_ID: Final = "device_id"
CONF_NOMINAL_POWER_W: Final = "nominal_power_w"
CONF_MAX_AC_CHARGE_POWER_W: Final = "max_ac_charge_power_w"
CONF_PV_ENERGY_ENTITY: Final = "pv_energy_entity"
CONF_INVERTER: Final = "inverter"
CONF_CAPACITY_WH: Final = "capacity_wh"
CONF_MAX_CHARGE_POWER_W: Final = "max_charge_power_w"
CONF_MAX_DISCHARGE_POWER_W: Final = "max_discharge_power_w"
CONF_MIN_SOC: Final = "min_soc"
CONF_MAX_SOC: Final = "max_soc"
CONF_SOC_ENTITY: Final = "soc_entity"
CONF_PLUGGED_ENTITY: Final = "plugged_entity"

CONF_IMPORT_LIMIT_W: Final = "import_limit_w"
CONF_EXPORT_LIMIT_W: Final = "export_limit_w"
CONF_GRID_IMPORT_ENTITY: Final = "grid_import_energy_entity"
CONF_GRID_EXPORT_ENTITY: Final = "grid_export_energy_entity"
CONF_LOAD_ENTITY: Final = "load_energy_entity"
CONF_RUN_INTERVAL_MIN: Final = "run_interval_min"
DEFAULT_RUN_INTERVAL_MIN: Final = 5
