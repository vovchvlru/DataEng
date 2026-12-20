from __future__ import annotations

import random
from decimal import Decimal

from ..config import Settings
from ..models import Customer, Product


_CITIES = (
    ("Владивосток", 18),
    ("Хабаровск", 12),
    ("Уссурийск", 6),
    ("Находка", 5),
    ("Благовещенск", 5),
    ("Иркутск", 8),
    ("Новосибирск", 10),
    ("Москва", 12),
)

_PRODUCTS = (
    ("Масляный фильтр", "Фильтры", "850.00"),
    ("Воздушный фильтр", "Фильтры", "1250.00"),
    ("Тормозные колодки", "Тормозная система", "4200.00"),
    ("Свеча зажигания", "Электрика", "900.00"),
    ("Щётка стеклоочистителя", "Расходники", "700.00"),
    ("Амортизатор", "Подвеска", "6800.00"),
    ("Радиатор охлаждения", "Охлаждение", "9400.00"),
    ("Компрессор кондиционера", "Кондиционирование", "18500.00"),
)


class Catalog:
    def __init__(self, settings: Settings) -> None:
        rng = random.Random(settings.seed)
        self.cities = tuple(city for city, _ in _CITIES)
        self.city_weights = tuple(weight for _, weight in _CITIES)
        self.customers = tuple(
            Customer(
                customer_id,
                rng.choices(self.cities, weights=self.city_weights, k=1)[0],
                "Автосервис" if rng.random() < 0.12 else "Частное лицо",
            )
            for customer_id in range(1, settings.customer_count + 1)
        )
        self.customer_weights = tuple(
            2.5 if customer.customer_type == "Автосервис" else 1.0
            for customer in self.customers
        )
        self.products = tuple(
            Product(product_id, name, category, Decimal(price))
            for product_id, (name, category, price) in enumerate(_PRODUCTS, 1)
        )
