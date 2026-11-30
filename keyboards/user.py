"""Foydalanuvchi paneli klaviaturalari."""

from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from services.channel_service import Channel

BTN_ENTER_CODE = "🔎 Kino kodini kiritish"
BTN_ABOUT = "ℹ️ Bot haqida"
BTN_CANCEL = "❌ Bekor qilish"

CB_CHECK_SUBSCRIPTION = "sub:check"


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_ENTER_CODE)],
            [KeyboardButton(text=BTN_ABOUT)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Kino kodini yuboring…",
    )


def cancel_menu(placeholder: str = "Kino kodi, masalan: 125") -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=BTN_CANCEL)]],
        resize_keyboard=True,
        input_field_placeholder=placeholder,
    )


def subscription_keyboard(statuses: list[tuple[Channel, bool]]) -> InlineKeyboardMarkup:
    """Obuna bo'linmagan har bir kanal uchun tugma + «Obunani tekshirish».

    Kanal nomi foydalanuvchiga ko'rsatilmaydi — tugma matni hamma kanal uchun bir xil.
    """
    rows = [
        [InlineKeyboardButton(text="➕ Kanalga obuna bo‘lish", url=channel.url)]
        for channel, subscribed in statuses
        if not subscribed
    ]
    rows.append(
        [
            InlineKeyboardButton(
                text="✅ Obunani tekshirish", callback_data=CB_CHECK_SUBSCRIPTION
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)
