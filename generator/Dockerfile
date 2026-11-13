FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
RUN pip install .

RUN useradd --create-home --uid 1000 app
USER app

# exec-форма: python получает SIGTERM напрямую и может завершиться корректно
CMD ["python", "-m", "generator", "--repository", "clickhouse"]
