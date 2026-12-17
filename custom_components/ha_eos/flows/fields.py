"""Selectors shared by the forms."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import PERCENTAGE, UnitOfElectricCurrent, UnitOfPower
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)


def watts() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=0,
            max=100_000,
            step=1,
            unit_of_measurement=UnitOfPower.WATT,
            mode=NumberSelectorMode.BOX,
        )
    )


def watt_hours() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=100, max=1_000_000, step=1, unit_of_measurement="Wh", mode=NumberSelectorMode.BOX
        )
    )


def percent() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(min=0, max=100, step=1, unit_of_measurement=PERCENTAGE)
    )


def sensor_of(device_class: SensorDeviceClass) -> EntitySelector:
    return EntitySelector(EntitySelectorConfig(domain="sensor", device_class=device_class))


PLUG_SELECTOR = EntitySelector(
    EntitySelectorConfig(domain=["binary_sensor", "input_boolean", "switch"])
)


SOC_SELECTOR = EntitySelector(EntitySelectorConfig(domain=["sensor", "input_number"]))


SETPOINT_SELECTOR = EntitySelector(EntitySelectorConfig(domain=["number", "input_number"]))


SWITCH_SELECTOR = EntitySelector(EntitySelectorConfig(domain=["switch", "input_boolean"]))


def amperes() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=1,
            max=80,
            step=1,
            unit_of_measurement=UnitOfElectricCurrent.AMPERE,
            mode=NumberSelectorMode.BOX,
        )
    )


def cents_per_kwh() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=0, max=500, step=0.01, unit_of_measurement="ct/kWh", mode=NumberSelectorMode.BOX
        )
    )
