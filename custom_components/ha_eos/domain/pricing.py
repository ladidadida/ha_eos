"""Energy priced at the price of its time, and savings against the day's average price."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class Counter:
    """Energy bought and its cost: today's and the total of finished days."""

    energy_kwh: float = 0.0
    cost: float = 0.0
    total_energy_kwh: float = 0.0
    total_cost: float = 0.0
    total_savings: float = 0.0

    def add(self, energy_kwh: float, price: float) -> None:
        self.energy_kwh += energy_kwh
        self.cost += energy_kwh * price

    def close_day(self, market_price: float | None) -> None:
        if market_price is not None:
            self.total_savings += self.energy_kwh * market_price - self.cost
        self.total_energy_kwh += self.energy_kwh
        self.total_cost += self.cost
        self.energy_kwh = self.cost = 0.0

    def savings_today(self, market_price: float | None) -> float | None:
        return None if market_price is None else self.energy_kwh * market_price - self.cost

    def savings(self, market_price: float | None) -> float:
        """Savings of finished days plus the running value of today."""
        return self.total_savings + (self.savings_today(market_price) or 0.0)

    @property
    def average_price_today(self) -> float | None:
        return self.cost / self.energy_kwh if self.energy_kwh > 0 else None

    @property
    def average_price(self) -> float | None:
        energy = self.total_energy_kwh + self.energy_kwh
        return (self.total_cost + self.cost) / energy if energy > 0 else None


@dataclass(slots=True)
class StatisticsState:
    day: str = ""
    price_sum: float = 0.0
    price_hours: float = 0.0
    feed_in_revenue: float = 0.0
    meters: dict[str, float] = field(default_factory=dict)
    counters: dict[str, Counter] = field(default_factory=dict)
