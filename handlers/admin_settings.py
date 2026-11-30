"""Admin sozlamalari: to'lov kartasi (raqam va karta egasi).

Jarayon admin panelidagi «💳 Karta raqami» tugmasi orqali boshlanadi
(tugma handleri ``handlers/admin.py`` da — u ``start_card_change`` ni chaqiradi).
"""

from __future__ import annotations

import logging

from aiogram import F, Router, html
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from database import Database
from filters import IsAdmin
from keyboards.admin import admin_menu, cancel_menu
from services import settings_service
from services.settings_service import CARD_DIGITS, HOLDER_MAX, Card
from states.admin_states import CardSettings

logger = logging.getLogger(__name__)

router = Router(name="admin_settings")
router.message.filter(F.chat.type == ChatType.PRIVATE, IsAdmin())

CARD_MISSING_WARNING = (
    "⚠️ <b>To‘lov kartasi kiritilmagan.</b>\n"
    "Pullik kinolarni sotish uchun «💳 Karta raqami» bo‘limida kartani kiriting."
)


def card_text(card: Card) -> str:
    return f"💳 <code>{card.formatted}</code>\n👤 {html.quote(card.holder)}"


async def start_card_change(message: Message, db: Database, state: FSMContext) -> None:
    card = await settings_service.get_card(db)
    current = (
        f"<b>Hozirgi karta:</b>\n{card_text(card)}"
        if card
        else "⚠️ Hozircha karta kiritilmagan."
    )
    await state.set_state(CardSettings.number)
    await message.answer(
        f"💳 <b>To‘lov kartasi</b>\n\n"
        f"{current}\n\n"
        f"Yangi karta raqamini kiriting ({CARD_DIGITS} ta raqam).\n"
        f"Masalan: <code>8600 1234 5678 9012</code>",
        reply_markup=cancel_menu(),
    )


@router.message(CardSettings.number)
async def card_number(message: Message, state: FSMContext) -> None:
    number = settings_service.parse_card_number(message.text or "")
    if number is None:
        await message.answer(
            f"⚠️ Karta raqami noto‘g‘ri.\n\n"
            f"U {CARD_DIGITS} ta raqamdan iborat bo‘lishi kerak. Qayta kiriting."
        )
        return
    await state.update_data(number=number)
    await state.set_state(CardSettings.holder)
    await message.answer(
        "👤 Karta egasining ism-familiyasini kiriting.\n\n"
        "Kartada qanday yozilgan bo‘lsa, shunday yozing. Masalan: <code>ALIYEV VALI</code>"
    )


@router.message(CardSettings.holder)
async def card_holder(message: Message, db: Database, state: FSMContext) -> None:
    holder = settings_service.clean_holder(message.text or "")
    if holder is None:
        await message.answer(
            f"⚠️ Ism-familiya 3 tadan {HOLDER_MAX} tagacha belgidan iborat bo‘lishi kerak. "
            f"Qayta kiriting."
        )
        return

    data = await state.get_data()
    await settings_service.set_card(db, data["number"], holder)
    await state.clear()
    logger.info("To'lov kartasi yangilandi: admin=%s", message.from_user.id)

    await message.answer(
        f"✅ <b>Karta saqlandi!</b>\n\n"
        f"{card_text(Card(number=data['number'], holder=holder))}\n\n"
        f"Endi pullik kino so‘ragan foydalanuvchilarga shu karta ko‘rsatiladi.",
        reply_markup=admin_menu(),
    )
