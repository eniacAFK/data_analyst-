"""Точка входа: сборка зависимостей, логирование, обработка сигналов."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading

from generator.config import ConfigError, Settings, load_settings
from generator.generation.catalog import build_catalog
from generator.repository.base import SalesRepository, TransientStorageError
from generator.repository.in_memory import InMemorySalesRepository
from generator.retry import RetryError, RetryPolicy
from generator.service.generator import GeneratorService

logger = logging.getLogger("generator")


def _build_repository(kind: str, settings: Settings) -> SalesRepository:
    if kind == "memory":
        return InMemorySalesRepository()
    # Импорт здесь, чтобы режим memory работал без драйвера ClickHouse.
    from generator.repository.clickhouse import ClickHouseSalesRepository

    return ClickHouseSalesRepository(settings.clickhouse)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Генератор потока продаж интернет-магазина")
    parser.add_argument(
        "--repository",
        choices=("clickhouse", "memory"),
        default="clickhouse",
        help="куда писать данные (по умолчанию clickhouse)",
    )
    parser.add_argument("--once", action="store_true", help="записать один батч и выйти")
    args = parser.parse_args(argv)

    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"Ошибка конфигурации: {exc}", file=sys.stderr)
        return 2

    logging.basicConfig(
        level=settings.generator.log_level,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        stream=sys.stdout,
    )

    stop_event = threading.Event()

    def handle_signal(signum: int, _frame: object) -> None:
        logger.info("Получен сигнал %s, завершаю текущий батч", signal.Signals(signum).name)
        stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    config = settings.generator
    retry = RetryPolicy(
        max_attempts=config.retry_max_attempts,
        base_delay=config.retry_base_delay,
        max_delay=config.retry_max_delay,
        retry_on=(TransientStorageError,),
        sleep=stop_event.wait,  # пауза прерывается сигналом остановки
    )
    service = GeneratorService(
        repository=_build_repository(args.repository, settings),
        catalog=build_catalog(),
        config=config,
        retry=retry,
        stop_event=stop_event,
    )
    logger.info(
        "Старт генератора: хранилище %s, seed %d, таймзона %s",
        args.repository,
        config.seed,
        config.timezone.key,
    )
    try:
        service.run(once=args.once)
    except RetryError as exc:
        logger.error("Хранилище недоступно: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
