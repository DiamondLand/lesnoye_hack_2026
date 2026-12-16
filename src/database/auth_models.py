from datetime import datetime

from tortoise import fields

from src.core.abstract import BaseORM


class UserORM(BaseORM):
    """Единый профиль для браузера и Telegram Mini App."""

    email: str = fields.CharField(max_length=254, unique=True)
    password_hash: str | None = fields.CharField(max_length=255, null=True)
    token_version: int = fields.IntField(default=0)
    telegram_id: int | None = fields.BigIntField(unique=True, null=True)

    class Meta:
        table = "traveler"


class EmailCodeORM(BaseORM):
    """Для каждого действия на один адрес действует только последний код."""

    email: str = fields.CharField(max_length=254)
    purpose: str = fields.CharField(max_length=16)
    code_hash: str = fields.CharField(max_length=255)
    attempts: int = fields.IntField(default=0)
    expires_at: datetime = fields.DatetimeField()

    class Meta:
        table = "email_code"
        unique_together = (("email", "purpose"),)
