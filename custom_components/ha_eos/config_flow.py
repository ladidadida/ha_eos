"""Config, options and subentry flows for the EOS Bridge integration."""

from __future__ import annotations

from collections.abc import Mapping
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
from homeassistant.const import (
    CONF_NAME,
    CONF_URL,
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfPower,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section as form_section
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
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
    TimeSelector,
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
    BIDDING_ZONES,
    CONF_AZIMUTH,
    CONF_BIDDING_ZONE,
    CONF_CAPACITY_WH,
    CONF_CHEAP_PRICE_CT_KWH,
    CONF_CONNECTED_ENTITY,
    CONF_CURRENT_SETPOINT_ENTITY,
    CONF_DEVICE_ID,
    CONF_DISCHARGE_ENABLE_ENTITY,
    CONF_DISCHARGE_LIMIT_ENTITY,
    CONF_ENABLE_ENTITY,
    CONF_ENERGY_ENTITY,
    CONF_EXPORT_LIMIT_W,
    CONF_EXPORT_POWER_ENTITY,
    CONF_FALLBACK,
    CONF_FEED_IN_CT_KWH,
    CONF_FEES_CT_KWH,
    CONF_GRID_CHARGE_POWER_ENTITY,
    CONF_GRID_EXPORT_ENTITY,
    CONF_GRID_IMPORT_ENTITY,
    CONF_HORIZON_HOURS,
    CONF_IMPORT_LIMIT_W,
    CONF_INTERVAL_SEC,
    CONF_INVERTER,
    CONF_LOAD_ENTITY,
    CONF_MAX_AC_CHARGE_POWER_W,
    CONF_MAX_CHARGE_POWER_W,
    CONF_MAX_CURRENT_A,
    CONF_MAX_DISCHARGE_POWER_W,
    CONF_MAX_SOC,
    CONF_MIN_CURRENT_A,
    CONF_MIN_MODE_MINUTES,
    CONF_MIN_SOC,
    CONF_NOMINAL_POWER_W,
    CONF_PEAK_POWER_KWP,
    CONF_PHASES,
    CONF_PLUGGED_ENTITY,
    CONF_POWER_SETPOINT_ENTITY,
    CONF_PRICE_CT_KWH,
    CONF_PV_API_KEY,
    CONF_PV_CHARGE_ENABLE_ENTITY,
    CONF_PV_ENERGY_ENTITY,
    CONF_PV_SITE_ID,
    CONF_RUN_INTERVAL_MIN,
    CONF_SOC_ENTITY,
    CONF_STORAGE_COST_CT_KWH,
    CONF_TARIFF,
    CONF_TIBBER_TOKEN,
    CONF_TILT,
    CONF_USE_HA_LOCATION,
    CONF_VAT_PERCENT,
    CONF_VEHICLE,
    CONF_WEEKLY_PLAN,
    CONF_YEAR_ENERGY_KWH,
    DEFAULT_BIDDING_ZONE,
    DEFAULT_MAX_CURRENT_A,
    DEFAULT_MIN_CURRENT_A,
    DEFAULT_RUN_INTERVAL_MIN,
    DEFAULT_URL,
    DOMAIN,
    LOGGER,
    PROVIDER_SECTIONS,
    SUBENTRY_BATTERY,
    SUBENTRY_INVERTER,
    SUBENTRY_PV_PLANE,
    SUBENTRY_VEHICLE,
    SUBENTRY_WALLBOX,
    WEEKDAYS,
    provider_option,
)
from .domain.eos_config import PV_KEY_SETTINGS
from .domain.site import Fallback, Phases, Tariff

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
SOC_SELECTOR = EntitySelector(EntitySelectorConfig(domain=["sensor", "input_number"]))
SETPOINT_SELECTOR = EntitySelector(EntitySelectorConfig(domain=["number", "input_number"]))
SWITCH_SELECTOR = EntitySelector(EntitySelectorConfig(domain=["switch", "input_boolean"]))


def _amperes() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=1,
            max=80,
            step=1,
            unit_of_measurement=UnitOfElectricCurrent.AMPERE,
            mode=NumberSelectorMode.BOX,
        )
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
            SUBENTRY_WALLBOX: WallboxSubentryFlow,
            SUBENTRY_PV_PLANE: PvPlaneSubentryFlow,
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
            errors = _validate_pv_key(user_input)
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
            errors = _validate_tariff(user_input)
            if not errors:
                return self.async_create_entry(data={**self._options, **user_input})
        return self.async_show_form(
            step_id="tariff",
            data_schema=self.add_suggested_values_to_schema(
                TARIFF_SCHEMA, user_input or self.config_entry.options
            ),
            errors=errors,
        )


def _validate_pv_key(user_input: Mapping[str, Any]) -> dict[str, str]:
    if not user_input.get(CONF_PV_API_KEY):
        return {}
    provider = user_input.get(provider_option("pvforecast"))
    if provider not in PV_KEY_SETTINGS:
        return {CONF_PV_API_KEY: "key_not_supported"}
    if PV_KEY_SETTINGS[provider][1] and not user_input.get(CONF_PV_SITE_ID):
        return {CONF_PV_SITE_ID: "site_id_required"}
    return {}


def _cents_per_kwh() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=0, max=500, step=0.01, unit_of_measurement="ct/kWh", mode=NumberSelectorMode.BOX
        )
    )


TARIFF_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_TARIFF, default=Tariff.EOS.value): SelectSelector(
            SelectSelectorConfig(
                options=[t.value for t in Tariff],
                translation_key=CONF_TARIFF,
                mode=SelectSelectorMode.LIST,
            )
        ),
        probatio.Optional(CONF_PRICE_CT_KWH): _cents_per_kwh(),
        probatio.Optional(CONF_FEES_CT_KWH): _cents_per_kwh(),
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
        probatio.Optional(CONF_TIBBER_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
        probatio.Optional(CONF_FEED_IN_CT_KWH): _cents_per_kwh(),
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


def _validate_tariff(user_input: dict[str, Any]) -> dict[str, str]:
    tariff = Tariff(user_input[CONF_TARIFF])
    if tariff is Tariff.FIXED and user_input.get(CONF_PRICE_CT_KWH) is None:
        return {CONF_PRICE_CT_KWH: "price_required"}
    if tariff is Tariff.TIBBER and not user_input.get(CONF_TIBBER_TOKEN):
        return {CONF_TIBBER_TOKEN: "token_required"}
    return {}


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
            probatio.Required(CONF_SOC_ENTITY): SOC_SELECTOR,
            probatio.Optional(CONF_GRID_CHARGE_POWER_ENTITY): SETPOINT_SELECTOR,
            probatio.Optional(CONF_DISCHARGE_LIMIT_ENTITY): SETPOINT_SELECTOR,
            probatio.Optional(CONF_DISCHARGE_ENABLE_ENTITY): SWITCH_SELECTOR,
            probatio.Optional(CONF_PV_CHARGE_ENABLE_ENTITY): SWITCH_SELECTOR,
            probatio.Optional(CONF_EXPORT_POWER_ENTITY): SETPOINT_SELECTOR,
            probatio.Required(CONF_STORAGE_COST_CT_KWH, default=0): NumberSelector(
                NumberSelectorConfig(
                    min=0,
                    max=100,
                    step=0.1,
                    unit_of_measurement="ct/kWh",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            probatio.Required(CONF_MIN_MODE_MINUTES, default=0): NumberSelector(
                NumberSelectorConfig(min=0, max=120, step=5, unit_of_measurement="min")
            ),
        }


class VehicleSubentryFlow(_DeviceSubentryFlow):
    def _validate(self, user_input: dict[str, Any]) -> dict[str, str]:
        plan = user_input.get(CONF_WEEKLY_PLAN) or {}
        for day in WEEKDAYS:
            if (plan.get(f"{day}_time") is None) != (plan.get(f"{day}_soc") is None):
                return {"base": "plan_incomplete"}
        return {}

    def _schema(self, device_id: str | None) -> dict[Any, Any]:
        plan: dict[Any, Any] = {}
        for day in WEEKDAYS:
            plan[probatio.Optional(f"{day}_time")] = TimeSelector()
            plan[probatio.Optional(f"{day}_soc")] = _percent()
        return {
            probatio.Required(CONF_CAPACITY_WH): _watt_hours(),
            probatio.Required(CONF_MAX_CHARGE_POWER_W): _watts(),
            probatio.Optional(CONF_SOC_ENTITY): SOC_SELECTOR,
            probatio.Optional(CONF_PLUGGED_ENTITY): PLUG_SELECTOR,
            probatio.Optional(CONF_CHEAP_PRICE_CT_KWH): NumberSelector(
                NumberSelectorConfig(
                    min=0,
                    max=200,
                    step=0.1,
                    unit_of_measurement="ct/kWh",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            probatio.Optional(CONF_WEEKLY_PLAN, default={}): form_section(
                probatio.Schema(plan), {"collapsed": False}
            ),
        }


class PvPlaneSubentryFlow(_DeviceSubentryFlow):
    """A PV module area with one orientation, fed into one inverter."""

    def _inverters(self) -> list[SelectOptionDict]:
        return [
            SelectOptionDict(value=s.data[CONF_DEVICE_ID], label=s.title)
            for s in self._get_entry().subentries.values()
            if s.subentry_type == SUBENTRY_INVERTER
        ]

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if not self._inverters():
            return self.async_abort(reason="no_inverter")
        return await super().async_step_user(user_input)

    def _schema(self, device_id: str | None) -> dict[Any, Any]:
        return {
            probatio.Required(CONF_INVERTER): SelectSelector(
                SelectSelectorConfig(options=self._inverters(), mode=SelectSelectorMode.DROPDOWN)
            ),
            probatio.Required(CONF_PEAK_POWER_KWP): NumberSelector(
                NumberSelectorConfig(
                    min=0.1,
                    max=1000,
                    step=0.01,
                    unit_of_measurement="kWp",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            probatio.Required(CONF_TILT, default=30): NumberSelector(
                NumberSelectorConfig(min=0, max=90, step=1, unit_of_measurement="°")
            ),
            probatio.Required(CONF_AZIMUTH, default=180): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=359, step=1, unit_of_measurement="°", mode=NumberSelectorMode.BOX
                )
            ),
        }


class WallboxSubentryFlow(_DeviceSubentryFlow):
    """A wallbox with a fixed vehicle; each vehicle has at most one wallbox."""

    def _free_vehicles(self, device_id: str | None) -> list[SelectOptionDict]:
        entry = self._get_entry()
        taken = {
            s.data[CONF_VEHICLE]
            for s in entry.subentries.values()
            if s.subentry_type == SUBENTRY_WALLBOX and s.data.get(CONF_DEVICE_ID) != device_id
        }
        return [
            SelectOptionDict(value=s.data[CONF_DEVICE_ID], label=s.title)
            for s in entry.subentries.values()
            if s.subentry_type == SUBENTRY_VEHICLE and s.data[CONF_DEVICE_ID] not in taken
        ]

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if not self._free_vehicles(None):
            return self.async_abort(reason="no_free_vehicle")
        return await super().async_step_user(user_input)

    def _validate(self, user_input: dict[str, Any]) -> dict[str, str]:
        if user_input[CONF_MIN_CURRENT_A] > user_input[CONF_MAX_CURRENT_A]:
            return {CONF_MIN_CURRENT_A: "min_above_max"}
        power = user_input.get(CONF_POWER_SETPOINT_ENTITY)
        if not power and not user_input.get(CONF_CURRENT_SETPOINT_ENTITY):
            return {"base": "no_setpoint"}
        if user_input[CONF_PHASES] == Phases.AUTO and not power:
            return {CONF_PHASES: "auto_phases_need_power"}
        return {}

    def _schema(self, device_id: str | None) -> dict[Any, Any]:
        return {
            probatio.Required(CONF_VEHICLE): SelectSelector(
                SelectSelectorConfig(
                    options=self._free_vehicles(device_id), mode=SelectSelectorMode.DROPDOWN
                )
            ),
            probatio.Optional(CONF_CONNECTED_ENTITY): PLUG_SELECTOR,
            probatio.Optional(CONF_CURRENT_SETPOINT_ENTITY): SETPOINT_SELECTOR,
            probatio.Optional(CONF_POWER_SETPOINT_ENTITY): SETPOINT_SELECTOR,
            probatio.Optional(CONF_ENERGY_ENTITY): _sensor(SensorDeviceClass.ENERGY),
            probatio.Optional(CONF_ENABLE_ENTITY): SWITCH_SELECTOR,
            probatio.Required(CONF_PHASES, default=Phases.THREE.value): SelectSelector(
                SelectSelectorConfig(
                    options=[p.value for p in Phases],
                    translation_key=CONF_PHASES,
                    mode=SelectSelectorMode.LIST,
                )
            ),
            probatio.Required(CONF_MIN_CURRENT_A, default=DEFAULT_MIN_CURRENT_A): _amperes(),
            probatio.Required(CONF_MAX_CURRENT_A, default=DEFAULT_MAX_CURRENT_A): _amperes(),
            probatio.Required(CONF_FALLBACK): SelectSelector(
                SelectSelectorConfig(
                    options=[f.value for f in Fallback],
                    translation_key=CONF_FALLBACK,
                    mode=SelectSelectorMode.LIST,
                )
            ),
        }
