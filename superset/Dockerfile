FROM apache/superset:4.1.2

USER root

# Драйвер ClickHouse для Superset, драйвер метабазы PostgreSQL и клиент Redis.
RUN pip install --no-cache-dir \
        "clickhouse-connect>=0.8,<1.0" \
        "psycopg2-binary>=2.9,<3.0" \
        "redis>=4.6,<6.0"

COPY superset_config.py /app/pythonpath/superset_config.py
COPY bootstrap_dashboard.py docker-entrypoint.sh /app/bootstrap/

# sed убирает CRLF, если репозиторий был склонирован в Windows без eol=lf.
RUN sed -i 's/\r$//' /app/bootstrap/docker-entrypoint.sh \
    && chmod +x /app/bootstrap/docker-entrypoint.sh

USER superset

EXPOSE 8088

ENTRYPOINT ["/app/bootstrap/docker-entrypoint.sh"]
