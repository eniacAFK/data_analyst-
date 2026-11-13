"""Доменные модели: справочники и строка таблицы фактов."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Product:
    product_id: int
    product_name: str
    category: str
    base_price: Decimal


@dataclass(frozen=True, slots=True)
class City:
    city_id: int
    city_name: str
    region: str


@dataclass(frozen=True, slots=True)
class Channel:
    channel_id: int
    channel_name: str


@dataclass(frozen=True, slots=True)
class SaleItem:
    """Одна товарная позиция в одном заказе — зерно таблицы fact_sales."""

    sale_item_id: int
    order_id: int
    product_id: int
    city_id: int
    channel_id: int
    date_id: int  # YYYYMMDD
    sale_hour: int  # 0..23
    category: str
    quantity: int
    unit_price: Decimal
    total_amount: Decimal


@dataclass(frozen=True, slots=True)
class StorageState:
    """Что уже лежит в хранилище: нужно, чтобы продолжить работу после перезапуска."""

    max_sale_item_id: int = 0
    max_order_id: int = 0
    first_date_id: int | None = None
    last_date_id: int | None = None
    last_hour: int | None = None
