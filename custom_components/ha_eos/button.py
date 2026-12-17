"""Button to start an optimization run."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .bridge.runtime import EosConfigEntry
from .entities.base import EosEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EosConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([OptimizeButton(entry)])


class OptimizeButton(EosEntity, ButtonEntity):
    _attr_translation_key = "optimize"

    def __init__(self, entry: EosConfigEntry) -> None:
        super().__init__(entry.runtime_data.coordinator, "optimize")
        self._runner = entry.runtime_data.runner

    async def async_press(self) -> None:
        await self._runner.async_run("button")
