from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or not key.strip():
            raise ValueError(f"Invalid .env line: {line!r}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True, slots=True)
class Settings:
    seed: int = 42
    batch_size: int = 100
    interval_seconds: float = 2.0
    customer_count: int = 100
    anomaly_probability: float = 0.015
    spike_probability: float = 0.008
    utc_offset_hours: int = 10

    def __post_init__(self) -> None:
        checks = (
            (0 <= self.seed < 2**64, "seed must be in [0, 2^64)"),
            (1 <= self.batch_size <= 10000, "batch size must be between 1 and 10000"),
            (0.1 <= self.interval_seconds <= 3600, "interval must be between 0.1 and 3600 seconds"),
            (1 <= self.customer_count <= 100000, "customer count must be between 1 and 100000"),
            (0 <= self.anomaly_probability <= 1, "anomaly probability must be between 0 and 1"),
            (0 <= self.spike_probability <= 1, "spike probability must be between 0 and 1"),
            (-12 <= self.utc_offset_hours <= 14, "UTC offset must be between -12 and 14"),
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
        return cls(
            seed=int(get("GENERATOR_SEED", "42")),
            batch_size=int(get("GENERATOR_BATCH_SIZE", "100")),
            interval_seconds=float(get("GENERATOR_INTERVAL_SECONDS", "2")),
            customer_count=int(get("GENERATOR_CUSTOMER_COUNT", "100")),
            anomaly_probability=float(get("GENERATOR_ANOMALY_PROBABILITY", "0.015")),
            spike_probability=float(get("GENERATOR_SPIKE_PROBABILITY", "0.008")),
            utc_offset_hours=int(get("GENERATOR_UTC_OFFSET_HOURS", "10")),
        )
