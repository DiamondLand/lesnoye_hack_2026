from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TaskCreateSchema(BaseModel):
    """Данные для создания задачи."""

    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)


class TaskUpdateSchema(BaseModel):
    """Поля задачи, которые можно изменить частично."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    is_completed: bool | None = None


class TaskSchema(BaseModel):
    """Представление задачи в ответе API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str | None
    is_completed: bool
    is_deleted: bool
    version: int
    created_at: datetime
    updated_at: datetime
