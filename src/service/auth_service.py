import asyncio
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from tortoise.exceptions import IntegrityError
from tortoise.expressions import F
from tortoise.transactions import in_transaction

from src.core.config import ACCESS_TOKEN_EXPIRE_MINUTES
from src.core.security import create_access_token, hash_password, verify_password
from src.database.auth_models import UserORM
from src.schema.auth_schema import (
    LoginSchema,
    PasswordSchema,
    RegisterSchema,
    TelegramSchema,
)
from src.service.telegram_service import TelegramService
from src.utils.confirmation import (
    check_confirmation_code,
    consume_confirmation_code,
)


def _token_response(user: UserORM) -> dict:
    token = create_access_token({"sub": str(user.id), "version": user.token_version})
    return {
        "access_token": token,
        "expires_at": datetime.now(UTC) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
        "user": user,
    }


class AuthService:
    @staticmethod
    async def register(schema: RegisterSchema) -> dict:
        code = await check_confirmation_code(schema, "register")
        telegram_id = None
        password_hash = None
        if schema.telegram:
            telegram_id = await asyncio.to_thread(TelegramService.verify, schema.telegram)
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
                    telegram_id=telegram_id,
                )
                return _token_response(user)
        except IntegrityError as exc:
            raise HTTPException(409, "Почта или Telegram уже заняты") from exc

    @staticmethod
    async def login(schema: LoginSchema) -> dict:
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
            return _token_response(current)

    @staticmethod
    async def change_password(schema: PasswordSchema) -> dict:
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

                return _token_response(user)
        except IntegrityError as exc:
            raise HTTPException(409, "Не удалось изменить пароль") from exc

    @staticmethod
    async def telegram(schema: TelegramSchema) -> dict:
        telegram_id = await asyncio.to_thread(TelegramService.verify, schema)
        user = await UserORM.get_or_none(telegram_id=telegram_id, is_deleted=False)
        if not user:
            raise HTTPException(404, "Зарегистрируйтесь или привяжите Telegram в профиле")
        return _token_response(user)

    @staticmethod
    async def link_telegram(user: UserORM, schema: TelegramSchema) -> UserORM:
        telegram_id = await asyncio.to_thread(TelegramService.verify, schema)
        if user.telegram_id == telegram_id:
            return user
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
        return user

    @staticmethod
    async def logout(user: UserORM) -> None:
        await UserORM.filter(id=user.id).update(token_version=F("token_version") + 1)
