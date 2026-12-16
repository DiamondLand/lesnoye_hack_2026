import asyncio
import hashlib
import hmac
import logging
import smtplib
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from tortoise.expressions import F

from src.core import config
from src.core.config import SECRET_KEY
from src.database.auth_models import EmailCodeORM, UserORM
from src.schema.auth_schema import CodeSchema
from src.service.mail_service import MailService
from src.utils.generator import generate_temp_code
from src.utils.rate_limit import enforce_rate_limit

logger = logging.getLogger("backend")


def _code_hash(email: str, purpose: str, code: str) -> str:
    return hmac.new(
        SECRET_KEY.encode(), f"{email}:{purpose}:{code}".encode(), hashlib.sha256
    ).hexdigest()


PURPOSE_REQUIRES_EXISTING_USER = {
    "register": False,
    "password": True,
    "password_change": True,
    "delete_account": True,
    "email_change": False,
}


async def send_confirmation_code(email: str, purpose: str) -> dict[str, str] | str:
    """Создать код, сохранить его и отправить на почту."""
    result = {"message": "Если действие доступно, код отправлен на почту"}
    if config.MODE == "DEV" and config.MAIL_CODE_TO_CONSOLE:
        result = {"message": "Если действие доступно, код показан в консоли backend. Письмо может не прийти."}
    if purpose not in PURPOSE_REQUIRES_EXISTING_USER:
        raise ValueError(f"Неизвестное назначение кода: {purpose}")
    exists = await UserORM.filter(email=email, is_deleted=False).exists()
    if exists != PURPOSE_REQUIRES_EXISTING_USER[purpose]:
        return result
    await enforce_rate_limit(
        "code", f"{email}:{purpose}", limit=5, window=timedelta(minutes=15)
    )

    code = generate_temp_code()
    encoded = _code_hash(email, purpose, code)
    await EmailCodeORM.update_or_create(
        email=email,
        purpose=purpose,
        defaults={
            "code_hash": encoded,
            "attempts": 0,
            "expires_at": datetime.now(UTC) + timedelta(minutes=10),
        },
    )

    # Для локальной проверки раскомментируйте следующую строку.
    # return code

    try:
        await asyncio.to_thread(MailService.send_code, email, purpose, code)
    except (OSError, ValueError, HTTPException, smtplib.SMTPException) as exc:
        logger.exception("Не удалось отправить код подтверждения на %s", email)
        if config.MODE == "DEV" and config.MAIL_CODE_TO_CONSOLE:
            return result
        await EmailCodeORM.filter(email=email, purpose=purpose, code_hash=encoded).delete()
        raise HTTPException(503, "Не удалось отправить письмо") from exc
    return result


async def check_confirmation_code(schema: CodeSchema, purpose: str) -> EmailCodeORM:
    record = await EmailCodeORM.get_or_none(email=schema.email, purpose=purpose)
    if record:
        updated = await EmailCodeORM.filter(
            id=record.id,
            code_hash=record.code_hash,
            attempts__lt=5,
            expires_at__gt=datetime.now(UTC),
        ).update(attempts=F("attempts") + 1)
        if updated and hmac.compare_digest(
            record.code_hash, _code_hash(schema.email, purpose, schema.code)
        ):
            return record
    raise HTTPException(400, "Код неверный или истёк")


async def consume_confirmation_code(record: EmailCodeORM) -> None:
    if not await EmailCodeORM.filter(
        id=record.id,
        code_hash=record.code_hash,
        expires_at__gt=datetime.now(UTC),
    ).delete():
        raise HTTPException(400, "Код уже использован или истёк")
