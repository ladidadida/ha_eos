"""Exceptions raised by the EOS client."""

from __future__ import annotations


class EosError(Exception):
    """Base class for all EOS client errors."""


class EosConnectionError(EosError):
    """EOS could not be reached or did not answer in time."""


class EosResponseError(EosError):
    """EOS answered with a body the client cannot interpret."""


class EosApiError(EosError):
    """EOS answered with an HTTP error status."""

    def __init__(
        self, status: int, title: str, detail: str | None = None, instance: str | None = None
    ) -> None:
        self.status = status
        self.title = title
        self.detail = detail
        self.instance = instance
        super().__init__(f"{status} {title}" + (f": {detail}" if detail else ""))


class EosUnsupportedVersionError(EosError):
    """The EOS server is older than the minimum supported version."""

    def __init__(self, version: str, minimum: str) -> None:
        self.version = version
        self.minimum = minimum
        super().__init__(f"EOS {version} is not supported, at least {minimum} is required")
