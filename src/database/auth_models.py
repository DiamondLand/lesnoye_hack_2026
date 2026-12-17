from datetime import datetime

from tortoise import fields

from src.core.abstract import BaseORM


class UserORM(BaseORM):
    """Единый профиль для браузера и Telegram Mini App."""

    email: str = fields.CharField(max_length=254, unique=True)
    password_hash: str | None = fields.CharField(max_length=255, null=True)
    token_version: int = fields.IntField(default=0)
    telegram_id: int | None = fields.BigIntField(unique=True, null=True)
    display_name: str | None = fields.CharField(max_length=100, null=True)
    bio: str | None = fields.TextField(null=True)
    home_region_code: str | None = fields.CharField(max_length=8, null=True)
    avatar_updated_at: datetime | None = fields.DatetimeField(null=True)

    @property
    def has_password(self) -> bool:
        return bool(self.password_hash)

    @property
    def needs_email(self) -> bool:
        return self.telegram_id is not None and self.email == f"telegram-{self.telegram_id}@telegram.invalid"

    @property
    def has_avatar(self) -> bool:
        return self.avatar_updated_at is not None

    class Meta:
        table = "traveler"


class AvatarORM(BaseORM):
    """Аватар пользователя храним отдельно от профиля, чтобы не грузить его каждый раз."""

    user = fields.OneToOneField("models.UserORM", related_name="avatar")
    image: bytes = fields.BinaryField()

    class Meta:
        table = "user_avatar"


class UserSettingsORM(BaseORM):
    """Настройки личного кабинета."""

    user = fields.OneToOneField("models.UserORM", related_name="settings")
    language: str = fields.CharField(max_length=8, default="ru")
    map_theme: str = fields.CharField(max_length=16, default="system")
    email_notifications: bool = fields.BooleanField(default=False)
    email_opted_in_at: datetime | None = fields.DatetimeField(null=True)
    private_profile: bool = fields.BooleanField(default=False)

    class Meta:
        table = "user_settings"


class SessionORM(BaseORM):
    """Активная сессия пользователя. JWT ссылается на неё через claim sid."""

    user = fields.ForeignKeyField("models.UserORM", related_name="sessions")
    user_agent: str | None = fields.CharField(max_length=512, null=True)
    ip: str | None = fields.CharField(max_length=64, null=True)
    last_used_at: datetime | None = fields.DatetimeField(null=True)
    expires_at: datetime = fields.DatetimeField()
    revoked_at: datetime | None = fields.DatetimeField(null=True)

    class Meta:
        table = "auth_session"
        indexes = (("user", "revoked_at"), ("expires_at",))


class UserAchievementORM(BaseORM):
    """Полученное пользователем достижение с датой открытия."""

    user = fields.ForeignKeyField("models.UserORM", related_name="achievements")
    key: str = fields.CharField(max_length=64)
    unlocked_at: datetime = fields.DatetimeField(auto_now_add=True)
    seen_at: datetime | None = fields.DatetimeField(null=True)

    class Meta:
        table = "user_achievement"
        unique_together = (("user", "key"),)


class RateLimitORM(BaseORM):
    """Счётчик запросов в скользящем окне (коды на почту, попытки входа)."""

    key: str = fields.CharField(max_length=64, unique=True)
    hits: int = fields.IntField(default=0)
    window_started_at: datetime = fields.DatetimeField()

    class Meta:
        table = "rate_limit"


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
