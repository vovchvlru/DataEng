from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import random

from ..config import Settings
from ..models import OrderEvent, Product
from .catalog import Catalog
from .demand import category_multiplier, demand_spike, poisson, volume_multiplier


class OrderGenerator:
    def __init__(self, settings: Settings, catalog: Catalog) -> None:
        self.settings = settings
        self.catalog = catalog
        self._rng = random.Random(settings.seed)
        self._next_event_id = 1

    def _choose_product(self, month: int) -> Product:
        weights = tuple(
            category_multiplier(product.category, month)
            for product in self.catalog.products
        )
        return self._rng.choices(self.catalog.products, weights=weights, k=1)[0]

    def generate_batch(self, at: datetime | None = None) -> list[OrderEvent]:
        end = at or datetime.now(UTC)
        if end.tzinfo is None:
            raise ValueError("A timezone-aware timestamp is required")
        end = end.astimezone(UTC)
        start = end - timedelta(seconds=self.settings.interval_seconds)
        spike = demand_spike(end, self.settings)
        mean_count = self.settings.batch_size * volume_multiplier(end, self.settings)
        if spike:
            mean_count *= 3
        count = max(1, poisson(mean_count, self._rng))
        timestamps = sorted(
            start + timedelta(seconds=self._rng.random() * self.settings.interval_seconds)
            for _ in range(count)
        )

        events = []
        for timestamp in timestamps:
            customer = self._rng.choices(
                self.catalog.customers,
                weights=self.catalog.customer_weights,
                k=1,
            )[0]
            local = timestamp.astimezone(self.settings.local_tz)
            product = self._choose_product(local.month)
            anomaly = self._choose_anomaly(spike)
            business = customer.customer_type == "Автосервис"

            quantity = self._rng.choices(
                (1, 2, 3, 4, 5, 8, 10, 12) if business else (1, 2, 3, 4),
                (10, 20, 20, 15, 15, 10, 7, 3) if business else (70, 19, 7, 4),
                k=1,
            )[0]
            if anomaly == "large_order":
                quantity *= self._rng.randint(8, 15)

            years = max(0.0, local.year - 2025 + (local.month - 1) / 12)
            inflation = 1 + 0.05 * years
            price = (
                product.unit_price * Decimal(str(inflation))
                * Decimal(str(self._rng.uniform(0.96, 1.04)))
            ).quantize(Decimal("0.01"))
            discount = self._rng.choices(
                (0, 5, 10, 15, 20), (67, 17, 10, 5, 1), k=1
            )[0]
            if business:
                discount = min(25, discount + (5 if quantity >= 3 else 0))
            total = (
                price * quantity * Decimal(100 - discount) / Decimal(100)
            ).quantize(Decimal("0.01"))

            returned = (
                self._rng.randint(1, quantity)
                if self._rng.random() < (0.028 if business else 0.045)
                else 0
            )
            if anomaly == "return_spike":
                returned = self._rng.randint(max(1, quantity // 2), quantity)

            shipping = int(max(
                15,
                self._rng.lognormvariate(5.1 if business else 5.5, 0.65),
            ))
            if local.hour < 8:
                shipping += (8 - local.hour) * 60 - local.minute
            if customer.city in ("Иркутск", "Новосибирск", "Москва"):
                shipping = int(shipping * 1.25)
            if anomaly == "shipping_delay":
                shipping += self._rng.randint(2 * 24 * 60, 6 * 24 * 60)

            events.append(OrderEvent(
                event_id=self._next_event_id,
                customer_id=customer.customer_id,
                product_id=product.product_id,
                timestamp=timestamp,
                quantity=quantity,
                unit_price=price,
                discount_percent=discount,
                total_amount=total,
                returned_quantity=returned,
                shipping_time_minutes=min(shipping, 14 * 24 * 60),
                is_anomaly=anomaly != "none",
                anomaly_type=anomaly,
            ))
            self._next_event_id += 1
        return events

    def _choose_anomaly(self, spike: bool) -> str:
        if spike:
            return "demand_spike"
        if self._rng.random() >= self.settings.anomaly_probability:
            return "none"
        return self._rng.choice(("large_order", "shipping_delay", "return_spike"))
