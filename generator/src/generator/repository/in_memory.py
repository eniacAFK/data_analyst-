"""Хранилище в памяти: для тестов и запуска без ClickHouse."""

from __future__ import annotations

from collections.abc import Sequence

from generator.generation.catalog import Catalog
from generator.models import SaleItem, StorageState


class InMemorySalesRepository:
    def __init__(self) -> None:
        self.catalog: Catalog | None = None
        self.rows: list[SaleItem] = []
        self.batches: list[int] = []
        self._tokens: set[str] = set()
        self.closed = False

    def ping(self) -> None:
        return None

    def save_catalog(self, catalog: Catalog) -> None:
        self.catalog = catalog

    def load_state(self) -> StorageState:
        if not self.rows:
            return StorageState()
        last = max(self.rows, key=lambda row: (row.date_id, row.sale_hour))
        return StorageState(
            max_sale_item_id=max(row.sale_item_id for row in self.rows),
            max_order_id=max(row.order_id for row in self.rows),
            first_date_id=min(row.date_id for row in self.rows),
            last_date_id=last.date_id,
            last_hour=last.sale_hour,
        )

    def save_sales(self, rows: Sequence[SaleItem], dedup_token: str) -> None:
        if dedup_token in self._tokens:
            return
        self._tokens.add(dedup_token)
        self.rows.extend(rows)
        self.batches.append(len(rows))

    def close(self) -> None:
        self.closed = True
