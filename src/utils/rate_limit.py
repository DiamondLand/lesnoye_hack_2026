import hashlib
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from tortoise.exceptions import IntegrityError
from tortoise.expressions import F

from src.database.auth_models import RateLimitORM


async def enforce_rate_limit(
    scope: str, identity: str, *, limit: int, window: timedelta
) -> None:
    """Ограничить число действий в окне; ключ не содержит email/IP в открытом виде."""
    key = hashlib.sha256(f"{scope}:{identity}".encode()).hexdigest()
    now = datetime.now(UTC)
    for _ in range(3):
        row = await RateLimitORM.get_or_none(key=key)
        if row is None:
            try:
                await RateLimitORM.create(key=key, hits=1, window_started_at=now)
                return
            except IntegrityError:
                continue

        started = row.window_started_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=UTC)
        if now - started >= window:
            await RateLimitORM.filter(id=row.id).update(hits=1, window_started_at=now)
            return
        if row.hits >= limit:
            raise HTTPException(429, "Слишком много запросов. Попробуйте позже")
        updated = await RateLimitORM.filter(id=row.id, hits=row.hits).update(
            hits=F("hits") + 1
        )
        if updated:
            return
    raise HTTPException(429, "Слишком много запросов. Попробуйте позже")
