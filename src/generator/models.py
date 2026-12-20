from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Customer:
    customer_id: int
    city: str
    customer_type: str


@dataclass(frozen=True, slots=True)
class Product:
    product_id: int
    name: str
    category: str
    unit_price: Decimal


@dataclass(frozen=True, slots=True)
class OrderEvent:
    event_id: int
    customer_id: int
    product_id: int
    timestamp: datetime
    quantity: int
    unit_price: Decimal
    discount_percent: int
    total_amount: Decimal
    returned_quantity: int
    shipping_time_minutes: int
    is_anomaly: bool
    anomaly_type: str
