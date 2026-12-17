from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

Password = Annotated[SecretStr, Field(min_length=8, max_length=128)]
DisplayName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Bio = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
RegionCode = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8)
]
Code = Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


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
    code: Code


class TelegramSchema(InputSchema):
    """Исходная строка Mini App или токен Telegram Login из браузера."""

    init_data: str | None = Field(default=None, min_length=1, max_length=16384)
    id_token: str | None = Field(default=None, min_length=1, max_length=16384)

    @model_validator(mode="after")
    def check_source(self):
        if bool(self.init_data) == bool(self.id_token):
            raise ValueError("Укажите либо init_data, либо id_token")
        return self


class TelegramOAuthSchema(InputSchema):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]
    code_verifier: Annotated[
        str, StringConstraints(pattern=r"^[A-Za-z0-9._~-]{43,128}$")
    ] | None = None
    redirect_uri: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)
    ]

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_code(cls, data: object) -> object:
        # Уже открытые вкладки предыдущей версии сайта отправляют oauth_code.
        if isinstance(data, dict) and "oauth_code" in data and "code" not in data:
            data = data.copy()
            data["code"] = data.pop("oauth_code")
        return data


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


class PasswordChangeSchema(InputSchema):
    current_password: Password | None = None
    new_password: Password
    code: Code


class EmailChangeRequestSchema(InputSchema):
    new_email: EmailStr = Field(max_length=254)

    @field_validator("new_email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class EmailChangeSchema(EmailChangeRequestSchema):
    password: Password | None = None
    code: Code


class DeleteAccountSchema(InputSchema):
    password: Password | None = None
    code: Code | None = None

    @model_validator(mode="after")
    def check_confirmation(self):
        if bool(self.password) == bool(self.code):
            raise ValueError("Укажите пароль или код подтверждения")
        return self


class UserSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    telegram_id: int | None
    created_at: datetime
    display_name: str | None = None
    bio: str | None = None
    home_region_code: str | None = None
    has_avatar: bool = False
    has_password: bool

    @field_validator("home_region_code")
    @classmethod
    def normalize_legacy_region(cls, value: str | None) -> str | None:
        return {"UA-43": "RU-CR", "UA-40": "RU-SV"}.get(value, value)


class UserUpdateSchema(InputSchema):
    display_name: DisplayName | None = None
    bio: Bio | None = None
    home_region_code: RegionCode | None = None


class SessionSchema(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserSchema


class AuthSessionSchema(BaseModel):
    id: int
    current: bool
    user_agent: str | None
    ip: str | None
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime


class SettingsSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    language: str
    map_theme: str
    email_notifications: bool
    private_profile: bool


class SettingsUpdateSchema(InputSchema):
    language: str | None = Field(default=None, min_length=2, max_length=8, pattern=r"^[a-z]+$")
    map_theme: Literal["light", "dark", "system"] | None = None
    email_notifications: bool | None = None
    private_profile: bool | None = None

    @field_validator("language", "map_theme", "email_notifications", "private_profile")
    @classmethod
    def check_not_null(cls, value):
        if value is None:
            raise ValueError("Поле нельзя обнулить")
        return value
