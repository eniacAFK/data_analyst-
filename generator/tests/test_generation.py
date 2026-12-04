import random
from datetime import date, datetime

import pytest

from generator.generation.anomalies import AnomalyKind, AnomalyPolicy
from generator.generation.catalog import build_catalog
from generator.generation.orders import (
    IntensityModel,
    OrderGenerator,
    from_date_id,
    poisson,
    to_date_id,
)
from generator.generation.seasonality import (
    HOURLY_FACTORS,
    WEEKDAY_FACTORS,
    diurnal_factor,
    trend_factor,
    weekly_factor,
)


def test_factors_are_normalized():
    assert sum(HOURLY_FACTORS) / 24 == pytest.approx(1.0)
    assert sum(WEEKDAY_FACTORS) / 7 == pytest.approx(1.0)


def test_evening_is_busier_than_night_and_weekend_than_weekday():
    assert diurnal_factor(20) > 5 * diurnal_factor(3)
    assert weekly_factor(date(2026, 11, 14)) > weekly_factor(date(2026, 11, 10))  # сб > вт


def test_trend_grows_and_is_capped():
    start = date(2026, 11, 1)
    assert trend_factor(start, start, 0.01) == 1.0
    assert trend_factor(date(2026, 11, 11), start, 0.01) == pytest.approx(1.1)
    assert trend_factor(date(2030, 1, 1), start, 0.01) == 3.0


def test_date_id_roundtrip():
    assert to_date_id(date(2026, 11, 13)) == 20261113
    assert from_date_id(20261113) == date(2026, 11, 13)


def test_anomalies_are_deterministic_and_rare():
    policy = AnomalyPolicy(seed=42, probability=0.03, strength=3.0)
    hours = [(20260101 + day, hour) for day in range(28) for hour in range(24)]
    found = [policy.decide(d, h) for d, h in hours]
    assert found == [AnomalyPolicy(42, 0.03, 3.0).decide(d, h) for d, h in hours]
    anomalies = [a for a in found if a is not None]
    assert 5 <= len(anomalies) <= 45  # ожидается около 20 из 672 часов
    for anomaly in anomalies:
        if anomaly.kind is AnomalyKind.SPIKE:
            assert anomaly.multiplier >= 2.4
        else:
            assert anomaly.multiplier <= 1 / 3


def test_no_anomalies_when_probability_is_zero():
    policy = AnomalyPolicy(seed=1, probability=0.0, strength=3.0)
    assert all(policy.decide(20261113, hour) is None for hour in range(24))


def test_poisson_mean_is_close_to_lambda():
    rng = random.Random(7)
    for lam in (0.5, 8.0, 400.0):
        mean = sum(poisson(rng, lam) for _ in range(4000)) / 4000
        assert mean == pytest.approx(lam, rel=0.08)
    assert poisson(rng, 0.0) == 0


def test_intensity_combines_factors():
    policy = AnomalyPolicy(seed=1, probability=0.0, strength=3.0)
    model = IntensityModel(60.0, date(2026, 11, 1), 0.0, policy)
    evening = model.rate_per_minute(datetime(2026, 11, 10, 20))
    night = model.rate_per_minute(datetime(2026, 11, 10, 3))
    assert evening == pytest.approx(60.0 * diurnal_factor(20) * weekly_factor(date(2026, 11, 10)))
    assert evening > night


def test_orders_are_consistent_with_catalog():
    catalog = build_catalog()
    products = {p.product_id: p for p in catalog.products}
    generator = OrderGenerator(catalog, next_sale_item_id=101, next_order_id=11)
    rows = generator.generate(random.Random(3), 20261113, 20, orders=300)

    assert [row.sale_item_id for row in rows] == list(range(101, 101 + len(rows)))
    assert {row.order_id for row in rows} == set(range(11, 311))
    city_ids = {c.city_id for c in catalog.cities}
    channel_ids = {c.channel_id for c in catalog.channels}
    by_order: dict[int, list] = {}
    for row in rows:
        product = products[row.product_id]
        assert row.category == product.category
        assert row.city_id in city_ids and row.channel_id in channel_ids
        assert (row.date_id, row.sale_hour) == (20261113, 20)
        assert 1 <= row.quantity <= 3
        assert row.total_amount == row.unit_price * row.quantity
        assert product.base_price * 0 < row.unit_price <= product.base_price * 2
        assert row.unit_price.as_tuple().exponent == -2  # ровно копейки
        by_order.setdefault(row.order_id, []).append(row)
    for items in by_order.values():
        assert 1 <= len(items) <= 4
        assert len({item.product_id for item in items}) == len(items)  # товары не повторяются
        assert len({(item.city_id, item.channel_id) for item in items}) == 1


def test_same_seed_gives_same_orders():
    catalog = build_catalog()
    first = OrderGenerator(catalog).generate(random.Random(5), 20261113, 12, 50)
    second = OrderGenerator(catalog).generate(random.Random(5), 20261113, 12, 50)
    assert first == second


def test_empty_batch_does_not_consume_ids():
    generator = OrderGenerator(build_catalog(), next_sale_item_id=101, next_order_id=11)
    rng = random.Random(5)

    assert generator.generate(rng, 20261113, 12, orders=0) == []

    rows = generator.generate(rng, 20261113, 12, orders=1)
    assert {row.order_id for row in rows} == {11}
    assert rows[0].sale_item_id == 101