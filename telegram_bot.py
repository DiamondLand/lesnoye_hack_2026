from __future__ import annotations

import asyncio
import html
import logging
import os
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env.dev", override=False)

from src.core import config
from src.core.lifespan import close_db, init_db
from src.service.analytics_service import AnalyticsService
from src.database.auth_models import UserORM
from src.service.mail_service import MailService

LOGGER = logging.getLogger("punktir.telegram_bot")
ROUTER = Router()
MINI_APP_URL = os.getenv("TELEGRAM_MINI_APP_URL", "https://map.oak-jads.ru").strip()
ADMIN_IDS = frozenset(
    int(value)
    for value in os.getenv("TELEGRAM_ADMIN_IDS", "").replace(";", ",").split(",")
    if value.strip().isdigit()
)


def mini_app_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Перейти в Пунктир",
                    web_app=WebAppInfo(url=MINI_APP_URL),
                )
            ]
        ]
    )


async def ask_for_mini_app(message: Message) -> None:
    await message.answer(
        "Все функции Пунктир'а доступны в Mini App. Откройте его кнопкой ниже 👇",
        reply_markup=mini_app_keyboard(),
    )


def is_admin(message: Message) -> bool:
    return bool(message.from_user and message.from_user.id in ADMIN_IDS)


def format_summary(data: dict) -> str:
    summary = data["summary"]
    period = data.get("period") or {}
    period_text = f"{period.get('from') or 'начало наблюдений'} → {period.get('to') or 'сейчас'}"
    lines = [
        "<b>Аналитика Пунктира</b>",
        f"Период: {html.escape(period_text)}",
        "",
        f"Путешественники: <b>{summary['travelers']}</b>",
        f"Посещения: <b>{summary['visits']}</b>",
        f"Поездки: <b>{summary['trips']}</b>",
        f"Фотографии: <b>{summary['photos']}</b>",
        f"Регионы: <b>{summary['regions']}</b>",
        f"Города: <b>{summary['cities']}</b>",
    ]
    if summary.get("avg_rating") != "":
        lines.append(f"Средняя оценка: <b>{summary['avg_rating']}</b>")
    destinations = data.get("destinations", [])[:5]
    if destinations:
        lines.extend(["", "<b>Популярные регионы</b>"])
        lines.extend(
            f"{index}. {html.escape(row['region_name'])} · {row['visits']} посещ."
            for index, row in enumerate(destinations, 1)
        )
    return "\n".join(lines)


async def require_admin(message: Message) -> bool:
    if is_admin(message):
        return True
    await message.answer("Команда доступна только администраторам")
    return False


@ROUTER.message(Command("analytics_service"))
async def analytics_service_command(message: Message) -> None:
    if not await require_admin(message):
        return
    msg = await message.answer("Считаю аналитику ⌛")
    data = await AnalyticsService.summary()
    await message.answer(format_summary(data))
    archive, filename = await AnalyticsService.export()
    await message.answer_document(
        BufferedInputFile(archive, filename=filename),
        caption="Полная обезличенная выгрузка аналитики",
    )
    try:
        await msg.delete()
    except TelegramAPIError as exc:
        LOGGER.debug("Не удалось удалить сообщение о расчёте аналитики: %s", exc)


@ROUTER.message(Command("stats"))
async def stats_command(message: Message) -> None:
    if not await require_admin(message):
        return
    data = await AnalyticsService.summary()
    await message.answer(format_summary(data))


@ROUTER.message(Command("top_regions"))
async def top_regions_command(message: Message) -> None:
    if not await require_admin(message):
        return
    rows = (await AnalyticsService.summary()).get("destinations", [])[:10]
    if not rows:
        await message.answer("Пока недостаточно данных для показа регионов")
        return
    text = "<b>Топ регионов</b>\n" + "\n".join(
        f"{index}. {html.escape(row['region_name'])} · "
        f"{row['visits']} посещ., {row['unique_travelers']} путешествен."
        for index, row in enumerate(rows, 1)
    )
    await message.answer(text)


@ROUTER.message(Command("top_cities"))
async def top_cities_command(message: Message) -> None:
    if not await require_admin(message):
        return
    rows = (await AnalyticsService.summary()).get("cities", [])[:10]
    if not rows:
        return await message.answer("Пока недостаточно данных для показа городов")

    text = "<b>Топ городов</b>\n" + "\n".join(
        f"{index}. {html.escape(row['city_name'])} · {row['visits']} посещ."
        for index, row in enumerate(rows, 1)
    )
    await message.answer(text)


@dataclass(frozen=True)
class Mailing:
    token: str
    expires: float
    subject: str
    body: str
    recipients: list[tuple[int, str]]


drafts: dict[int, Mailing] = {}
mailing_lock = asyncio.Lock()
FOOTER = 'Отключить рассылку можно в профиле Пунктира в разделе настроек «Письма на почту»'


def subscribers():
    return UserORM.filter(
        is_deleted=False, settings__is_deleted=False, settings__email_notifications=True,
        settings__email_opted_in_at__isnull=False,
    ).exclude(email__iendswith="@telegram.invalid")


@ROUTER.message(Command("mailing"))
async def mailing_command(message: Message, command: CommandObject) -> None:
    if not await require_admin(message):
        return
    if message.chat.type != "private":
        await message.answer("Создайте рассылку в личном чате с ботом")
        return
    subject, _, body = (command.args or "").strip().partition("\n")
    subject, body = subject.strip(), body.strip()
    if not subject or not body or len(subject) > 120 or len(body) > 3500 or "\r" in subject:
        await message.answer(
            "Пришлите одним сообщением тему до 120 символов и текст до 3500 символов\n\n"
            "<code>/mailing Новые маршруты\nМы добавили маршруты по Карелии</code>"
        )
        return
    if not config.SMTP_HOST or not config.SMTP_FROM:
        await message.answer("Отправка почты не настроена. Проверьте SMTP_HOST и SMTP_FROM")
        return
    recipients = await subscribers().order_by("id").values_list("id", "email")
    if not recipients:
        await message.answer("Нет подписчиков с подключённой почтой")
        return
    draft = Mailing(secrets.token_hex(10), time.monotonic() + 900, subject, body, recipients)
    drafts[message.chat.id] = draft

    def expire(admin: int, token: str) -> None:
        current = drafts.get(admin)
        if current and current.token == token:
            del drafts[admin]

    asyncio.get_running_loop().call_later(900, expire, message.chat.id, draft.token)
    await message.answer(
        f"<b>Предпросмотр рассылки</b> · Получателей: {len(recipients)}\n\n"
        f"<b>{html.escape(subject)} | Пунктир</b>\n\n{html.escape(body)}\n\n"
        f"<i>{FOOTER}</i>\n\nПодтверждение доступно 15 минут",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Отправить", callback_data=f"mail:send:{draft.token}"),
            InlineKeyboardButton(text="Отменить", callback_data=f"mail:cancel:{draft.token}"),
        ]]),
    )


async def deliver_mailing(draft: Mailing) -> tuple[int, int, int]:
    sent = skipped = failed = 0
    for user_id, email in draft.recipients:
        if not await subscribers().filter(id=user_id, email=email).exists():
            skipped += 1
            continue
        try:
            await asyncio.to_thread(
                MailService.send_notice, email, draft.subject, f"{draft.body}\n\n{FOOTER}"
            )
            sent += 1
        except Exception as exc:
            LOGGER.warning("Mailing delivery failed: %s", type(exc).__name__)
            failed += 1
    return sent, skipped, failed


@ROUTER.callback_query(F.data.startswith("mail:"))
async def mailing_action(callback: CallbackQuery) -> None:
    admin = callback.from_user.id
    message = callback.message
    if admin not in ADMIN_IDS or not isinstance(message, Message) or message.chat.id != admin:
        await callback.answer("Нет доступа", show_alert=True)
        return
    draft = drafts.get(admin)
    action, _, token = callback.data.removeprefix("mail:").partition(":")
    if not draft or draft.token != token or time.monotonic() >= draft.expires:
        await callback.answer("Черновик недоступен. Создайте новый через /mailing", show_alert=True)
        return
    if action == "cancel":
        del drafts[admin]
        await callback.answer()
        await message.edit_text("Рассылка отменена")
        return
    if action != "send" or mailing_lock.locked():
        await callback.answer("Дождитесь завершения текущей рассылки", show_alert=True)
        return
    del drafts[admin]
    async with mailing_lock:
        await callback.answer()
        await message.edit_text(f"Отправляю письма · Получателей: {len(draft.recipients)}")
        try:
            sent, skipped, failed = await deliver_mailing(draft)
        except Exception:
            LOGGER.exception("Mailing interrupted")
            await message.edit_text("Рассылка прервана. Часть писем могла быть отправлена")
            return
        await message.edit_text(
            f"<b>Рассылка завершена</b>\n{html.escape(draft.subject)}\n"
            f"Принято почтовым сервером: {sent}\nПропущено: {skipped}\nОшибок: {failed}"
        )


@ROUTER.message(F.text.startswith("/"))
async def any_command(message: Message) -> None:
    await ask_for_mini_app(message)


async def run() -> None:
    if not config.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("В .env.dev не задан TELEGRAM_BOT_TOKEN")
    if not MINI_APP_URL.startswith(("https://", "http://localhost", "http://127.0.0.1")):
        raise RuntimeError("TELEGRAM_MINI_APP_URL должен быть HTTPS-адресом Mini App")

    bot = Bot(
        token=config.TELEGRAM_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = Dispatcher()
    dispatcher.include_router(ROUTER)
    await bot.set_my_commands(
        [
            BotCommand(command="analytics_service", description="Аналитика для администраторов"),
            BotCommand(command="stats", description="Краткая статистика"),
            BotCommand(command="mailing", description="Рассылка подписчикам для администраторов"),
            BotCommand(command="top_regions", description="Популярные регионы"),
            BotCommand(command="top_cities", description="Популярные города"),
        ]
    )
    await init_db()
    try:
        await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())
    finally:
        await close_db()
        await bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(run())
    except (KeyboardInterrupt, SystemExit):
        pass
