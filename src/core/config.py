import os
from pathlib import Path
from typing import Literal, cast

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = Path(os.getenv("ENV_FILE", ".env.dev"))
if not ENV_FILE.is_absolute():
    ENV_FILE = PROJECT_ROOT / ENV_FILE
load_dotenv(ENV_FILE, override=False)


def _required(name: str) -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        raise RuntimeError(f"Не задана обязательная переменная окружения: {name}")
    return value.strip()


def _integer(name: str, *, minimum: int = 0) -> int:
    raw = _required(name)
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} должна быть целым числом") from exc
    if value < minimum:
        raise RuntimeError(f"{name} должна быть не меньше {minimum}")
    return value


def _boolean(name: str) -> bool:
    raw = _required(name).lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} должна содержать true или false")


def _optional_boolean(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} должна содержать true или false")


def _csv(name: str) -> tuple[str, ...]:
    values = tuple(value.strip() for value in _required(name).split(",") if value.strip())
    if not values:
        raise RuntimeError(f"{name} должна содержать хотя бы одно значение")
    return values


raw_mode = _required("APP_ENV").upper()
if raw_mode not in {"DEV", "PROD"}:
    raise RuntimeError("APP_ENV должна содержать DEV или PROD")
MODE = cast(Literal["DEV", "PROD"], raw_mode)

APP_TITLE = _required("APP_TITLE")
APP_DESCRIPTION = _required("APP_DESCRIPTION")
APP_VERSION = _required("APP_VERSION")
APP_HOST = _required("APP_HOST")
APP_PORT = _integer("APP_PORT", minimum=1)
APP_RELOAD = _boolean("APP_RELOAD")
APP_WORKERS = _integer("APP_WORKERS", minimum=1)
APP_DOCS_ENABLED = _boolean("APP_DOCS_ENABLED")
UVICORN_LOG_LEVEL = _required("UVICORN_LOG_LEVEL").lower()

PROXY_PREFIX = _required("PROXY_PREFIX").rstrip("/") or "/"
CORS_ALLOW_ORIGINS = list(_csv("CORS_ALLOW_ORIGINS"))
CORS_ALLOW_CREDENTIALS = _boolean("CORS_ALLOW_CREDENTIALS")
CORS_ALLOW_METHODS = list(_csv("CORS_ALLOW_METHODS"))
CORS_ALLOW_HEADERS = list(_csv("CORS_ALLOW_HEADERS"))

DATABASE_URL = _required("DATABASE_URL")
ROUTING_URL = os.getenv("ROUTING_URL", "https://routing.openstreetmap.de/routed-car").rstrip("/")
LOG_DIR = _required("LOG_DIR")
LOG_LEVEL = _required("LOG_LEVEL").upper()
FILE_LOG_LEVEL = _required("FILE_LOG_LEVEL").upper()
SQL_LOG_LEVEL = _required("SQL_LOG_LEVEL").upper()
LOG_MAX_BYTES = _integer("LOG_MAX_BYTES", minimum=1)
LOG_BACKUP_COUNT = _integer("LOG_BACKUP_COUNT", minimum=0)

SECRET_KEY = _required("SECRET_KEY")
ACCESS_TOKEN_EXPIRE_MINUTES = _integer("ACCESS_TOKEN_EXPIRE_MINUTES", minimum=1)

# Экспорт обезличенной аналитики для банка. Пустой токен отключает выгрузку.
ANALYTICS_EXPORT_TOKEN = os.getenv("ANALYTICS_EXPORT_TOKEN", "").strip()
ANALYTICS_MIN_GROUP_SIZE = int(os.getenv("ANALYTICS_MIN_GROUP_SIZE", "5"))
if ANALYTICS_MIN_GROUP_SIZE < 1:
    raise RuntimeError("ANALYTICS_MIN_GROUP_SIZE должна быть не меньше 1")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CLIENT_ID = os.getenv("TELEGRAM_CLIENT_ID", "").strip()
TELEGRAM_CLIENT_SECRET = os.getenv("TELEGRAM_CLIENT_SECRET", "").strip()
if TELEGRAM_BOT_TOKEN:
    bot_id = TELEGRAM_BOT_TOKEN.partition(":")[0]
    if TELEGRAM_CLIENT_ID and TELEGRAM_CLIENT_ID != bot_id:
        raise RuntimeError("Для Telegram Login и Mini App нужен один бот")
    TELEGRAM_CLIENT_ID = bot_id

SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "").strip()
SMTP_SECURITY = os.getenv("SMTP_SECURITY", "starttls").lower()
if SMTP_SECURITY not in {"ssl", "starttls", "none"}:
    raise RuntimeError("SMTP_SECURITY должна содержать ssl, starttls или none")

# В режиме разработки письмо можно прочитать локально без почтового сервера.
MAIL_OUTBOX = PROJECT_ROOT / ".outbox"
# Временный флаг для локальной отладки: печатать коды подтверждения в консоль.
MAIL_CODE_TO_CONSOLE = _optional_boolean("MAIL_CODE_TO_CONSOLE")

DATABASE_MODULES = [
    "src.database.auth_models",
    "src.database.travel_models",
]
TORTOISE_ORM = {
    "connections": {"default": DATABASE_URL},
    "apps": {
        "models": {
            "models": DATABASE_MODULES,
            "default_connection": "default",
            "migrations": "src.database.migrations",
        }
    },
}
