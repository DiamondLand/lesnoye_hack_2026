FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
COPY src/data/regions-map.json /src/data/regions-map.json
RUN npm run build

FROM python:3.13.7-slim

ARG POETRY_VERSION=2.2.1
ARG APP_UID=1000
ARG APP_GID=1000

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_CREATE=false

WORKDIR /app

RUN pip install --no-cache-dir "poetry==${POETRY_VERSION}"

COPY pyproject.toml poetry.lock README.md ./
RUN poetry install --only main --no-root --no-ansi

COPY middleware.py my_logger.py telegram_bot.py ./
COPY src ./src
COPY --from=frontend /frontend/dist ./frontend/dist
COPY docker_entrypoint.py /usr/local/bin/docker-entrypoint.py
RUN poetry install --only main --no-ansi \
    && addgroup --gid "${APP_GID}" app \
    && adduser --disabled-password --gecos "" --uid "${APP_UID}" --gid "${APP_GID}" app \
    && mkdir -p /app/logs /app/data \
    && chown -R app:app /app/logs /app/data

EXPOSE 8000

VOLUME ["/app/data", "/app/logs"]

ENTRYPOINT ["python", "/usr/local/bin/docker-entrypoint.py"]
CMD ["python", "-c", "from src.cli import main; main()"]
