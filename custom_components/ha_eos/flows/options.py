"""Options of the integration: runs, meters, tariff and providers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_URL, PERCENTAGE
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from eos_client import EosClient, EosError

from ..const import (
    BIDDING_ZONES,
    CONF_BIDDING_ZONE,
    CONF_EXPORT_LIMIT_W,
    CONF_FEED_IN_CT_KWH,
    CONF_FEES_CT_KWH,
    CONF_GRID_EXPORT_ENTITY,
    CONF_GRID_IMPORT_ENTITY,
    CONF_HORIZON_HOURS,
    CONF_IMPORT_LIMIT_W,
    CONF_INTERVAL_SEC,
    CONF_LOAD_ENTITY,
    CONF_PRICE_CT_KWH,
    CONF_PRICE_FORECAST,
    CONF_PV_API_KEY,
    CONF_PV_SITE_ID,
    CONF_RUN_INTERVAL_MIN,
    CONF_TARIFF,
    CONF_TIBBER_TOKEN,
    CONF_USE_HA_LOCATION,
    CONF_VAT_PERCENT,
    CONF_YEAR_ENERGY_KWH,
    DEFAULT_BIDDING_ZONE,
    DEFAULT_RUN_INTERVAL_MIN,
    PROVIDER_SECTIONS,
    provider_option,
)
from ..domain.eos_config import PV_KEY_SETTINGS
from ..domain.site import PriceForecast, Tariff
from .fields import cents_per_kwh, sensor_of, watts

OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_IMPORT_LIMIT_W): watts(),
        probatio.Optional(CONF_EXPORT_LIMIT_W): watts(),
        probatio.Optional(CONF_GRID_IMPORT_ENTITY): sensor_of(SensorDeviceClass.ENERGY),
        probatio.Optional(CONF_GRID_EXPORT_ENTITY): sensor_of(SensorDeviceClass.ENERGY),
        probatio.Optional(CONF_LOAD_ENTITY): sensor_of(SensorDeviceClass.ENERGY),
        probatio.Required(CONF_RUN_INTERVAL_MIN, default=DEFAULT_RUN_INTERVAL_MIN): NumberSelector(
            NumberSelectorConfig(min=1, max=60, step=1, unit_of_measurement="min")
        ),
    }
)


class EosOptionsFlow(OptionsFlow):
    """Grid connection, site meters and run interval, then EOS settings."""

    def __init__(self) -> None:
        self._options: dict[str, Any] = {}
        self._providers: dict[str, list[str]] = {}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._options = user_input
            return await self.async_step_eos()
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )

    async def async_step_eos(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_pv_key(user_input)
            if not errors:
                self._options = {**self._options, **user_input}
                return await self.async_step_tariff()
        if not self._providers:
            client = EosClient(async_get_clientsession(self.hass), self.config_entry.data[CONF_URL])
            try:
                for section in PROVIDER_SECTIONS:
                    providers = await client.get_config_value([section, "providers"])
                    self._providers[section] = [str(p) for p in providers or []]
            except EosError:
                return self.async_abort(reason="cannot_connect")
        schema: dict[Any, Any] = {
            probatio.Optional(CONF_HORIZON_HOURS): NumberSelector(
                NumberSelectorConfig(min=1, max=168, step=1, unit_of_measurement="h")
            ),
            probatio.Optional(CONF_INTERVAL_SEC): SelectSelector(
                SelectSelectorConfig(
                    options=["900", "3600"],
                    translation_key=CONF_INTERVAL_SEC,
                    mode=SelectSelectorMode.LIST,
                )
            ),
            probatio.Required(CONF_USE_HA_LOCATION, default=True): BooleanSelector(),
        }
        for section, providers in self._providers.items():
            schema[probatio.Optional(provider_option(section))] = SelectSelector(
                SelectSelectorConfig(options=providers, mode=SelectSelectorMode.DROPDOWN)
            )
        schema[probatio.Optional(CONF_PV_API_KEY)] = TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
        schema[probatio.Optional(CONF_PV_SITE_ID)] = TextSelector()
        return self.async_show_form(
            step_id="eos",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(schema), user_input or self.config_entry.options
            ),
            errors=errors,
        )

    async def async_step_tariff(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_tariff(user_input)
            if not errors:
                return self.async_create_entry(data={**self._options, **user_input})
        return self.async_show_form(
            step_id="tariff",
            data_schema=self.add_suggested_values_to_schema(
                TARIFF_SCHEMA, user_input or self.config_entry.options
            ),
            errors=errors,
        )


def validate_pv_key(user_input: Mapping[str, Any]) -> dict[str, str]:
    if not user_input.get(CONF_PV_API_KEY):
        return {}
    provider = user_input.get(provider_option("pvforecast"))
    if provider not in PV_KEY_SETTINGS:
        return {CONF_PV_API_KEY: "key_not_supported"}
    if PV_KEY_SETTINGS[provider][1] and not user_input.get(CONF_PV_SITE_ID):
        return {CONF_PV_SITE_ID: "site_id_required"}
    return {}


TARIFF_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_TARIFF, default=Tariff.EOS.value): SelectSelector(
            SelectSelectorConfig(
                options=[t.value for t in Tariff],
                translation_key=CONF_TARIFF,
                mode=SelectSelectorMode.LIST,
            )
        ),
        probatio.Optional(CONF_PRICE_CT_KWH): cents_per_kwh(),
        probatio.Optional(CONF_FEES_CT_KWH): cents_per_kwh(),
        probatio.Optional(CONF_VAT_PERCENT): NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=100,
                step=0.1,
                unit_of_measurement=PERCENTAGE,
                mode=NumberSelectorMode.BOX,
            )
        ),
        probatio.Optional(CONF_BIDDING_ZONE, default=DEFAULT_BIDDING_ZONE): SelectSelector(
            SelectSelectorConfig(options=list(BIDDING_ZONES), mode=SelectSelectorMode.DROPDOWN)
        ),
        probatio.Optional(
            CONF_PRICE_FORECAST, default=PriceForecast.SEASONAL.value
        ): SelectSelector(
            SelectSelectorConfig(
                options=[f.value for f in PriceForecast],
                translation_key=CONF_PRICE_FORECAST,
                mode=SelectSelectorMode.LIST,
            )
        ),
        probatio.Optional(CONF_TIBBER_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
        probatio.Optional(CONF_FEED_IN_CT_KWH): cents_per_kwh(),
        probatio.Optional(CONF_YEAR_ENERGY_KWH): NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=1_000_000,
                step=1,
                unit_of_measurement="kWh",
                mode=NumberSelectorMode.BOX,
            )
        ),
    }
)


def validate_tariff(user_input: dict[str, Any]) -> dict[str, str]:
    tariff = Tariff(user_input[CONF_TARIFF])
    if tariff is Tariff.FIXED and user_input.get(CONF_PRICE_CT_KWH) is None:
        return {CONF_PRICE_CT_KWH: "price_required"}
    if (
        tariff is Tariff.DYNAMIC
        and user_input.get(CONF_PRICE_FORECAST) == PriceForecast.WEATHER
        and user_input.get(CONF_BIDDING_ZONE, DEFAULT_BIDDING_ZONE) != DEFAULT_BIDDING_ZONE
    ):
        return {CONF_PRICE_FORECAST: "weather_needs_de_lu"}
    if tariff is Tariff.TIBBER and not user_input.get(CONF_TIBBER_TOKEN):
        return {CONF_TIBBER_TOKEN: "token_required"}
    return {}
