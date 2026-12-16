from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.core.config import SECRET_KEY
from src.database.auth_models import UserORM

bearer_scheme = HTTPBearer(auto_error=False)


def decode_jwt(token: str) -> dict:
    return jwt.decode(
        token, SECRET_KEY, algorithms=["HS256"], options={"require": ["sub", "exp", "version"]}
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
    except (TypeError, ValueError) as exc:
        raise HTTPException(401, "Неверный токен") from exc
    user = await UserORM.get_or_none(
        id=user_id,
        token_version=version,
        is_deleted=False,
    )
    if not user:
        raise HTTPException(401, "Требуется повторный вход")
    return user
