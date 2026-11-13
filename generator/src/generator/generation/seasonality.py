"""Сезонность спроса: чистые функции времени.

Все множители нормированы так, что их среднее равно 1, поэтому
``GENERATOR_ORDERS_PER_MINUTE`` — это средняя интенсивность за неделю.
"""

from __future__ import annotations

from datetime import date, datetime

# Относительная активность покупателей по часам суток (0..23):
# ночной спад, плавный рост с утра, небольшой обеденный подъём, вечерний пик.
_HOURLY_SHAPE = (
    0.30, 0.22, 0.18, 0.16, 0.18, 0.25,
    0.45, 0.70, 0.95, 1.10, 1.20, 1.30,
    1.40, 1.30, 1.20, 1.15, 1.20, 1.35,
    1.60, 1.90, 2.00, 1.80, 1.30, 0.70,
)  # fmt: skip

# Понедельник..воскресенье: в выходные покупают больше.
_WEEKDAY_SHAPE = (0.92, 0.90, 0.92, 0.95, 1.05, 1.30, 1.25)

_MAX_TREND = 3.0


def _normalized(shape: tuple[float, ...]) -> tuple[float, ...]:
    mean = sum(shape) / len(shape)
    return tuple(value / mean for value in shape)


HOURLY_FACTORS = _normalized(_HOURLY_SHAPE)
WEEKDAY_FACTORS = _normalized(_WEEKDAY_SHAPE)


def diurnal_factor(hour: int) -> float:
    """Суточный множитель для часа 0..23."""
    return HOURLY_FACTORS[hour % 24]


def weekly_factor(at: date | datetime) -> float:
    """Недельный множитель: понедельник = 0 ... воскресенье = 6."""
    return WEEKDAY_FACTORS[at.weekday()]


def trend_factor(day: date, trend_start: date, trend_per_day: float) -> float:
    """Линейный рост спроса от даты первых данных, ограниченный сверху."""
    days = max(0, (day - trend_start).days)
    return min(1.0 + trend_per_day * days, _MAX_TREND)
