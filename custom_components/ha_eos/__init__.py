"""The EOS Bridge integration."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from eos_client import EosClient, EosError, EosUnsupportedVersionError

from .bridge.config import build_site
from .bridge.coordinator import EosCoordinator
from .bridge.executor import ISSUE_FALLBACK, EosExecutor
from .bridge.runner import ISSUE_RUNS_FAILING, EosRunner
from .bridge.runtime import EosConfigEntry, EosRuntimeData
from .bridge.statistics import EosStatistics
from .const import CONF_RUN_INTERVAL_MIN, DEFAULT_RUN_INTERVAL_MIN, DOMAIN
from .domain.site import Site
from .frontend import async_setup_frontend

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DATETIME,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
]


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    await async_setup_frontend(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EosConfigEntry) -> bool:
    client = EosClient(async_get_clientsession(hass), entry.data[CONF_URL])
    try:
        await client.check_version()
    except EosUnsupportedVersionError as err:
        raise ConfigEntryError(str(err)) from err
    except EosError as err:
        raise ConfigEntryNotReady(str(err)) from err

    site = build_site(entry)
    coordinator = EosCoordinator(hass, entry, client)
    interval = timedelta(minutes=entry.options.get(CONF_RUN_INTERVAL_MIN, DEFAULT_RUN_INTERVAL_MIN))
    runner = EosRunner(hass, client, coordinator, site, interval)
    try:
        await runner.async_sync_config()
    except EosError as err:
        raise ConfigEntryNotReady(f"Writing the site to EOS failed: {err}") from err

    await coordinator.async_config_entry_first_refresh()
    hub = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="EOS",
        manufacturer="Akkudoktor-EOS",
        model="EOS",
        sw_version=coordinator.data.health.version,
        configuration_url=entry.data[CONF_URL],
    )
    coordinator.hub_device_id = hub.id
    _remove_retired_entities(hass, entry, site)
    executor = EosExecutor(
        hass,
        coordinator,
        site,
        interval,
        runner.targets,
        lambda vehicle_id: entry.async_create_background_task(
            hass, runner.async_run("charge_now", [vehicle_id]), "ha_eos charge now ended"
        ),
    )
    statistics = EosStatistics(hass, coordinator, site, entry.entry_id)
    await statistics.async_start()
    entry.async_on_unload(statistics.async_stop)
    entry.runtime_data = EosRuntimeData(coordinator, runner, executor, site, statistics)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    runner.async_start()
    entry.async_on_unload(runner.async_stop)
    entry.async_on_unload(coordinator.async_add_listener(executor.async_schedule))
    entry.async_on_unload(executor.async_start())
    entry.async_create_background_task(hass, runner.async_run("setup"), "ha_eos initial run")
    return True


def _remove_retired_entities(hass: HomeAssistant, entry: EosConfigEntry, site: Site) -> None:
    registry = er.async_get(hass)
    retired = (("number", "soc_correction"), ("number", "charge_target"), ("time", "departure"))
    for vehicle in site.vehicles:
        for domain, key in retired:
            unique_id = f"{entry.entry_id}_{vehicle.device_id}_{key}"
            if entity_id := registry.async_get_entity_id(domain, DOMAIN, unique_id):
                registry.async_remove(entity_id)


async def _async_update_listener(hass: HomeAssistant, entry: EosConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EosConfigEntry) -> bool:
    ir.async_delete_issue(hass, DOMAIN, ISSUE_FALLBACK)
    ir.async_delete_issue(hass, DOMAIN, ISSUE_RUNS_FAILING)
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
