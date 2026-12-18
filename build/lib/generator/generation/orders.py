"""Deterministic orders by minute, independent of write batch and wall clock."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import random

from ..config import Settings
from ..models import DateDimension, OrderItem
from .catalog import Catalog, ProductSpec
from .demand import category_multiplier, demand_spike, expected_orders, poisson

ORDERS_PER_ID_MINUTE = 10_000
ITEMS_PER_ID_ORDER = 100
Order = tuple[OrderItem, ...]


def minute_number(at: datetime) -> int:
    if at.tzinfo is None:
        raise ValueError("A timezone-aware timestamp is required")
    return int(at.timestamp()) // 60


def minute_start(number: int) -> datetime:
    return datetime.fromtimestamp(number * 60, UTC)


def money(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(Decimal("0.01"))


class OrderGenerator:
    def __init__(self, settings: Settings, catalog: Catalog) -> None:
        self.settings = settings
        self.catalog = catalog
        self._weights: dict[tuple[tuple[str, str], int], tuple[float, ...]] = {}

    def generate_minute(self, number: int) -> list[Order]:
        at = minute_start(number)
        if at < datetime(2025, 1, 1, tzinfo=UTC):
            raise ValueError("Catalogue supports events from 2025-01-01 UTC")
        rng = random.Random((number * 0xD6E8FEB86659FD93) ^ self.settings.seed ^ 0xA170)
        spike = demand_spike(at, self.settings)
        count = poisson(expected_orders(at, self.settings, spike), rng)
        if count >= ORDERS_PER_ID_MINUTE:
            raise ValueError("Too many orders in minute for ID format")
        # Order IDs increase with timestamp, even if a minute is split across inserts.
        offsets = sorted(rng.randrange(60_000) for _ in range(count))
        return [
            self._generate_order(
                number * ORDERS_PER_ID_MINUTE + index,
                at + timedelta(milliseconds=offset),
                spike, rng,
            )
            for index, offset in enumerate(offsets, 1)
        ]

    def _select_product(self, car: tuple[str, str], month: int,
                        already: set[int], rng: random.Random) -> ProductSpec:
        products = self.catalog.by_car[car]
        key = car, month
        weights = self._weights.get(key)
        if weights is None:
            weights = tuple(
                spec.popularity * category_multiplier(spec.product.category, month)
                for spec in products
            )
            self._weights[key] = weights
        # Small baskets compared to the catalogue; rejection avoids duplicates.
        while True:
            spec = rng.choices(products, weights=weights, k=1)[0]
            if spec.product.product_id not in already:
                return spec

    def _generate_order(self, order_id: int, timestamp: datetime,
                        spike: bool, rng: random.Random) -> Order:
        profile = self.catalog.choose_customer(rng)
        user = profile.user
        business = user.user_type == "Автосервис"
        local = timestamp.astimezone(self.settings.local_tz)
        city_id = profile.city_id
        if rng.random() < .04:
            city_id = rng.choices(self.catalog.cities, weights=self.catalog.city_weights, k=1)[0].city_id

        # Autoshops sometimes order for a different customer vehicle.
        car = profile.car_key
        if business and rng.random() < .55:
            car = rng.choices(self.catalog.car_keys, weights=self.catalog.car_weights, k=1)[0]

        anomaly = "demand_spike" if spike else "none"
        if not spike and rng.random() < self.settings.anomaly_probability:
            anomaly = rng.choice(("large_order", "shipping_delay", "return_spike"))

        # The number of positions and quantities differ by customer segment.
        positions = rng.choices(
            (1, 2, 3, 4, 5, 6),
            weights=(43, 30, 16, 8, 2, 1) if not business else (16, 25, 27, 18, 9, 5),
            k=1,
        )[0]
        if anomaly == "large_order":
            positions = max(positions, 4)

        # Dispatch is an order-level characteristic, shared by all positions.
        minutes = int(max(15, rng.lognormvariate(5.1 if business else 5.5, .65)))
        if 0 <= local.hour < 8:
            minutes += (8 - local.hour) * 60 - local.minute
        if city_id in (6, 11, 12):
            minutes = int(minutes * 1.25)
        if anomaly == "shipping_delay":
            minutes += rng.randint(2 * 24 * 60, 6 * 24 * 60)
        minutes = min(minutes, 14 * 24 * 60)
        date_id = DateDimension.from_date(local.date()).date_id
        time_id = local.hour * 60 + local.minute
        already: set[int] = set()
        items = []
        for line in range(1, positions + 1):
            spec = self._select_product(car, local.month, already, rng)
            product = spec.product
            already.add(product.product_id)
            if business:
                quantity = rng.choices((1, 2, 3, 4, 5, 8, 10, 12), (10, 20, 20, 15, 15, 10, 7, 3), k=1)[0]
            else:
                quantity = rng.choices((1, 2, 3, 4), (70, 19, 7, 4), k=1)[0]
                if product.product_name.startswith("Свеча"):
                    quantity = rng.choices((1, 2, 4, 6), (12, 10, 70, 8), k=1)[0]
            if anomaly == "large_order":
                quantity *= rng.randint(8, 15)

            # Price varies around a catalogue baseline, with gradual inflation.
            elapsed_years = max(0, (local.year - 2025) + (local.month - 1) / 12)
            inflation = 1 + .05 * elapsed_years
            price_cents = max(100, int(round(spec.base_price_cents * inflation * rng.uniform(.96, 1.04) / 100) * 100))
            discount = rng.choices((0, 5, 10, 15, 20), (67, 17, 10, 5, 1), k=1)[0]
            if business:
                discount = min(25, discount + (5 if quantity >= 3 else 0))
            if quantity >= 8:
                discount = min(30, discount + 5)

            total_cents = (price_cents * quantity * (100 - discount) + 50) // 100
            return_probability = .028 if business else .045
            returned = rng.randint(1, quantity) if rng.random() < return_probability else 0
            if anomaly == "return_spike":
                returned = rng.randint(max(1, quantity // 2), quantity)

            items.append(OrderItem(
                order_id * ITEMS_PER_ID_ORDER + line, order_id, user.user_id,
                product.product_id, city_id, date_id, time_id, quantity,
                money(price_cents), discount, money(total_cents), returned,
                minutes, timestamp, anomaly != "none", anomaly,
            ))
        return tuple(items)
