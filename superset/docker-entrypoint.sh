#!/bin/bash
# Автоматическая инициализация Superset при каждом старте контейнера.
# Все шаги идемпотентны: повторный запуск ничего не ломает и не дублирует.
set -euo pipefail

echo "[init] Миграции метабазы"
superset db upgrade

echo "[init] Администратор"
superset fab create-admin \
    --username "${SUPERSET_ADMIN_USERNAME}" \
    --firstname Admin \
    --lastname User \
    --email "${SUPERSET_ADMIN_EMAIL}" \
    --password "${SUPERSET_ADMIN_PASSWORD}" || true

echo "[init] Роли и права"
superset init

echo "[init] Подключение к ClickHouse, датасеты, графики, дашборд"
python /app/bootstrap/bootstrap_dashboard.py

echo "[init] Запуск веб-сервера"
exec gunicorn \
    --bind 0.0.0.0:8088 \
    --workers 2 \
    --worker-class gthread \
    --threads 8 \
    --timeout 120 \
    --limit-request-line 0 \
    --limit-request-field_size 0 \
    "superset.app:create_app()"
