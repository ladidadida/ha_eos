"""Config flow for the Akkudoktor EOS integration."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import probatio
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from eos_client import (
    MIN_EOS_VERSION,
    EosClient,
    EosConnectionError,
    EosError,
    EosUnsupportedVersionError,
)

from .const import DEFAULT_URL, DOMAIN, LOGGER

SCHEMA = probatio.Schema(
    {probatio.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL))}
)


def normalize_url(url: str) -> str:
    return url.strip().rstrip("/")


class EosConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = normalize_url(user_input[CONF_URL])
            self._async_abort_entries_match({CONF_URL: url})
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                errors[CONF_URL] = "invalid_url"
            else:
                client = EosClient(async_get_clientsession(self.hass), url)
                try:
                    await client.check_version()
                except EosUnsupportedVersionError:
                    errors["base"] = "unsupported_version"
                except EosConnectionError:
                    errors["base"] = "cannot_connect"
                except EosError:
                    errors["base"] = "invalid_response"
                except Exception:
                    LOGGER.exception("Unexpected error while connecting to EOS")
                    errors["base"] = "unknown"
                else:
                    return self.async_create_entry(
                        title=f"EOS ({parsed.hostname})", data={CONF_URL: url}
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                SCHEMA, user_input or {CONF_URL: DEFAULT_URL}
            ),
            errors=errors,
            description_placeholders={"min_version": str(MIN_EOS_VERSION)},
        )
