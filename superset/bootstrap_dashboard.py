"""Создаёт в Superset подключение к ClickHouse, датасеты, графики и дашборд.

Запускается из docker-entrypoint.sh при каждом старте контейнера. Скрипт
идемпотентен: существующие объекты находит по имени и обновляет.
"""

from __future__ import annotations

import json
import logging
import os
from urllib.parse import quote_plus

from superset.app import create_app

logging.basicConfig(level=logging.INFO, format="[bootstrap] %(message)s")
log = logging.getLogger("bootstrap")

DATABASE_NAME = "ClickHouse — магазин одежды"
DASHBOARD_TITLE = "Продажи интернет-магазина одежды"
DASHBOARD_SLUG = "sales"

CH_DB = os.environ["CLICKHOUSE_DB"]

# Датасеты: представление ClickHouse -> (колонка времени, метрики).
# Имена метрик не совпадают с именами колонок: иначе ORDER BY по метрике
# ClickHouse понимает как сортировку по неагрегированной колонке.
# v_sales_hourly и v_sales_daily читают агрегаты из Materialized View,
# v_sales_items — детальные строки таблицы фактов.
COLUMN_LABELS = {
    "ts": "Время",
    "date": "Дата",
    "sale_hour": "Час",
    "month": "Месяц",
    "day_of_week": "День недели",
    "category": "Категория",
    "product_name": "Товар",
    "city_name": "Город",
    "region": "Регион",
    "channel_name": "Канал",
    "quantity": "Количество",
    "unit_price": "Цена, ₽",
    "total_amount": "Сумма, ₽",
    "total_quantity": "Продано, шт.",
    "revenue": "Выручка, ₽",
}

DATASETS = {
    "v_sales_hourly": {
        "dttm": "ts",
        "metrics": {
            "total_revenue": ("Выручка, ₽", "SUM(revenue)"),
            "total_units": ("Продано, шт.", "SUM(total_quantity)"),
        },
    },
    "v_sales_daily": {
        "dttm": "date",
        "metrics": {
            "total_revenue": ("Выручка, ₽", "SUM(revenue)"),
            "total_units": ("Продано, шт.", "SUM(total_quantity)"),
        },
    },
    "v_sales_items": {
        "dttm": "ts",
        "metrics": {
            "total_revenue": ("Выручка, ₽", "SUM(total_amount)"),
            "total_units": ("Продано, шт.", "SUM(quantity)"),
            "orders_count": ("Заказов", "COUNT(DISTINCT order_id)"),
            "avg_check": ("Средний чек, ₽", "SUM(total_amount) / COUNT(DISTINCT order_id)"),
        },
    },
}


def time_filter(column: str) -> list[dict]:
    """Фильтр по времени, которым управляет фильтр дашборда «Период»."""
    return [
        {
            "clause": "WHERE",
            "subject": column,
            "operator": "TEMPORAL_RANGE",
            "comparator": "No filter",
            "expressionType": "SIMPLE",
        }
    ]


def big_number(metric: str, fmt: str, subheader: str) -> dict:
    return {
        "viz_type": "big_number_total",
        "metric": metric,
        "y_axis_format": fmt,
        "subheader": subheader,
        "header_font_size": 0.4,
        "subheader_font_size": 0.15,
        "time_format": "smart_date",
    }


# Графики: (ключ, название, датасет, ширина, высота, параметры).
CHARTS = [
    (
        "kpi_revenue",
        "Выручка",
        "v_sales_hourly",
        big_number("total_revenue", ",.0f", "рублей за период (из Materialized View)"),
    ),
    (
        "kpi_units",
        "Продано товаров",
        "v_sales_hourly",
        big_number("total_units", ",d", "штук за период (из Materialized View)"),
    ),
    (
        "kpi_orders",
        "Заказов",
        "v_sales_items",
        big_number("orders_count", ",d", "уникальных заказов за период"),
    ),
    (
        "kpi_avg_check",
        "Средний чек",
        "v_sales_items",
        big_number("avg_check", ",.0f", "рублей на заказ"),
    ),
    (
        "ts_revenue",
        "Выручка по часам (Materialized View)",
        "v_sales_hourly",
        {
            "viz_type": "echarts_timeseries_line",
            "x_axis": "ts",
            "time_grain_sqla": "PT1H",
            "metrics": ["total_revenue"],
            "groupby": [],
            "row_limit": 10000,
            "rich_tooltip": True,
            "show_legend": False,
            "markerEnabled": False,
            "zoomable": True,
            "y_axis_format": "~s",
            "x_axis_time_format": "smart_date",
            "truncateYAxis": False,
        },
    ),
    (
        "bar_category",
        "Выручка по категориям товаров",
        "v_sales_hourly",
        {
            "viz_type": "echarts_timeseries_bar",
            "x_axis": "category",
            "metrics": ["total_revenue"],
            "groupby": [],
            "row_limit": 100,
            "x_axis_sort": "total_revenue",
            "x_axis_sort_asc": True,
            "orientation": "horizontal",
            "show_legend": False,
            "show_value": True,
            "y_axis_format": "~s",
            "rich_tooltip": True,
        },
    ),
    (
        "pie_channel",
        "Доля каналов привлечения в выручке",
        "v_sales_hourly",
        {
            "viz_type": "pie",
            "groupby": ["channel_name"],
            "metric": "total_revenue",
            "row_limit": 100,
            "donut": True,
            "innerRadius": 40,
            "outerRadius": 70,
            "show_labels": True,
            "labels_outside": True,
            "label_type": "percent",
            "show_legend": True,
            "legendOrientation": "bottom",
            "number_format": ",.0f",
            "sort_by_metric": True,
        },
    ),
    (
        "bar_city",
        "Выручка по городам",
        "v_sales_hourly",
        {
            "viz_type": "echarts_timeseries_bar",
            "x_axis": "city_name",
            "metrics": ["total_revenue"],
            "groupby": [],
            "row_limit": 100,
            "x_axis_sort": "total_revenue",
            "x_axis_sort_asc": True,
            "orientation": "horizontal",
            "show_legend": False,
            "show_value": True,
            "y_axis_format": "~s",
            "rich_tooltip": True,
        },
    ),
    (
        "daily_category",
        "Выручка по дням и категориям",
        "v_sales_daily",
        {
            "viz_type": "echarts_timeseries_bar",
            "x_axis": "date",
            "time_grain_sqla": "P1D",
            "metrics": ["total_revenue"],
            "groupby": ["category"],
            "row_limit": 10000,
            "stack": "Stack",
            "show_legend": True,
            "legendOrientation": "bottom",
            "y_axis_format": "~s",
            "x_axis_time_format": "%d.%m",
            "rich_tooltip": True,
        },
    ),
    (
        "top_products",
        "Топ-10 товаров по выручке",
        "v_sales_items",
        {
            "viz_type": "table",
            "query_mode": "aggregate",
            "groupby": ["product_name", "category"],
            "metrics": ["total_revenue", "total_units", "orders_count"],
            "timeseries_limit_metric": "total_revenue",
            "order_desc": True,
            "row_limit": 10,
            "server_pagination": False,
            "show_cell_bars": True,
            "include_search": False,
            "table_timestamp_format": "smart_date",
            "column_config": {
                "total_revenue": {"d3NumberFormat": ",.0f"},
                "total_units": {"d3NumberFormat": ",d"},
                "orders_count": {"d3NumberFormat": ",d"},
            },
        },
    ),
]

# Раскладка дашборда: строки из (ключ графика, ширина из 12, высота).
LAYOUT = [
    [("kpi_revenue", 3, 16), ("kpi_units", 3, 16), ("kpi_orders", 3, 16), ("kpi_avg_check", 3, 16)],
    [("ts_revenue", 12, 44)],
    [("bar_category", 4, 44), ("pie_channel", 4, 44), ("bar_city", 4, 44)],
    [("daily_category", 6, 50), ("top_products", 6, 50)],
]


def clickhouse_uri() -> str:
    user = quote_plus(os.environ["CLICKHOUSE_USER"])
    password = quote_plus(os.environ["CLICKHOUSE_PASSWORD"])
    host = os.environ.get("CLICKHOUSE_HOST", "clickhouse")
    port = os.environ.get("CLICKHOUSE_PORT", "8123")
    return f"clickhousedb://{user}:{password}@{host}:{port}/{CH_DB}"


def ensure_database(db):
    from superset.models.core import Database

    database = db.session.query(Database).filter_by(database_name=DATABASE_NAME).one_or_none()
    if database is None:
        database = Database(database_name=DATABASE_NAME)
        db.session.add(database)
        log.info("Создано подключение к ClickHouse")
    database.set_sqlalchemy_uri(clickhouse_uri())
    database.expose_in_sqllab = True
    database.cache_timeout = int(os.environ.get("SUPERSET_CACHE_TIMEOUT", "10"))
    db.session.commit()
    return database


def ensure_dataset(db, database, table_name: str, spec: dict):
    from superset.connectors.sqla.models import SqlaTable, SqlMetric

    dataset = (
        db.session.query(SqlaTable)
        .filter_by(table_name=table_name, database_id=database.id)
        .one_or_none()
    )
    if dataset is None:
        dataset = SqlaTable(table_name=table_name, schema=CH_DB, database=database)
        db.session.add(dataset)
        db.session.commit()
        log.info("Создан датасет %s", table_name)
    dataset.fetch_metadata()  # читает колонки представления из ClickHouse
    dataset.main_dttm_col = spec["dttm"]
    for column in dataset.columns:
        if column.column_name == spec["dttm"]:
            column.is_dttm = True
        column.verbose_name = COLUMN_LABELS.get(column.column_name, column.verbose_name)
    existing = {metric.metric_name: metric for metric in dataset.metrics}
    for name, (verbose, expression) in spec["metrics"].items():
        metric = existing.get(name)
        if metric is None:
            metric = SqlMetric(metric_name=name)
            dataset.metrics.append(metric)
        metric.verbose_name = verbose
        metric.expression = expression
    for name, metric in existing.items():
        if name not in spec["metrics"]:
            dataset.metrics.remove(metric)
    db.session.commit()
    return dataset


def ensure_chart(db, key: str, name: str, dataset, params: dict):
    from superset.models.slice import Slice

    chart = db.session.query(Slice).filter_by(slice_name=name).one_or_none()
    is_new = chart is None
    if is_new:
        chart = Slice(slice_name=name)
    dttm = dataset.main_dttm_col
    full_params = {
        "datasource": f"{dataset.id}__table",
        "granularity_sqla": dttm,
        "time_range": "No filter",
        "adhoc_filters": time_filter(dttm),
        **params,
    }
    chart.viz_type = params["viz_type"]
    chart.datasource_id = dataset.id
    chart.datasource_type = "table"
    chart.datasource_name = dataset.table_name
    chart.params = json.dumps(full_params, ensure_ascii=False)
    chart.description = key
    if is_new:
        # Добавляем в сессию только полностью заполненный объект: при вставке
        # Superset вычисляет права по datasource_type.
        db.session.add(chart)
        log.info("Создан график «%s»", name)
    db.session.commit()
    return chart


def build_position(charts: dict) -> dict:
    position = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
        "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"type": "HEADER", "id": "HEADER_ID", "meta": {"text": DASHBOARD_TITLE}},
    }
    for row_index, row in enumerate(LAYOUT, start=1):
        row_id = f"ROW-{row_index}"
        position["GRID_ID"]["children"].append(row_id)
        position[row_id] = {
            "type": "ROW",
            "id": row_id,
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        for key, width, height in row:
            chart = charts[key]
            chart_id = f"CHART-{key}"
            position[row_id]["children"].append(chart_id)
            position[chart_id] = {
                "type": "CHART",
                "id": chart_id,
                "children": [],
                "parents": ["ROOT_ID", "GRID_ID", row_id],
                "meta": {
                    "chartId": chart.id,
                    "sliceName": chart.slice_name,
                    "uuid": str(chart.uuid),
                    "width": width,
                    "height": height,
                },
            }
    return position


def select_filter(filter_id: str, name: str, dataset_id: int, column: str, chart_ids: list) -> dict:
    return {
        "id": filter_id,
        "name": name,
        "filterType": "filter_select",
        "type": "NATIVE_FILTER",
        "description": "",
        "targets": [{"datasetId": dataset_id, "column": {"name": column}}],
        "defaultDataMask": {"extraFormData": {}, "filterState": {}, "ownState": {}},
        "controlValues": {
            "enableEmptyFilter": False,
            "defaultToFirstItem": False,
            "multiSelect": True,
            "searchAllOptions": False,
            "inverseSelection": False,
        },
        "cascadeParentIds": [],
        "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
        "chartsInScope": chart_ids,
        "tabsInScope": [],
    }


def build_metadata(charts: dict, datasets: dict) -> dict:
    chart_ids = sorted(chart.id for chart in charts.values())
    hourly_id = datasets["v_sales_hourly"].id
    filters = [
        {
            "id": "NATIVE_FILTER-period",
            "name": "Период",
            "filterType": "filter_time",
            "type": "NATIVE_FILTER",
            "description": "Интервал времени для всех графиков",
            "targets": [{}],
            "defaultDataMask": {
                "extraFormData": {"time_range": "Last week"},
                "filterState": {"value": "Last week"},
                "ownState": {},
            },
            "controlValues": {"enableEmptyFilter": False},
            "cascadeParentIds": [],
            "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
            "chartsInScope": chart_ids,
            "tabsInScope": [],
        },
        select_filter("NATIVE_FILTER-category", "Категория", hourly_id, "category", chart_ids),
        select_filter("NATIVE_FILTER-city", "Город", hourly_id, "city_name", chart_ids),
        select_filter("NATIVE_FILTER-channel", "Канал", hourly_id, "channel_name", chart_ids),
    ]
    return {
        "native_filter_configuration": filters,
        "refresh_frequency": 10,  # автообновление каждые 10 секунд
        "timed_refresh_immune_slices": [],
        "expanded_slices": {},
        "color_scheme": "supersetColors",
        "label_colors": {},
        "cross_filters_enabled": True,
        "chart_configuration": {},
        "global_chart_configuration": {
            "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
            "chartsInScope": chart_ids,
        },
        "default_filters": "{}",
    }


def ensure_dashboard(db, charts: dict, datasets: dict):
    from superset.models.dashboard import Dashboard

    dashboard = db.session.query(Dashboard).filter_by(slug=DASHBOARD_SLUG).one_or_none()
    if dashboard is None:
        dashboard = Dashboard(slug=DASHBOARD_SLUG)
        db.session.add(dashboard)
        log.info("Создан дашборд «%s»", DASHBOARD_TITLE)
    dashboard.dashboard_title = DASHBOARD_TITLE
    dashboard.published = True
    dashboard.slices = list(charts.values())
    dashboard.position_json = json.dumps(build_position(charts), ensure_ascii=False)
    dashboard.json_metadata = json.dumps(build_metadata(charts, datasets), ensure_ascii=False)
    db.session.commit()
    return dashboard


def main() -> None:
    app = create_app()
    with app.app_context():
        from superset import db, security_manager

        database = ensure_database(db)
        datasets = {
            name: ensure_dataset(db, database, name, spec) for name, spec in DATASETS.items()
        }
        charts = {
            key: ensure_chart(db, key, name, datasets[dataset_name], params)
            for key, name, dataset_name, params in CHARTS
        }
        dashboard = ensure_dashboard(db, charts, datasets)

        admin = security_manager.find_user(os.environ["SUPERSET_ADMIN_USERNAME"])
        if admin is not None:
            for obj in [dashboard, *charts.values(), *datasets.values()]:
                if admin not in obj.owners:
                    obj.owners.append(admin)
            db.session.commit()
        log.info(
            "Готово: датасетов %d, графиков %d, дашборд /superset/dashboard/%s/",
            len(datasets),
            len(charts),
            DASHBOARD_SLUG,
        )


if __name__ == "__main__":
    main()
