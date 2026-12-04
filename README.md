# Анализ продаж интернет-магазина одежды

End-to-end система сбора и анализа потоковых данных: генератор создаёт поток покупок, ClickHouse хранит
события и считает агрегаты в реальном времени, Superset показывает дашборд, Jupyter Notebook содержит анализ.

Групповой проект по дисциплине «Аналитик данных».
Участники: Куценко Игорь Алексеевич, Ковалев Дмитрий Михайлович.

## Предметная область

**Тема:** анализ продаж интернет-магазина одежды по категориям товаров, городам и каналам привлечения
покупателей.

Магазин продаёт 40 товаров в 7 категориях, доставляет в 12 городов и привлекает покупателей через 5 каналов.
Система отвечает на вопросы: сколько и на какую сумму продано, как продажи меняются в течение суток и недели,
какие категории, города и каналы дают больше выручки, какие товары популярнее и когда поток заказов вёл себя
аномально.

## Архитектура

```mermaid
flowchart LR
    G["Генератор<br/>(Python-сервис)"] -- "батчи INSERT<br/>HTTP :8123" --> F

    subgraph CH["ClickHouse"]
        F[("fact_sales<br/>+ справочники dim_*")]
        MV{{"Materialized View<br/>mv_sales_daily / mv_sales_hourly"}}
        A[("agg_sales_daily<br/>agg_sales_hourly<br/>SummingMergeTree")]
        F --> MV --> A
    end

    A --> S["Apache Superset<br/>дашборд :8088"]
    F --> S
    A --> J["Jupyter Notebook<br/>анализ :8888"]
    F --> J

    S --- P[("PostgreSQL<br/>метаданные Superset")]
    S --- R[("Redis<br/>кэш Superset")]
```

| Сервис | Образ | Назначение |
|---|---|---|
| `generator` | свой, `./generator` | Генерирует покупки и пишет их в ClickHouse батчами |
| `clickhouse` | `clickhouse/clickhouse-server:24.8` | Хранит факты и справочники, считает агрегаты через Materialized View |
| `superset` | свой, `./superset` (на базе `apache/superset:4.1.2`) | BI-дашборд |
| `superset-db` | `postgres:16-alpine` | Метабаза Superset |
| `redis` | `redis:7-alpine` | Кэш Superset |
| `jupyter` | свой, `./jupyter` (на базе `jupyter/base-notebook`) | Ноутбук с анализом |

## Быстрый старт

Нужны Docker и Docker Compose v2.

```bash
git clone https://github.com/eniacAFK/data_analyst-.git
cd data_analyst-
cp .env.example .env
docker compose up -d --build
```

Первая сборка занимает несколько минут (скачиваются образы). Дальше всё происходит автоматически:

1. ClickHouse создаёт таблицы, Materialized View и представления (скрипты из `clickhouse/`).
2. Генератор дожидается готовности ClickHouse, записывает справочники, догружает историю за 14 дней
   (около 1,4 млн строк, 15–20 секунд) и переходит к генерации в реальном времени.
3. Superset применяет миграции, создаёт администратора, подключение к ClickHouse, датасеты, графики и дашборд.
4. Jupyter запускается с готовым ноутбуком.

Проверить состояние: `docker compose ps` — у сервисов должен быть статус `healthy`.

Остановить: `docker compose down` (данные сохраняются). Удалить вместе с данными: `docker compose down -v`.

## Порты и доступы

Значения по умолчанию из `.env.example`. Все логины, пароли и порты задаются в `.env`.

| Сервис | Адрес | Логин | Пароль |
|---|---|---|---|
| Superset | http://localhost:8088 | `admin` | `admin` |
| Дашборд | http://localhost:8088/superset/dashboard/sales/ | — | — |
| Jupyter | http://localhost:8888/lab/tree/sales_analysis.ipynb?token=jupyter_token | — | токен `jupyter_token` |
| ClickHouse HTTP | http://localhost:8123 | `analyst` | `analyst_password` |
| ClickHouse native | `localhost:9000` | `analyst` | `analyst_password` |
| PostgreSQL (метабаза) | только внутри сети Docker | `superset` | `superset_password` |
| Redis | только внутри сети Docker | — | — |

База данных ClickHouse — `shop`.

## Модель данных

Схема «звезда»: таблица фактов и четыре справочника.

**Зерно:** одна строка `fact_sales` — одна товарная позиция в одном заказе. Если покупатель заказал футболку
и джинсы, в таблице две строки с одним `order_id` и разными `sale_item_id` и `product_id`.

```mermaid
erDiagram
    dim_products ||--o{ fact_sales : product_id
    dim_cities   ||--o{ fact_sales : city_id
    dim_channels ||--o{ fact_sales : channel_id
    dim_date     ||--o{ fact_sales : date_id
    fact_sales   ||--o{ agg_sales_daily  : "mv_sales_daily"
    fact_sales   ||--o{ agg_sales_hourly : "mv_sales_hourly"

    dim_products {
        UInt32 product_id PK
        String product_name
        String category
        Decimal base_price
    }
    dim_cities {
        UInt16 city_id PK
        String city_name
        String region
    }
    dim_channels {
        UInt8 channel_id PK
        String channel_name
    }
    dim_date {
        UInt32 date_id PK "YYYYMMDD"
        Date date
        UInt8 month
        UInt8 day_of_week
    }
    fact_sales {
        UInt64 sale_item_id "ключ дедупликации"
        UInt64 order_id
        UInt32 product_id FK
        UInt16 city_id FK
        UInt8 channel_id FK
        UInt32 date_id FK
        UInt8 sale_hour
        String category
        UInt16 quantity
        Decimal unit_price
        Decimal total_amount
    }
    agg_sales_daily {
        UInt32 date_id
        String category
        UInt16 city_id
        UInt8 channel_id
        UInt64 total_quantity
        Decimal revenue
    }
    agg_sales_hourly {
        UInt32 date_id
        UInt8 sale_hour
        String category
        UInt16 city_id
        UInt8 channel_id
        UInt64 total_quantity
        Decimal revenue
    }
```

| Таблица | Движок | Партиции | ORDER BY |
|---|---|---|---|
| `fact_sales` | ReplacingMergeTree | по месяцу (`intDiv(date_id, 100)`) | `date_id, sale_hour, sale_item_id` |
| `agg_sales_daily` | SummingMergeTree | по месяцу | `date_id, category, city_id, channel_id` |
| `agg_sales_hourly` | SummingMergeTree | по месяцу | `date_id, sale_hour, category, city_id, channel_id` |
| `dim_products`, `dim_cities`, `dim_channels`, `dim_date` | ReplacingMergeTree | — | первичный ключ справочника |

Решения по схеме:

- **Деньги — `Decimal`**, не `Float`: суммы в факте и в агрегатах совпадают до копейки.
- **`category` продублирована в факте.** Отчёты по категориям строятся по агрегатам без JOIN с `dim_products`.
- **Агрегаты покрывают все три оси темы** — категорию, город и канал — в дневном и почасовом разрезе.
- **Времени в факте нет**, только `date_id` (ссылка на `dim_date`) и `sale_hour`.
- **Дедупликация по `sale_item_id`.** PRIMARY KEY в ClickHouse не гарантирует уникальность, поэтому:
  `fact_sales` — ReplacingMergeTree с `sale_item_id` в ключе сортировки; кроме того, генератор передаёт
  с каждым батчем `insert_deduplication_token`, а на таблицах включена дедупликация блоков. Повторная
  отправка батча при ретрае отбрасывается и в `fact_sales`, и в агрегатах Materialized View.
- **Откуда берутся идентификаторы.** `sale_item_id` и `order_id` — счётчики генератора. При старте он
  читает максимумы из ClickHouse и продолжает с них, поэтому после перезапуска номера не пересекаются.

Для BI поверх агрегатов созданы представления `v_sales_hourly`, `v_sales_daily` (агрегаты + названия из
справочников) и `v_sales_items` (детальные строки факта).

## Генератор данных

Python-сервис в `generator/`. Слои: `generation` (чистая логика генерации), `repository` (порт хранилища и
адаптеры ClickHouse и in-memory), `service` (цикл работы, повторы, остановка).

- **Два связанных потока:** справочники (товары, города, каналы) и события продаж, связанные по ключам.
- **Батчевая запись:** за один тик формируются все заказы и пишутся одной вставкой.
- **Сезонность:** суточная (ночной спад, вечерний пик в 19–21 час), недельная (в выходные больше),
  линейный тренд роста.
- **Аномалии:** в случайные часы поток заказов вырастает или падает примерно в 3 раза. Решение зависит
  только от `seed`, даты и часа, поэтому история воспроизводима.
- **История:** при первом запуске догружаются данные за `GENERATOR_BACKFILL_DAYS` дней; после простоя
  догружаются пропущенные часы.
- **Отказоустойчивость:** при недоступности ClickHouse — повторы с экспоненциальной паузой и джиттером;
  ошибки авторизации и схемы не повторяются. Незаписанные батчи остаются в очереди.
- **Graceful shutdown:** по SIGTERM/SIGINT дописывается текущий батч, закрывается соединение, код выхода 0.
- **Логирование:** старт, догрузка истории, сбои и повторы, статистика каждые 30 секунд, остановка.

Настройки (переменные окружения, см. `.env.example`):

| Переменная | По умолчанию | Смысл |
|---|---|---|
| `GENERATOR_INTERVAL_SECONDS` | `2` | Пауза между батчами |
| `GENERATOR_ORDERS_PER_MINUTE` | `40` | Средняя интенсивность потока заказов |
| `GENERATOR_SEED` | `42` | Зерно случайных чисел |
| `GENERATOR_BACKFILL_DAYS` | `14` | Глубина истории при первом запуске |
| `GENERATOR_BATCH_SIZE` | `20000` | Максимум строк в одной вставке при догрузке истории |
| `GENERATOR_ANOMALY_PROBABILITY` | `0.03` | Доля аномальных часов |
| `GENERATOR_ANOMALY_STRENGTH` | `3.0` | Во сколько раз меняется поток при аномалии |
| `GENERATOR_TREND_PER_DAY` | `0.01` | Рост спроса в день |
| `GENERATOR_TIMEZONE` | `UTC` | Часовой пояс для `date_id` и `sale_hour` |
| `GENERATOR_RETRY_MAX_ATTEMPTS` / `_BASE_DELAY` / `_MAX_DELAY` | `8` / `1` / `30` | Параметры повторов |
| `LOG_LEVEL` | `INFO` | Уровень логирования |

## Дашборд Superset

Дашборд «Продажи интернет-магазина одежды» создаётся автоматически и обновляется каждые 10 секунд.

| Визуализация | Тип | Источник |
|---|---|---|
| Выручка, Продано товаров | KPI (Big Number) | `agg_sales_hourly` (Materialized View) |
| Заказов, Средний чек | KPI (Big Number) | `fact_sales` |
| Выручка по часам | временной ряд | `agg_sales_hourly` (Materialized View) |
| Выручка по категориям товаров | bar | `agg_sales_hourly` (Materialized View) |
| Доля каналов привлечения в выручке | pie | `agg_sales_hourly` (Materialized View) |
| Выручка по городам | bar | `agg_sales_hourly` (Materialized View) |
| Выручка по дням и категориям | bar со стеком | `agg_sales_daily` (Materialized View) |
| Топ-10 товаров по выручке | таблица топ-N | `fact_sales` + `dim_products` |

Интерактивные фильтры: «Период», «Категория», «Город», «Канал» — действуют на все графики.

![Дашборд Superset](docs/screenshots/superset_dashboard.jpg)

Фильтр по категории «Обувь»:

![Дашборд с фильтром](docs/screenshots/superset_filter.jpg)

## Jupyter Notebook

Ноутбук [`jupyter/notebooks/sales_analysis.ipynb`](jupyter/notebooks/sales_analysis.ipynb) подключается к
ClickHouse из контейнера, выполняет 7 аналитических запросов, строит 5 графиков и содержит выводы.
В репозитории он сохранён вместе с результатами выполнения.

Выручка по часам — видна суточная и недельная сезонность:

![Выручка по часам](docs/screenshots/jupyter_hourly_revenue.png)

Средний суточный профиль в будни и выходные:

![Суточный профиль](docs/screenshots/jupyter_daily_profile.png)

Распределение выручки по категориям, каналам и городам:

![Разбивки](docs/screenshots/jupyter_breakdowns.png)

Поиск аномалий: ожидаемое число заказов считается как типичный суточный профиль, умноженный на уровень дня;
час считается аномальным при отклонении более чем в 1,8 раза.

![Аномалии](docs/screenshots/jupyter_anomalies.png)

Основные наблюдения (запуск с `GENERATOR_SEED=42`, история 14 дней):

- пик продаж в 20:00, минимум в 3:00, разница около 15 раз;
- в субботу продажи на 16 %, в воскресенье на 26 % выше среднего дня;
- «Верхняя одежда» и «Обувь» дают по 21–22 % выручки, хотя по штукам лидируют «Аксессуары» и «Футболки»;
- органический поиск — 32 % выручки, контекстная реклама — 24 %, социальные сети — 22 %;
- найдено 9 аномальных часов: 5 всплесков и 4 провала, что совпадает с заложенными генератором.

## Сценарий демонстрации

```bash
# 1. Запуск одной командой
docker compose up -d --build
docker compose ps

# 2. Живая генерация: логи генератора и растущее число строк
docker compose logs -f generator
docker compose exec clickhouse clickhouse-client -u analyst --password analyst_password -d shop \
  -q "SELECT count() FROM fact_sales"

# 3. Materialized View наполняются: суммы в агрегатах равны сумме в факте
docker compose exec clickhouse clickhouse-client -u analyst --password analyst_password -d shop -q "
  SELECT 'fact' AS src, sum(quantity) AS units, sum(total_amount) AS revenue FROM fact_sales
  UNION ALL SELECT 'daily', sum(total_quantity), sum(revenue) FROM agg_sales_daily
  UNION ALL SELECT 'hourly', sum(total_quantity), sum(revenue) FROM agg_sales_hourly"

# 4. Сохранность данных после перезапуска
docker compose down
docker compose up -d
docker compose exec clickhouse clickhouse-client -u analyst --password analyst_password -d shop \
  -q "SELECT count() FROM fact_sales"
```

Дашборд и ноутбук открываются по адресам из раздела «Порты и доступы».

## Структура репозитория

```
├── docker-compose.yml        # все сервисы, healthcheck, volumes, порядок старта
├── .env.example              # шаблон настроек и учётных данных
├── clickhouse/
│   ├── init/                 # скрипт, применяющий схему при первом старте
│   └── schema/               # таблицы, Materialized View, справочник дат, представления
├── generator/
│   ├── src/generator/
│   │   ├── generation/       # сезонность, аномалии, справочники, заказы
│   │   ├── repository/       # порт хранилища, адаптеры ClickHouse и in-memory
│   │   ├── service/          # догрузка истории, цикл реального времени
│   │   ├── config.py         # настройки из переменных окружения
│   │   ├── retry.py          # повторы с backoff
│   │   └── cli.py            # точка входа, сигналы, логирование
│   └── tests/                # pytest
├── superset/                 # образ, конфиг и скрипт автосоздания дашборда
├── jupyter/                  # образ и ноутбук с анализом
└── docs/screenshots/         # скриншоты для README
```

## Разработка генератора

```bash
cd generator
uv sync
uv run pytest          # тесты
uv run ruff check .    # линтер
uv run python -m generator --repository memory --once   # запуск без ClickHouse
```

## Тома

Именованные тома Docker: `clickhouse_data` (данные ClickHouse), `superset_db_data` (метабаза Superset),
`redis_data` (кэш). Данные переживают `docker compose down` и перезапуск контейнеров.
