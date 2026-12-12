"""Async client for the EOS REST API."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any, Final
from urllib.parse import quote

import aiohttp
from packaging.version import InvalidVersion, Version

from .exceptions import (
    EosApiError,
    EosConnectionError,
    EosResponseError,
    EosUnsupportedVersionError,
)
from .models import Health

MIN_EOS_VERSION: Final = Version("0.4.0rc4")

ConfigPath = str | Sequence[str]


def config_path(path: ConfigPath) -> str:
    """Build the URL path of a configuration key, e.g. ``devices/batteries/bat1``."""
    parts = path.strip("/").split("/") if isinstance(path, str) else list(path)
    if not parts or any(not part for part in parts):
        raise ValueError(f"Invalid configuration path: {path!r}")
    return "/".join(quote(part, safe="") for part in parts)


class EosClient:
    """Client for one EOS server. The aiohttp session is owned by the caller."""

    def __init__(
        self, session: aiohttp.ClientSession, base_url: str, *, timeout: float = 10.0
    ) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    @property
    def base_url(self) -> str:
        return self._base_url

    async def health(self) -> Health:
        return Health.from_json(await self._request("GET", "/v1/health"))

    async def check_version(self) -> Health:
        """Return the health info, raise if the server is older than ``MIN_EOS_VERSION``."""
        health = await self.health()
        try:
            version = Version(health.version)
        except InvalidVersion as err:
            raise EosResponseError(f"Invalid EOS version: {health.version!r}") from err
        if version < MIN_EOS_VERSION:
            raise EosUnsupportedVersionError(health.version, str(MIN_EOS_VERSION))
        return health

    async def get_config(self) -> dict[str, Any]:
        """Full configuration. Secrets are masked by EOS, so never write it back as a whole."""
        return self._expect_dict(await self._request("GET", "/v1/config"))

    async def get_config_value(self, path: ConfigPath) -> Any:
        return await self._request("GET", f"/v1/config/{config_path(path)}")

    async def set_config_value(self, path: ConfigPath, value: Any) -> dict[str, Any]:
        """Set one configuration key and return the resulting full configuration."""
        return self._expect_dict(
            await self._request("PUT", f"/v1/config/{config_path(path)}", value)
        )

    async def _request(self, method: str, path: str, payload: Any = None) -> Any:
        url = self._base_url + path
        kwargs: dict[str, Any] = {"timeout": self._timeout}
        if method in ("PUT", "POST"):
            kwargs["data"] = json.dumps(payload)
            kwargs["headers"] = {"Content-Type": "application/json"}
        try:
            async with self._session.request(method, url, **kwargs) as response:
                body = await response.text()
                status = response.status
                reason = response.reason or ""
        except TimeoutError as err:
            raise EosConnectionError(f"Timeout on {method} {url}") from err
        except aiohttp.ClientError as err:
            raise EosConnectionError(f"{method} {url} failed: {err}") from err

        if status >= 400:
            raise _api_error(status, reason, body)
        try:
            return json.loads(body)
        except ValueError as err:
            raise EosResponseError(f"{method} {url} returned no JSON") from err

    @staticmethod
    def _expect_dict(data: Any) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise EosResponseError(f"Expected a JSON object, got {type(data).__name__}")
        return data


def _api_error(status: int, reason: str, body: str) -> EosApiError:
    try:
        problem = json.loads(body)
    except ValueError:
        problem = None
    if isinstance(problem, dict):
        detail = problem.get("detail")
        if not isinstance(detail, str):
            detail = json.dumps(detail) if detail is not None else None
        return EosApiError(
            status,
            str(problem.get("title") or reason),
            detail,
            problem.get("instance"),
        )
    return EosApiError(status, reason)
