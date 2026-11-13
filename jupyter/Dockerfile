FROM quay.io/jupyter/base-notebook:python-3.12

# Библиотеки для анализа: драйвер ClickHouse, таблицы и графики.
RUN pip install --no-cache-dir \
        "clickhouse-connect>=0.8,<1.0" \
        "pandas>=2.2,<3.0" \
        "matplotlib>=3.9,<4.0"

# Ноутбуки монтируются из репозитория в /home/jovyan/work.
WORKDIR /home/jovyan/work
