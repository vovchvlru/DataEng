"""Domain entities. Field names follow the supplied star schema."""
from __future__ import annotations

from dataclasses import astuple, dataclass, fields
from datetime import date, datetime
from decimal import Decimal
from typing import TypeVar


@dataclass(frozen=True, slots=True)
class User:
    user_id: int
    name: str
    surname: str
    email: str
    phone: str
    registration_date: date
    user_type: str


@dataclass(frozen=True, slots=True)
class Product:
    product_id: int
    product_name: str
    brand: str
    category: str
    car_brand: str
    car_model: str
    article_number: str
    manufacturer: str


@dataclass(frozen=True, slots=True)
class City:
    city_id: int
    name: str
    region: str
    country: str


@dataclass(frozen=True, slots=True)
class DateDimension:
    date_id: int
    date: date
    day: int
    month: int
    year: int
    quarter: int
    day_of_week: int

    @classmethod
    def from_date(cls, value: date) -> DateDimension:
        return cls(
            value.year * 10000 + value.month * 100 + value.day,
            value, value.day, value.month, value.year,
            (value.month - 1) // 3 + 1, value.isoweekday(),
        )

    @classmethod
    def from_id(cls, value: int) -> DateDimension:
        year, rest = divmod(value, 10000)
        month, day = divmod(rest, 100)
        return cls.from_date(date(year, month, day))


@dataclass(frozen=True, slots=True)
class TimeDimension:
    time_id: int
    hour: int
    minute: int
    is_day_time: bool

    @classmethod
    def from_minute(cls, minute: int) -> TimeDimension:
        hour, minute_of_hour = divmod(minute, 60)
        return cls(minute, hour, minute_of_hour, 8 <= hour < 20)


@dataclass(frozen=True, slots=True)
class OrderItem:
    order_item_id: int
    order_id: int
    user_id: int
    product_id: int
    city_id: int
    date_id: int
    time_id: int
    quantity: int
    price: Decimal
    discount: int
    total_amount: Decimal
    returned_quantity: int
    time_to_ship_minutes: int
    timestamp: datetime
    is_anomaly: bool
    anomaly_type: str


T = TypeVar("T")


def columns(model: type[T]) -> list[str]:
    return [field.name for field in fields(model)]


def row(model: T) -> tuple:
    return astuple(model)
