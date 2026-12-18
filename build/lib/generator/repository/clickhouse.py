from __future__ import annotations

from collections.abc import Sequence
import hashlib
import logging
from typing import Any

from ..config import Settings
from ..generation.catalog import Catalog
from ..models import (
    City, DateDimension, OrderItem, Product, TimeDimension, User, columns, row,
)
from .base import DatasetMismatchError

log = logging.getLogger(__name__)


class ClickHouseRepository:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: Any = None
        self._date_ids: set[int] = set()

    def _conn(self) -> Any:
        if self._client is None:
            try:
                import clickhouse_connect
            except ImportError as exc:
                raise ValueError(
                    "Install the generator and ClickHouse driver: "
                    "py -3 -m pip install -e ."
                ) from exc
            self._client = clickhouse_connect.get_client(
                host=self.settings.clickhouse_host,
                port=self.settings.clickhouse_port,
                database=self.settings.clickhouse_database,
                username=self.settings.clickhouse_user,
                password=self.settings.clickhouse_password,
                connect_timeout=5,
                send_receive_timeout=15,
            )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None

    def _ensure_schema(self) -> None:
        statements = (
            """CREATE TABLE IF NOT EXISTS DIM_USER (
                user_id UInt32, name String, surname String, email String,
                phone String, registration_date Date, user_type LowCardinality(String)
            ) ENGINE = MergeTree ORDER BY user_id
            SETTINGS non_replicated_deduplication_window = 1000""",
            """CREATE TABLE IF NOT EXISTS DIM_PRODUCT (
                product_id UInt32, product_name String, brand LowCardinality(String),
                category LowCardinality(String), car_brand LowCardinality(String),
                car_model LowCardinality(String), article_number String,
                manufacturer LowCardinality(String)
            ) ENGINE = MergeTree ORDER BY product_id
            SETTINGS non_replicated_deduplication_window = 1000""",
            """CREATE TABLE IF NOT EXISTS DIM_CITY (
                city_id UInt32, name String, region LowCardinality(String),
                country LowCardinality(String)
            ) ENGINE = MergeTree ORDER BY city_id
            SETTINGS non_replicated_deduplication_window = 1000""",
            """CREATE TABLE IF NOT EXISTS DIM_DATE (
                date_id UInt32, date Date, day UInt8, month UInt8, year UInt16,
                quarter UInt8, day_of_week UInt8
            ) ENGINE = MergeTree ORDER BY date_id
            SETTINGS non_replicated_deduplication_window = 1000""",
            """CREATE TABLE IF NOT EXISTS DIM_TIME (
                time_id UInt16, hour UInt8, minute UInt8, is_day_time UInt8
            ) ENGINE = MergeTree ORDER BY time_id
            SETTINGS non_replicated_deduplication_window = 1000""",
            """CREATE TABLE IF NOT EXISTS FACT_ORDER (
                order_item_id UInt64, order_id UInt64, user_id UInt32,
                product_id UInt32, city_id UInt32, date_id UInt32, time_id UInt16,
                quantity UInt32, price Decimal(16, 2), discount UInt8,
                total_amount Decimal(16, 2), returned_quantity UInt32,
                time_to_ship_minutes UInt32, timestamp DateTime64(3, 'UTC'),
                is_anomaly UInt8, anomaly_type LowCardinality(String),
                CONSTRAINT positive_quantity CHECK quantity > 0,
                CONSTRAINT valid_discount CHECK discount <= 100,
                CONSTRAINT valid_return CHECK returned_quantity <= quantity
            ) ENGINE = MergeTree
            PARTITION BY toYYYYMM(timestamp)
            ORDER BY (timestamp, order_id, order_item_id)
            SETTINGS non_replicated_deduplication_window = 1000""",
            """CREATE TABLE IF NOT EXISTS GENERATOR_META (
                signature String
            ) ENGINE = MergeTree ORDER BY signature
            SETTINGS non_replicated_deduplication_window = 1000""",
        )
        client = self._conn()
        for statement in statements:
            client.command(statement)

    def _query(self, sql: str) -> list:
        return self._conn().query(sql).result_rows

    def _insert(self, table: str, values: Sequence[tuple],
                names: list[str], token_material: str) -> None:
        if not values:
            return
        token = hashlib.sha256(f"{table}:{token_material}".encode()).hexdigest()
        self._conn().insert(
            table, list(values), column_names=names,
            settings={
                "insert_deduplicate": 1,
                "insert_deduplication_token": token,
                "async_insert": 0,
            },
        )

    def _ensure_dimension(self, table: str, model: type,
                          records: Sequence, key: str) -> None:
        existing = {r[0] for r in self._query(f"SELECT {key} FROM {table}")}
        missing = [record for record in records if getattr(record, key) not in existing]
        for start in range(0, len(missing), 1000):
            part = missing[start:start + 1000]
            values = [row(obj) for obj in part]
            ids = ",".join(str(getattr(obj, key)) for obj in part)
            self._insert(table, values, columns(model), ids)
        log.info("%s: %d new; %d already present", table, len(missing), len(existing))

    def prepare(self, catalog: Catalog, signature: str) -> None:
        self._ensure_schema()
        signatures = {r[0] for r in self._query("SELECT DISTINCT signature FROM GENERATOR_META")}
        if signatures and signatures != {signature}:
            raise DatasetMismatchError(
                "Dataset model differs (seed/rate/catalog/anomalies/timezone). "
                "Use the original settings or create a new database."
            )
        if not signatures:
            if self.last_order_id() is not None:
                raise DatasetMismatchError("FACT_ORDER contains rows but no generator signature")
            self._insert("GENERATOR_META", [(signature,)], ["signature"], signature)
        self._ensure_dimension("DIM_CITY", City, catalog.cities, "city_id")
        self._ensure_dimension("DIM_USER", User, catalog.users, "user_id")
        self._ensure_dimension("DIM_PRODUCT", Product, catalog.products, "product_id")
        self._ensure_dimension("DIM_TIME", TimeDimension, catalog.times, "time_id")
        self._date_ids = {r[0] for r in self._query("SELECT date_id FROM DIM_DATE")}

    def last_order_id(self) -> int | None:
        value = self._query("SELECT maxOrNull(order_id) FROM FACT_ORDER")[0][0]
        return int(value) if value is not None else None

    def insert_batch(self, items: Sequence[OrderItem]) -> None:
        if not items:
            return
        missing = sorted({item.date_id for item in items} - self._date_ids)
        if missing:
            already = {r[0] for r in self._query("SELECT date_id FROM DIM_DATE")}
            self._date_ids.update(already)
            missing = sorted(set(missing) - already)
            if missing:
                dates = [DateDimension.from_id(value) for value in missing]
                self._insert("DIM_DATE", [row(d) for d in dates],
                             columns(DateDimension), ",".join(map(str, missing)))
                self._date_ids.update(missing)
        ids = f"{items[0].order_item_id}:{items[-1].order_item_id}:{len(items)}"
        self._insert("FACT_ORDER", [row(item) for item in items], columns(OrderItem), ids)
