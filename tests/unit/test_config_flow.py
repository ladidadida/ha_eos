# pyright: reportTypedDictNotRequiredAccess=false
from __future__ import annotations

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.const import DOMAIN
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
        (EosUnsupportedVersionError("0.3.0", "0.4.0rc4"), "unsupported_version"),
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
