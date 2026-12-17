import base64
import gzip
import hashlib
import hmac
import json
import logging
import time
import zlib
from dataclasses import dataclass
from http.client import HTTPException as HTTPClientError
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

import jwt
from fastapi import HTTPException

from src.core import config
from src.schema.auth_schema import TelegramOAuthSchema, TelegramSchema
from src.service.photo_service import MAX_AVATAR_BYTES, prepare_avatar

TELEGRAM_ISSUER = "https://oauth.telegram.org"
logger = logging.getLogger("backend")


def _telegram_json(response) -> dict:
    # Telegram can return gzip even when urllib requests identity encoding.
    limit = 256 * 1024
    data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Oversized Telegram response")
    if data.startswith(b"\x1f\x8b"):
        try:
            with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
                data = stream.read(limit + 1)
        except (OSError, EOFError, zlib.error) as exc:
            raise ValueError("Invalid Telegram gzip response") from exc
        if len(data) > limit:
            raise ValueError("Oversized Telegram response")
    payload = json.loads(data)
    if not isinstance(payload, dict):
        raise ValueError("Expected a Telegram JSON object")
    return payload


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class TelegramKeys(jwt.PyJWKClient):
    def fetch_data(self) -> dict:
        request = Request(self.uri, headers={"Accept": "application/json", "Accept-Encoding": "gzip"})
        try:
            with build_opener(_NoRedirect()).open(request, timeout=self.timeout) as response:
                payload = _telegram_json(response)
            if not isinstance(payload.get("keys"), list) or not payload["keys"]:
                raise ValueError("Missing Telegram keys")
        except (OSError, HTTPClientError, ValueError) as exc:
            logger.warning("Telegram JWKS unavailable: %s", type(exc).__name__)
            raise jwt.PyJWKClientConnectionError("Telegram JWKS unavailable") from exc
        self._last_successful_fetch = time.monotonic()
        return payload


TELEGRAM_KEYS = TelegramKeys(f"{TELEGRAM_ISSUER}/.well-known/jwks.json", timeout=5)


def _trusted_photo(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.netloc.lower()
    return parts.scheme == "https" and (
        host in {"t.me", "telegram.org", "telesco.pe"}
        or host.endswith((".telegram.org", ".telesco.pe", ".cdn-telegram.org"))
    )


class _PhotoRedirect(HTTPRedirectHandler):
    max_redirections = 2

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _trusted_photo(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass(frozen=True)
class TelegramProfile:
    id: int
    name: str | None = None
    photo_url: str | None = None

    def avatar(self) -> bytes | None:
        try:
            if not self.photo_url or not _trusted_photo(self.photo_url):
                return None
            with build_opener(_PhotoRedirect()).open(self.photo_url, timeout=2) as response:
                data = response.read(MAX_AVATAR_BYTES + 1)
            if len(data) <= MAX_AVATAR_BYTES:
                return prepare_avatar(data)
        except (OSError, ValueError, HTTPClientError, HTTPException):
            logger.info("Telegram profile photo unavailable")
        return None


def _mini_app(init_data: str) -> dict:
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
    return json.loads(values["user"])


def _browser(id_token: str) -> dict:
    """В браузере Telegram Login передаёт подписанный ID-токен с полем id."""
    if not config.TELEGRAM_CLIENT_ID:
        raise HTTPException(503, "Не настроен Telegram Login")
    header = jwt.get_unverified_header(id_token)
    if header.get("alg") not in {"RS256", "ES256"}:
        raise HTTPException(401, "Алгоритм подписи Telegram не поддерживается")
    key = TELEGRAM_KEYS.get_signing_key_from_jwt(id_token)
    try:
        claims = jwt.decode(
            id_token,
            key.key,
            algorithms=["RS256", "ES256"],
            audience=config.TELEGRAM_CLIENT_ID,
            issuer=TELEGRAM_ISSUER,
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.InvalidAudienceError as exc:
        logger.warning("Telegram ID token audience does not match configured client ID")
        raise HTTPException(401, "Telegram Client ID на сервере не совпадает с ID бота") from exc
    except jwt.InvalidIssuerError as exc:
        raise HTTPException(401, "Недопустимый издатель токена Telegram") from exc
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(401, "Срок действия входа через Telegram истёк. Повторите вход") from exc
    except jwt.InvalidSignatureError as exc:
        raise HTTPException(401, "Подпись Telegram не прошла проверку") from exc
    profile_id = claims.get("id")
    if profile_id is None:
        raise HTTPException(401, "Telegram не передал ID профиля. Проверьте область profile")
    return {**claims, "id": int(profile_id)}


class TelegramService:
    @staticmethod
    def exchange_code(schema: TelegramOAuthSchema) -> str:
        if not config.TELEGRAM_CLIENT_ID or not config.TELEGRAM_CLIENT_SECRET:
            raise HTTPException(503, "Не настроен Telegram OAuth Client Secret")
        # Use a form encoder instead of interpolating user-controlled redirect URIs.
        from urllib.parse import urlencode

        parameters = {
            "grant_type": "authorization_code",
            "code": schema.code,
            "redirect_uri": schema.redirect_uri,
            "client_id": config.TELEGRAM_CLIENT_ID,
        }
        if schema.code_verifier:
            parameters["code_verifier"] = schema.code_verifier
        body = urlencode(parameters).encode()
        credentials = base64.b64encode(
            f"{config.TELEGRAM_CLIENT_ID}:{config.TELEGRAM_CLIENT_SECRET}".encode()
        ).decode()
        request = Request(
            f"{TELEGRAM_ISSUER}/token",
            data=body,
            headers={
                "Authorization": f"Basic {credentials}",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=10) as response:
                result = _telegram_json(response)
        except HTTPError as exc:
            try:
                details = _telegram_json(exc)
                reason = details.get("error")
            except (ValueError, AttributeError):
                reason = None
            if reason not in {"invalid_client", "invalid_grant", "invalid_request"}:
                reason = "unknown"
            logger.warning("Telegram OAuth token exchange failed: HTTP %s, %s", exc.code, reason)
            explanations = {
                "invalid_client": "Проверьте Telegram Client ID и Client Secret на сервере",
                "invalid_grant": "Код Telegram устарел или адрес возврата не совпадает. Повторите вход",
                "invalid_request": "Telegram отклонил параметры авторизации. Повторите вход",
            }
            raise HTTPException(401, explanations.get(reason, "Telegram отклонил авторизацию")) from exc
        except (URLError, TimeoutError) as exc:
            logger.warning("Telegram OAuth token exchange unavailable: %s", type(exc).__name__)
            raise HTTPException(503, "Не удалось связаться с Telegram. Повторите вход") from exc
        except ValueError as exc:
            raise HTTPException(502, "Telegram вернул некорректный ответ") from exc
        id_token = result.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise HTTPException(401, "Telegram OAuth не вернул id_token")
        return id_token

    @staticmethod
    def verify(schema: TelegramSchema) -> TelegramProfile:
        source = "Mini App" if schema.init_data else "браузерного Telegram Login"
        try:
            profile = (
                _mini_app(schema.init_data) if schema.init_data else _browser(schema.id_token)
            )
            telegram_id = profile["id"]
            if type(telegram_id) is not int or not 0 < telegram_id < 2**63:
                raise ValueError
            name = profile.get("name")
            if not isinstance(name, str) or not name.strip():
                name = " ".join(
                    part for key in ("first_name", "last_name", "given_name", "family_name")
                    if isinstance(part := profile.get(key), str)
                )
            photo = profile.get("photo_url") or profile.get("picture")
            return TelegramProfile(
                telegram_id, " ".join(name.split())[:100].strip() or None,
                photo if isinstance(photo, str) else None,
            )
        except jwt.PyJWKClientConnectionError as exc:
            raise HTTPException(503, "Не удалось получить ключи Telegram") from exc
        except UnicodeDecodeError as exc:
            logger.warning("Telegram %s payload is not valid UTF-8", source)
            raise HTTPException(
                401,
                f"Telegram передал повреждённые данные {source}. Откройте вход заново",
            ) from exc
        except (ValueError, KeyError, TypeError, jwt.PyJWTError) as exc:
            logger.warning("Telegram %s validation failed: %s", source, type(exc).__name__)
            raise HTTPException(
                401,
                f"Недействительные данные {source}. Повторите вход",
            ) from exc
