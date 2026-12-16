"""Базовые классы для моделей и HTTP-исключений приложения."""

from __future__ import annotations

import datetime
from typing import Any

from fastapi import HTTPException
from tortoise import Model, fields
from tortoise.signals import pre_save


async def pre_save_model(
    sender: Any,
    instance: BaseORM,
    using_db: str,
    update_fields: list[str],
) -> None:
    """Увеличить версию записи перед сохранением."""
    instance.version += 1


class BaseORM(Model):
    """Общие поля, которые полезны для большинства сущностей."""

    id: int = fields.IntField(pk=True)
    created_at: datetime.datetime = fields.DatetimeField(auto_now_add=True)
    updated_at: datetime.datetime = fields.DatetimeField(auto_now=True)
    # Мягкое удаление оставляет запись в базе, но исключает её из выдачи.
    is_deleted: bool = fields.BooleanField(default=False)
    # Версия помогает отслеживать количество изменений записи.
    version: int = fields.IntField(default=0)

    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        pre_save(cls)(pre_save_model)

    class Meta:
        abstract = True


class BaseHTTPException(HTTPException):
    """Исключение с единым описанием и HTTP-кодом."""

    status_code = 500
    detail = "Внутренняя ошибка приложения"

    def __init__(self) -> None:
        super().__init__(status_code=self.status_code, detail=self.detail)

    @classmethod
    def get_dict(cls) -> dict[str, str]:
        return {"detail": cls.detail}
