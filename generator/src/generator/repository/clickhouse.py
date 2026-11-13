"""Адаптер ClickHouse на clickhouse-connect (HTTP-интерфейс, порт 8123)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import TypeVar

import clickhouse_connect
from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.exceptions import DatabaseError, OperationalError

from generator.config import ClickHouseConfig
from generator.generation.catalog import Catalog
from generator.models import SaleItem, StorageState

from .base import TransientStorageError

logger = logging.getLogger(__name__)

T = TypeVar("T")

_FACT_COLUMNS = [
    "sale_item_id",
    "order_id",
    "product_id",
    "city_id",
    "channel_id",
    "date_id",
    "sale_hour",
    "category",
    "quantity",
    "unit_price",
    "total_amount",
]

# Коды ошибок сервера ClickHouse, при которых повтор имеет смысл:
# таймауты, сетевые сбои, перегрузка, сервер ещё запускается.
_TRANSIENT_CODES = (
    "Code: 159.",  # TIMEOUT_EXCEEDED
    "Code: 202.",  # TOO_MANY_SIMULTANEOUS_QUERIES
    "Code: 203.",  # NO_FREE_CONNECTION
    "Code: 209.",  # SOCKET_TIMEOUT
    "Code: 210.",  # NETWORK_ERROR
    "Code: 241.",  # MEMORY_LIMIT_EXCEEDED
    "Code: 252.",  # TOO_MANY_PARTS
    "Code: 425.",  # SYSTEM_ERROR
)


class ClickHouseSalesRepository:
    """Соединение создаётся лениво, чтобы недоступность БД на старте
    обрабатывалась общей политикой повторов, а не роняла процесс."""

    def __init__(self, config: ClickHouseConfig) -> None:
        self._config = config
        self._client: Client | None = None

    # -- порт -----------------------------------------------------------------

    def ping(self) -> None:
        self._call(lambda client: client.command("SELECT 1"))

    def save_catalog(self, catalog: Catalog) -> None:
        # Справочники — ReplacingMergeTree: повторная вставка тех же ключей
        # схлопывается при слиянии, а читаем мы их с FINAL.
        self._call(
            lambda client: client.insert(
                "dim_products",
                [
                    [p.product_id, p.product_name, p.category, p.base_price]
                    for p in catalog.products
                ],
                column_names=["product_id", "product_name", "category", "base_price"],
            )
        )
        self._call(
            lambda client: client.insert(
                "dim_cities",
                [[c.city_id, c.city_name, c.region] for c in catalog.cities],
                column_names=["city_id", "city_name", "region"],
            )
        )
        self._call(
            lambda client: client.insert(
                "dim_channels",
                [[c.channel_id, c.channel_name] for c in catalog.channels],
                column_names=["channel_id", "channel_name"],
            )
        )

    def load_state(self) -> StorageState:
        row = self._call(
            lambda client: (
                client.query(
                    "SELECT max(sale_item_id), max(order_id), min(date_id), "
                    "max(date_id * 100 + sale_hour), count() FROM fact_sales"
                ).first_row
            )
        )
        max_item, max_order, first_date_id, last_point, count = (int(value) for value in row)
        if count == 0:
            return StorageState()
        return StorageState(
            max_sale_item_id=max_item,
            max_order_id=max_order,
            first_date_id=first_date_id,
            last_date_id=last_point // 100,
            last_hour=last_point % 100,
        )

    def save_sales(self, rows: Sequence[SaleItem], dedup_token: str) -> None:
        data = [
            [
                row.sale_item_id,
                row.order_id,
                row.product_id,
                row.city_id,
                row.channel_id,
                row.date_id,
                row.sale_hour,
                row.category,
                row.quantity,
                row.unit_price,
                row.total_amount,
            ]
            for row in rows
        ]
        # Токен делает повторную отправку батча идемпотентной: сервер
        # отбросит блок с уже виденным токеном — и в fact_sales, и в
        # агрегирующих таблицах, куда пишут Materialized View.
        self._call(
            lambda client: client.insert(
                "fact_sales",
                data,
                column_names=_FACT_COLUMNS,
                settings={
                    "insert_deduplication_token": dedup_token,
                    "deduplicate_blocks_in_dependent_materialized_views": 1,
                },
            )
        )

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    # -- внутреннее -------------------------------------------------------------

    def _connect(self) -> Client:
        if self._client is None:
            self._client = clickhouse_connect.get_client(
                host=self._config.host,
                port=self._config.port,
                username=self._config.user,
                password=self._config.password,
                database=self._config.database,
                connect_timeout=5,
                send_receive_timeout=30,
            )
            logger.info(
                "Подключение к ClickHouse %s:%d, база %s",
                self._config.host,
                self._config.port,
                self._config.database,
            )
        return self._client

    def _call(self, action: Callable[[Client], T]) -> T:
        """Выполняет действие и переводит временные ошибки в TransientStorageError."""
        try:
            return action(self._connect())
        except OperationalError as exc:
            self._reset()
            raise TransientStorageError(str(exc)) from exc
        except DatabaseError as exc:
            if any(code in str(exc) for code in _TRANSIENT_CODES):
                self._reset()
                raise TransientStorageError(str(exc)) from exc
            raise  # ошибка авторизации, схемы или запроса: повтор не поможет
        except (ConnectionError, TimeoutError, OSError) as exc:
            self._reset()
            raise TransientStorageError(str(exc)) from exc

    def _reset(self) -> None:
        """Сбрасывает соединение, чтобы следующая попытка создала его заново."""
        try:
            self.close()
        except Exception:  # noqa: BLE001 - соединение уже может быть мёртвым
            self._client = None
