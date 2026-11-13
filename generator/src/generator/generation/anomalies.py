"""Аномалии покупательской активности.

Аномалия — это свойство часа: в «аномальный» час поток заказов резко растёт
(всплеск, например вирусная реклама) или падает (сбой оплаты, недоступность
сайта). Решение — детерминированная функция от (seed, дата, час), поэтому
историческая догрузка и работа в реальном времени дают одинаковую картину,
а перезапуск генератора её не меняет.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum


class AnomalyKind(StrEnum):
    SPIKE = "spike"
    DROP = "drop"


@dataclass(frozen=True, slots=True)
class Anomaly:
    kind: AnomalyKind
    multiplier: float


_SPIKE_SHARE = 0.6  # доля всплесков среди аномалий, остальное — провалы


class AnomalyPolicy:
    def __init__(self, seed: int, probability: float, strength: float) -> None:
        self._seed = seed
        self._probability = probability
        self._strength = strength

    def decide(self, date_id: int, hour: int) -> Anomaly | None:
        """Возвращает аномалию для часа или None."""
        roll, kind_roll, size_roll = self._uniforms(date_id, hour)
        if roll >= self._probability:
            return None
        if kind_roll < _SPIKE_SHARE:
            # Всплеск: поток вырастает в 0.8..1.3 от strength раз.
            return Anomaly(AnomalyKind.SPIKE, self._strength * (0.8 + 0.5 * size_roll))
        # Провал: поток падает в strength..2*strength раз.
        return Anomaly(AnomalyKind.DROP, 1.0 / (self._strength * (1.0 + size_roll)))

    def multiplier(self, date_id: int, hour: int) -> float:
        anomaly = self.decide(date_id, hour)
        return anomaly.multiplier if anomaly else 1.0

    def _uniforms(self, date_id: int, hour: int) -> tuple[float, float, float]:
        digest = hashlib.sha256(f"{self._seed}:{date_id}:{hour}".encode()).digest()
        scale = float(2**32)
        return (
            int.from_bytes(digest[0:4], "big") / scale,
            int.from_bytes(digest[4:8], "big") / scale,
            int.from_bytes(digest[8:12], "big") / scale,
        )
