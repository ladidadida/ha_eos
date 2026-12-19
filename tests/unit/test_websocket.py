from __future__ import annotations

import json
from typing import Any

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockUser
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator, WebSocketGenerator

from custom_components.ha_eos.bridge.config import build_site
from custom_components.ha_eos.domain.site import PlanEntry
from custom_components.ha_eos.frontend import CARDS_DIR, CARDS_URL
from tests.common import GRID_IMPORT, MockEos

MANIFEST = CARDS_DIR.parents[1] / "manifest.json"


async def setup(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def test_overview(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    await setup(hass, config_entry)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "ha_eos/overview"})
    response = await client.receive_json()
    assert response["success"], response
    result: dict[str, Any] = response["result"]

    assert result["version"] == json.loads(MANIFEST.read_text())["version"]
    assert len(result["slots"]) == 16
    slot = result["slots"][0]
    assert {"start", "price", "pv_wh", "load_wh", "soc"} <= set(slot)
    assert {d["id"] for d in result["devices"]} >= {"bat1", "ev1"}
    bat1 = next(d for d in result["devices"] if d["id"] == "bat1")
    assert bat1["modes"] and bat1["control"] == "switch.bat1_control"
    ev1 = next(v for v in result["vehicles"] if v["id"] == "ev1")
    assert ev1["entities"]["one_off"] == "switch.ev1_one_off_target"
    assert ev1["entities"]["next_target"] == "sensor.ev1_next_charge_target"
    assert result["wallboxes"][0]["vehicle"] == "ev1"
    assert result["statistics"]["grid_meter"] == GRID_IMPORT
    assert result["statistics"]["grid_cost"] == "sensor.eos_grid_energy_cost"
    assert result["tail"]["storage"] is None
    assert [s["discharge_wh"] for s in result["tail"]["slots"]] == [0.0, 224.0]


async def test_update_vehicle(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    await setup(hass, config_entry)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "ha_eos/vehicle/update", "vehicle": "ev1", "weekly_plan": {"wed_time": "07:30"}}
    )
    response = await client.receive_json()
    assert response["error"]["code"] == "plan_incomplete"

    await client.send_json_auto_id(
        {
            "type": "ha_eos/vehicle/update",
            "vehicle": "ev1",
            "weekly_plan": {"wed_time": "07:30", "wed_soc": 100, "sat_time": "", "sat_soc": None},
            "cheap_price_ct_kwh": 25,
        }
    )
    response = await client.receive_json()
    assert response["success"], response
    await hass.async_block_till_done()
    vehicle = next(v for v in build_site(config_entry).vehicles if v.device_id == "ev1")
    assert vehicle.weekly_plan == (PlanEntry(2, vehicle.weekly_plan[0].departure, 100),)
    assert vehicle.weekly_plan[0].departure.isoformat() == "07:30:00"
    assert vehicle.cheap_price_ct_kwh == 25

    await client.send_json_auto_id(
        {"type": "ha_eos/vehicle/update", "vehicle": "ev1", "cheap_price_ct_kwh": None}
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    vehicle = next(v for v in build_site(config_entry).vehicles if v.device_id == "ev1")
    assert vehicle.cheap_price_ct_kwh is None
    assert vehicle.weekly_plan


async def test_regular_users_update_the_plan(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
) -> None:
    await setup(hass, config_entry)
    group = await hass.auth.async_get_group("system-users")
    assert group
    hass_admin_user.groups = [group]
    hass_admin_user.invalidate_cache()
    assert not hass_admin_user.is_admin
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "ha_eos/vehicle/update", "vehicle": "ev1", "cheap_price_ct_kwh": 20}
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    vehicle = next(v for v in build_site(config_entry).vehicles if v.device_id == "ev1")
    assert vehicle.cheap_price_ct_kwh == 20


async def test_read_only_users_cannot_update(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    await setup(hass, config_entry)
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id(
        {"type": "ha_eos/vehicle/update", "vehicle": "ev1", "cheap_price_ct_kwh": 20}
    )
    assert (await client.receive_json())["error"]["code"] == "unauthorized"


async def test_cards_are_served(
    hass: HomeAssistant,
    mock_eos: MockEos,
    config_entry: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    await setup(hass, config_entry)
    client = await hass_client()
    for name in CARDS_DIR.glob("*.js"):
        response = await client.get(f"{CARDS_URL}/{name.name}")
        assert response.status == 200, name
