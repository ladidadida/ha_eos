from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigSubentryData

FIXTURES = Path(__file__).parent.parent / "packages" / "eos-client" / "tests" / "fixtures"
URL = "http://eos.local:8503"
# Inside the fixture plan: ev1 charges at full rate, bat1 and bat2 self-consume.
NOW = "2026-12-12T22:43:00+01:00"

SOC_BAT1 = "sensor.bat1_soc"
BAT1_GRID_CHARGE = "input_number.bat1_grid_charge_power"
BAT1_DISCHARGE_LIMIT = "input_number.bat1_discharge_limit"
BAT1_DISCHARGE_ENABLE = "input_boolean.bat1_discharge"
BAT1_PV_CHARGE = "input_boolean.bat1_pv_charge"
BAT1_EXPORT = "input_number.bat1_export_power"
WB1_CURRENT = "input_number.wb1_current"
WB1_ENABLE = "input_boolean.wb1_charging"
SOC_EV1 = "sensor.ev1_soc"
PLUG_EV1 = "binary_sensor.ev1_plugged"
CONNECTED_WB1 = "binary_sensor.wb1_connected"
PV_INV1 = "sensor.inv1_pv_energy"
GRID_IMPORT = "sensor.grid_import"

SUBENTRIES: list[ConfigSubentryData] = [
    ConfigSubentryData(
        subentry_type="inverter",
        title="inv1",
        unique_id="inv1",
        data={"device_id": "inv1", "nominal_power_w": 10000, "pv_energy_entity": PV_INV1},
    ),
    ConfigSubentryData(
        subentry_type="inverter",
        title="inv2",
        unique_id="inv2",
        data={"device_id": "inv2", "nominal_power_w": 5000},
    ),
    ConfigSubentryData(
        subentry_type="battery",
        title="bat1",
        unique_id="bat1",
        data={
            "device_id": "bat1",
            "inverter": "inv1",
            "capacity_wh": 10000,
            "max_charge_power_w": 5000,
            "max_discharge_power_w": 5000,
            "min_soc": 5,
            "max_soc": 100,
            "soc_entity": SOC_BAT1,
            "grid_charge_power_entity": BAT1_GRID_CHARGE,
            "discharge_limit_entity": BAT1_DISCHARGE_LIMIT,
            "discharge_enable_entity": BAT1_DISCHARGE_ENABLE,
            "pv_charge_enable_entity": BAT1_PV_CHARGE,
            "export_power_entity": BAT1_EXPORT,
            "storage_cost_ct_kwh": 12.5,
        },
    ),
    ConfigSubentryData(
        subentry_type="battery",
        title="bat2",
        unique_id="bat2",
        data={
            "device_id": "bat2",
            "inverter": "inv2",
            "capacity_wh": 5000,
            "max_charge_power_w": 2500,
            "max_discharge_power_w": 2500,
            "min_soc": 0,
            "max_soc": 100,
        },
    ),
    ConfigSubentryData(
        subentry_type="vehicle",
        title="ev1",
        unique_id="ev1",
        data={
            "device_id": "ev1",
            "capacity_wh": 60000,
            "max_charge_power_w": 11000,
            "soc_entity": SOC_EV1,
            "plugged_entity": PLUG_EV1,
        },
    ),
    ConfigSubentryData(
        subentry_type="vehicle",
        title="ev2",
        unique_id="ev2",
        data={"device_id": "ev2", "capacity_wh": 40000, "max_charge_power_w": 7400},
    ),
    ConfigSubentryData(
        subentry_type="wallbox",
        title="wb1",
        unique_id="wb1",
        data={
            "device_id": "wb1",
            "vehicle": "ev1",
            "connected_entity": CONNECTED_WB1,
            "current_setpoint_entity": WB1_CURRENT,
            "enable_entity": WB1_ENABLE,
            "phases": "3",
            "min_current_a": 6,
            "max_current_a": 16,
            "fallback": "stop",
        },
    ),
]

OPTIONS = {"import_limit_w": 16000, "grid_import_energy_entity": GRID_IMPORT, "run_interval_min": 5}


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


@dataclass
class MockEos:
    health: AsyncMock
    check_version: AsyncMock
    get_plan: AsyncMock
    get_solution: AsyncMock
    get_native_solution: AsyncMock
    get_config_value: AsyncMock
    set_config_value: AsyncMock
    put_measurement_value: AsyncMock
    run_energy_management: AsyncMock
    get_profile_names: AsyncMock
