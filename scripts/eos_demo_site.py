"""Configure a local EOS with a synthetic multi-device site and optionally run an optimization.

Overwrites the device and forecast provider configuration of the target EOS. Only use it
against a development instance (``scripts/eos-dev.sh``).

    uv run python scripts/eos_demo_site.py [--url URL] [--run] [--fixtures DIR]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import aiohttp

from eos_client import EosClient

DEVICES: dict[str, Any] = {
    "inverters": {
        "inv1": {
            "device_id": "inv1",
            "battery_id": "bat1",
            "profile_adjustment": {"nominal_power_w": 10000},
        },
        "inv2": {
            "device_id": "inv2",
            "battery_id": "bat2",
            "profile_adjustment": {"nominal_power_w": 5000},
        },
    },
    "batteries": {
        "bat1": {"device_id": "bat1", "profile_adjustment": {"nominal_capacity_wh": 10000}},
        "bat2": {"device_id": "bat2", "profile_adjustment": {"nominal_capacity_wh": 5000}},
    },
    "electric_vehicles": {
        "ev1": {
            "device_id": "ev1",
            "charge_rates": [0, 0.25, 0.5, 1],
            "profile_adjustment": {"nominal_capacity_wh": 60000, "max_charge_power_w": 11000},
        },
        "ev2": {
            "device_id": "ev2",
            "charge_rates": [0, 0.5, 1],
            "profile_adjustment": {"nominal_capacity_wh": 40000, "max_charge_power_w": 7400},
        },
    },
    "grid_connection": {"import_limit_w": 16000},
}

SETTINGS: dict[str, Any] = {
    "optimization/interval_sec": 900,
    "optimization/horizon_hours": 24,
    "elecprice/provider": "ElecPriceImport",
    "feedintariff/provider": "FeedInTariffFixed",
    "feedintariff/feedintarifffixed/feed_in_tariff_amt_kwh": {
        "windows": [{"start_time": "00:00", "duration": "PT24H", "value": 0.08}]
    },
    "load/provider": "LoadImport",
    "pvforecast/provider": "PVForecastImport",
    "pvforecast/planes": [{"surface_tilt": 30, "surface_azimuth": 180, "peakpower": 8.0}],
}


def forecasts(start: datetime, hours: int = 80) -> dict[str, tuple[str, list[float]]]:
    times = [start + timedelta(minutes=15 * i) for i in range(hours * 4)]
    hod = [t.hour + t.minute / 60 for t in times]
    price = [(0.25 + 0.12 * math.sin((h - 6) / 24 * 2 * math.pi)) / 1000 for h in hod]
    pv = [6000 * math.sin((h - 7) / 11 * math.pi) if 7 <= h <= 18 else 0.0 for h in hod]
    load = [400.0 + 300.0 * (17 <= h <= 21) for h in hod]
    return {
        "ElecPriceImport": ("elecprice_marketprice_wh", price),
        "PVForecastImport": ("pvforecast_ac_power", pv),
        "LoadImport": ("loadforecast_power_w", load),
    }


async def main(url: str, run: bool, fixtures: Path | None) -> None:
    now = datetime.now().astimezone()
    start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    deadline = (now + timedelta(days=1)).replace(hour=7, minute=0, second=0, microsecond=0)
    devices = json.loads(json.dumps(DEVICES))
    devices["electric_vehicles"]["ev1"] |= {
        "min_soc_percentage": 80,
        "min_soc_deadline_datetime": deadline.isoformat(),
    }

    async with aiohttp.ClientSession() as session:
        client = EosClient(session, url)
        await client.check_version()
        await client.set_config_value("devices", devices)
        for path, value in SETTINGS.items():
            await client.set_config_value(path, value)
        common = {"start_datetime": start.isoformat(), "interval": "15 minutes"}
        for provider, (key, values) in forecasts(start).items():
            await client.import_prediction(provider, {**common, key: values})
        print(f"Configured demo site on {url}")

        if not run:
            return
        plan = await client.run_energy_management(
            {"soc": {"bat1": 40, "bat2": 70, "ev1": 20, "ev2": 50}}
        )
        print(f"Plan {plan.id}: {len(plan.instructions)} instructions")

        if fixtures is not None:
            fixtures.mkdir(parents=True, exist_ok=True)
            for name, path in {
                "health": "/v1/health",
                "plan": "/v1/energy-management/plan",
                "solution": "/v1/energy-management/optimization/solution",
                "native_solution": "/v1/energy-management/optimization/solution/OHMRAKEL42",
            }.items():
                async with session.get(url.rstrip("/") + path) as response:
                    data = await response.json()
                (fixtures / f"{name}.json").write_text(json.dumps(data, indent=1) + "\n")
            print(f"Wrote fixtures to {fixtures}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8503")
    parser.add_argument("--run", action="store_true", help="run an optimization afterwards")
    parser.add_argument("--fixtures", type=Path, help="save raw API responses after the run")
    args = parser.parse_args()
    asyncio.run(main(args.url, args.run, args.fixtures))
