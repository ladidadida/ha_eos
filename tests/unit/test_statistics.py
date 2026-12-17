from __future__ import annotations

from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_eos.bridge.statistics import Counter
from custom_components.ha_eos.const import DOMAIN
from tests.common import GRID_IMPORT, NOW, MockEos

PRICE_2245 = 0.13636838446058736


def test_counter_closes_days() -> None:
    counter = Counter()
    counter.add(2, 0.30)
    counter.add(2, 0.20)
    assert counter.average_price_today == pytest.approx(0.25)
    assert counter.savings_today(0.30) == pytest.approx(0.20)
    assert counter.savings(0.30) == pytest.approx(0.20)
    counter.close_day(0.30)
    assert (counter.energy_kwh, counter.cost) == (0, 0)
    assert counter.total_cost == pytest.approx(1.0)
    assert counter.total_savings == pytest.approx(0.20)
    assert counter.average_price == pytest.approx(0.25)
    assert counter.savings(None) == pytest.approx(0.20)


async def test_grid_import_is_priced_and_saved_per_day(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(NOW)
    hass.states.async_set(GRID_IMPORT, "100", {ATTR_UNIT_OF_MEASUREMENT: "kWh"})
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)

    def value(key: str) -> float:
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{config_entry.entry_id}_{key}")
        assert entity_id
        state = hass.states.get(entity_id)
        assert state is not None
        return float(state.state)

    freezer.tick(timedelta(minutes=3))
    hass.states.async_set(GRID_IMPORT, "102000", {ATTR_UNIT_OF_MEASUREMENT: "Wh"})
    await hass.async_block_till_done()
    assert value("grid_cost") == pytest.approx(round(2 * PRICE_2245, 2))
    assert value("price_paid_today") == pytest.approx(round(PRICE_2245, 4))

    statistics = config_entry.runtime_data.statistics
    statistics.state.price_sum, statistics.state.price_hours = 0.20, 1.0
    statistics.state.day = "2026-12-11"
    await config_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert value("savings") == pytest.approx(round(2 * 0.20 - 2 * PRICE_2245, 2))
    assert value("grid_cost") == pytest.approx(round(2 * PRICE_2245, 2))
    assert statistics.state.counters["grid"].energy_kwh == 0


async def test_statistics_survive_a_restart(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(NOW)
    hass.states.async_set(GRID_IMPORT, "100", {ATTR_UNIT_OF_MEASUREMENT: "kWh"})
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set(GRID_IMPORT, "101", {ATTR_UNIT_OF_MEASUREMENT: "kWh"})
    await hass.async_block_till_done()

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    grid = config_entry.runtime_data.statistics.state.counters["grid"]
    assert grid.energy_kwh == pytest.approx(1)
