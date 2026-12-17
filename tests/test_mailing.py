import unittest
from unittest.mock import AsyncMock, Mock, patch

from aiogram.types import Message

import telegram_bot as bot


class MailingActionsTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_draft_owner_can_confirm_once(self):
        message = Mock(spec=Message)
        message.chat = Mock(id=42)
        message.edit_text = AsyncMock()
        callback = Mock(message=message, data="mail:send:abc", answer=AsyncMock())
        draft = bot.Mailing("abc", float("inf"), "Новости", "Текст", [])
        with (
            patch.object(bot, "ADMIN_IDS", {42, 43}),
            patch.object(bot, "drafts", {42: draft}),
            patch.object(bot, "deliver_mailing", return_value=(1, 0, 0)) as deliver,
        ):
            for user in (10, 43):
                callback.from_user.id = user
                await bot.mailing_action(callback)
            deliver.assert_not_awaited()
            callback.from_user.id = 42
            await bot.mailing_action(callback)
            await bot.mailing_action(callback)
            deliver.assert_awaited_once_with(draft)

    async def test_cancel_prevents_delivery(self):
        message = Mock(spec=Message)
        message.chat = Mock(id=42)
        message.edit_text = AsyncMock()
        callback = Mock(message=message, data="mail:cancel:abc", answer=AsyncMock())
        callback.from_user.id = 42
        with (
            patch.object(bot, "ADMIN_IDS", {42}),
            patch.object(bot, "drafts", {42: bot.Mailing("abc", float("inf"), "A", "B", [])}),
            patch.object(bot, "deliver_mailing") as deliver,
        ):
            await bot.mailing_action(callback)
            callback.data = "mail:send:abc"
            await bot.mailing_action(callback)
            deliver.assert_not_awaited()
