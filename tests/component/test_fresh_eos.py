"""A site configured only from Home Assistant plans on an unconfigured EOS.

Needs an EOS without prior configuration at ``EOS_FRESH_URL`` and internet access for the
PV forecast weather (Open-Meteo) and exchange prices (Energy-Charts). The test overwrites the configuration of that EOS.
"""

from __future__ import annotations

import os

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, CONF_URL, PERCENTAGE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.const import DOMAIN, WEEKDAYS
from eos_client import EosClient

pytestmark = pytest.mark.component

EOS_FRESH_URL = os.environ.get("EOS_FRESH_URL")

SOC_BATTERY = "sensor.battery_soc"
SOC_CAR = "sensor.car_soc"
CAR_CONNECTED = "binary_sensor.wallbox_car_connected"

SITE: list[ConfigSubentryData] = [
    ConfigSubentryData(
        subentry_type="inverter",
        title="PV",
        unique_id="pv",
        data={"device_id": "pv", "nominal_power_w": 6000},
    ),
    ConfigSubentryData(
        subentry_type="inverter",
        title="Battery inverter",
        unique_id="battery_inverter",
        data={"device_id": "battery_inverter", "nominal_power_w": 3400},
    ),
    ConfigSubentryData(
        subentry_type="battery",
        title="Battery",
        unique_id="battery",
        data={
            "device_id": "battery",
            "inverter": "battery_inverter",
            "capacity_wh": 5000,
            "max_charge_power_w": 3400,
            "max_discharge_power_w": 3400,
            "min_soc": 0,
            "max_soc": 100,
            "soc_entity": SOC_BATTERY,
            "storage_cost_ct_kwh": 12,
        },
    ),
    ConfigSubentryData(
        subentry_type="vehicle",
        title="Car",
        unique_id="car",
        data={
            "device_id": "car",
            "capacity_wh": 58000,
            "max_charge_power_w": 11000,
            "soc_entity": SOC_CAR,
            "cheap_price_ct_kwh": 25,
            "weekly_plan": {f"{day}_time": "07:30:00" for day in WEEKDAYS}
            | {f"{day}_soc": 80 for day in WEEKDAYS},
        },
    ),
    ConfigSubentryData(
        subentry_type="wallbox",
        title="Wallbox",
        unique_id="wallbox",
        data={
            "device_id": "wallbox",
            "vehicle": "car",
            "connected_entity": CAR_CONNECTED,
            "current_setpoint_entity": "number.wallbox_current",
            "phases": "3",
            "min_current_a": 6,
            "max_current_a": 16,
            "fallback": "stop",
        },
    ),
    ConfigSubentryData(
        subentry_type="pv_plane",
        title="South",
        unique_id="south",
        data={
            "device_id": "south",
            "inverter": "pv",
            "peak_power_kwp": 7.9,
            "tilt": 35,
            "azimuth": 180,
        },
    ),
]


@pytest.fixture
async def fresh_eos(socket_enabled: None) -> str:
    if not EOS_FRESH_URL:
        pytest.skip("EOS_FRESH_URL is not set")
    async with aiohttp.ClientSession() as session:
        try:
            await EosClient(session, EOS_FRESH_URL).health()
        except Exception as err:
            pytest.skip(f"No EOS server at {EOS_FRESH_URL}: {err}")
    return EOS_FRESH_URL


@pytest.mark.parametrize(
    ("tariff", "price_provider"),
    [
        ({"tariff": "fixed", "price_ct_kwh": 32.5}, "ElecPriceFixed"),
        (
            {"tariff": "dynamic", "fees_ct_kwh": 18, "vat_percent": 19},
            "ElecPriceEnergyCharts",
        ),
    ],
    ids=["fixed", "dynamic"],
)
async def test_site_from_ha_alone_is_planned(
    hass: HomeAssistant, fresh_eos: str, tariff: dict[str, object], price_provider: str
) -> None:
    hass.config.latitude, hass.config.longitude = 52.52, 13.405
    await hass.config.async_set_time_zone("Europe/Berlin")
    hass.states.async_set(SOC_BATTERY, "40", {ATTR_UNIT_OF_MEASUREMENT: PERCENTAGE})
    hass.states.async_set(SOC_CAR, "30", {ATTR_UNIT_OF_MEASUREMENT: PERCENTAGE})
    hass.states.async_set(CAR_CONNECTED, "on")
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_URL: fresh_eos},
        options={
            "run_interval_min": 5,
            "use_ha_location": True,
            "feed_in_ct_kwh": 7.9,
            "year_energy_kwh": 3500,
            **tariff,
        },
        subentries_data=SITE,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED

    runner = entry.runtime_data.runner
    assert runner.last_result is not None
    assert runner.last_result.error is None, runner.last_result.error

    coordinator = entry.runtime_data.coordinator
    await coordinator.async_refresh()
    plan = coordinator.data.plan
    assert plan is not None, "EOS produced no plan"
    assert {i.resource_id for i in plan.instructions} >= {"battery", "car"}

    async with aiohttp.ClientSession() as session:
        client = EosClient(session, fresh_eos)
        assert await client.get_config_value("elecprice/provider") == price_provider
        assert await client.get_config_value("pvforecast/provider") == "PVForecastAkkudoktor"
        assert await client.get_config_value("pvforecast/akkudoktor/backend") == "local"
        assert await client.get_config_value(
            "devices/batteries/battery/levelized_cost_of_storage_amt_kwh"
        ) == pytest.approx(0.12)
        car = await client.get_config_value("devices/electric_vehicles/car")
        assert car["min_soc_percentage"] == 80
        assert car["min_soc_deadline_datetime"] is not None
        assert car["soc_value_steps"] == [[100, 0.25]]
