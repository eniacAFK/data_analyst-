"""Генерация заказов: интенсивность потока и состав корзины."""

from __future__ import annotations

import math
import random
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from itertools import accumulate

from generator.models import SaleItem

from .anomalies import AnomalyPolicy
from .catalog import Catalog
from .seasonality import diurnal_factor, trend_factor, weekly_factor

_CENT = Decimal("0.01")

# Сколько позиций в заказе и сколько штук в позиции (значение, вес).
_ITEMS_IN_ORDER = ((1, 55.0), (2, 28.0), (3, 12.0), (4, 5.0))
_QUANTITY = ((1, 85.0), (2, 12.0), (3, 3.0))
# Цена продажи относительно базовой: чаще всего без изменений, иногда акция.
_PRICE_FACTORS = (
    (Decimal("1.00"), 70.0),
    (Decimal("0.95"), 12.0),
    (Decimal("0.90"), 10.0),
    (Decimal("0.80"), 5.0),
    (Decimal("1.05"), 3.0),
)


def to_date_id(day: date) -> int:
    return day.year * 10000 + day.month * 100 + day.day


def from_date_id(date_id: int) -> date:
    return date(date_id // 10000, date_id // 100 % 100, date_id % 100)


def poisson(rng: random.Random, lam: float) -> int:
    """Случайное число событий при среднем ``lam``."""
    if lam <= 0:
        return 0
    if lam > 50:
        # Для больших lam распределение Пуассона близко к нормальному.
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    threshold = math.exp(-lam)
    count = 0
    product = rng.random()
    while product > threshold:
        count += 1
        product *= rng.random()
    return count


class IntensityModel:
    """Интенсивность потока заказов в минуту для заданного момента времени."""

    def __init__(
        self,
        orders_per_minute: float,
        trend_start: date,
        trend_per_day: float,
        anomaly_policy: AnomalyPolicy,
    ) -> None:
        self._base = orders_per_minute
        self._trend_start = trend_start
        self._trend_per_day = trend_per_day
        self._anomalies = anomaly_policy

    def rate_per_minute(self, at: datetime) -> float:
        day = at.date()
        return (
            self._base
            * diurnal_factor(at.hour)
            * weekly_factor(day)
            * trend_factor(day, self._trend_start, self._trend_per_day)
            * self._anomalies.multiplier(to_date_id(day), at.hour)
        )


class _Weighted:
    """Выбор значения с весами по заранее посчитанным накопленным суммам."""

    def __init__(self, pairs: tuple[tuple[object, float], ...]) -> None:
        self._values = [value for value, _ in pairs]
        self._cum_weights = list(accumulate(weight for _, weight in pairs))

    def pick(self, rng: random.Random):  # noqa: ANN201 - тип зависит от содержимого
        return rng.choices(self._values, cum_weights=self._cum_weights, k=1)[0]


class OrderGenerator:
    """Собирает заказы из справочников и выдаёт строки таблицы фактов."""

    def __init__(self, catalog: Catalog, next_sale_item_id: int = 1, next_order_id: int = 1):
        self._products = list(catalog.products)
        self._product_weights = list(catalog.product_weights)
        self._cities = _Weighted(tuple(zip(catalog.cities, catalog.city_weights, strict=True)))
        self._channels = _Weighted(
            tuple(zip(catalog.channels, catalog.channel_weights, strict=True))
        )
        self._items_in_order = _Weighted(_ITEMS_IN_ORDER)
        self._quantity = _Weighted(_QUANTITY)
        self._price_factor = _Weighted(_PRICE_FACTORS)
        self._next_sale_item_id = next_sale_item_id
        self._next_order_id = next_order_id

    def generate(self, rng: random.Random, date_id: int, hour: int, orders: int) -> list[SaleItem]:
        """Генерирует ``orders`` заказов, оформленных в указанный час."""
        rows: list[SaleItem] = []
        for _ in range(orders):
            order_id = self._next_order_id
            self._next_order_id += 1
            city = self._cities.pick(rng)
            channel = self._channels.pick(rng)
            for product in self._pick_products(rng, self._items_in_order.pick(rng)):
                quantity = self._quantity.pick(rng)
                unit_price = (product.base_price * self._price_factor.pick(rng)).quantize(
                    _CENT, rounding=ROUND_HALF_UP
                )
                rows.append(
                    SaleItem(
                        sale_item_id=self._next_sale_item_id,
                        order_id=order_id,
                        product_id=product.product_id,
                        city_id=city.city_id,
                        channel_id=channel.channel_id,
                        date_id=date_id,
                        sale_hour=hour,
                        category=product.category,
                        quantity=quantity,
                        unit_price=unit_price,
                        total_amount=unit_price * quantity,
                    )
                )
                self._next_sale_item_id += 1
        return rows

    def _pick_products(self, rng: random.Random, count: int) -> list:
        """Выбирает ``count`` разных товаров с учётом популярности."""
        chosen: dict[int, object] = {}
        while len(chosen) < count:
            product = rng.choices(self._products, weights=self._product_weights, k=1)[0]
            chosen.setdefault(product.product_id, product)
        return list(chosen.values())
