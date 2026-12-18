from __future__ import annotations

from collections.abc import Sequence

from ..generation.catalog import Catalog
from ..models import DateDimension, OrderItem
from .base import DatasetMismatchError


class MemoryRepository:
    """In-memory test/demo backend; do not use as a persistent storage."""

    def __init__(self) -> None:
        self.catalog: Catalog | None = None
        self.signature: str | None = None
        self.dates: dict[int, DateDimension] = {}
        self.items: dict[int, OrderItem] = {}
        self.batches: list[int] = []
        self._last: int | None = None

    def prepare(self, catalog: Catalog, signature: str) -> None:
        if self.signature is not None and self.signature != signature:
            raise DatasetMismatchError("Different simulation settings for existing dataset")
        self.catalog = catalog
        self.signature = signature

    def last_order_id(self) -> int | None:
        return self._last

    def insert_batch(self, items: Sequence[OrderItem]) -> None:
        if not items:
            return
        for item in items:
            old = self.items.get(item.order_item_id)
            if old is not None and old != item:
                raise ValueError(f"Conflicting item ID {item.order_item_id}")
            self.items[item.order_item_id] = item
            self.dates.setdefault(item.date_id, DateDimension.from_id(item.date_id))
            self._last = max(self._last or 0, item.order_id)
        self.batches.append(len(items))

    def close(self) -> None:
        pass
