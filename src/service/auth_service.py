import asyncio
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request
from tortoise.exceptions import IntegrityError
from tortoise.expressions import F
from tortoise.transactions import in_transaction

from src.core import config
from src.core.config import ACCESS_TOKEN_EXPIRE_MINUTES
from src.core.security import create_access_token, hash_password, verify_password
from src.database.auth_models import AvatarORM, SessionORM, UserORM
from src.schema.auth_schema import (
    CodeSchema,
    DeleteAccountSchema,
    EmailChangeRequestSchema,
    EmailChangeSchema,
    LoginSchema,
    PasswordChangeSchema,
    PasswordSchema,
    RegisterSchema,
    TelegramOAuthSchema,
    TelegramSchema,
)
from src.service.mail_service import MailService
from src.service.telegram_service import TelegramProfile, TelegramService

MAX_ACTIVE_SESSIONS = 20
from src.utils.confirmation import (
    check_confirmation_code,
    consume_confirmation_code,
    send_confirmation_code,
)
from src.utils.rate_limit import enforce_rate_limit


def _client_info(request: Request | None) -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    user_agent = request.headers.get("user-agent")
    if user_agent:
        user_agent = user_agent[:512]
    address = request.client.host if request.client else None
    return user_agent, address


async def _revoke_sessions(user_id: int) -> None:
    await SessionORM.filter(user_id=user_id, revoked_at__isnull=True).update(
        revoked_at=datetime.now(UTC)
    )


async def _send_notice(email: str, subject: str, text: str) -> None:
    if not email or (config.MODE == "DEV" and not config.SMTP_HOST):
        return
    try:
        await asyncio.to_thread(MailService.send_notice, email, subject, text)
    except (OSError, ValueError, HTTPException):
        # Письмо-уведомление не должно отменять уже выполненную операцию.
        return


async def _token_response(
    user: UserORM, request: Request | None = None, expires_delta: timedelta | None = None
) -> dict:
    now = datetime.now(UTC)
    expires_at = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    active = SessionORM.filter(
        user_id=user.id, revoked_at__isnull=True, expires_at__gt=now
    )
    active_count = await active.count()
    if active_count >= MAX_ACTIVE_SESSIONS:
        excess = active_count - MAX_ACTIVE_SESSIONS + 1
        oldest_ids = await active.order_by("id").limit(excess).values_list("id", flat=True)
        await SessionORM.filter(id__in=oldest_ids).update(revoked_at=now)
    user_agent, ip = _client_info(request)
    session = await SessionORM.create(
        user=user,
        user_agent=user_agent,
        ip=ip,
        last_used_at=datetime.now(UTC),
        expires_at=expires_at,
    )
    token = create_access_token(
        {
            "sub": str(user.id),
            "version": user.token_version,
            "sid": session.id,
        },
        expires_delta=expires_delta,
    )
    return {
        "access_token": token,
        "expires_at": expires_at,
        "user": user,
    }


async def _fill_telegram_profile(user: UserORM, profile: TelegramProfile) -> UserORM:
    avatar = None
    if not user.has_avatar and profile.photo_url:
        try:
            avatar = await asyncio.wait_for(asyncio.to_thread(profile.avatar), timeout=3)
        except TimeoutError:
            pass
    # Recheck empty fields after downloading so a concurrent profile edit wins.
    account = UserORM.filter(id=user.id, telegram_id=profile.id, is_deleted=False)
    if profile.name and not user.display_name:
        if await account.filter(display_name__isnull=True).update(display_name=profile.name):
            user.display_name = profile.name
    if avatar:
        async with in_transaction():
            now = datetime.now(UTC)
            if await account.filter(avatar_updated_at__isnull=True).update(avatar_updated_at=now):
                await AvatarORM.get_or_create(user=user, defaults={"image": avatar})
                user.avatar_updated_at = now
    return user


class AuthService:
    @staticmethod
    async def register(schema: RegisterSchema, request: Request | None = None) -> dict:
        code = await check_confirmation_code(schema, "register")
        profile = None
        password_hash = None
        if schema.telegram:
            profile = await asyncio.to_thread(TelegramService.verify, schema.telegram)
        if schema.password:
            password_hash = await asyncio.to_thread(
                hash_password, schema.password.get_secret_value()
            )
        try:
            async with in_transaction():
                await consume_confirmation_code(code)
                user = await UserORM.create(
                    email=schema.email,
                    password_hash=password_hash,
                    telegram_id=profile.id if profile else None,
                )
                session = await _token_response(user, request)
        except IntegrityError as exc:
            raise HTTPException(409, "Почта или Telegram уже заняты") from exc
        if profile:
            await _fill_telegram_profile(user, profile)
        return session

    @staticmethod
    async def login(schema: LoginSchema, request: Request | None = None) -> dict:
        _, ip = _client_info(request)
        await enforce_rate_limit(
            "login",
            f"{schema.email}:{ip or 'unknown'}",
            limit=20,
            window=timedelta(minutes=5),
        )
        user = await UserORM.get_or_none(email=schema.email, is_deleted=False)
        valid = user and await asyncio.to_thread(
            verify_password, schema.password.get_secret_value(), user.password_hash
        )
        if not valid or not user:
            raise HTTPException(401, "Неверная почта или пароль")
        async with in_transaction():
            # Между проверкой пароля и выдачей сессии пароль мог измениться.
            current = (
                await UserORM.filter(id=user.id, password_hash=user.password_hash, is_deleted=False)
                .select_for_update()
                .first()
            )
            if not current:
                raise HTTPException(401, "Пароль изменился")
            return await _token_response(current, request)

    @staticmethod
    async def change_password(schema: PasswordSchema, request: Request | None = None) -> dict:
        code = await check_confirmation_code(schema, "password")
        encoded = await asyncio.to_thread(hash_password, schema.new_password.get_secret_value())
        try:
            async with in_transaction():
                await consume_confirmation_code(code)
                user = (
                    await UserORM.filter(email=schema.email, is_deleted=False)
                    .select_for_update()
                    .first()
                )
                if not user:
                    raise HTTPException(400, "Пользователь не найден")
                user.password_hash = encoded
                user.token_version += 1
                await user.save()
                await _revoke_sessions(user.id)

                result = await _token_response(user, request)
            await _send_notice(
                user.email,
                f"Пароль изменён | {config.APP_TITLE}",
                "Пароль от вашего аккаунта изменён. Если это были не вы, срочно свяжитесь с поддержкой.",
            )
            return result
        except IntegrityError as exc:
            raise HTTPException(409, "Не удалось изменить пароль") from exc

    @staticmethod
    async def request_password_change_code(user: UserORM) -> dict[str, str] | str:
        if user.needs_email:
            raise HTTPException(400, "Сначала привяжите почту")
        return await send_confirmation_code(user.email, "password_change")

    @staticmethod
    async def change_password_authenticated(
        user: UserORM, schema: PasswordChangeSchema, request: Request | None = None
    ) -> dict:
        if user.needs_email:
            raise HTTPException(400, "Сначала привяжите почту")
        if user.has_password and not schema.current_password:
            raise HTTPException(422, "Введите текущий пароль")
        if user.has_password and not await asyncio.to_thread(
            verify_password, schema.current_password.get_secret_value(), user.password_hash
        ):
            raise HTTPException(401, "Неверный текущий пароль")
        code = await check_confirmation_code(
            CodeSchema(email=user.email, code=schema.code), "password_change"
        )
        encoded = await asyncio.to_thread(hash_password, schema.new_password.get_secret_value())
        async with in_transaction():
            await consume_confirmation_code(code)
            current = (
                await UserORM.filter(id=user.id, is_deleted=False)
                .select_for_update()
                .first()
            )
            if not current or current.password_hash != user.password_hash or current.email != user.email:
                raise HTTPException(401, "Пароль изменился")
            current.password_hash = encoded
            current.token_version += 1
            await current.save()
            await _revoke_sessions(current.id)
            result = await _token_response(current, request)
            email = current.email
        await _send_notice(
            email,
            f"Пароль изменён | {config.APP_TITLE}",
            "Пароль от вашего аккаунта изменён. Если это были не вы, срочно свяжитесь с поддержкой.",
        )
        return result

    @staticmethod
    async def request_email_change_code(
        user: UserORM, schema: EmailChangeRequestSchema
    ) -> dict[str, str] | str:
        if not user.needs_email and not user.has_password:
            raise HTTPException(400, "Сначала создайте пароль в разделе безопасности")
        if schema.new_email == user.email:
            raise HTTPException(422, "Почта не изменилась")
        if await UserORM.filter(email=schema.new_email, is_deleted=False).exists():
            raise HTTPException(409, "Почта уже занята")
        return await send_confirmation_code(schema.new_email, "email_change")

    @staticmethod
    async def change_email(user: UserORM, schema: EmailChangeSchema) -> UserORM:
        first_email = user.needs_email and not user.has_password
        if not first_email:
            if not user.has_password:
                raise HTTPException(400, "Сначала создайте пароль в разделе безопасности")
            if not schema.password:
                raise HTTPException(422, "Введите текущий пароль")
            if not await asyncio.to_thread(
                verify_password, schema.password.get_secret_value(), user.password_hash
            ):
                raise HTTPException(401, "Неверный пароль")
        code = await check_confirmation_code(
            CodeSchema(email=schema.new_email, code=schema.code), "email_change"
        )
        old_email = user.email
        try:
            async with in_transaction():
                await consume_confirmation_code(code)
                current = (
                    await UserORM.filter(id=user.id, is_deleted=False)
                    .select_for_update()
                    .first()
                )
                if (
                    not current or current.email != old_email
                    or current.password_hash != user.password_hash
                    or current.telegram_id != user.telegram_id
                ):
                    raise HTTPException(401, "Требуется повторный вход")
                if await UserORM.filter(email=schema.new_email).exclude(id=user.id).exists():
                    raise HTTPException(409, "Почта уже занята")
                current.email = schema.new_email
                await current.save()
                result = current
            if first_email:
                return result
            await _send_notice(
                old_email,
                f"Почта аккаунта изменена | {config.APP_TITLE}",
                f"Почта вашего аккаунта изменена на {schema.new_email}. Если это были не вы, срочно свяжитесь с поддержкой.",
            )
            return result
        except IntegrityError as exc:
            raise HTTPException(409, "Почта уже занята") from exc

    @staticmethod
    async def request_delete_code(user: UserORM) -> dict[str, str] | str:
        return await send_confirmation_code(user.email, "delete_account")

    @staticmethod
    async def delete_account(user: UserORM, schema: DeleteAccountSchema) -> None:
        old_email = user.email
        code = None
        if schema.password:
            valid = await asyncio.to_thread(
                verify_password, schema.password.get_secret_value(), user.password_hash
            )
            if not valid:
                raise HTTPException(401, "Неверный пароль")
        else:
            code = await check_confirmation_code(
                CodeSchema(email=user.email, code=schema.code), "delete_account"
            )
        async with in_transaction():
            current = (
                await UserORM.filter(id=user.id, is_deleted=False)
                .select_for_update()
                .first()
            )
            if not current:
                raise HTTPException(401, "Требуется повторный вход")
            if code is not None:
                await consume_confirmation_code(code)
            current.is_deleted = True
            current.token_version += 1
            current.email = f"deleted-{current.id}@deleted.invalid"
            current.password_hash = None
            current.telegram_id = None
            current.display_name = None
            current.bio = None
            current.home_region_code = None
            current.avatar_updated_at = None
            await current.save()
            await _revoke_sessions(current.id)
            await AvatarORM.filter(user_id=current.id).delete()
        await _send_notice(
            old_email,
            f"Аккаунт удалён | {config.APP_TITLE}",
            "Ваш аккаунт удалён. Если это были не вы, срочно свяжитесь с поддержкой.",
        )

    @staticmethod
    async def telegram(schema: TelegramSchema, request: Request | None = None) -> dict:
        profile = await asyncio.to_thread(TelegramService.verify, schema)
        telegram_id = profile.id
        user = await UserORM.get_or_none(telegram_id=telegram_id, is_deleted=False)
        if not user:
            try:
                user = await UserORM.create(
                    email=f"telegram-{telegram_id}@telegram.invalid",
                    telegram_id=telegram_id,
                )
            except IntegrityError:
                user = await UserORM.get_or_none(telegram_id=telegram_id, is_deleted=False)
                if not user:
                    raise HTTPException(409, "Не удалось создать Telegram-профиль")
        await _fill_telegram_profile(user, profile)
        return await _token_response(user, request)

    @staticmethod
    async def telegram_oauth(
        schema: TelegramOAuthSchema, request: Request | None = None
    ) -> dict:
        id_token = await asyncio.to_thread(TelegramService.exchange_code, schema)
        return await AuthService.telegram(TelegramSchema(id_token=id_token), request)

    @staticmethod
    async def link_telegram_oauth(user: UserORM, schema: TelegramOAuthSchema) -> UserORM:
        id_token = await asyncio.to_thread(TelegramService.exchange_code, schema)
        return await AuthService.link_telegram(user, TelegramSchema(id_token=id_token))

    @staticmethod
    async def link_telegram(user: UserORM, schema: TelegramSchema) -> UserORM:
        profile = await asyncio.to_thread(TelegramService.verify, schema)
        telegram_id = profile.id
        if user.telegram_id == telegram_id:
            return await _fill_telegram_profile(user, profile)
        try:
            updated = await UserORM.filter(id=user.id, telegram_id__isnull=True).update(
                telegram_id=telegram_id,
                updated_at=datetime.now(UTC),
                version=F("version") + 1,
            )
        except IntegrityError as exc:
            raise HTTPException(409, "Telegram уже привязан к другому профилю") from exc
        if not updated:
            raise HTTPException(409, "К профилю уже привязан Telegram")
        user.telegram_id = telegram_id
        return await _fill_telegram_profile(user, profile)

    @staticmethod
    async def logout(user: UserORM) -> None:
        async with in_transaction():
            await UserORM.filter(id=user.id).update(token_version=F("token_version") + 1)
            await _revoke_sessions(user.id)

    @staticmethod
    async def logout_current(user: UserORM) -> None:
        session_id = getattr(user, "session_id", None)
        if session_id:
            await SessionORM.filter(
                id=session_id, user_id=user.id, revoked_at__isnull=True
            ).update(revoked_at=datetime.now(UTC))

    @staticmethod
    async def sessions(user: UserORM) -> list[dict]:
        now = datetime.now(UTC)
        rows = await SessionORM.filter(
            user_id=user.id, revoked_at__isnull=True, expires_at__gt=now
        ).order_by("-id")
        current_id = getattr(user, "session_id", None)
        return [
            {
                "id": row.id,
                "current": row.id == current_id,
                "user_agent": row.user_agent,
                "ip": row.ip,
                "created_at": row.created_at,
                "last_used_at": row.last_used_at,
                "expires_at": row.expires_at,
            }
            for row in rows
        ]

    @staticmethod
    async def revoke_session(user: UserORM, session_id: int) -> None:
        updated = await SessionORM.filter(
            id=session_id,
            user_id=user.id,
            revoked_at__isnull=True,
            expires_at__gt=datetime.now(UTC),
        ).update(revoked_at=datetime.now(UTC))
        if not updated:
            raise HTTPException(404, "Сессия не найдена")
