"""The Akkudoktor EOS integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from eos_client import EosClient, EosError, EosUnsupportedVersionError

from .const import DOMAIN
from .coordinator import EosCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]

type EosConfigEntry = ConfigEntry[EosCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: EosConfigEntry) -> bool:
    client = EosClient(async_get_clientsession(hass), entry.data[CONF_URL])
    try:
        await client.check_version()
    except EosUnsupportedVersionError as err:
        raise ConfigEntryError(str(err)) from err
    except EosError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = EosCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    hub = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="EOS",
        manufacturer="Akkudoktor",
        model="EOS",
        sw_version=coordinator.data.health.version,
        configuration_url=entry.data[CONF_URL],
    )
    coordinator.hub_device_id = hub.id
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EosConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
