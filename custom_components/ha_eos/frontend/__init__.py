"""Dashboard cards and the websocket commands they use."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http.server import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from ..const import DOMAIN
from .websocket import async_register

CARDS_URL = f"/{DOMAIN}/cards"
CARDS_DIR = Path(__file__).parent / "www"


async def async_setup_frontend(hass: HomeAssistant) -> None:
    """Serve the cards, load them in the frontend and register their websocket commands."""
    if hass.http is not None:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARDS_URL, str(CARDS_DIR), cache_headers=False)]
        )
    if "frontend" in hass.config.components:
        integration = await async_get_integration(hass, DOMAIN)
        add_extra_js_url(hass, f"{CARDS_URL}/eos-bridge-cards.js?v={integration.version}")
    async_register(hass)
