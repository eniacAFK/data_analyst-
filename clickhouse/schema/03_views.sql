-- Представления для BI и ноутбука: агрегаты из MV + названия из справочников.
-- Superset строит графики по этим представлениям, то есть по данным из MV.
-- FINAL у справочников убирает ещё не схлопнутые дубликаты ReplacingMergeTree.

CREATE VIEW IF NOT EXISTS v_sales_hourly AS
SELECT
    toDateTime(d.date) + toIntervalHour(a.sale_hour) AS ts,
    d.date                                           AS date,
    a.sale_hour                                      AS sale_hour,
    d.day_of_week                                    AS day_of_week,
    a.category                                       AS category,
    c.city_name                                      AS city_name,
    c.region                                         AS region,
    ch.channel_name                                  AS channel_name,
    a.total_quantity                                 AS total_quantity,
    a.revenue                                        AS revenue
FROM agg_sales_hourly AS a
INNER JOIN dim_date AS d FINAL ON a.date_id = d.date_id
INNER JOIN dim_cities AS c FINAL ON a.city_id = c.city_id
INNER JOIN dim_channels AS ch FINAL ON a.channel_id = ch.channel_id;

-- date приведена к DateTime (полночь), чтобы фильтр BI по интервалу времени
-- «до текущего момента» включал сегодняшний день.
CREATE VIEW IF NOT EXISTS v_sales_daily AS
SELECT
    toDateTime(d.date) AS date,
    d.month          AS month,
    d.day_of_week    AS day_of_week,
    a.category       AS category,
    c.city_name      AS city_name,
    c.region         AS region,
    ch.channel_name  AS channel_name,
    a.total_quantity AS total_quantity,
    a.revenue        AS revenue
FROM agg_sales_daily AS a
INNER JOIN dim_date AS d FINAL ON a.date_id = d.date_id
INNER JOIN dim_cities AS c FINAL ON a.city_id = c.city_id
INNER JOIN dim_channels AS ch FINAL ON a.channel_id = ch.channel_id;

-- Детальные продажи (для топа товаров): факт + справочники.
CREATE VIEW IF NOT EXISTS v_sales_items AS
SELECT
    toDateTime(d.date) + toIntervalHour(f.sale_hour) AS ts,
    f.sale_item_id                                   AS sale_item_id,
    f.order_id                                       AS order_id,
    p.product_name                                   AS product_name,
    f.category                                       AS category,
    c.city_name                                      AS city_name,
    ch.channel_name                                  AS channel_name,
    f.quantity                                       AS quantity,
    f.unit_price                                     AS unit_price,
    f.total_amount                                   AS total_amount
FROM fact_sales AS f
INNER JOIN dim_date AS d FINAL ON f.date_id = d.date_id
INNER JOIN dim_products AS p FINAL ON f.product_id = p.product_id
INNER JOIN dim_cities AS c FINAL ON f.city_id = c.city_id
INNER JOIN dim_channels AS ch FINAL ON f.channel_id = ch.channel_id;
