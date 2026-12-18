"""Backfill and realtime scheduling; database changes occur only via a port."""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
import logging
from threading import Event
from time import monotonic

from ..config import Settings
from ..generation.catalog import Catalog
from ..generation.orders import Order, OrderGenerator, ORDERS_PER_ID_MINUTE, minute_number
from ..models import OrderItem
from ..repository.base import Repository
from ..retry import RetryPolicy

log = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


class GeneratorService:
    def __init__(
        self, settings: Settings, repository: Repository, stop: Event,
        clock: Callable[[], datetime] = utc_now,
        retry: RetryPolicy | None = None,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.stop = stop
        self.clock = clock
        self.catalog = Catalog(settings)
        self.generator = OrderGenerator(settings, self.catalog)
        self.retry = retry or RetryPolicy(settings, stop)
        self.pending: list[OrderItem] = []
        self.last_seen = 0
        self.cursor = 0
        self.min_time = datetime(2025, 1, 1, tzinfo=UTC)
        self.rows_written = 0
        self.orders_written = 0
        self.batches_written = 0
        self.phase = "init"

    def prepare(self) -> None:
        self.retry.execute(
            lambda: self.repository.prepare(self.catalog, self.settings.model_signature()),
            "initialise schema and dimensions",
        )
        latest = self.retry.execute(self.repository.last_order_id, "read checkpoint")
        now = self.clock()
        if latest is not None:
            self.last_seen = latest
            self.cursor = latest // ORDERS_PER_ID_MINUTE
            log.info("Resume after order_id=%d", latest)
        else:
            self.min_time = self.settings.backfill_start or max(
                now - timedelta(days=self.settings.backfill_days),
                datetime(2025, 1, 1, tzinfo=UTC),
            )
            if self.min_time > now:
                raise ValueError("Backfill start cannot be in the future")
            self.cursor = minute_number(self.min_time)
            log.info("New dataset; historical start %s", self.min_time.isoformat())
        log.info("Catalogue: %d users, %d products, %d cities, %d minutes of day",
                 len(self.catalog.users), len(self.catalog.products),
                 len(self.catalog.cities), len(self.catalog.times))

    def _flush(self) -> None:
        if not self.pending:
            return
        batch = tuple(self.pending)
        self.retry.execute(lambda: self.repository.insert_batch(batch), "insert batch")
        self.pending.clear()
        self.rows_written += len(batch)
        self.orders_written += sum(item.order_item_id % 100 == 1 for item in batch)
        self.batches_written += 1
        if self.phase != "backfill" or self.batches_written % 25 == 0:
            log.info("%s: +%d rows; total=%d orders / %d rows; until %s",
                     self.phase, len(batch), self.orders_written,
                     self.rows_written, batch[-1].timestamp.isoformat())

    @staticmethod
    def _partition(item: OrderItem) -> tuple[int, int]:
        return item.timestamp.year, item.timestamp.month

    def _add(self, order: Order, once: bool) -> bool:
        # Preserve full orders, keep every batch within a UTC monthly partition.
        if self.pending and (
            len(self.pending) + len(order) > self.settings.batch_size
            or self._partition(self.pending[0]) != self._partition(order[0])
        ):
            self._flush()
            if once:
                return False
        self.pending.extend(order)
        self.last_seen = order[0].order_id
        if len(self.pending) >= self.settings.batch_size:
            self._flush()
            if once:
                return False
        return True

    def collect_until(self, cutoff: datetime, once: bool = False) -> None:
        """Only release events whose timestamps are no later than cutoff."""
        final_minute = minute_number(cutoff)
        while self.cursor <= final_minute and not self.stop.is_set():
            for order in self.generator.generate_minute(self.cursor):
                if self.stop.is_set():
                    break
                item = order[0]
                if item.order_id <= self.last_seen or item.timestamp < self.min_time:
                    continue
                if item.timestamp > cutoff:
                    break
                if not self._add(order, once):
                    return
            if self.cursor == final_minute:
                break  # revisit the current minute next tick for later orders
            self.cursor += 1

    def run(self, once: bool = False) -> None:
        try:
            self.prepare()
            initial_cutoff = self.clock()
            # Backfill is bounded by the initial clock snapshot, never by
            # generated future timestamps.
            self.phase = "backfill" if not once else "once"
            tick = monotonic()
            self.collect_until(initial_cutoff, once)
            self._flush()
            log.info("Historical phase done: %d orders, %d rows, %.2fs",
                     self.orders_written, self.rows_written, monotonic() - tick)
            if once or self.stop.is_set():
                return

            self.phase = "realtime"
            log.info("Realtime: poll every %.2fs", self.settings.interval_seconds)
            pending_since: float | None = None
            while not self.stop.is_set():
                self.collect_until(self.clock())
                if self.pending:
                    if pending_since is None:
                        pending_since = monotonic()
                    # Most inserts are multi-row batches; a lone row can wait
                    # for the next order, but no longer than 15 seconds.
                    if len(self.pending) >= 2 or monotonic() - pending_since >= 15:
                        self._flush()
                        pending_since = None
                else:
                    pending_since = None
                self.stop.wait(self.settings.interval_seconds)
            self._flush()  # final pending batch on controlled shutdown
        finally:
            try:
                self.repository.close()
            finally:
                log.info("Generator stopped: %d orders / %d rows / %d inserts",
                         self.orders_written, self.rows_written, self.batches_written)
