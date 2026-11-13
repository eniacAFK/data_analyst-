"""Сервисный слой: догрузка истории, цикл реального времени, отказоустойчивость."""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from generator.config import GeneratorConfig
from generator.generation.anomalies import AnomalyPolicy
from generator.generation.catalog import Catalog
from generator.generation.orders import (
    IntensityModel,
    OrderGenerator,
    from_date_id,
    poisson,
    to_date_id,
)
from generator.models import SaleItem, StorageState
from generator.repository.base import SalesRepository
from generator.retry import RetryAborted, RetryError, RetryPolicy

logger = logging.getLogger(__name__)

_MAX_PENDING_ROWS = 200_000
_STATS_PERIOD_SECONDS = 30.0


class GeneratorService:
    def __init__(
        self,
        repository: SalesRepository,
        catalog: Catalog,
        config: GeneratorConfig,
        retry: RetryPolicy,
        stop_event: threading.Event,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._repository = repository
        self._catalog = catalog
        self._config = config
        self._retry = retry
        self._stop = stop_event
        self._clock = clock or (lambda: datetime.now(config.timezone))
        self._monotonic = monotonic
        self._rng = random.Random(config.seed)
        self._anomalies = AnomalyPolicy(
            config.seed, config.anomaly_probability, config.anomaly_strength
        )
        # Батчи, которые не удалось записать: (строки, токен дедупликации).
        self._pending: list[tuple[list[SaleItem], str]] = []
        self._intensity: IntensityModel | None = None
        self._orders: OrderGenerator | None = None
        self._rows_written = 0
        self._batches_written = 0

    # -- публичный интерфейс ----------------------------------------------------

    def run(self, once: bool = False) -> None:
        """Запускает генератор. ``once`` — записать один батч и выйти."""
        try:
            self._prepare()
            if not self._stop.is_set():
                self._realtime_loop(once)
        except RetryAborted:
            logger.info("Остановка во время ожидания хранилища")
        finally:
            self._shutdown()

    # -- этапы ------------------------------------------------------------------

    def _prepare(self) -> None:
        self._retry.execute(self._repository.ping, "проверка хранилища")
        self._retry.execute(
            lambda: self._repository.save_catalog(self._catalog), "запись справочников"
        )
        logger.info(
            "Справочники записаны: товаров %d, городов %d, каналов %d",
            len(self._catalog.products),
            len(self._catalog.cities),
            len(self._catalog.channels),
        )
        state = self._retry.execute(self._repository.load_state, "чтение состояния")
        now = self._clock()
        history_start = now - timedelta(days=self._config.backfill_days)
        trend_start = (
            from_date_id(state.first_date_id) if state.first_date_id else history_start.date()
        )
        self._intensity = IntensityModel(
            self._config.orders_per_minute,
            trend_start,
            self._config.trend_per_day,
            self._anomalies,
        )
        # Идентификаторы продолжаются с максимума в БД, поэтому после
        # перезапуска не пересекаются с уже записанными.
        self._orders = OrderGenerator(
            self._catalog,
            next_sale_item_id=state.max_sale_item_id + 1,
            next_order_id=state.max_order_id + 1,
        )
        self._backfill(state, now, history_start)

    def _backfill(self, state: StorageState, now: datetime, history_start: datetime) -> None:
        """Догружает историю по часам: с начала окна либо с последнего записанного часа."""
        assert self._intensity is not None and self._orders is not None
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        start = history_start.replace(minute=0, second=0, microsecond=0)
        if state.last_date_id is not None and state.last_hour is not None:
            last_day = from_date_id(state.last_date_id)
            last = current_hour.replace(
                year=last_day.year, month=last_day.month, day=last_day.day, hour=state.last_hour
            )
            start = max(start, last + timedelta(hours=1))
        if start > current_hour:
            logger.info("Догрузка истории не требуется")
            return

        logger.info("Догрузка истории с %s по %s", start.isoformat(), now.isoformat())
        buffer: list[SaleItem] = []
        hours = 0
        point = start
        while point <= current_hour and not self._stop.is_set():
            # Текущий, ещё не закончившийся час догружаем пропорционально прошедшему времени.
            fraction = (now - point).total_seconds() / 3600 if point == current_hour else 1.0
            date_id = to_date_id(point.date())
            # Отдельный генератор на каждый час: история воспроизводима при том же seed.
            rng = random.Random(f"{self._config.seed}:{date_id}:{point.hour}")
            count = poisson(rng, self._intensity.rate_per_minute(point) * 60 * fraction)
            buffer.extend(self._orders.generate(rng, date_id, point.hour, count))
            if len(buffer) >= self._config.batch_size:
                self._write(buffer)
                buffer = []
            hours += 1
            point += timedelta(hours=1)
        if buffer:
            self._write(buffer)
        logger.info("История догружена: часов %d, строк %d", hours, self._rows_written)

    def _realtime_loop(self, once: bool) -> None:
        assert self._intensity is not None and self._orders is not None
        logger.info(
            "Генерация в реальном времени: интервал %.1f с, в среднем %.1f заказов/мин",
            self._config.interval_seconds,
            self._config.orders_per_minute,
        )
        last_tick = self._monotonic()
        last_stats = last_tick
        while not self._stop.is_set():
            if self._stop.wait(self._config.interval_seconds):
                break
            tick = self._monotonic()
            elapsed = tick - last_tick
            last_tick = tick

            now = self._clock()
            expected = self._intensity.rate_per_minute(now) / 60 * elapsed
            count = poisson(self._rng, expected)
            rows = self._orders.generate(self._rng, to_date_id(now.date()), now.hour, count)
            if rows or self._pending:
                self._write(rows)

            if tick - last_stats >= _STATS_PERIOD_SECONDS:
                last_stats = tick
                logger.info(
                    "Записано батчей %d, строк %d; интенсивность %.1f заказов/мин%s",
                    self._batches_written,
                    self._rows_written,
                    self._intensity.rate_per_minute(now),
                    self._anomaly_note(now),
                )
            if once:
                break

    def _shutdown(self) -> None:
        if self._pending:
            logger.info("Попытка записать отложенные батчи перед остановкой")
            self._flush_pending(final=True)
        if self._pending:
            lost = sum(len(rows) for rows, _ in self._pending)
            logger.error("Не удалось записать %d строк: хранилище недоступно", lost)
        self._repository.close()
        logger.info(
            "Генератор остановлен корректно: батчей %d, строк %d",
            self._batches_written,
            self._rows_written,
        )

    # -- запись -----------------------------------------------------------------

    def _write(self, rows: list[SaleItem]) -> None:
        """Ставит батч в очередь и пытается записать всё накопленное."""
        if rows:
            # Токен зависит только от содержимого батча, поэтому при повторной
            # отправке он тот же и сервер отбросит дубликат.
            token = f"{rows[0].sale_item_id}-{rows[-1].sale_item_id}"
            self._pending.append((rows, token))
        self._flush_pending()
        self._trim_pending()

    def _flush_pending(self, final: bool = False) -> None:
        while self._pending:
            rows, token = self._pending[0]

            def save(rows: list[SaleItem] = rows, token: str = token) -> None:
                self._repository.save_sales(rows, token)

            try:
                if final:
                    save()  # одна попытка без ожиданий: процесс завершается
                else:
                    self._retry.execute(save, "запись батча")
            except RetryError as exc:
                logger.error("%s; батч из %d строк отложен", exc, len(rows))
                return
            except RetryAborted:
                return
            except Exception as exc:  # noqa: BLE001
                if final:
                    logger.error("Запись при остановке не удалась: %s", exc)
                    return
                raise
            self._pending.pop(0)
            self._rows_written += len(rows)
            self._batches_written += 1
            logger.debug("Записан батч: %d строк, токен %s", len(rows), token)

    def _trim_pending(self) -> None:
        """Ограничивает память: при долгой недоступности БД старые батчи отбрасываются."""
        total = sum(len(rows) for rows, _ in self._pending)
        while self._pending and total > _MAX_PENDING_ROWS:
            rows, _ = self._pending.pop(0)
            total -= len(rows)
            logger.error("Очередь переполнена: отброшен батч из %d строк", len(rows))

    def _anomaly_note(self, now: datetime) -> str:
        anomaly = self._anomalies.decide(to_date_id(now.date()), now.hour)
        if anomaly is None:
            return ""
        return f" (аномалия: {anomaly.kind.value}, x{anomaly.multiplier:.2f})"
