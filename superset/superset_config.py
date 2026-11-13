"""Конфигурация Superset. Все значения берутся из переменных окружения."""

import os
from urllib.parse import quote_plus

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]

# Метабаза Superset — отдельный сервис PostgreSQL.
SQLALCHEMY_DATABASE_URI = (
    "postgresql+psycopg2://"
    f"{quote_plus(os.environ['POSTGRES_USER'])}:{quote_plus(os.environ['POSTGRES_PASSWORD'])}"
    f"@{os.environ['POSTGRES_HOST']}:{os.environ.get('POSTGRES_PORT', '5432')}"
    f"/{os.environ['POSTGRES_DB']}"
)

# Кэш — отдельный сервис Redis.
REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
# Малое время жизни кэша данных: дашборд показывает свежие события.
DATA_CACHE_TIMEOUT = int(os.environ.get("SUPERSET_CACHE_TIMEOUT", "10"))


def _redis_cache(db: int, prefix: str, timeout: int) -> dict:
    return {
        "CACHE_TYPE": "RedisCache",
        "CACHE_DEFAULT_TIMEOUT": timeout,
        "CACHE_KEY_PREFIX": prefix,
        "CACHE_REDIS_HOST": REDIS_HOST,
        "CACHE_REDIS_PORT": REDIS_PORT,
        "CACHE_REDIS_DB": db,
    }


CACHE_CONFIG = _redis_cache(0, "superset_meta_", 300)
DATA_CACHE_CONFIG = _redis_cache(1, "superset_data_", DATA_CACHE_TIMEOUT)
FILTER_STATE_CACHE_CONFIG = _redis_cache(2, "superset_filter_", 86400)
EXPLORE_FORM_DATA_CACHE_CONFIG = _redis_cache(3, "superset_explore_", 86400)
RATELIMIT_STORAGE_URI = f"redis://{REDIS_HOST}:{REDIS_PORT}/4"

# Локальный запуск по HTTP: отключаем принудительный HTTPS и строгий CSP.
TALISMAN_ENABLED = False
WTF_CSRF_ENABLED = True

SUPERSET_WEBSERVER_TIMEOUT = 120
ROW_LIMIT = 10000
# Варианты автообновления дашборда, включая короткие интервалы.
DASHBOARD_AUTO_REFRESH_INTERVALS = [
    [0, "Не обновлять"],
    [10, "10 секунд"],
    [30, "30 секунд"],
    [60, "1 минута"],
    [300, "5 минут"],
]
SUPERSET_DASHBOARD_PERIODICAL_REFRESH_LIMIT = 0

# «Last week», «Last day» и т. п. отсчитываются от текущего момента, а не от
# полуночи: в выбранный период попадают и события, записанные только что.
DEFAULT_RELATIVE_START_TIME = "now"
DEFAULT_RELATIVE_END_TIME = "now"
