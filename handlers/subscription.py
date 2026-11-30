"""Majburiy obuna: talab matni va «Obunani tekshirish» tugmasi.

Tekshiruvning o'zi ``middlewares/subscription.py`` da har bir murojaat oldidan
bajariladi; bu yerda foydalanuvchi tugmani bosgandagi qayta tekshiruv turadi.
"""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from config import Config
from database import Database
from handlers.user import send_main_menu
from keyboards.user import CB_CHECK_SUBSCRIPTION, subscription_keyboard
from services import channel_service

router = Router(name="subscription")

NOT_SUBSCRIBED_ALERT = "❌ Siz hali barcha kanallarga obuna bo‘lmagansiz."


def subscription_text(*, after_check: bool = False) -> str:
    """Obuna talabi matni.

    Kanallar matnda sanab o'tilmaydi — qaysi kanalga obuna bo'lish kerakligini
    xabar ostidagi tugmalar ko'rsatadi (obuna bo'lingan kanal tugmasi chiqmaydi).
    """
    if after_check:
        return (
            "⚠️ <b>Siz hali barcha kanallarga obuna bo‘lmagansiz.</b>\n\n"
            "Quyidagi tugma orqali obuna bo‘ling va «✅ Obunani tekshirish» "
            "tugmasini qayta bosing."
        )
    return (
        "🔒 <b>Botdan foydalanish uchun kanallarga obuna bo‘ling.</b>\n\n"
        "Obuna bo‘lgach, «✅ Obunani tekshirish» tugmasini bosing."
    )


@router.callback_query(F.data == CB_CHECK_SUBSCRIPTION)
async def check_subscription(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config, state: FSMContext
) -> None:
    user = callback.from_user
    statuses = await channel_service.check_subscriptions(
        bot, db, user.id, config.admin_ids
    )

    if all(subscribed for _, subscribed in statuses):
        await callback.answer("✅ Obuna tasdiqlandi!")
        await state.clear()
        if callback.message is not None:
            try:
                await callback.message.delete()
            except TelegramAPIError:
                pass
        await send_main_menu(bot, user.id, user.full_name)
        return

    await callback.answer(NOT_SUBSCRIBED_ALERT, show_alert=True)
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                subscription_text(after_check=True),
                reply_markup=subscription_keyboard(statuses),
            )
        except TelegramBadRequest:
            # Matn o'zgarmagan bo'lsa Telegram xato qaytaradi — bu normal holat.
            pass
