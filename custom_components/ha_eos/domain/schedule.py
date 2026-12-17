"""When optimization runs happen: aligned to the starts of the plan's intervals."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

RUN_DELAY = timedelta(seconds=5)


def slot_start(at: datetime, interval: timedelta) -> datetime:
    """Start of the interval containing ``at``, counted from the Unix epoch."""
    seconds = interval.total_seconds()
    return datetime.fromtimestamp(at.timestamp() // seconds * seconds, UTC)


def next_run_time(now: datetime, interval: timedelta) -> datetime:
    """Shortly after the next interval start, so each run plans a fresh slot."""
    return slot_start(now - RUN_DELAY, interval) + interval + RUN_DELAY
