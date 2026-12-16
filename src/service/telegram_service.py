import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

import jwt
from fastapi import HTTPException

from src.core import config
from src.schema.auth_schema import TelegramSchema

TELEGRAM_ISSUER = "https://oauth.telegram.org"
TELEGRAM_KEYS = jwt.PyJWKClient(f"{TELEGRAM_ISSUER}/.well-known/jwks.json", timeout=5)


def _mini_app(init_data: str) -> int:
    """Проверить подпись исходной строки Telegram.WebApp.initData."""
    if not config.TELEGRAM_BOT_TOKEN:
        raise HTTPException(503, "Не настроен токен Telegram-бота")

    pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True, max_num_fields=40)
    values = dict(pairs)
    if len(values) != len(pairs) or any("\n" in k or "\n" in v for k, v in pairs):
        raise ValueError
    signature = values.pop("hash")
    payload = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret = hmac.digest(b"WebAppData", config.TELEGRAM_BOT_TOKEN.encode(), "sha256")
    expected = hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise ValueError
    if not -30 <= time.time() - int(values["auth_date"]) <= 600:
        raise ValueError
    return json.loads(values["user"])["id"]


def _browser(id_token: str) -> int:
    """В браузере Telegram Login передаёт подписанный ID-токен с полем id."""
    if not config.TELEGRAM_CLIENT_ID:
        raise HTTPException(503, "Не настроен Telegram Login")
    if jwt.get_unverified_header(id_token).get("alg") != "RS256":
        raise ValueError
    key = TELEGRAM_KEYS.get_signing_key_from_jwt(id_token)
    claims = jwt.decode(
        id_token,
        key.key,
        algorithms=["RS256"],
        audience=config.TELEGRAM_CLIENT_ID,
        issuer=TELEGRAM_ISSUER,
        options={"require": ["exp", "iat", "sub", "id"]},
    )
    if time.time() - int(claims["iat"]) > 600:
        raise ValueError
    return claims["id"]


class TelegramService:
    @staticmethod
    def verify(schema: TelegramSchema) -> int:
        try:
            telegram_id = (
                _mini_app(schema.init_data) if schema.init_data else _browser(schema.id_token)
            )
            if type(telegram_id) is not int or not 0 < telegram_id < 2**63:
                raise ValueError
            return telegram_id
        except jwt.PyJWKClientConnectionError as exc:
            raise HTTPException(503, "Не удалось получить ключи Telegram") from exc
        except (ValueError, KeyError, TypeError, jwt.PyJWTError) as exc:
            raise HTTPException(401, "Недействительные данные Telegram") from exc
