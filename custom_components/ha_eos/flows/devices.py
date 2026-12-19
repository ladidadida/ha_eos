"""Subentry flows adding and changing devices."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigSubentryFlow, SubentryFlowResult
from homeassistant.const import CONF_NAME, CONF_URL
from homeassistant.data_entry_flow import section as form_section
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TimeSelector,
)
from homeassistant.util import slugify

from eos_client import EosClient, EosError

from ..const import (
    CONF_AZIMUTH,
    CONF_BATTERY_PROFILE,
    CONF_CAPACITY_WH,
    CONF_CHEAP_PRICE_CT_KWH,
    CONF_CONNECTED_ENTITY,
    CONF_CURRENT_SETPOINT_ENTITY,
    CONF_DEVICE_ID,
    CONF_DISCHARGE_ENABLE_ENTITY,
    CONF_DISCHARGE_LIMIT_ENTITY,
    CONF_ENABLE_ENTITY,
    CONF_ENERGY_ENTITY,
    CONF_EXPORT_POWER_ENTITY,
    CONF_FALLBACK,
    CONF_GRID_CHARGE_POWER_ENTITY,
    CONF_INVERTER,
    CONF_MAX_AC_CHARGE_POWER_W,
    CONF_MAX_CHARGE_POWER_W,
    CONF_MAX_CURRENT_A,
    CONF_MAX_DISCHARGE_POWER_W,
    CONF_MAX_SOC,
    CONF_MIN_CURRENT_A,
    CONF_MIN_SOC,
    CONF_NOMINAL_POWER_W,
    CONF_PEAK_POWER_KWP,
    CONF_PHASES,
    CONF_PLUGGED_ENTITY,
    CONF_POWER_SETPOINT_ENTITY,
    CONF_PV_CHARGE_ENABLE_ENTITY,
    CONF_PV_ENERGY_ENTITY,
    CONF_SOC_ENTITY,
    CONF_STORAGE_COST_CT_KWH,
    CONF_TILT,
    CONF_VEHICLE,
    CONF_WEEKLY_PLAN,
    DEFAULT_MAX_CURRENT_A,
    DEFAULT_MIN_CURRENT_A,
    SUBENTRY_BATTERY,
    SUBENTRY_INVERTER,
    SUBENTRY_VEHICLE,
    SUBENTRY_WALLBOX,
    WEEKDAYS,
)
from ..domain.site import Fallback, Phases
from .fields import (
    PLUG_SELECTOR,
    SETPOINT_SELECTOR,
    SOC_SELECTOR,
    SWITCH_SELECTOR,
    amperes,
    percent,
    sensor_of,
    watt_hours,
    watts,
)


class DeviceSubentryFlow(ConfigSubentryFlow):
    """Common add/reconfigure handling. The device ID is derived from the name once."""

    preferred_profiles: tuple[str, ...] = ()
    _profiles: list[str] | None = None

    async def _async_load_profiles(self) -> None:
        if not self.preferred_profiles or self._profiles is not None:
            return
        client = EosClient(async_get_clientsession(self.hass), self._get_entry().data[CONF_URL])
        try:
            self._profiles = await client.get_profile_names("battery")
        except EosError:
            self._profiles = []

    def _profile_field(self) -> dict[Any, Any]:
        names = self._profiles or []
        default = next((p for p in self.preferred_profiles if p in names), None)
        default = default or (names[0] if names else self.preferred_profiles[0])
        return {
            probatio.Required(CONF_BATTERY_PROFILE, default=default): SelectSelector(
                SelectSelectorConfig(
                    options=names, custom_value=True, mode=SelectSelectorMode.DROPDOWN
                )
            )
        }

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
        await self._async_load_profiles()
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
        await self._async_load_profiles()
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


class InverterSubentryFlow(DeviceSubentryFlow):
    def _schema(self, device_id: str | None) -> dict[Any, Any]:
        return {
            probatio.Required(CONF_NOMINAL_POWER_W): watts(),
            probatio.Optional(CONF_MAX_AC_CHARGE_POWER_W): watts(),
            probatio.Optional(CONF_PV_ENERGY_ENTITY): sensor_of(SensorDeviceClass.ENERGY),
        }


class BatterySubentryFlow(DeviceSubentryFlow):
    preferred_profiles = ("generic-lfp",)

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
            **self._profile_field(),
            probatio.Required(CONF_CAPACITY_WH): watt_hours(),
            probatio.Required(CONF_MAX_CHARGE_POWER_W): watts(),
            probatio.Required(CONF_MAX_DISCHARGE_POWER_W): watts(),
            probatio.Required(CONF_MIN_SOC, default=0): percent(),
            probatio.Required(CONF_MAX_SOC, default=100): percent(),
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
        }


class VehicleSubentryFlow(DeviceSubentryFlow):
    preferred_profiles = ("generic-ev", "generic-lfp")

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
            plan[probatio.Optional(f"{day}_soc")] = percent()
        return {
            **self._profile_field(),
            probatio.Required(CONF_CAPACITY_WH): watt_hours(),
            probatio.Required(CONF_MAX_CHARGE_POWER_W): watts(),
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


class PvPlaneSubentryFlow(DeviceSubentryFlow):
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


class WallboxSubentryFlow(DeviceSubentryFlow):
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
            probatio.Optional(CONF_ENERGY_ENTITY): sensor_of(SensorDeviceClass.ENERGY),
            probatio.Optional(CONF_ENABLE_ENTITY): SWITCH_SELECTOR,
            probatio.Required(CONF_PHASES, default=Phases.THREE.value): SelectSelector(
                SelectSelectorConfig(
                    options=[p.value for p in Phases],
                    translation_key=CONF_PHASES,
                    mode=SelectSelectorMode.LIST,
                )
            ),
            probatio.Required(CONF_MIN_CURRENT_A, default=DEFAULT_MIN_CURRENT_A): amperes(),
            probatio.Required(CONF_MAX_CURRENT_A, default=DEFAULT_MAX_CURRENT_A): amperes(),
            probatio.Required(CONF_FALLBACK): SelectSelector(
                SelectSelectorConfig(
                    options=[f.value for f in Fallback],
                    translation_key=CONF_FALLBACK,
                    mode=SelectSelectorMode.LIST,
                )
            ),
        }
