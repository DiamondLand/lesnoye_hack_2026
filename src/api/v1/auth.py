from fastapi import APIRouter, status

from src.schema.auth_schema import (
    CodeRequestSchema,
    LoginSchema,
    PasswordSchema,
    RegisterSchema,
    SessionSchema,
    TelegramSchema,
    UserSchema,
)
from src.service.auth_service import AuthService
from src.utils.confirmation import send_confirmation_code
from src.utils.depends import CurrentUser

router = APIRouter()


@router.post("/code", summary="Получить код регистрации или смены пароля")
async def request_code(schema: CodeRequestSchema) -> dict[str, str] | str:
    return await send_confirmation_code(schema.email, schema.purpose)


@router.post(
    "/register",
    response_model=SessionSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Подтвердить почту и создать профиль",
)
async def register(schema: RegisterSchema):
    return await AuthService.register(schema)


@router.post("/login", response_model=SessionSchema, summary="Войти по email и паролю")
async def login(schema: LoginSchema):
    return await AuthService.login(schema)


@router.post(
    "/password", response_model=SessionSchema, summary="Задать новый пароль по коду из письма"
)
async def change_password(schema: PasswordSchema):
    return await AuthService.change_password(schema)


@router.post("/telegram", response_model=SessionSchema, summary="Войти через Telegram")
async def telegram(schema: TelegramSchema):
    return await AuthService.telegram(schema)


@router.post("/telegram/link", response_model=UserSchema, summary="Привязать Telegram к профилю")
async def link_telegram(schema: TelegramSchema, user: CurrentUser):
    return await AuthService.link_telegram(user, schema)


@router.get("/me", response_model=UserSchema, summary="Получить свой профиль")
async def me(user: CurrentUser):
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Завершить все сеансы")
async def logout(user: CurrentUser):
    await AuthService.logout(user)
