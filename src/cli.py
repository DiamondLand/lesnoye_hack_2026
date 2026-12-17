import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from uvicorn import run

from middleware import ProxyPrefixMiddleware, StaticCacheMiddleware, TimeMiddleware
from my_logger import logger
from src.api.v1 import analytics, auth, photo, profile, travel
from src.api.v1 import map as travel_map
from src.core import config
from src.core.lifespan import lifecycle
from src.database.auth_models import UserORM
from src.database.travel_models import VisitORM

app = FastAPI(
    title=config.APP_TITLE,
    description=config.APP_DESCRIPTION,
    version=config.APP_VERSION,
    docs_url="/docs" if config.APP_DOCS_ENABLED else None,
    redoc_url="/redoc" if config.APP_DOCS_ENABLED else None,
    lifespan=lifecycle,
)

start_time = time.time()
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc: RequestValidationError):
    """В ответах валидации не возвращаем пароли, коды и данные Telegram."""
    errors = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.get("/health", tags=["system"])
async def health() -> dict[str, float]:
    try:
        # Соединение с пустой базой ещё не означает готовность API к работе.
        await UserORM.all().limit(1).values("id")
        await VisitORM.all().limit(1).values("id")
    except Exception as exc:
        logger.exception("Проверка health завершилась ошибкой: база недоступна")
        raise HTTPException(status_code=503, detail="База данных недоступна") from exc
    return {"uptime": time.time() - start_time}


app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ALLOW_ORIGINS,
    allow_credentials=config.CORS_ALLOW_CREDENTIALS,
    allow_methods=config.CORS_ALLOW_METHODS,
    allow_headers=config.CORS_ALLOW_HEADERS,
)
app.add_middleware(StaticCacheMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(TimeMiddleware)
app.add_middleware(ProxyPrefixMiddleware)
app.include_router(auth.router, prefix="/api/v1/auth", tags=["Авторизация"])
app.include_router(travel.router, prefix="/api/v1", tags=["Дневник и поездки"])
app.include_router(photo.router, prefix="/api/v1/photos", tags=["Фотографии"])
app.include_router(travel_map.router, prefix="/api/v1", tags=["Карта и прогресс"])
app.include_router(profile.router, prefix="/api/v1", tags=["Личный кабинет"])
app.include_router(analytics.router, prefix="/api/v1", tags=["Аналитика"])
if FRONTEND_DIR.is_dir():
    app.mount(
        "/",
        StaticFiles(directory=FRONTEND_DIR, html=True),
        name="frontend",
    )


def _run(expected_mode: str | None = None) -> None:
    if expected_mode is not None and config.MODE != expected_mode:
        raise RuntimeError(f"Эта команда требует APP_ENV={expected_mode}, получено {config.MODE}")
    run(
        "src.cli:app",
        host=config.APP_HOST,
        port=config.APP_PORT,
        reload=config.APP_RELOAD,
        workers=config.APP_WORKERS,
        log_level=config.UVICORN_LOG_LEVEL,
    )


def main() -> None:
    _run()


def dev() -> None:
    _run("DEV")


def prod() -> None:
    _run("PROD")
