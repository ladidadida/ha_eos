"""Typed async client for the Akkudoktor EOS REST API."""

from __future__ import annotations

from ._version import __version__
from .client import MIN_EOS_VERSION, EosClient, config_path
from .exceptions import (
    EosApiError,
    EosConnectionError,
    EosError,
    EosResponseError,
    EosUnsupportedVersionError,
)
from .models import Health

__all__ = [
    "MIN_EOS_VERSION",
    "EosApiError",
    "EosClient",
    "EosConnectionError",
    "EosError",
    "EosResponseError",
    "EosUnsupportedVersionError",
    "Health",
    "__version__",
    "config_path",
]
