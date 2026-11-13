#!/bin/bash
# Выполняется entrypoint-скриптом образа ClickHouse при первом старте
# (пустой каталог данных). Применяет SQL-файлы из /schema по порядку
# в базе CLICKHOUSE_DB.
set -e

for file in /schema/*.sql; do
    echo "Применяю ${file}"
    clickhouse-client \
        --user "${CLICKHOUSE_USER}" \
        --password "${CLICKHOUSE_PASSWORD}" \
        --database "${CLICKHOUSE_DB}" \
        --multiquery \
        --queries-file "${file}"
done
echo "Схема создана"
