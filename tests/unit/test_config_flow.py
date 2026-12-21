# pyright: reportTypedDictNotRequiredAccess=false
from __future__ import annotations

from datetime import time
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohasupervisor.models import AddonState
from homeassistant.config_entries import SOURCE_USER, SubentryFlowResult
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.bridge.config import build_site
from custom_components.ha_eos.const import DEFAULT_URL, DOMAIN
from custom_components.ha_eos.domain.site import PlanEntry
from eos_client import EosConnectionError, EosResponseError, EosUnsupportedVersionError
from tests.common import URL, MockEos


async def test_user_flow(hass: HomeAssistant, mock_eos: MockEos) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: URL + "/"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "EOS (eos.local)"
    assert result["data"] == {CONF_URL: URL}


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (EosConnectionError("down"), "cannot_connect"),
        (EosUnsupportedVersionError("0.3.0", "0.4.0"), "unsupported_version"),
        (EosResponseError("garbage"), "invalid_response"),
        (RuntimeError("boom"), "unknown"),
    ],
)
async def test_user_flow_errors_recover(
    hass: HomeAssistant, mock_eos: MockEos, error: Exception, expected: str
) -> None:
    mock_eos.check_version.side_effect = error
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": expected}

    mock_eos.check_version.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL})
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize("url", ["eos.local:8503", "ftp://eos.local", "http://"])
async def test_user_flow_invalid_url(hass: HomeAssistant, mock_eos: MockEos, url: str) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: url})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_URL: "invalid_url"}
    mock_eos.check_version.assert_not_called()


async def test_user_flow_already_configured(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_changes_the_address(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    subentries = dict(config_entry.subentries)
    result = await config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert _suggested_url(result) == URL

    mock_eos.check_version.side_effect = EosConnectionError("down")
    new_url = "http://ec9bffb2-eos:8503"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: new_url + "/"}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    mock_eos.check_version.side_effect = None
    with patch("custom_components.ha_eos.async_setup_entry", return_value=True) as setup:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_URL: new_url}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    setup.assert_called_once()
    assert config_entry.data == {CONF_URL: new_url}
    assert config_entry.title == "EOS (ec9bffb2-eos)"
    assert dict(config_entry.subentries) == subentries


async def test_reconfigure_rejects_another_entrys_address(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    other = MockConfigEntry(domain=DOMAIN, data={CONF_URL: "http://other:8503"})
    other.add_to_hass(hass)
    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://other:8503"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def _start_subentry(
    hass: HomeAssistant, entry: MockConfigEntry, kind: str
) -> SubentryFlowResult:
    return await hass.config_entries.subentries.async_init(
        (entry.entry_id, kind), context={"source": SOURCE_USER}
    )


async def test_add_inverter_and_battery(
    hass: HomeAssistant, mock_eos: MockEos, empty_entry: MockConfigEntry
) -> None:
    empty_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(empty_entry.entry_id)
    await hass.async_block_till_done()

    result = await _start_subentry(hass, empty_entry, "battery")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_free_inverter"

    result = await _start_subentry(hass, empty_entry, "inverter")
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Hybrid Inverter", "nominal_power_w": 8000}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    inverter = next(iter(empty_entry.subentries.values()))
    assert inverter.data == {"device_id": "hybrid_inverter", "nominal_power_w": 8000}
    assert inverter.unique_id == "hybrid_inverter"

    result = await _start_subentry(hass, empty_entry, "battery")
    assert result["type"] is FlowResultType.FORM
    battery = {
        "name": "Home Battery",
        "inverter": "hybrid_inverter",
        "capacity_wh": 10000,
        "max_charge_power_w": 5000,
        "max_discharge_power_w": 5000,
        "min_soc": 50,
        "max_soc": 40,
        "soc_entity": "sensor.soc",
    }
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], battery)
    assert result["errors"] == {"min_soc": "min_above_max"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**battery, "min_soc": 10}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    written = [
        c.args[1]["home_battery"]
        for c in mock_eos.set_config_value.call_args_list
        if c.args[0] == ["devices", "batteries"] and "home_battery" in c.args[1]
    ]
    assert written and written[-1]["battery_profile"] == "generic-lfp"


async def test_duplicate_name_is_rejected(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    result = await _start_subentry(hass, config_entry, "vehicle")
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "EV1", "capacity_wh": 50000, "max_charge_power_w": 11000}
    )
    assert result["errors"] == {"name": "name_in_use"}


async def test_reconfigure_vehicle(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    subentry = next(s for s in config_entry.subentries.values() if s.unique_id == "ev2")
    result = await config_entry.start_subentry_reconfigure_flow(hass, subentry.subentry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"capacity_wh": 77000, "max_charge_power_w": 11000}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    updated = config_entry.subentries[subentry.subentry_id]
    assert updated.data == {
        "device_id": "ev2",
        "battery_profile": "generic-ev",
        "capacity_wh": 77000,
        "max_charge_power_w": 11000,
        "weekly_plan": {},
    }


async def test_weekly_plan_needs_time_and_target(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    subentry = next(s for s in config_entry.subentries.values() if s.unique_id == "ev2")
    result = await config_entry.start_subentry_reconfigure_flow(hass, subentry.subentry_id)
    car = {"capacity_wh": 77000, "max_charge_power_w": 11000}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**car, "weekly_plan": {"wed_time": "07:30:00"}}
    )
    assert result["errors"] == {"base": "plan_incomplete"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**car, "weekly_plan": {"wed_time": "07:30:00", "wed_soc": 100}}
    )
    assert result["type"] is FlowResultType.ABORT
    vehicle = next(v for v in build_site(config_entry).vehicles if v.device_id == "ev2")
    assert vehicle.weekly_plan == (PlanEntry(2, time(7, 30), 100),)


async def test_add_wallbox(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await _start_subentry(hass, config_entry, "wallbox")
    assert result["type"] is FlowResultType.FORM
    wallbox = {
        "name": "Garage",
        "vehicle": "ev2",
        "phases": "auto",
        "min_current_a": 6,
        "max_current_a": 16,
        "fallback": "max",
    }
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], wallbox)
    assert result["errors"] == {"base": "no_setpoint"}
    wallbox["current_setpoint_entity"] = "number.garage_current"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], wallbox)
    assert result["errors"] == {"phases": "auto_phases_need_power"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**wallbox, "min_current_a": 20}
    )
    assert result["errors"] == {"min_current_a": "min_above_max"}
    wallbox["power_setpoint_entity"] = "number.garage_power"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], wallbox)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    written = [
        c.args[1]
        for c in mock_eos.set_config_value.call_args_list
        if c.args[0] == ["devices", "electric_vehicles"]
    ]
    assert written[-1]["ev2"]["charge_rates"] is not None

    result = await _start_subentry(hass, config_entry, "wallbox")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_free_vehicle"


async def test_options_flow(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    optimization = mock_eos.get_config_value.return_value

    def config_value(path: str | list[str]) -> object:
        if isinstance(path, list) and path[-1] == "providers":
            return ["PVForecastAkkudoktor", "OpenMeteo"]
        return optimization

    mock_eos.get_config_value.side_effect = config_value
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"export_limit_w": 7000, "run_interval_min": 15}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "eos"
    eos_step = {"interval_sec": "3600", "use_ha_location": True, "weather_provider": "OpenMeteo"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**eos_step, "pv_api_key": "key"}
    )
    assert result["errors"] == {"pv_api_key": "key_not_supported"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], eos_step)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tariff"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"tariff": "dynamic", "bidding_zone": "AT", "price_forecast": "weather"}
    )
    assert result["errors"] == {"price_forecast": "weather_needs_de_lu"}
    tariff = {
        "tariff": "tibber",
        "bidding_zone": "DE-LU",
        "price_forecast": "seasonal",
        "feed_in_ct_kwh": 8.1,
    }
    result = await hass.config_entries.options.async_configure(result["flow_id"], tariff)
    assert result["errors"] == {"tibber_token": "token_required"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**tariff, "tibber_token": "secret"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert config_entry.options == {
        "export_limit_w": 7000,
        "run_interval_min": 15,
        "interval_sec": "3600",
        "use_ha_location": True,
        "weather_provider": "OpenMeteo",
        **tariff,
        "tibber_token": "secret",
    }
    written = {
        "/".join(c.args[0]) if isinstance(c.args[0], list) else c.args[0]: c.args[1]
        for c in mock_eos.set_config_value.call_args_list
    }
    assert written["devices/grid_connection/export_limit_w"] == 7000
    assert written["optimization/interval_sec"] == 3600
    assert written["weather/provider"] == "OpenMeteo"
    assert written["elecprice/tibber/access_token"] == "secret"
    assert written["elecprice/provider"] == "ElecPriceTibber"
    assert written["feedintariff/provider"] == "FeedInTariffFixed"
    assert written["general/latitude"] == hass.config.latitude
    assert "optimization/horizon_hours" not in written


async def test_options_flow_needs_eos(
    hass: HomeAssistant, mock_eos: MockEos, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    mock_eos.get_config_value.side_effect = EosConnectionError("down")
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_add_pv_plane(
    hass: HomeAssistant, mock_eos: MockEos, empty_entry: MockConfigEntry
) -> None:
    empty_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(empty_entry.entry_id)
    await hass.async_block_till_done()

    result = await _start_subentry(hass, empty_entry, "pv_plane")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_inverter"

    result = await _start_subentry(hass, empty_entry, "inverter")
    await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "PV", "nominal_power_w": 6000}
    )
    await hass.async_block_till_done()
    result = await _start_subentry(hass, empty_entry, "pv_plane")
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "South", "inverter": "pv", "peak_power_kwp": 7.9, "tilt": 35, "azimuth": 180},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    written = {
        c.args[0]: c.args[1]
        for c in mock_eos.set_config_value.call_args_list
        if isinstance(c.args[0], str)
    }
    assert written["pvforecast/planes"] == [
        {
            "name": "South",
            "peakpower": 7.9,
            "surface_tilt": 35,
            "surface_azimuth": 180,
            "inverter_paco": 6000,
        }
    ]
    assert written["pvforecast/akkudoktor/backend"] == "local"
    assert written["pvforecast/akkudoktor/calibration_enabled"] is False
    assert written["pvforecast/provider"] == "PVForecastAkkudoktor"


def _suggested_url(result: Any) -> str:
    for key in result["data_schema"].schema:
        if key == CONF_URL:
            return cast(Any, key).description["suggested_value"]
    raise AssertionError("no URL field")


@pytest.mark.parametrize(
    ("apps", "answers", "expected"),
    [
        ([("a0d7b954_eos", AddonState.STARTED)], True, "http://a0d7b954-eos:8503"),
        ([("local_eos-lb", AddonState.STARTED)], True, "http://local-eos-lb:8503"),
        ([("a0d7b954_eos", AddonState.STOPPED)], True, DEFAULT_URL),
        ([("a0d7b954_eos", AddonState.STARTED)], False, DEFAULT_URL),
        ([("core_mosquitto", AddonState.STARTED)], True, DEFAULT_URL),
    ],
)
async def test_user_flow_suggests_the_eos_app(
    hass: HomeAssistant,
    mock_eos: MockEos,
    apps: list[tuple[str, AddonState]],
    answers: bool,
    expected: str,
) -> None:
    supervisor = MagicMock()
    supervisor.addons.list = AsyncMock(
        return_value=[MagicMock(slug=slug, state=state) for slug, state in apps]
    )
    if not answers:
        mock_eos.check_version.side_effect = EosConnectionError("refused")
    with (
        patch("custom_components.ha_eos.flows.discovery.is_hassio", return_value=True),
        patch("homeassistant.components.hassio.get_supervisor_client", return_value=supervisor),
    ):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert _suggested_url(result) == expected


async def test_user_flow_without_supervisor_suggests_localhost(
    hass: HomeAssistant, mock_eos: MockEos
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert _suggested_url(result) == DEFAULT_URL
