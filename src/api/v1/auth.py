from fastapi import APIRouter, Request, Response, UploadFile, status

from src.core import config
from src.schema.auth_schema import (
    AuthSessionSchema,
    CodeRequestSchema,
    DeleteAccountSchema,
    EmailChangeRequestSchema,
    EmailChangeSchema,
    LoginSchema,
    PasswordChangeSchema,
    PasswordSchema,
    RegisterSchema,
    SessionSchema,
    TelegramOAuthSchema,
    TelegramSchema,
    UserSchema,
    UserUpdateSchema,
)
from src.service.auth_service import AuthService
from src.service.profile_service import ProfileService
from src.utils.confirmation import send_confirmation_code
from src.utils.depends import CurrentUser

router = APIRouter()


@router.get("/telegram/config", summary="Публичная конфигурация входа через Telegram")
async def telegram_config() -> dict[str, bool | str | None]:
    """Return only values that are safe to expose to the browser."""
    return {
        "enabled": bool(config.TELEGRAM_BOT_TOKEN or config.TELEGRAM_CLIENT_ID),
        "client_id": config.TELEGRAM_CLIENT_ID or None,
    }


@router.post("/code", summary="Получить код регистрации или смены пароля")
async def request_code(schema: CodeRequestSchema) -> dict[str, str] | str:
    return await send_confirmation_code(schema.email, schema.purpose)


@router.post(
    "/register",
    response_model=SessionSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Подтвердить почту и создать профиль",
)
async def register(schema: RegisterSchema, request: Request):
    return await AuthService.register(schema, request)


@router.post("/login", response_model=SessionSchema, summary="Войти по email и паролю")
async def login(schema: LoginSchema, request: Request):
    return await AuthService.login(schema, request)


@router.post(
    "/password", response_model=SessionSchema, summary="Задать новый пароль по коду из письма"
)
async def change_password(schema: PasswordSchema, request: Request):
    return await AuthService.change_password(schema, request)


@router.post(
    "/password/change/code",
    summary="Отправить код подтверждения смены пароля в личном кабинете",
)
async def request_password_change_code(user: CurrentUser) -> dict[str, str] | str:
    return await AuthService.request_password_change_code(user)


@router.post(
    "/password/change",
    response_model=SessionSchema,
    summary="Сменить пароль из личного кабинета по коду",
)
async def change_password_authenticated(
    schema: PasswordChangeSchema, user: CurrentUser, request: Request
):
    return await AuthService.change_password_authenticated(user, schema, request)


@router.post("/email/change/code", summary="Отправить код на новую почту")
async def request_email_change_code(
    schema: EmailChangeRequestSchema, user: CurrentUser
) -> dict[str, str] | str:
    return await AuthService.request_email_change_code(user, schema)


@router.post(
    "/email/change", response_model=UserSchema, summary="Подтвердить смену почты"
)
async def change_email(schema: EmailChangeSchema, user: CurrentUser):
    return await AuthService.change_email(user, schema)


@router.post("/delete/code", summary="Отправить код для удаления аккаунта")
async def request_delete_code(user: CurrentUser) -> dict[str, str] | str:
    return await AuthService.request_delete_code(user)


@router.post("/telegram", response_model=SessionSchema, summary="Войти через Telegram")
async def telegram(schema: TelegramSchema, request: Request):
    return await AuthService.telegram(schema, request)


@router.post("/telegram/oauth", response_model=SessionSchema, summary="Завершить Telegram OAuth вход")
async def telegram_oauth(schema: TelegramOAuthSchema, request: Request):
    return await AuthService.telegram_oauth(schema, request)


@router.post("/telegram/oauth/link", response_model=UserSchema, summary="Привязать Telegram через OAuth")
async def link_telegram_oauth(schema: TelegramOAuthSchema, user: CurrentUser):
    return await AuthService.link_telegram_oauth(user, schema)


@router.post("/telegram/link", response_model=UserSchema, summary="Привязать Telegram к профилю")
async def link_telegram(schema: TelegramSchema, user: CurrentUser):
    return await AuthService.link_telegram(user, schema)


@router.get("/me", response_model=UserSchema, summary="Получить свой профиль")
async def me(user: CurrentUser):
    return user


@router.patch("/me", response_model=UserSchema, summary="Редактировать профиль")
async def update_me(schema: UserUpdateSchema, user: CurrentUser):
    return await ProfileService.update(user, schema)


@router.put("/me/avatar", response_model=UserSchema, summary="Загрузить или заменить аватар")
async def upload_avatar(file: UploadFile, user: CurrentUser):
    return await ProfileService.upload_avatar(user, file)


@router.get(
    "/me/avatar",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    summary="Получить свой аватар",
)
async def get_avatar(user: CurrentUser):
    content = await ProfileService.avatar_content(user)
    return Response(
        content, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"}
    )


@router.delete("/me/avatar", status_code=204, summary="Удалить аватар")
async def delete_avatar(user: CurrentUser):
    await ProfileService.delete_avatar(user)


@router.delete("/me", status_code=204, summary="Удалить аккаунт")
async def delete_account(schema: DeleteAccountSchema, user: CurrentUser):
    await AuthService.delete_account(user, schema)


@router.get(
    "/sessions",
    response_model=list[AuthSessionSchema],
    summary="Активные сеансы пользователя",
)
async def sessions(user: CurrentUser):
    return await AuthService.sessions(user)


@router.delete("/sessions/{session_id}", status_code=204, summary="Отозвать сеанс")
async def revoke_session(session_id: int, user: CurrentUser):
    await AuthService.revoke_session(user, session_id)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Завершить все сеансы")
async def logout(user: CurrentUser):
    await AuthService.logout(user)


@router.post(
    "/logout/current", status_code=status.HTTP_204_NO_CONTENT, summary="Завершить текущий сеанс"
)
async def logout_current(user: CurrentUser):
    await AuthService.logout_current(user)
