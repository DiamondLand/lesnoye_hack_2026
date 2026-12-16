from tortoise import fields

from src.core.abstract import BaseORM


class TaskORM(BaseORM):
    """Пример предметной модели, которую можно заменить своей сущностью."""

    title: str = fields.CharField(max_length=200)
    description: str = fields.TextField(null=True)
    is_completed: bool = fields.BooleanField(default=False)

    class Meta:
        table = "task"
        ordering = ("-created_at",)
