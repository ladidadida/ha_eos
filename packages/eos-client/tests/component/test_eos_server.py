"""Tests against a running EOS server (``scripts/eos-dev.sh``), URL from ``EOS_URL``."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import aiohttp
import pytest

from eos_client import EosApiError, EosClient

pytestmark = pytest.mark.component

EOS_URL = os.environ.get("EOS_URL", "http://127.0.0.1:8503")


@pytest.fixture
async def client() -> AsyncIterator[EosClient]:
    async with aiohttp.ClientSession() as session:
        client = EosClient(session, EOS_URL)
        try:
            await client.health()
        except Exception as err:
            pytest.skip(f"No EOS server at {EOS_URL}: {err}")
        yield client


async def test_version_is_supported(client: EosClient) -> None:
    health = await client.check_version()
    assert health.status == "alive"


async def test_config_roundtrip(client: EosClient) -> None:
    path = "optimization/horizon_hours"
    original = await client.get_config_value(path)
    try:
        config = await client.set_config_value(path, original + 1)
        assert config["optimization"]["horizon_hours"] == original + 1
        assert await client.get_config_value(path) == original + 1
    finally:
        await client.set_config_value(path, original)


async def test_config_contains_sections(client: EosClient) -> None:
    config = await client.get_config()
    assert {"devices", "optimization", "measurement", "ems"} <= config.keys()


async def test_invalid_value_is_rejected(client: EosClient) -> None:
    with pytest.raises(EosApiError) as info:
        await client.set_config_value("optimization/horizon_hours", "abc")
    assert info.value.status == 400


async def test_unknown_path_is_rejected(client: EosClient) -> None:
    with pytest.raises(EosApiError):
        await client.get_config_value("does/not/exist")


async def test_put_measurement_value(client: EosClient) -> None:
    from datetime import UTC, datetime

    config = await client.get_config()
    batteries = config["devices"].get("batteries") or {}
    if not batteries:
        pytest.skip("No battery configured")
    key = next(iter(batteries.values()))["measurement_key_soc_factor"]
    await client.put_measurement_value(key, 0.42, datetime.now(UTC))
