from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from eos_client import (
    EosApiError,
    EosClient,
    EosConnectionError,
    EosResponseError,
    EosUnsupportedVersionError,
    config_path,
)

ServerFactory = Callable[[web.Application], Awaitable[TestServer]]

HEALTH = {
    "status": "alive",
    "pid": 1,
    "started_at": "2026-12-12T19:31:46.584185+01:00",
    "version": "0.4.0rc7.dev2612111285354784",
    "energy-management": {
        "start_datetime": "2026-12-12T19:00:00+01:00",
        "last_run_datetime": None,
    },
}


async def make_client(
    aiohttp_server: ServerFactory,
    routes: list[web.RouteDef],
    timeout: float = 5.0,
) -> tuple[EosClient, aiohttp.ClientSession]:
    app = web.Application()
    app.add_routes(routes)
    server = await aiohttp_server(app)
    session = aiohttp.ClientSession()
    return EosClient(session, str(server.make_url("/")), timeout=timeout), session


def json_handler(
    payload: Any, status: int = 200
) -> Callable[[web.Request], Awaitable[web.Response]]:
    async def handler(request: web.Request) -> web.Response:
        return web.json_response(payload, status=status)

    return handler


async def test_health(aiohttp_server: ServerFactory) -> None:
    client, session = await make_client(
        aiohttp_server, [web.get("/v1/health", json_handler(HEALTH))]
    )
    async with session:
        health = await client.health()
    assert health.version == HEALTH["version"]
    assert health.ems_start is not None and health.ems_start.hour == 19
    assert health.ems_last_run is None


@pytest.mark.parametrize("version", ["0.4.0", "0.4.0.dev2612122085354784", "0.4.1", "1.0.0"])
async def test_check_version_accepts(aiohttp_server: ServerFactory, version: str) -> None:
    client, session = await make_client(
        aiohttp_server, [web.get("/v1/health", json_handler({**HEALTH, "version": version}))]
    )
    async with session:
        assert (await client.check_version()).version == version


@pytest.mark.parametrize("version", ["0.3.0", "0.4.0rc7", "0.4.0rc7.dev2612111285354784"])
async def test_check_version_rejects_old(aiohttp_server: ServerFactory, version: str) -> None:
    client, session = await make_client(
        aiohttp_server, [web.get("/v1/health", json_handler({**HEALTH, "version": version}))]
    )
    async with session:
        with pytest.raises(EosUnsupportedVersionError):
            await client.check_version()


async def test_check_version_rejects_garbage(aiohttp_server: ServerFactory) -> None:
    client, session = await make_client(
        aiohttp_server, [web.get("/v1/health", json_handler({**HEALTH, "version": "banana"}))]
    )
    async with session:
        with pytest.raises(EosResponseError):
            await client.check_version()


async def test_set_config_value_sends_json(aiohttp_server: ServerFactory) -> None:
    received: dict[str, Any] = {}

    async def handler(request: web.Request) -> web.Response:
        received["path"] = request.match_info["path"]
        received["body"] = await request.json()
        return web.json_response({"optimization": {"horizon_hours": 30}})

    client, session = await make_client(aiohttp_server, [web.put("/v1/config/{path:.*}", handler)])
    async with session:
        config = await client.set_config_value("optimization/horizon_hours", 30)
    assert received == {"path": "optimization/horizon_hours", "body": 30}
    assert config["optimization"]["horizon_hours"] == 30


async def test_get_config_value_null(aiohttp_server: ServerFactory) -> None:
    client, session = await make_client(
        aiohttp_server, [web.get("/v1/config/devices/batteries", json_handler(None))]
    )
    async with session:
        assert await client.get_config_value(["devices", "batteries"]) is None


async def test_profile_names(aiohttp_server: ServerFactory) -> None:
    profiles = [
        {"name": "generic-lfp", "source": "package", "packaged": True},
        {"name": "my-battery", "source": "user", "packaged": False},
    ]
    client, session = await make_client(
        aiohttp_server, [web.get("/v1/profile/battery", json_handler(profiles))]
    )
    async with session:
        assert await client.get_profile_names("battery") == ["generic-lfp", "my-battery"]


async def test_problem_details_error(aiohttp_server: ServerFactory) -> None:
    problem = {
        "type": "about:blank",
        "title": "Error on update of configuration",
        "status": 400,
        "detail": "horizon_hours: Input should be a valid integer",
        "instance": "/v1/config/optimization/horizon_hours",
    }
    client, session = await make_client(
        aiohttp_server, [web.put("/v1/config/{path:.*}", json_handler(problem, 400))]
    )
    async with session:
        with pytest.raises(EosApiError) as info:
            await client.set_config_value("optimization/horizon_hours", "abc")
    assert info.value.status == 400
    assert info.value.title == problem["title"]
    assert info.value.detail == problem["detail"]


async def test_html_error(aiohttp_server: ServerFactory) -> None:
    async def handler(request: web.Request) -> web.Response:
        return web.Response(
            status=404, text="<html>Page Not Found</html>", content_type="text/html"
        )

    client, session = await make_client(aiohttp_server, [web.get("/v1/config", handler)])
    async with session:
        with pytest.raises(EosApiError) as info:
            await client.get_config()
    assert info.value.status == 404


async def test_non_json_body(aiohttp_server: ServerFactory) -> None:
    async def handler(request: web.Request) -> web.Response:
        return web.Response(text="not json")

    client, session = await make_client(aiohttp_server, [web.get("/v1/config", handler)])
    async with session:
        with pytest.raises(EosResponseError):
            await client.get_config()


async def test_timeout(aiohttp_server: ServerFactory) -> None:
    async def handler(request: web.Request) -> web.Response:
        await asyncio.sleep(1)
        return web.json_response(HEALTH)

    client, session = await make_client(
        aiohttp_server, [web.get("/v1/health", handler)], timeout=0.05
    )
    async with session:
        with pytest.raises(EosConnectionError):
            await client.health()


async def test_connection_refused(unused_tcp_port: int) -> None:
    async with aiohttp.ClientSession() as session:
        client = EosClient(session, f"http://127.0.0.1:{unused_tcp_port}")
        with pytest.raises(EosConnectionError):
            await client.health()


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("optimization/horizon_hours", "optimization/horizon_hours"),
        ("/devices/batteries/", "devices/batteries"),
        (["devices", "batteries", "my bat"], "devices/batteries/my%20bat"),
    ],
)
def test_config_path(path: str | list[str], expected: str) -> None:
    assert config_path(path) == expected


@pytest.mark.parametrize("path", ["", "/", "a//b", []])
def test_config_path_invalid(path: str | list[str]) -> None:
    with pytest.raises(ValueError):
        config_path(path)


def test_problem_detail_non_string() -> None:
    from eos_client.client import _api_error

    error = _api_error(422, "Unprocessable", json.dumps({"detail": [{"loc": ["body"]}]}))
    assert error.detail == '[{"loc": ["body"]}]'


async def test_plan_is_none_before_first_run(aiohttp_server: ServerFactory) -> None:
    problem = {"title": "Not Found", "status": 404, "detail": "No plan"}
    client, session = await make_client(
        aiohttp_server,
        [
            web.get("/v1/energy-management/plan", json_handler(problem, 404)),
            web.get("/v1/energy-management/optimization/solution", json_handler(problem, 404)),
            web.get(
                "/v1/energy-management/optimization/solution/OHMRAKEL42",
                json_handler(problem, 404),
            ),
        ],
    )
    async with session:
        assert await client.get_plan() is None
        assert await client.get_solution() is None
        assert await client.get_native_solution() is None


async def test_run_energy_management(aiohttp_server: ServerFactory) -> None:
    plan = json.loads((Path(__file__).parent.parent / "fixtures" / "plan.json").read_text())
    received: dict[str, Any] = {}

    async def handler(request: web.Request) -> web.Response:
        received["body"] = await request.json()
        return web.json_response(plan)

    client, session = await make_client(
        aiohttp_server, [web.post("/v1/energy-management/run", handler)]
    )
    async with session:
        result = await client.run_energy_management({"soc": {"bat1": 40}})
    assert received["body"] == {"soc": {"bat1": 40}}
    assert result.id == plan["id"]


async def test_empty_body_is_none(aiohttp_server: ServerFactory) -> None:
    async def handler(request: web.Request) -> web.Response:
        return web.Response(status=200)

    client, session = await make_client(
        aiohttp_server, [web.put("/v1/prediction/import/{provider}", handler)]
    )
    async with session:
        assert await client.import_prediction("LoadImport", {"x": [1]}) is None


async def test_put_measurement_value(aiohttp_server: ServerFactory) -> None:
    from datetime import UTC, datetime

    received: dict[str, str] = {}

    async def handler(request: web.Request) -> web.Response:
        received.update(request.query)
        return web.json_response(None)

    client, session = await make_client(aiohttp_server, [web.put("/v1/measurement/value", handler)])
    async with session:
        await client.put_measurement_value("bat1-soc-factor", 0.5, datetime(2026, 1, 1, tzinfo=UTC))
        with pytest.raises(ValueError):
            await client.put_measurement_value("k", 1, datetime(2026, 1, 1))
    assert received == {
        "datetime": "2026-01-01T00:00:00+00:00",
        "key": "bat1-soc-factor",
        "value": "0.5",
    }
