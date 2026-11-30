"""Maxsus filtrlar."""

from __future__ import annotations

from aiogram.filters import BaseFilter
from aiogram.types import TelegramObject, User

from config import Config


class IsAdmin(BaseFilter):
    """Faqat .env dagi ADMIN_IDS ro'yxatida bor foydalanuvchini o'tkazadi."""

    async def __call__(
        self, event: TelegramObject, config: Config, event_from_user: User | None = None
    ) -> bool:
        return event_from_user is not None and config.is_admin(event_from_user.id)
