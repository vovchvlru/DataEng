from __future__ import annotations

from contextlib import redirect_stdout
from datetime import UTC, datetime
from decimal import Decimal
import io
import json
from pathlib import Path
from threading import Event
import unittest

from generator.config import ROOT, Settings
from generator.generation.catalog import Catalog
from generator.generation.demand import category_multiplier, trend_multiplier, volume_multiplier
from generator.generation.orders import OrderGenerator
from generator.service import GeneratorService


class TestGenerator(unittest.TestCase):
    def test_project_root_and_settings(self):
        self.assertEqual(ROOT, Path(__file__).resolve().parents[1])
        self.assertEqual(Settings().batch_size, 100)

    def test_daily_weekly_and_long_term_patterns(self):
        settings = Settings()
        night = datetime(2026, 1, 5, 17, tzinfo=UTC)
        afternoon = datetime(2026, 1, 6, 4, tzinfo=UTC)
        weekend = datetime(2026, 1, 11, 4, tzinfo=UTC)

        self.assertLess(volume_multiplier(night, settings), volume_multiplier(afternoon, settings))
        self.assertGreater(volume_multiplier(afternoon, settings), volume_multiplier(weekend, settings))
        self.assertGreater(trend_multiplier(datetime(2026, 1, 1)), trend_multiplier(datetime(2025, 1, 1)))
        self.assertGreater(category_multiplier("Охлаждение", 7), category_multiplier("Охлаждение", 1))

    def test_batch_has_linked_records_and_consistent_totals(self):
        settings = Settings(seed=11, batch_size=10, customer_count=20)
        catalog = Catalog(settings)
        generator = OrderGenerator(settings, catalog)
        events = generator.generate_batch(datetime(2026, 12, 18, tzinfo=UTC))
        customer_ids = {customer.customer_id for customer in catalog.customers}
        products = {product.product_id for product in catalog.products}

        self.assertGreaterEqual(len(events), 1)
        self.assertEqual(
            [event.event_id for event in events],
            list(range(1, len(events) + 1)),
        )
        for event in events:
            self.assertIn(event.customer_id, customer_ids)
            self.assertIn(event.product_id, products)
            self.assertEqual(
                event.total_amount,
                (
                    event.unit_price
                    * event.quantity
                    * Decimal(100 - event.discount_percent)
                    / Decimal(100)
                ).quantize(Decimal("0.01")),
            )
            self.assertLessEqual(event.returned_quantity, event.quantity)

    def test_same_seed_generates_same_batch(self):
        settings = Settings(seed=17, batch_size=5)
        at = datetime(2026, 12, 18, tzinfo=UTC)
        first = OrderGenerator(settings, Catalog(settings)).generate_batch(at)
        second = OrderGenerator(settings, Catalog(settings)).generate_batch(at)
        self.assertEqual(first, second)

    def test_anomaly_probability_marks_orders(self):
        settings = Settings(
            seed=23,
            batch_size=10,
            anomaly_probability=1,
            spike_probability=0,
        )
        events = OrderGenerator(settings, Catalog(settings)).generate_batch(
            datetime(2026, 12, 18, tzinfo=UTC)
        )

        self.assertTrue(events)
        self.assertTrue(all(event.is_anomaly for event in events))
        self.assertTrue(all(
            event.anomaly_type in {"large_order", "shipping_delay", "return_spike"}
            for event in events
        ))

    def test_hourly_spike_is_marked(self):
        settings = Settings(seed=31, batch_size=2, spike_probability=1)
        events = OrderGenerator(settings, Catalog(settings)).generate_batch(
            datetime(2026, 12, 18, tzinfo=UTC)
        )
        self.assertTrue(all(event.is_anomaly for event in events))
        self.assertTrue(all(event.anomaly_type == "demand_spike" for event in events))

    def test_once_prints_json_batch(self):
        settings = Settings(batch_size=3)
        generator = OrderGenerator(settings, Catalog(settings))
        output = io.StringIO()
        with redirect_stdout(output):
            GeneratorService(settings, generator, Event()).run(once=True)

        batch = json.loads(output.getvalue())
        self.assertGreaterEqual(len(batch), 1)
        self.assertIn("anomaly_type", batch[0])


if __name__ == "__main__":
    unittest.main()
