"""Oddiy foydalanuvchi handlerlari: /start, menyu va kino kodini qidirish."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router, html
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import Config
from database import Database
from handlers import payments
from keyboards.admin import menu_for
from keyboards.user import BTN_ABOUT, BTN_CANCEL, BTN_ENTER_CODE, cancel_menu, main_menu
from services import movie_service, payment_service
from states.user_states import UserStates

logger = logging.getLogger(__name__)

router = Router(name="user")
router.message.filter(F.chat.type == ChatType.PRIVATE)

ABOUT_TEXT = (
    "ℹ️ <b>Bot haqida</b>\n\n"
    "🎬 Bu bot orqali kinolarni maxsus kod yordamida bir zumda topasiz.\n\n"
    "<b>Qanday ishlaydi?</b>\n"
    "1️⃣ «🔎 Kino kodini kiritish» tugmasini bosing yoki kodni shunchaki yozib yuboring.\n"
    "2️⃣ 🆓 Bepul kino — darhol yuboriladi.\n"
    "3️⃣ 💰 Pullik kino — ko‘rsatilgan kartaga to‘lov qilib, chek rasmini yuborasiz. "
    "Admin to‘lovni tasdiqlagach, kino sizga keladi.\n\n"
    "📢 Kino kodlarini kanalimizdan topishingiz mumkin."
)


async def send_main_menu(bot: Bot, chat_id: int, full_name: str) -> None:
    """Salomlashuv va asosiy menyuni yuboradi."""
    await bot.send_message(
        chat_id,
        f"👋 Assalomu alaykum, <b>{html.quote(full_name)}</b>!\n\n"
        f"🎬 <b>Kino botga xush kelibsiz!</b>\n\n"
        f"Bu yerda sevimli kinolaringizni maxsus kod orqali bir zumda topasiz.\n\n"
        f"🔎 Kino kodini yuboring yoki quyidagi menyudan foydalaning 👇",
        reply_markup=main_menu(),
    )


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    await send_main_menu(bot, message.chat.id, message.from_user.full_name)


@router.message(F.text == BTN_CANCEL)
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("↩️ Bekor qilindi. Asosiy menyu:", reply_markup=main_menu())


@router.message(F.text == BTN_ENTER_CODE)
async def ask_code(message: Message, state: FSMContext) -> None:
    await state.set_state(UserStates.waiting_code)
    await message.answer(
        "🔎 <b>Kino kodini yuboring</b>\n\nMasalan: <code>125</code>",
        reply_markup=cancel_menu(),
    )


@router.message(F.text == BTN_ABOUT)
async def about(message: Message) -> None:
    await message.answer(ABOUT_TEXT)


@router.message(StateFilter(None, UserStates.waiting_code), F.text)
async def find_movie(
    message: Message, bot: Bot, db: Database, config: Config, state: FSMContext
) -> None:
    is_admin = config.is_admin(message.from_user.id)
    menu = menu_for(config, message.from_user.id)
    text = message.text.strip()
    if text.startswith("/"):
        await message.answer("🤔 Noma’lum buyruq. Boshlash uchun /start yuboring.")
        return

    code = movie_service.normalize_code(text)
    if code is None:
        await message.answer(
            "⚠️ Kod noto‘g‘ri ko‘rinishda.\n\n"
            "Kod faqat lotin harflari va raqamlardan iborat bo‘ladi, masalan: <code>125</code>"
        )
        return

    movie = await movie_service.get_movie_by_code(db, code)
    if movie is None:
        await message.answer(
            f"😔 <code>{html.quote(code)}</code> kodli kino topilmadi.\n\n"
            f"Kodni tekshirib, qaytadan yuboring."
        )
        return

    await state.clear()

    # Pullik kino faqat tasdiqlangan to'lovi bor foydalanuvchiga yuboriladi.
    # Qolganlar to'lov jarayoniga yo'naltiriladi (admin o'z kinosini tekshira oladi).
    needs_payment = (
        movie.is_paid
        and not is_admin
        and not await payment_service.has_access(db, message.from_user.id, movie.id)
    )
    if needs_payment:
        await payments.start_payment(message, db, state, movie)
        return

    try:
        await movie_service.send_movie(
            bot,
            message.chat.id,
            movie,
            reply_markup=menu,
            protect=movie.is_paid and not is_admin,
        )
    except TelegramAPIError:
        logger.exception("Kinoni yuborib bo'lmadi: kod=%s, id=%s", movie.code, movie.id)
        await message.answer(
            "⚠️ Kinoni yuborishda xatolik yuz berdi. Iltimos, keyinroq urinib ko‘ring.",
            reply_markup=menu,
        )
        return
    if not is_admin:
        await movie_service.increment_views(db, movie.id)


@router.message(StateFilter(None))
async def unknown_content(message: Message, config: Config) -> None:
    await message.answer(
        "🤔 Tushunmadim. Kino kodini matn ko‘rinishida yuboring yoki menyudan foydalaning.",
        reply_markup=menu_for(config, message.from_user.id),
    )
