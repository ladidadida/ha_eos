from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from custom_components.ha_eos.domain.schedule import next_run_time


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("07:03:00", "07:15:05"),
        ("07:00:02", "07:00:05"),
        ("07:00:05", "07:15:05"),
        ("07:59:59", "08:00:05"),
    ],
)
def test_runs_start_shortly_after_each_interval(now: str, expected: str) -> None:
    def at(clock: str) -> datetime:
        return datetime.fromisoformat(f"2026-12-17T{clock}+01:00")

    assert next_run_time(at(now), timedelta(minutes=15)) == at(expected)
