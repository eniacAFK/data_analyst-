"""Порт хранилища: сервис зависит от этого интерфейса, а не от ClickHouse."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from generator.generation.catalog import Catalog
from generator.models import SaleItem, StorageState


class TransientStorageError(Exception):
    """Временная ошибка хранилища (сеть, таймаут, перегрузка): имеет смысл повторить."""


class SalesRepository(Protocol):
    def ping(self) -> None:
        """Проверяет доступность хранилища; при недоступности бросает TransientStorageError."""

    def save_catalog(self, catalog: Catalog) -> None:
        """Записывает справочники. Повторный вызов не создаёт дубликатов."""

    def load_state(self) -> StorageState:
        """Возвращает максимальные идентификаторы и границы уже записанных данных."""

    def save_sales(self, rows: Sequence[SaleItem], dedup_token: str) -> None:
        """Записывает батч одной вставкой.

        Повторный вызов с тем же ``dedup_token`` не должен задваивать данные.
        """

    def close(self) -> None:
        """Освобождает соединения."""
