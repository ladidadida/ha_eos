from __future__ import annotations

from datetime import datetime, time, timedelta

from custom_components.ha_eos.domain.site import PlanEntry, Vehicle
from custom_components.ha_eos.domain.targets import VehicleTargets, target_config


def test_target_config() -> None:
    saturday = datetime.fromisoformat("2026-12-12T22:40:00+01:00")
    car = Vehicle("ev1", "ev1", "s", 58000, 11000)
    assert target_config(car, VehicleTargets(), saturday) == {
        "max_soc_percentage": 100,
        "min_soc_percentage": 0,
        "min_soc_deadline_datetime": None,
        "soc_value_steps": None,
    }

    car = Vehicle(
        "ev1",
        "ev1",
        "s",
        58000,
        11000,
        weekly_plan=(PlanEntry(2, time(7, 30), 100), PlanEntry(5, time(23, 0), 60)),
        cheap_price_ct_kwh=25,
    )
    config = target_config(car, VehicleTargets(), saturday)
    assert config["min_soc_percentage"] == 60
    assert config["min_soc_deadline_datetime"] == "2026-12-12T23:00:00+01:00"
    assert config["soc_value_steps"] == [[100, 0.25]]

    sunday = saturday + timedelta(hours=2)
    config = target_config(car, VehicleTargets(charge_limit=90), sunday)
    assert config["min_soc_percentage"] == 90
    assert config["min_soc_deadline_datetime"] == "2026-12-16T07:30:00+01:00"
    assert config["soc_value_steps"] == [[90, 0.25]]

    monday = datetime.fromisoformat("2026-12-14T18:00:00+01:00")
    one_off = VehicleTargets(one_off_soc=80, one_off_at=monday, one_off_active=True)
    config = target_config(car, one_off, sunday)
    assert config["min_soc_percentage"] == 80
    assert config["min_soc_deadline_datetime"] == monday.isoformat()
    one_off.one_off_active = False
    assert target_config(car, one_off, sunday)["min_soc_percentage"] == 100

    paused = VehicleTargets(weekly_active=False)
    config = target_config(car, paused, sunday)
    assert config["min_soc_percentage"] == 0
    assert config["min_soc_deadline_datetime"] is None
    assert config["soc_value_steps"] == [[100, 0.25]]
    paused.one_off_soc, paused.one_off_at, paused.one_off_active = 80, monday, True
    assert target_config(car, paused, sunday)["min_soc_percentage"] == 80
