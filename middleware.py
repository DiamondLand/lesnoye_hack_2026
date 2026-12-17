"""Общие middleware приложения для всех endpoint’ов."""

from __future__ import annotations

import re
import time

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from my_logger import logger
from src.core.config import PROXY_PREFIX

HASHED_ASSET = re.compile(r"^/assets/[^/]+-[A-Za-z0-9_-]{8}\.(?:js|css)$")
SKIPPED_PREFIXES = ("/api/", "/docs/", "/redoc/")


def static_cache_control(path: str) -> str | None:
    """Cache-Control для статики фронтенда; None — заголовок не трогаем."""
    if (
        path in {"/api", "/health", "/docs", "/redoc", "/openapi.json"}
        or path.startswith(SKIPPED_PREFIXES)
    ):
        return None
    if path in {"", "/", "/index.html"}:
        return "no-cache"
    if HASHED_ASSET.match(path):
        return "public, max-age=31536000, immutable"
    return "public, max-age=86400"


class StaticCacheMiddleware(BaseHTTPMiddleware):
    """Добавить Cache-Control статике фронтенда, не затрагивая API."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if (
            request.method in {"GET", "HEAD"}
            and response.status_code in {200, 304}
            and "cache-control" not in response.headers
        ):
            value = static_cache_control(request.url.path)
            if value:
                response.headers["Cache-Control"] = value
        return response


class TimeMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        started_at = time.perf_counter()
        response = await call_next(request)
        elapsed = round(time.perf_counter() - started_at, 4)
        response.headers["X-execute-time"] = str(elapsed)

        remote_addr = request.client.host if request.client else "unknown"
        log = logger.warning if elapsed >= 5 else logger.info if elapsed >= 1 else logger.debug
        log(
            "%s %s from %s in %s seconds",
            request.method,
            request.url.path,
            remote_addr,
            elapsed,
            extra={
                "path": request.url.path,
                "execution_time": elapsed,
                "method": request.method,
                "remote_addr": remote_addr,
                "user_agent": request.headers.get("User-Agent") or "",
            },
        )
        return response


class ProxyPrefixMiddleware(BaseHTTPMiddleware):
    """Убрать публичный префикс reverse proxy перед поиском маршрута."""

    async def dispatch(self, request: Request, call_next):
        if PROXY_PREFIX != "/":
            path = request.scope["path"]
            if path == PROXY_PREFIX or path.startswith(f"{PROXY_PREFIX}/"):
                request.scope["path"] = path[len(PROXY_PREFIX):] or "/"
        return await call_next(request)
