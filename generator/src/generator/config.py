"""Конфигурация из переменных окружения (Twelve-Factor App)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from zoneinfo import ZoneInfo


class ConfigError(ValueError):
    """Некорректное значение переменной окружения."""


def _get(env: Mapping[str, str], name: str, default: str) -> str:
    value = env.get(name, "").strip()
    return value if value else default


def _int(env: Mapping[str, str], name: str, default: int, minimum: int = 0) -> int:
    raw = _get(env, name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name}: ожидалось целое число, получено {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name}: значение должно быть не меньше {minimum}")
    return value


def _float(env: Mapping[str, str], name: str, default: float, minimum: float = 0.0) -> float:
    raw = _get(env, name, str(default))
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name}: ожидалось число, получено {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name}: значение должно быть не меньше {minimum}")
    return value


@dataclass(frozen=True, slots=True)
class ClickHouseConfig:
    host: str
    port: int
    database: str
    user: str
    password: str


@dataclass(frozen=True, slots=True)
class GeneratorConfig:
    interval_seconds: float
    orders_per_minute: float
    seed: int
    backfill_days: int
    batch_size: int
    anomaly_probability: float
    anomaly_strength: float
    trend_per_day: float
    timezone: ZoneInfo
    retry_max_attempts: int
    retry_base_delay: float
    retry_max_delay: float
    log_level: str


@dataclass(frozen=True, slots=True)
class Settings:
    clickhouse: ClickHouseConfig
    generator: GeneratorConfig


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env

    tz_name = _get(env, "GENERATOR_TIMEZONE", "UTC")
    try:
        timezone = ZoneInfo(tz_name)
    except Exception as exc:  # noqa: BLE001 - zoneinfo бросает разные исключения
        raise ConfigError(f"GENERATOR_TIMEZONE: неизвестная таймзона {tz_name!r}") from exc

    probability = _float(env, "GENERATOR_ANOMALY_PROBABILITY", 0.03)
    if probability > 1.0:
        raise ConfigError("GENERATOR_ANOMALY_PROBABILITY: значение должно быть от 0 до 1")

    return Settings(
        clickhouse=ClickHouseConfig(
            host=_get(env, "CLICKHOUSE_HOST", "localhost"),
            port=_int(env, "CLICKHOUSE_PORT", 8123, minimum=1),
            database=_get(env, "CLICKHOUSE_DB", "shop"),
            user=_get(env, "CLICKHOUSE_USER", "default"),
            password=env.get("CLICKHOUSE_PASSWORD", ""),
        ),
        generator=GeneratorConfig(
            interval_seconds=_float(env, "GENERATOR_INTERVAL_SECONDS", 2.0, minimum=0.1),
            orders_per_minute=_float(env, "GENERATOR_ORDERS_PER_MINUTE", 40.0, minimum=0.1),
            seed=_int(env, "GENERATOR_SEED", 42),
            backfill_days=_int(env, "GENERATOR_BACKFILL_DAYS", 14),
            batch_size=_int(env, "GENERATOR_BATCH_SIZE", 20000, minimum=1),
            anomaly_probability=probability,
            anomaly_strength=_float(env, "GENERATOR_ANOMALY_STRENGTH", 3.0, minimum=1.0),
            trend_per_day=_float(env, "GENERATOR_TREND_PER_DAY", 0.01),
            timezone=timezone,
            retry_max_attempts=_int(env, "GENERATOR_RETRY_MAX_ATTEMPTS", 8, minimum=1),
            retry_base_delay=_float(env, "GENERATOR_RETRY_BASE_DELAY", 1.0, minimum=0.01),
            retry_max_delay=_float(env, "GENERATOR_RETRY_MAX_DELAY", 30.0, minimum=0.01),
            log_level=_get(env, "LOG_LEVEL", "INFO").upper(),
        ),
    )
