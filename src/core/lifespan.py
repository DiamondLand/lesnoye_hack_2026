import inspect
from contextlib import asynccontextmanager

from fastapi import FastAPI
from tortoise import Tortoise
from tortoise.exceptions import DBConnectionError
from tortoise.migrations.executor import MigrationExecutor

from my_logger import logger
from src.core.config import DATABASE_URL, MODE, TORTOISE_ORM

TORTOISE_INIT_SUPPORTS_GLOBAL_FALLBACK = (
    "_enable_global_fallback" in inspect.signature(Tortoise.init).parameters
)


async def init_db() -> None:
    init_kwargs = {"config": TORTOISE_ORM}
    if TORTOISE_INIT_SUPPORTS_GLOBAL_FALLBACK:
        init_kwargs["_enable_global_fallback"] = True
    try:
        await Tortoise.init(**init_kwargs)
        if MODE == "DEV" and DATABASE_URL.startswith("sqlite://"):
            # В локальной базе применяем те же миграции, что и на сервере.
            executor = MigrationExecutor(Tortoise.get_connection("default"), TORTOISE_ORM["apps"])
            await executor.migrate(direction="forward")
        logger.info("База данных инициализирована")
    except DBConnectionError:
        logger.exception("Не удалось инициализировать базу данных")
        raise


async def close_db() -> None:
    await Tortoise.close_connections()


@asynccontextmanager
async def lifecycle(app: FastAPI):
    await init_db()
    try:
        yield
    finally:
        await close_db()
