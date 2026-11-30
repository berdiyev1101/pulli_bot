"""Majburiy obunani har bir murojaat oldidan tekshiradigan middleware."""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, Bot
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Message, TelegramObject

from config import Config
from database import Database
from handlers.subscription import subscription_text
from keyboards.user import CB_CHECK_SUBSCRIPTION, subscription_keyboard
from services import channel_service

Handler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]


class SubscriptionMiddleware(BaseMiddleware):
    """Barcha majburiy kanallarga obuna bo'lmagan foydalanuvchini to'xtatadi.

    Adminlar tekshirilmaydi. «Obunani tekshirish» tugmasi o'tkazib yuboriladi,
    chunki uning o'zi tekshiruvni bajaradi.
    """

    async def __call__(
        self, handler: Handler, event: TelegramObject, data: dict[str, Any]
    ) -> Any:
        user = data.get("event_from_user")
        chat = data.get("event_chat")
        config: Config = data["config"]

        if (
            user is None
            or user.is_bot
            or (chat is not None and chat.type != ChatType.PRIVATE)
            or config.is_admin(user.id)
            or (isinstance(event, CallbackQuery) and event.data == CB_CHECK_SUBSCRIPTION)
        ):
            return await handler(event, data)

        bot: Bot = data["bot"]
        db: Database = data["db"]
        statuses = await channel_service.check_subscriptions(
            bot, db, user.id, config.admin_ids
        )
        if all(subscribed for _, subscribed in statuses):
            return await handler(event, data)

        state = data.get("state")
        if state is not None:
            await state.clear()

        text = subscription_text()
        markup = subscription_keyboard(statuses)
        if isinstance(event, CallbackQuery):
            await event.answer("🔒 Avval kanallarga obuna bo‘ling.", show_alert=True)
            await bot.send_message(user.id, text, reply_markup=markup)
        elif isinstance(event, Message):
            await event.answer(text, reply_markup=markup)
        return None
