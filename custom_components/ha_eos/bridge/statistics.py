"""Costs, revenues and savings counted from energy meters and the EOS price of the moment.

Savings measure timing: per day, the energy bought times the day's average market price minus
what it actually cost. A day is added to the totals once it is over.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..domain.site import METER_GRID_EXPORT, METER_GRID_IMPORT, Site
from .coordinator import EosCoordinator
from .runner import read_energy_kwh

STORAGE_VERSION = 1
PRICE_KEY = "elec_price_amt_kwh"
FEED_IN_KEY = "feed_in_tariff_amt_kwh"
GRID = "grid"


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


class EosStatistics:
    """Counts grid import, feed-in and vehicle charging at the price EOS planned with."""

    def __init__(self, hass: HomeAssistant, coordinator: EosCoordinator, site: Site, key: str):
        self.hass = hass
        self.coordinator = coordinator
        self.site = site
        self.state = StatisticsState()
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{key}")
        self._last_tick: datetime | None = None
        self._listeners: list[CALLBACK_TYPE] = []
        self._unsubscribe: list[CALLBACK_TYPE] = []
        self.sources: dict[str, str] = {}
        if entity := site.meters.get(METER_GRID_IMPORT):
            self.sources[entity] = GRID
        if entity := site.meters.get(METER_GRID_EXPORT):
            self.sources[entity] = METER_GRID_EXPORT
        for wallbox in site.wallboxes:
            if wallbox.energy_entity:
                self.sources[wallbox.energy_entity] = wallbox.vehicle_id

    @property
    def counted(self) -> set[str]:
        """Counters with a meter: ``grid`` and vehicle IDs."""
        return {source for source in self.sources.values() if source != METER_GRID_EXPORT}

    @property
    def has_feed_in(self) -> bool:
        return METER_GRID_EXPORT in self.sources.values()

    async def async_start(self) -> None:
        if (stored := await self._store.async_load()) is not None:
            counters = {k: Counter(**v) for k, v in stored.pop("counters", {}).items()}
            self.state = StatisticsState(**stored, counters=counters)
        for source in self.counted:
            self.state.counters.setdefault(source, Counter())
        for entity_id in self.sources:
            if (
                entity_id not in self.state.meters
                and (value := read_energy_kwh(self.hass, entity_id)) is not None
            ):
                self.state.meters[entity_id] = value
        self._roll_day(dt_util.now())
        if self.sources:
            self._unsubscribe.append(
                async_track_state_change_event(self.hass, list(self.sources), self._meter_changed)
            )
        self._unsubscribe.append(self.coordinator.async_add_listener(self._tick))

    async def async_stop(self) -> None:
        while self._unsubscribe:
            self._unsubscribe.pop()()
        await self._store.async_save(asdict(self.state))

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def _price(self, key: str, at: datetime) -> float | None:
        data = self.coordinator.data
        slot = data.solution.prediction_at(at) if data and data.solution else None
        value = slot.values.get(key) if slot else None
        return None if value is None else float(value)

    @property
    def market_price_today(self) -> float | None:
        if self.state.price_hours <= 0:
            return None
        return self.state.price_sum / self.state.price_hours

    def _roll_day(self, now: datetime) -> None:
        today = now.date().isoformat()
        if self.state.day == today:
            return
        if self.state.day:
            market = self.market_price_today
            for counter in self.state.counters.values():
                counter.close_day(market)
        self.state.day = today
        self.state.price_sum = self.state.price_hours = 0.0

    @callback
    def _tick(self) -> None:
        now = dt_util.now()
        self._roll_day(now)
        price = self._price(PRICE_KEY, now)
        if price is not None and self._last_tick is not None:
            hours = (now - self._last_tick).total_seconds() / 3600
            if 0 < hours <= 1:
                self.state.price_sum += price * hours
                self.state.price_hours += hours
        self._last_tick = now
        self._save()
        self._notify()

    @callback
    def _meter_changed(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        value = read_energy_kwh(self.hass, entity_id)
        if value is None:
            return
        last = self.state.meters.get(entity_id)
        self.state.meters[entity_id] = value
        if last is None or value <= last:
            self._save()
            return
        now = dt_util.now()
        self._roll_day(now)
        source = self.sources[entity_id]
        if source == METER_GRID_EXPORT:
            if (feed_in := self._price(FEED_IN_KEY, now)) is not None:
                self.state.feed_in_revenue += (value - last) * feed_in
        elif (price := self._price(PRICE_KEY, now)) is not None:
            self.state.counters[source].add(value - last, price)
        self._save()
        self._notify()

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    def _save(self) -> None:
        self._store.async_delay_save(lambda: asdict(self.state), 10)
