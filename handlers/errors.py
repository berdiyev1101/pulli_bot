"""Umumiy xatolarni ushlash: bot to'xtab qolmaydi, xato logga yoziladi."""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ErrorEvent

logger = logging.getLogger(__name__)

router = Router(name="errors")

_USER_MESSAGE = (
    "⚠️ Kutilmagan xatolik yuz berdi. Iltimos, birozdan so'ng qayta urinib ko'ring "
    "yoki /start buyrug'ini yuboring."
)


@router.errors()
async def on_error(event: ErrorEvent) -> bool:
    update = event.update
    logger.error(
        "Update %s ni qayta ishlashda xato", update.update_id, exc_info=event.exception
    )

    try:
        if update.message is not None:
            await update.message.answer(_USER_MESSAGE)
        elif update.callback_query is not None:
            await update.callback_query.answer(
                "⚠️ Xatolik yuz berdi. Qayta urinib ko'ring.", show_alert=True
            )
    except TelegramAPIError:
        logger.warning("Foydalanuvchiga xato haqida xabar yuborib bo'lmadi.")

    return True
