"""Constants for the Akkudoktor EOS integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Final

DOMAIN: Final = "ha_eos"
LOGGER = logging.getLogger(__package__)

DEFAULT_URL: Final = "http://localhost:8503"
UPDATE_INTERVAL: Final = timedelta(seconds=60)
