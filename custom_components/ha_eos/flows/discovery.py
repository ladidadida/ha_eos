"""Finds the address of an EOS app (add-on) installed in Home Assistant."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.hassio import is_hassio

from ..const import LOGGER

EOS_APP_SLUGS = frozenset({"eos", "eos-lb"})
EOS_APP_PORT = 8503


async def async_find_eos_app(hass: HomeAssistant) -> str | None:
    """URL of a started EOS app; None without Supervisor or app."""
    if not is_hassio(hass):
        return None
    from aiohasupervisor import SupervisorError
    from aiohasupervisor.models import AddonState
    from homeassistant.components.hassio import get_supervisor_client, hostname_from_addon_slug

    try:
        apps = await get_supervisor_client(hass).addons.list()
    except SupervisorError as err:
        LOGGER.debug("Listing the apps failed: %s", err)
        return None
    for app in apps:
        if app.state == AddonState.STARTED and app.slug.rsplit("_", 1)[-1] in EOS_APP_SLUGS:
            return f"http://{hostname_from_addon_slug(app.slug)}:{EOS_APP_PORT}"
    return None
