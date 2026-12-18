"""Stable synthetic reference data; no real customer contacts or part fitment claims."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import random

from ..config import Settings
from ..models import City, Product, TimeDimension, User


# city, region, relative demand, vehicle-model preference is generated separately.
_CITIES = [
    ("Владивосток", "Приморский край", 18),
    ("Хабаровск", "Хабаровский край", 12),
    ("Уссурийск", "Приморский край", 6),
    ("Находка", "Приморский край", 5),
    ("Благовещенск", "Амурская область", 5),
    ("Южно-Сахалинск", "Сахалинская область", 4),
    ("Иркутск", "Иркутская область", 8),
    ("Новосибирск", "Новосибирская область", 10),
    ("Красноярск", "Красноярский край", 7),
    ("Екатеринбург", "Свердловская область", 7),
    ("Москва", "Москва", 12),
    ("Санкт-Петербург", "Санкт-Петербург", 6),
]

# Each tuple is a plausible make/model pair, not a fitment database.
_CARS = [
    ("Toyota", "Corolla", 13), ("Toyota", "Camry", 10),
    ("Toyota", "RAV4", 9), ("Honda", "Fit", 8),
    ("Honda", "CR-V", 7), ("Nissan", "X-Trail", 8),
    ("Nissan", "Note", 6), ("Mazda", "CX-5", 7),
    ("Hyundai", "Solaris", 8), ("Kia", "Rio", 8),
    ("Lada", "Vesta", 8), ("Volkswagen", "Polo", 6),
]

# category -> (part, price range in RUB, demand weight)
PARTS = [
    ("Фильтры", "Фильтр масляный", 400, 1800, 14),
    ("Фильтры", "Фильтр воздушный", 550, 2400, 9),
    ("Фильтры", "Фильтр салонный", 450, 1800, 8),
    ("Тормозная система", "Колодки тормозные", 1800, 9500, 10),
    ("Тормозная система", "Диск тормозной", 2500, 12500, 5),
    ("Подвеска", "Амортизатор", 3500, 18000, 6),
    ("Подвеска", "Стойка стабилизатора", 800, 4800, 5),
    ("Подвеска", "Шаровая опора", 1000, 6400, 4),
    ("Электрика", "Аккумулятор", 5500, 23000, 4),
    ("Электрика", "Свеча зажигания", 400, 3000, 8),
    ("Электрика", "Лампа фары", 250, 3500, 6),
    ("Охлаждение", "Радиатор охлаждения", 4500, 24000, 2),
    ("Охлаждение", "Термостат", 1000, 6700, 3),
    ("Кондиционирование", "Компрессор кондиционера", 13000, 49000, 1),
    ("Расходники", "Щётка стеклоочистителя", 450, 2300, 8),
    ("Расходники", "Ремень приводной", 850, 6900, 4),
]

# Invented product brands/manufacturers (not real part numbers).
_BRANDS = [
    ("NordLine", "NordLine Parts", 0.88, 1.25),
    ("MotorPeak", "MotorPeak Components", 1.00, 1.00),
    ("AutoVector", "AutoVector Industries", 1.25, 0.78),
]

_MALE = ["Алексей", "Иван", "Дмитрий", "Андрей", "Сергей", "Максим", "Никита", "Артём", "Павел", "Олег", "Михаил", "Владимир", "Александр", "Денис", "Роман", "Евгений"]
_FEMALE = ["Анна", "Елена", "Мария", "Ольга", "Ирина", "Наталья", "Екатерина", "Виктория", "Светлана", "Татьяна", "Юлия", "Дарья"]
_SURNAMES = ["Иванов", "Петров", "Сидоров", "Смирнов", "Кузнецов", "Попов", "Соколов", "Лебедев", "Морозов", "Волков", "Новиков", "Козлов", "Орлов", "Павлов", "Васильев", "Николаев", "Фёдоров", "Алексеев", "Семёнов", "Громов"]


@dataclass(frozen=True, slots=True)
class ProductSpec:
    product: Product
    base_price_cents: int
    popularity: float


@dataclass(frozen=True, slots=True)
class CustomerProfile:
    user: User
    city_id: int
    car_key: tuple[str, str]
    activity: float


class Catalog:
    def __init__(self, settings: Settings) -> None:
        rng = random.Random(settings.seed ^ 0xC4A7A109)
        self.cities = tuple(
            City(i, name, region, "Россия")
            for i, (name, region, _) in enumerate(_CITIES, 1)
        )
        self.city_weights = tuple(weight for _, _, weight in _CITIES)
        self.car_keys = tuple((brand, model) for brand, model, _ in _CARS)
        self.car_weights = tuple(weight for _, _, weight in _CARS)
        self.times = tuple(TimeDimension.from_minute(i) for i in range(1440))

        specs: list[ProductSpec] = []
        self.by_car: dict[tuple[str, str], list[ProductSpec]] = {}
        for car_brand, car_model in self.car_keys:
            key = car_brand, car_model
            self.by_car[key] = []
            for category, name, low, high, popularity in PARTS:
                # The price of the same SKU remains correlated across all purchases.
                base = rng.uniform(low, high)
                for brand, manufacturer, factor, weight in _BRANDS:
                    ident = len(specs) + 1
                    product = Product(
                        ident, f"{name} {car_brand} {car_model}",
                        brand, category, car_brand, car_model,
                        f"SYN-{ident:06d}", manufacturer,
                    )
                    spec = ProductSpec(product, int(round(base * factor / 10) * 1000),
                                       popularity * weight)
                    specs.append(spec)
                    self.by_car[key].append(spec)
        self.specs = tuple(specs)
        self.products = tuple(spec.product for spec in specs)

        profiles: list[CustomerProfile] = []
        # A fixed registration window keeps the reference catalogue stable even
        # when the historical starting date or system clock changes.
        first = date(2020, 1, 1)
        last = date(2024, 12, 31)
        for ident in range(1, settings.user_count + 1):
            female = rng.random() < 0.28
            surname = rng.choice(_SURNAMES) + ("а" if female else "")
            user_type = "Автосервис" if rng.random() < 0.12 else "Частное лицо"
            user = User(
                ident, rng.choice(_FEMALE if female else _MALE), surname,
                f"customer{ident:06d}@example.invalid", f"+7-000-{ident:07d}",
                first + timedelta(days=rng.randrange((last - first).days + 1)),
                user_type,
            )
            profiles.append(CustomerProfile(
                user,
                rng.choices(self.cities, weights=self.city_weights, k=1)[0].city_id,
                rng.choices(self.car_keys, weights=self.car_weights, k=1)[0],
                rng.lognormvariate(0, 0.75) * (2.5 if user_type == "Автосервис" else 1.0),
            ))
        self.profiles = tuple(profiles)
        self.users = tuple(profile.user for profile in profiles)
        # Precompute cumulative weights to make repeated purchases inexpensive.
        total = 0.0
        cumulative = []
        for profile in profiles:
            total += profile.activity
            cumulative.append(total)
        self.customer_weights = tuple(cumulative)

    def choose_customer(self, rng: random.Random) -> CustomerProfile:
        return rng.choices(self.profiles, cum_weights=self.customer_weights, k=1)[0]
