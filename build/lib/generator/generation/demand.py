"""Time-dependent intensity and category demand, parameterised for testing."""
from __future__ import annotations

from datetime import datetime
import math
import random

from ..config import Settings


HOURLY = (
    .30, .20, .14, .12, .12, .18, .35, .58,
    .80, 1.05, 1.20, 1.27, 1.30, 1.33, 1.35, 1.38,
    1.43, 1.55, 1.70, 1.80, 1.65, 1.30, .85, .50,
)
WEEKDAY = (1.04, 1.02, 1.02, 1.05, 1.12, .88, .78)


def trend_multiplier(local: datetime) -> float:
    """Illustrative long-term +35% yearly growth with sensible bounds."""
    years = (local.date().toordinal() - datetime(2025, 1, 1).date().toordinal()) / 365.25
    return max(.7, min(2.5, 1.0 + .35 * years))


def category_multiplier(category: str, month: int) -> float:
    if category == "Электрика" and month in (11, 12, 1, 2):
        return 2.0
    if category == "Подвеска" and month in (3, 4, 5):
        return 1.60
    if category in ("Охлаждение", "Кондиционирование") and month in (6, 7, 8):
        return 2.8
    if category == "Расходники" and month in (9, 10, 11):
        return 1.7
    if category == "Фильтры" and month in (4, 5, 9, 10):
        return 1.3
    return 1.0


def demand_spike(at: datetime, settings: Settings) -> bool:
    # Independent RNG per UTC hour: a surge lasts one whole hour.
    hour_index = int(at.timestamp()) // 3600
    rng = random.Random((hour_index * 0x9E3779B97F4A7C15) ^ settings.seed ^ 0x5F1CE)
    return rng.random() < settings.spike_probability


def expected_orders(at: datetime, settings: Settings, spike: bool = False) -> float:
    local = at.astimezone(settings.local_tz)
    return (
        settings.base_orders_per_minute * HOURLY[local.hour]
        * WEEKDAY[local.weekday()] * trend_multiplier(local)
        * (3.0 if spike else 1.0)
    )


def poisson(rate: float, rng: random.Random) -> int:
    """Exact Poisson sampling; split large lambdas to avoid exp underflow."""
    total = 0
    while rate > 0:
        part = min(rate, 25.0)
        rate -= part
        threshold = math.exp(-part)
        product = 1.0
        count = -1
        while product > threshold:
            count += 1
            product *= rng.random()
        total += count
    return total
