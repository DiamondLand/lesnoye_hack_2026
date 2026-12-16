from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

Password = Annotated[SecretStr, Field(min_length=8, max_length=128)]


class InputSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmailSchema(InputSchema):
    email: EmailStr = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class CodeRequestSchema(EmailSchema):
    purpose: Literal["register", "password"]


class CodeSchema(EmailSchema):
    code: str = Field(pattern=r"^[0-9]{6}$")


class TelegramSchema(InputSchema):
    """Исходная строка Mini App или токен Telegram Login из браузера."""

    init_data: str | None = Field(default=None, min_length=1, max_length=16384)
    id_token: str | None = Field(default=None, min_length=1, max_length=16384)

    @model_validator(mode="after")
    def check_source(self):
        if bool(self.init_data) == bool(self.id_token):
            raise ValueError("Укажите либо init_data, либо id_token")
        return self


class RegisterSchema(CodeSchema):
    password: Password | None = None
    telegram: TelegramSchema | None = None

    @model_validator(mode="after")
    def check_credentials(self):
        if not self.password and not self.telegram:
            raise ValueError("Укажите пароль или данные Telegram")
        return self


class LoginSchema(EmailSchema):
    password: Password


class PasswordSchema(CodeSchema):
    new_password: Password


class UserSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    telegram_id: int | None
    created_at: datetime


class SessionSchema(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserSchema
