-- Схема «звезда» для анализа продаж интернет-магазина одежды.
-- Скрипт выполняется автоматически при первом старте контейнера ClickHouse
-- (каталог /docker-entrypoint-initdb.d) в базе из переменной CLICKHOUSE_DB.

-- ---------------------------------------------------------------------------
-- Справочники. ReplacingMergeTree: повторная вставка той же строки при
-- перезапуске генератора не создаёт дубликатов (ключ дедупликации = ORDER BY).
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS dim_products
(
    product_id   UInt32,
    product_name String,
    category     LowCardinality(String),
    base_price   Decimal(10, 2)
)
ENGINE = ReplacingMergeTree
ORDER BY product_id;

CREATE TABLE IF NOT EXISTS dim_cities
(
    city_id   UInt16,
    city_name String,
    region    LowCardinality(String)
)
ENGINE = ReplacingMergeTree
ORDER BY city_id;

CREATE TABLE IF NOT EXISTS dim_channels
(
    channel_id   UInt8,
    channel_name String
)
ENGINE = ReplacingMergeTree
ORDER BY channel_id;

-- Номинальный справочник дат. date_id имеет вид YYYYMMDD (например, 20261113).
CREATE TABLE IF NOT EXISTS dim_date
(
    date_id     UInt32,
    date        Date,
    month       UInt8,
    day_of_week UInt8 -- 1 = понедельник ... 7 = воскресенье
)
ENGINE = ReplacingMergeTree
ORDER BY date_id;

-- ---------------------------------------------------------------------------
-- Таблица фактов. Зерно: одна товарная позиция в одном заказе.
--
-- PRIMARY KEY в ClickHouse не гарантирует уникальность, поэтому дедупликация
-- по sale_item_id сделана явно:
--   1) ReplacingMergeTree схлопывает строки с одинаковым ключом сортировки,
--      а sale_item_id входит в ORDER BY;
--   2) non_replicated_deduplication_window включает дедупликацию блоков:
--      генератор передаёт insert_deduplication_token, и повторная отправка
--      того же батча при ретрае отбрасывается целиком. Та же настройка стоит
--      на агрегирующих таблицах, а вставка идёт с
--      deduplicate_blocks_in_dependent_materialized_views = 1, поэтому
--      повторный батч не задваивает и агрегаты в Materialized View.
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS fact_sales
(
    sale_item_id UInt64,
    order_id     UInt64,
    product_id   UInt32,
    city_id      UInt16,
    channel_id   UInt8,
    date_id      UInt32,
    sale_hour    UInt8,
    category     LowCardinality(String),
    quantity     UInt16,
    unit_price   Decimal(10, 2),
    total_amount Decimal(12, 2)
)
ENGINE = ReplacingMergeTree
PARTITION BY intDiv(date_id, 100) -- помесячно: YYYYMM
ORDER BY (date_id, sale_hour, sale_item_id)
SETTINGS non_replicated_deduplication_window = 1000;

-- ---------------------------------------------------------------------------
-- Агрегаты. SummingMergeTree складывает total_quantity и revenue для строк
-- с одинаковым ключом сортировки. Слияние происходит в фоне, поэтому в
-- запросах к агрегатам всегда нужен sum(...) GROUP BY.
-- non_replicated_deduplication_window — защита от задвоения при ретраях
-- (см. комментарий к fact_sales).
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS agg_sales_daily
(
    date_id        UInt32,
    category       LowCardinality(String),
    city_id        UInt16,
    channel_id     UInt8,
    total_quantity UInt64,
    revenue        Decimal(18, 2)
)
ENGINE = SummingMergeTree
PARTITION BY intDiv(date_id, 100)
ORDER BY (date_id, category, city_id, channel_id)
SETTINGS non_replicated_deduplication_window = 1000;

CREATE TABLE IF NOT EXISTS agg_sales_hourly
(
    date_id        UInt32,
    sale_hour      UInt8,
    category       LowCardinality(String),
    city_id        UInt16,
    channel_id     UInt8,
    total_quantity UInt64,
    revenue        Decimal(18, 2)
)
ENGINE = SummingMergeTree
PARTITION BY intDiv(date_id, 100)
ORDER BY (date_id, sale_hour, category, city_id, channel_id)
SETTINGS non_replicated_deduplication_window = 1000;

-- Materialized View срабатывают на каждую вставку в fact_sales.

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_sales_daily TO agg_sales_daily AS
SELECT
    date_id,
    category,
    city_id,
    channel_id,
    toUInt64(sum(quantity))                 AS total_quantity,
    toDecimal128(sum(total_amount), 2)      AS revenue
FROM fact_sales
GROUP BY date_id, category, city_id, channel_id;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_sales_hourly TO agg_sales_hourly AS
SELECT
    date_id,
    sale_hour,
    category,
    city_id,
    channel_id,
    toUInt64(sum(quantity))                 AS total_quantity,
    toDecimal128(sum(total_amount), 2)      AS revenue
FROM fact_sales
GROUP BY date_id, sale_hour, category, city_id, channel_id;
