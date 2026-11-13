import threading
from datetime import UTC, datetime, timedelta

import pytest

from generator.config import ConfigError, load_settings
from generator.generation.catalog import build_catalog
from generator.repository.base import TransientStorageError
from generator.repository.in_memory import InMemorySalesRepository
from generator.retry import RetryAborted, RetryError, RetryPolicy
from generator.service.generator import GeneratorService

NOW = datetime(2026, 11, 13, 15, 30, tzinfo=UTC)


class FakeTime:
    """Управляемые часы: каждый вызов wait сдвигает время на длину паузы."""

    def __init__(self, stop: threading.Event, now: datetime = NOW, max_waits: int = 3):
        self.stop = stop
        self.now = now
        self.seconds = 0.0
        self.waits: list[float] = []
        self.max_waits = max_waits

    def clock(self) -> datetime:
        return self.now + timedelta(seconds=self.seconds)

    def monotonic(self) -> float:
        return self.seconds

    def wait(self, delay: float) -> bool:
        self.waits.append(delay)
        self.seconds += delay
        if len(self.waits) >= self.max_waits:
            self.stop.set()
        return False


def make_service(repository, env=None, max_waits=3, now=NOW):
    settings = load_settings(
        {"GENERATOR_BACKFILL_DAYS": "2", "GENERATOR_BATCH_SIZE": "5000", **(env or {})}
    )
    stop = threading.Event()
    fake = FakeTime(stop, now=now, max_waits=max_waits)
    stop.wait = fake.wait  # type: ignore[method-assign]
    retry = RetryPolicy(
        max_attempts=3,
        base_delay=0.5,
        max_delay=2.0,
        retry_on=(TransientStorageError,),
        sleep=lambda delay: False,
    )
    service = GeneratorService(
        repository,
        build_catalog(),
        settings.generator,
        retry,
        stop,
        clock=fake.clock,
        monotonic=fake.monotonic,
    )
    return service, fake


def test_backfill_then_realtime_writes_batches():
    repository = InMemorySalesRepository()
    service, _ = make_service(repository)
    service.run()

    assert repository.catalog is not None
    assert repository.closed
    hours = {(row.date_id, row.sale_hour) for row in repository.rows}
    assert (20261111, 15) in hours and (20261113, 15) in hours
    assert len(hours) == 49  # 48 полных часов истории + текущий
    assert all(size > 1 for size in repository.batches[:-3])  # история пишется пачками
    ids = [row.sale_item_id for row in repository.rows]
    assert ids == list(range(1, len(ids) + 1))


def test_restart_continues_ids_and_does_not_repeat_history():
    repository = InMemorySalesRepository()
    make_service(repository)[0].run()
    rows_before = len(repository.rows)
    max_order = max(row.order_id for row in repository.rows)

    later = NOW + timedelta(hours=3)
    make_service(repository, now=later)[0].run()

    ids = [row.sale_item_id for row in repository.rows]
    assert len(ids) == len(set(ids))
    new_rows = repository.rows[rows_before:]
    assert min(row.order_id for row in new_rows) == max_order + 1
    # Догружаются только часы после последнего записанного (15-й): 16, 17, 18.
    assert {row.sale_hour for row in new_rows if row.date_id == 20261113} == {16, 17, 18}


def test_same_seed_reproduces_history():
    first, second = InMemorySalesRepository(), InMemorySalesRepository()
    make_service(first, max_waits=1)[0].run()
    make_service(second, max_waits=1)[0].run()
    assert first.rows == second.rows


def test_once_writes_single_realtime_tick():
    repository = InMemorySalesRepository()
    service, fake = make_service(repository, {"GENERATOR_BACKFILL_DAYS": "0"}, max_waits=99)
    service.run(once=True)
    assert len(fake.waits) == 1


class FlakyRepository(InMemorySalesRepository):
    def __init__(self, failures: int):
        super().__init__()
        self.failures = failures
        self.attempts = 0

    def save_sales(self, rows, dedup_token):
        self.attempts += 1
        if self.failures > 0:
            self.failures -= 1
            raise TransientStorageError("нет соединения")
        super().save_sales(rows, dedup_token)


def test_transient_failures_are_retried_without_duplicates():
    repository = FlakyRepository(failures=2)
    make_service(repository, max_waits=1)[0].run()
    ids = [row.sale_item_id for row in repository.rows]
    assert ids and len(ids) == len(set(ids))
    assert repository.attempts > len(repository.batches)


def test_batch_is_kept_when_storage_stays_down():
    repository = FlakyRepository(failures=4)  # первая запись исчерпает 3 попытки
    make_service(repository, max_waits=1)[0].run()
    ids = [row.sale_item_id for row in repository.rows]
    assert ids == list(range(1, len(ids) + 1))  # отложенный батч записан позже, без потерь


def test_retry_policy_backoff_and_errors():
    delays: list[float] = []
    policy = RetryPolicy(4, 1.0, 5.0, (TransientStorageError,), jitter=0.0, sleep=delays.append)

    def always_fail():
        raise TransientStorageError("down")

    with pytest.raises(RetryError):
        policy.execute(always_fail)
    assert delays == [1.0, 2.0, 4.0]
    assert policy.backoff_delay(10) == 5.0  # упирается в max_delay

    def not_retryable():
        raise PermissionError("auth")

    with pytest.raises(PermissionError):
        policy.execute(not_retryable)

    aborting = RetryPolicy(4, 1.0, 5.0, (TransientStorageError,), sleep=lambda delay: True)
    with pytest.raises(RetryAborted):
        aborting.execute(always_fail)


def test_config_validation():
    assert load_settings({}).generator.seed == 42
    with pytest.raises(ConfigError):
        load_settings({"GENERATOR_INTERVAL_SECONDS": "abc"})
    with pytest.raises(ConfigError):
        load_settings({"GENERATOR_ANOMALY_PROBABILITY": "1.5"})
    with pytest.raises(ConfigError):
        load_settings({"GENERATOR_TIMEZONE": "Mars/Olympus"})
