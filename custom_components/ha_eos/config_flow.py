"""Config, options and subentry flows for the EOS Bridge integration."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
)
from homeassistant.const import CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from eos_client import (
    MIN_EOS_VERSION,
    EosClient,
    EosConnectionError,
    EosError,
    EosUnsupportedVersionError,
)

from .const import (
    DEFAULT_URL,
    DOMAIN,
    LOGGER,
    SUBENTRY_BATTERY,
    SUBENTRY_INVERTER,
    SUBENTRY_PV_PLANE,
    SUBENTRY_VEHICLE,
    SUBENTRY_WALLBOX,
)
from .flows.devices import (
    BatterySubentryFlow,
    InverterSubentryFlow,
    PvPlaneSubentryFlow,
    VehicleSubentryFlow,
    WallboxSubentryFlow,
)
from .flows.discovery import async_find_eos_app
from .flows.options import EosOptionsFlow

URL_SCHEMA = probatio.Schema(
    {probatio.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL))}
)


def normalize_url(url: str) -> str:
    return url.strip().rstrip("/")


class EosConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return EosOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {
            SUBENTRY_INVERTER: InverterSubentryFlow,
            SUBENTRY_BATTERY: BatterySubentryFlow,
            SUBENTRY_VEHICLE: VehicleSubentryFlow,
            SUBENTRY_WALLBOX: WallboxSubentryFlow,
            SUBENTRY_PV_PLANE: PvPlaneSubentryFlow,
        }

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = normalize_url(user_input[CONF_URL])
            self._async_abort_entries_match({CONF_URL: url})
            if not (errors := await self._async_validate(url)):
                return self.async_create_entry(title=_title(url), data={CONF_URL: url})

        if user_input is None:
            user_input = {CONF_URL: await self._async_default_url()}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(URL_SCHEMA, user_input),
            errors=errors,
            description_placeholders={"min_version": str(MIN_EOS_VERSION)},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            url = normalize_url(user_input[CONF_URL])
            self._async_abort_entries_match({CONF_URL: url})
            if not (errors := await self._async_validate(url)):
                return self.async_update_reload_and_abort(
                    entry, title=_title(url), data_updates={CONF_URL: url}
                )
        else:
            user_input = {CONF_URL: entry.data[CONF_URL]}
        app_url = await self._async_app_url()
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(URL_SCHEMA, user_input),
            errors=errors,
            description_placeholders={
                "min_version": str(MIN_EOS_VERSION),
                "app_url": app_url or "–",
            },
        )

    async def _async_validate(self, url: str) -> dict[str, str]:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return {CONF_URL: "invalid_url"}
        client = EosClient(async_get_clientsession(self.hass), url)
        try:
            await client.check_version()
        except EosUnsupportedVersionError:
            return {"base": "unsupported_version"}
        except EosConnectionError:
            return {"base": "cannot_connect"}
        except EosError:
            return {"base": "invalid_response"}
        except Exception:
            LOGGER.exception("Unexpected error while connecting to EOS")
            return {"base": "unknown"}
        return {}

    async def _async_app_url(self) -> str | None:
        """The address of an installed EOS app if it answers like EOS."""
        if (url := await async_find_eos_app(self.hass)) is None:
            return None
        try:
            await EosClient(async_get_clientsession(self.hass), url).check_version()
        except EosError:
            LOGGER.debug("EOS app found at %s, but it does not answer", url)
            return None
        return url

    async def _async_default_url(self) -> str:
        return await self._async_app_url() or DEFAULT_URL


def _title(url: str) -> str:
    return f"EOS ({urlparse(url).hostname})"
