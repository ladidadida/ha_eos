"""Config, options and subentry flows for the Akkudoktor EOS integration."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import probatio
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME, CONF_URL, PERCENTAGE, UnitOfPower
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import slugify

from eos_client import (
    MIN_EOS_VERSION,
    EosClient,
    EosConnectionError,
    EosError,
    EosUnsupportedVersionError,
)

from .const import (
    CONF_CAPACITY_WH,
    CONF_DEVICE_ID,
    CONF_EXPORT_LIMIT_W,
    CONF_GRID_EXPORT_ENTITY,
    CONF_GRID_IMPORT_ENTITY,
    CONF_IMPORT_LIMIT_W,
    CONF_INVERTER,
    CONF_LOAD_ENTITY,
    CONF_MAX_AC_CHARGE_POWER_W,
    CONF_MAX_CHARGE_POWER_W,
    CONF_MAX_DISCHARGE_POWER_W,
    CONF_MAX_SOC,
    CONF_MIN_SOC,
    CONF_NOMINAL_POWER_W,
    CONF_PLUGGED_ENTITY,
    CONF_PV_ENERGY_ENTITY,
    CONF_RUN_INTERVAL_MIN,
    CONF_SOC_ENTITY,
    DEFAULT_RUN_INTERVAL_MIN,
    DEFAULT_URL,
    DOMAIN,
    LOGGER,
    SUBENTRY_BATTERY,
    SUBENTRY_INVERTER,
    SUBENTRY_VEHICLE,
)

URL_SCHEMA = probatio.Schema(
    {probatio.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL))}
)


def normalize_url(url: str) -> str:
    return url.strip().rstrip("/")


def _watts() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=0,
            max=100_000,
            step=1,
            unit_of_measurement=UnitOfPower.WATT,
            mode=NumberSelectorMode.BOX,
        )
    )


def _watt_hours() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=100, max=1_000_000, step=1, unit_of_measurement="Wh", mode=NumberSelectorMode.BOX
        )
    )


def _percent() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(min=0, max=100, step=1, unit_of_measurement=PERCENTAGE)
    )


def _sensor(device_class: SensorDeviceClass) -> EntitySelector:
    return EntitySelector(EntitySelectorConfig(domain="sensor", device_class=device_class))


PLUG_SELECTOR = EntitySelector(
    EntitySelectorConfig(domain=["binary_sensor", "input_boolean", "switch"])
)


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
        }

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
                URL_SCHEMA, user_input or {CONF_URL: DEFAULT_URL}
            ),
            errors=errors,
            description_placeholders={"min_version": str(MIN_EOS_VERSION)},
        )


OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_IMPORT_LIMIT_W): _watts(),
        probatio.Optional(CONF_EXPORT_LIMIT_W): _watts(),
        probatio.Optional(CONF_GRID_IMPORT_ENTITY): _sensor(SensorDeviceClass.ENERGY),
        probatio.Optional(CONF_GRID_EXPORT_ENTITY): _sensor(SensorDeviceClass.ENERGY),
        probatio.Optional(CONF_LOAD_ENTITY): _sensor(SensorDeviceClass.ENERGY),
        probatio.Required(CONF_RUN_INTERVAL_MIN, default=DEFAULT_RUN_INTERVAL_MIN): NumberSelector(
            NumberSelectorConfig(min=1, max=60, step=1, unit_of_measurement="min")
        ),
    }
)


class EosOptionsFlow(OptionsFlow):
    """Grid connection, site meters and run interval."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )


class _DeviceSubentryFlow(ConfigSubentryFlow):
    """Common add/reconfigure handling. The device ID is derived from the name once."""

    def _schema(self, device_id: str | None) -> dict[Any, Any]:
        raise NotImplementedError

    def _validate(self, user_input: dict[str, Any]) -> dict[str, str]:
        return {}

    def _used_device_ids(self) -> set[str]:
        return {
            subentry.data[CONF_DEVICE_ID]
            for subentry in self._get_entry().subentries.values()
            if CONF_DEVICE_ID in subentry.data
        }

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = dict(user_input)
            name = data.pop(CONF_NAME).strip()
            device_id = slugify(name)
            if not device_id:
                errors[CONF_NAME] = "invalid_name"
            elif device_id in self._used_device_ids():
                errors[CONF_NAME] = "name_in_use"
            else:
                errors = self._validate(data)
            if not errors:
                return self.async_create_entry(
                    title=name, data={**data, CONF_DEVICE_ID: device_id}, unique_id=device_id
                )
        schema = probatio.Schema({probatio.Required(CONF_NAME): str, **self._schema(None)})
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        device_id = subentry.data[CONF_DEVICE_ID]
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate(user_input)
            if not errors:
                return self.async_update_and_abort(
                    self._get_entry(), subentry, data={**user_input, CONF_DEVICE_ID: device_id}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(self._schema(device_id)), user_input or dict(subentry.data)
            ),
            errors=errors,
            description_placeholders={"device_id": device_id},
        )


class InverterSubentryFlow(_DeviceSubentryFlow):
    def _schema(self, device_id: str | None) -> dict[Any, Any]:
        return {
            probatio.Required(CONF_NOMINAL_POWER_W): _watts(),
            probatio.Optional(CONF_MAX_AC_CHARGE_POWER_W): _watts(),
            probatio.Optional(CONF_PV_ENERGY_ENTITY): _sensor(SensorDeviceClass.ENERGY),
        }


class BatterySubentryFlow(_DeviceSubentryFlow):
    def _free_inverters(self, device_id: str | None) -> list[SelectOptionDict]:
        entry = self._get_entry()
        taken = {
            s.data[CONF_INVERTER]
            for s in entry.subentries.values()
            if s.subentry_type == SUBENTRY_BATTERY and s.data.get(CONF_DEVICE_ID) != device_id
        }
        return [
            SelectOptionDict(value=s.data[CONF_DEVICE_ID], label=s.title)
            for s in entry.subentries.values()
            if s.subentry_type == SUBENTRY_INVERTER and s.data[CONF_DEVICE_ID] not in taken
        ]

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if not self._free_inverters(None):
            return self.async_abort(reason="no_free_inverter")
        return await super().async_step_user(user_input)

    def _validate(self, user_input: dict[str, Any]) -> dict[str, str]:
        if user_input[CONF_MIN_SOC] >= user_input[CONF_MAX_SOC]:
            return {CONF_MIN_SOC: "min_above_max"}
        return {}

    def _schema(self, device_id: str | None) -> dict[Any, Any]:
        return {
            probatio.Required(CONF_INVERTER): SelectSelector(
                SelectSelectorConfig(
                    options=self._free_inverters(device_id), mode=SelectSelectorMode.DROPDOWN
                )
            ),
            probatio.Required(CONF_CAPACITY_WH): _watt_hours(),
            probatio.Required(CONF_MAX_CHARGE_POWER_W): _watts(),
            probatio.Required(CONF_MAX_DISCHARGE_POWER_W): _watts(),
            probatio.Required(CONF_MIN_SOC, default=0): _percent(),
            probatio.Required(CONF_MAX_SOC, default=100): _percent(),
            probatio.Required(CONF_SOC_ENTITY): _sensor(SensorDeviceClass.BATTERY),
        }


class VehicleSubentryFlow(_DeviceSubentryFlow):
    def _schema(self, device_id: str | None) -> dict[Any, Any]:
        return {
            probatio.Required(CONF_CAPACITY_WH): _watt_hours(),
            probatio.Required(CONF_MAX_CHARGE_POWER_W): _watts(),
            probatio.Optional(CONF_SOC_ENTITY): _sensor(SensorDeviceClass.BATTERY),
            probatio.Optional(CONF_PLUGGED_ENTITY): PLUG_SELECTOR,
        }
