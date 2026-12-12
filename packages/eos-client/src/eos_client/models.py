"""Response models of the EOS REST API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .exceptions import EosResponseError


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError) as err:
        raise EosResponseError(f"Invalid datetime: {value!r}") from err


@dataclass(frozen=True, slots=True)
class Health:
    status: str
    version: str
    started_at: datetime | None
    ems_start: datetime | None
    ems_last_run: datetime | None

    @classmethod
    def from_json(cls, data: Any) -> Health:
        if not isinstance(data, dict) or not isinstance(data.get("version"), str):
            raise EosResponseError(f"Invalid health response: {data!r}")
        ems = data.get("energy-management") or {}
        return cls(
            status=str(data.get("status", "")),
            version=data["version"],
            started_at=_parse_datetime(data.get("started_at")),
            ems_start=_parse_datetime(ems.get("start_datetime")),
            ems_last_run=_parse_datetime(ems.get("last_run_datetime")),
        )
