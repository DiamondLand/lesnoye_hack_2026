"""Общие middleware приложения для всех endpoint’ов."""

from __future__ import annotations

import time

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from my_logger import logger
from src.core.config import PROXY_PREFIX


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
