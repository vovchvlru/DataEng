from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from ..generation.catalog import Catalog
from ..models import OrderItem


class DatasetMismatchError(ValueError):
    """Existing dataset was generated with a different model configuration."""


class Repository(Protocol):
    def prepare(self, catalog: Catalog, signature: str) -> None: ...
    def last_order_id(self) -> int | None: ...
    def insert_batch(self, items: Sequence[OrderItem]) -> None: ...
    def close(self) -> None: ...
