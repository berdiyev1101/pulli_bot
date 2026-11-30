"""Har bir murojaatda foydalanuvchini bazaga yozib boradigan middleware."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.types import TelegramObject

from database import Database
from services import user_service

logger = logging.getLogger(__name__)

Handler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]


class UserMiddleware(BaseMiddleware):
    """Shaxsiy chatda yozgan foydalanuvchini ``users`` jadvaliga saqlaydi."""

    async def __call__(
        self, handler: Handler, event: TelegramObject, data: dict[str, Any]
    ) -> Any:
        user = data.get("event_from_user")
        chat = data.get("event_chat")
        is_private = chat is None or chat.type == ChatType.PRIVATE

        if user is not None and not user.is_bot and is_private:
            db: Database = data["db"]
            try:
                await user_service.upsert_user(db, user.id, user.username, user.full_name)
            except Exception:
                # Bazadagi vaqtinchalik xato foydalanuvchiga javob berishga to'sqinlik qilmasin.
                logger.exception("Foydalanuvchini saqlab bo'lmadi: %s", user.id)

        return await handler(event, data)
