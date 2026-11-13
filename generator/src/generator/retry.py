"""Повторные попытки с экспоненциальным backoff и джиттером."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from typing import TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class RetryError(Exception):
    """Все попытки исчерпаны."""


class RetryAborted(Exception):
    """Ожидание прервано: сервис останавливается."""


class RetryPolicy:
    """Повторяет действие только при ошибках из ``retry_on``.

    Остальные исключения (ошибка авторизации, синтаксиса, схемы) пробрасываются
    сразу: повтор их не исправит.

    ``sleep`` получает паузу в секундах и возвращает True, если пришёл сигнал
    остановки, — тогда повторы прекращаются.
    """

    def __init__(
        self,
        max_attempts: int,
        base_delay: float,
        max_delay: float,
        retry_on: tuple[type[BaseException], ...],
        backoff_factor: float = 2.0,
        jitter: float = 0.1,
        sleep: Callable[[float], bool | None] = time.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self._max_attempts = max_attempts
        self._base_delay = base_delay
        self._max_delay = max_delay
        self._retry_on = retry_on
        self._backoff_factor = backoff_factor
        self._jitter = jitter
        self._sleep = sleep
        self._rng = rng or random.Random()

    def execute(self, fn: Callable[[], T], what: str = "действие") -> T:
        attempt = 0
        while True:
            try:
                return fn()
            except self._retry_on as exc:
                attempt += 1
                if attempt >= self._max_attempts:
                    raise RetryError(
                        f"{what}: не удалось после {self._max_attempts} попыток"
                    ) from exc
                delay = self.backoff_delay(attempt)
                logger.warning(
                    "%s: сбой попытки %d/%d (%s); повтор через %.2f с",
                    what,
                    attempt,
                    self._max_attempts,
                    exc,
                    delay,
                )
                if self._sleep(delay):
                    raise RetryAborted(f"{what}: прервано сигналом остановки") from exc

    def backoff_delay(self, attempt: int) -> float:
        base = self._base_delay * (self._backoff_factor ** (attempt - 1))
        capped = min(base, self._max_delay)
        return capped * (1.0 + self._rng.uniform(-self._jitter, self._jitter))
