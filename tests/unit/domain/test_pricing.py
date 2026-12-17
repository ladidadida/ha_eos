from __future__ import annotations

import pytest

from custom_components.ha_eos.domain.pricing import Counter


def test_counter_closes_days() -> None:
    counter = Counter()
    counter.add(2, 0.30)
    counter.add(2, 0.20)
    assert counter.average_price_today == pytest.approx(0.25)
    assert counter.savings_today(0.30) == pytest.approx(0.20)
    assert counter.savings(0.30) == pytest.approx(0.20)
    counter.close_day(0.30)
    assert (counter.energy_kwh, counter.cost) == (0, 0)
    assert counter.total_cost == pytest.approx(1.0)
    assert counter.total_savings == pytest.approx(0.20)
    assert counter.average_price == pytest.approx(0.25)
    assert counter.savings(None) == pytest.approx(0.20)
