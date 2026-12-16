from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.core.config import SECRET_KEY
from src.database.auth_models import SessionORM, UserORM

bearer_scheme = HTTPBearer(auto_error=False)
SESSION_TOUCH_INTERVAL = timedelta(minutes=5)


def decode_jwt(token: str) -> dict:
    return jwt.decode(
        token,
        SECRET_KEY,
        algorithms=["HS256"],
        options={"require": ["sub", "exp", "version", "sid"]},
    )


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> dict:
    if not credentials:
        raise HTTPException(401, "Требуется авторизация")
    try:
        return decode_jwt(credentials.credentials)
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(401, "Токен истёк") from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(401, "Неверный токен") from exc


async def get_current_active_user(
    payload: Annotated[dict, Depends(get_current_user)],
) -> UserORM:
    try:
        user_id = int(payload["sub"])
        version = int(payload["version"])
        session_id = int(payload["sid"])
    except (TypeError, ValueError) as exc:
        raise HTTPException(401, "Неверный токен") from exc
    now = datetime.now(UTC)
    user = await UserORM.get_or_none(
        id=user_id,
        token_version=version,
        is_deleted=False,
    )
    if not user:
        raise HTTPException(401, "Требуется повторный вход")
    session = await SessionORM.get_or_none(
        id=session_id,
        user_id=user.id,
        revoked_at__isnull=True,
        expires_at__gt=now,
    )
    if not session:
        raise HTTPException(401, "Сессия недействительна")
    user.session_id = session.id
    last_used = session.last_used_at
    if last_used is not None and last_used.tzinfo is None:
        last_used = last_used.replace(tzinfo=UTC)
    if last_used is None or now - last_used >= SESSION_TOUCH_INTERVAL:
        await SessionORM.filter(id=session.id).update(last_used_at=now)
    return user
