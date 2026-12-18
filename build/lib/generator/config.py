"""Validated environment configuration (no third-party dependencies)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Read simple KEY=VALUE lines; process environment takes precedence."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not key.strip():
            raise ValueError(f"Invalid .env line: {line!r}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def parse_datetime(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("GENERATOR_BACKFILL_START must include a UTC offset")
    return dt.astimezone(UTC)


@dataclass(frozen=True)
class Settings:
    seed: int = 42
    base_orders_per_minute: float = 12.0
    interval_seconds: float = 2.0
    batch_size: int = 1000
    backfill_days: int = 30
    backfill_start: datetime | None = None
    user_count: int = 3000
    utc_offset_hours: int = 10
    anomaly_probability: float = 0.015
    spike_probability: float = 0.008
    retry_attempts: int = 8
    retry_base_delay: float = 0.5
    retry_max_delay: float = 15.0
    clickhouse_host: str = "localhost"
    clickhouse_port: int = 8123
    clickhouse_database: str = "autoparts"
    clickhouse_user: str = "default"
    clickhouse_password: str = ""

    def __post_init__(self) -> None:
        checks = (
            (0 <= self.seed < 2**64, "seed must be in [0, 2^64)"),
            (0 < self.base_orders_per_minute <= 200, "rate must be in (0, 200]"),
            (0.25 <= self.interval_seconds <= 60, "interval must be 0.25–60 s"),
            (10 <= self.batch_size <= 10000, "batch size must be 10–10000 rows"),
            (0 <= self.backfill_days <= 3650, "backfill days must be 0–3650"),
            (100 <= self.user_count <= 100000, "user count must be 100–100000"),
            (-12 <= self.utc_offset_hours <= 14, "UTC offset must be -12..14"),
            (0 <= self.anomaly_probability <= 1, "anomaly probability must be 0..1"),
            (0 <= self.spike_probability <= 1, "spike probability must be 0..1"),
            (1 <= self.retry_attempts <= 100, "retry attempts must be 1..100"),
            (0 < self.retry_base_delay <= self.retry_max_delay <= 120, "bad retry delays"),
            (1 <= self.clickhouse_port <= 65535, "invalid ClickHouse port"),
            (bool(self.clickhouse_database) and self.clickhouse_database.isascii()
             and self.clickhouse_database.replace("_", "a").isalnum()
             and not self.clickhouse_database[0].isdigit(), "invalid database name"),
            (self.backfill_start is None or (
                self.backfill_start.tzinfo is not None
                and self.backfill_start >= datetime(2025, 1, 1, tzinfo=UTC)
            ), "backfill start must be timezone aware and >= 2025-01-01 UTC"),
        )
        for valid, message in checks:
            if not valid:
                raise ValueError(message)

    @property
    def local_tz(self) -> timezone:
        return timezone(timedelta(hours=self.utc_offset_hours))

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv()
        get = os.environ.get
        start = get("GENERATOR_BACKFILL_START", "").strip()
        return cls(
            seed=int(get("GENERATOR_SEED", "42")),
            base_orders_per_minute=float(get("GENERATOR_ORDERS_PER_MINUTE", "12")),
            interval_seconds=float(get("GENERATOR_INTERVAL_SECONDS", "2")),
            batch_size=int(get("GENERATOR_BATCH_SIZE", "1000")),
            backfill_days=int(get("GENERATOR_BACKFILL_DAYS", "30")),
            backfill_start=parse_datetime(start) if start else None,
            user_count=int(get("GENERATOR_USER_COUNT", "3000")),
            utc_offset_hours=int(get("GENERATOR_UTC_OFFSET_HOURS", "10")),
            anomaly_probability=float(get("GENERATOR_ANOMALY_PROBABILITY", "0.015")),
            spike_probability=float(get("GENERATOR_SPIKE_PROBABILITY", "0.008")),
            retry_attempts=int(get("GENERATOR_RETRY_ATTEMPTS", "8")),
            retry_base_delay=float(get("GENERATOR_RETRY_BASE_SECONDS", "0.5")),
            retry_max_delay=float(get("GENERATOR_RETRY_MAX_SECONDS", "15")),
            clickhouse_host=get("CLICKHOUSE_HOST", "localhost"),
            clickhouse_port=int(get("CLICKHOUSE_PORT", "8123")),
            clickhouse_database=get("CLICKHOUSE_DATABASE", "autoparts"),
            clickhouse_user=get("CLICKHOUSE_USER", "default"),
            clickhouse_password=get("CLICKHOUSE_PASSWORD", ""),
        )

    def model_signature(self) -> str:
        """Parameters that determine IDs/content; operational settings can vary."""
        import hashlib
        import json
        profile = [
            "autoparts-v1", self.seed, self.base_orders_per_minute,
            self.user_count, self.utc_offset_hours, self.anomaly_probability,
            self.spike_probability,
        ]
        return hashlib.sha256(json.dumps(profile).encode()).hexdigest()
