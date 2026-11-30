"""To'lovlar: foydalanuvchi chek yuboradi, admin tasdiqlaydi yoki rad etadi.

Ikkita router bor:
    admin_router — tasdiqlash/rad etish tugmalari (faqat adminlar uchun);
    user_router  — chek rasmini qabul qilish.

Xavfsizlik qoidalari:
    * pullik kino faqat to'lov tasdiqlangandan keyin yuboriladi;
    * bitta to'lovni ikki marta tasdiqlab bo'lmaydi (bazadagi atomar UPDATE);
    * tasdiqlash tugmalari IsAdmin filtri ortida — oddiy foydalanuvchi o'zining
      yoki boshqa birovning buyurtmasini tasdiqlay olmaydi.
"""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router, html
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Config
from database import Database
from filters import IsAdmin
from keyboards.admin import (
    PAYMENT_APPROVE,
    PAYMENT_REJECT,
    PaymentCB,
    admin_menu,
    payment_keyboard,
)
from keyboards.user import cancel_menu, main_menu
from services import movie_service, payment_service, settings_service, user_service
from services.movie_service import Movie
from services.payment_service import STATUS_APPROVED, STATUS_PENDING, STATUS_REJECTED, Payment
from services.user_service import UserInfo
from states.user_states import UserStates
from utils import format_datetime

logger = logging.getLogger(__name__)

admin_router = Router(name="payments_admin")
admin_router.callback_query.filter(IsAdmin())

user_router = Router(name="payments_user")
user_router.message.filter(F.chat.type == ChatType.PRIVATE)

# «🧾 To'lovlar» bosilganda bir martada ko'rsatiladigan cheklar soni.
PENDING_BATCH = 10

RECEIPT_SENT_TEXT = (
    "✅ To‘lov chekingiz adminga yuborildi. To‘lov tasdiqlanishini kuting. "
    "Tasdiqlangandan so‘ng kino sizga yuboriladi."
)
APPROVED_TEXT = "✅ To‘lovingiz tasdiqlandi! Marhamat, kinoni tomosha qiling 🍿"
REJECTED_TEXT = (
    "❌ <b>To‘lovingiz tasdiqlanmadi.</b>\n\n"
    "🎬 Kino: {title}\n"
    "🧾 Buyurtma raqami: №{order}\n\n"
    "Chek noto‘g‘ri yoki to‘lov kelib tushmagan bo‘lishi mumkin. To‘lovni tekshirib, "
    "kino kodini qayta yuboring va yangi chek jo‘nating."
)


# ── Matnlar ─────────────────────────────────────────────────────────────


def payment_caption(payment: Payment, user: UserInfo | None) -> str:
    """Admin uchun buyurtma ma'lumotlari (chek rasmi ostidagi matn)."""
    if payment.status == STATUS_APPROVED:
        head = f"🧾 <b>Buyurtma №{payment.id}</b> — ✅ TASDIQLANGAN"
    elif payment.status == STATUS_REJECTED:
        head = f"🧾 <b>Buyurtma №{payment.id}</b> — ❌ RAD ETILGAN"
    else:
        head = f"🧾 <b>Yangi to‘lov — buyurtma №{payment.id}</b>"

    name = html.quote(user.full_name) if user and user.full_name else "Noma’lum"
    username = f"@{user.username}" if user and user.username else "yo‘q"
    lines = [
        head,
        "",
        f"🎬 Kino: <b>{html.quote(payment.movie_title)}</b>",
        f"🔢 Kod: <code>{html.quote(payment.movie_code)}</code>",
        f"💰 Narxi: <b>{movie_service.format_price(payment.amount)}</b>",
        "",
        f'👤 Foydalanuvchi: <a href="tg://user?id={payment.user_id}">{name}</a>',
        f"🆔 Telegram ID: <code>{payment.user_id}</code>",
        f"📎 Username: {username}",
        f"🕒 Yuborilgan: {format_datetime(payment.created_at)}",
    ]
    if payment.reviewed_at:
        lines.append(f"☑️ Ko‘rib chiqilgan: {format_datetime(payment.reviewed_at)}")
    return "\n".join(lines)


def _payment_prompt(movie: Movie, card: settings_service.Card) -> str:
    parts = [f"🎬 <b>{html.quote(movie.title)}</b>"]
    if movie.description.strip():
        parts.append(html.quote(movie.description.strip()))
    parts.append(f"💰 Narxi: <b>{movie_service.format_price(movie.price)}</b>")
    parts.append(
        f"💳 <b>To‘lov uchun karta:</b>\n"
        f"<code>{card.formatted}</code>\n"
        f"👤 Karta egasi: <b>{html.quote(card.holder)}</b>"
    )
    parts.append(
        "📸 To‘lovni amalga oshirgach, <b>chek rasmini</b> (skrinshot) shu yerga yuboring."
    )
    return "\n\n".join(parts)


def _pending_notice(payment: Payment) -> str:
    return (
        f"⏳ «<b>{html.quote(payment.movie_title)}</b>» uchun to‘lovingiz tekshirilmoqda.\n\n"
        f"🧾 Buyurtma raqami: <b>№{payment.id}</b>\n"
        f"Admin tasdiqlashi bilan kino sizga yuboriladi."
    )


# ── Foydalanuvchi: to'lovni boshlash va chek yuborish ───────────────────


async def start_payment(message: Message, db: Database, state: FSMContext, movie: Movie) -> None:
    """Pullik kino uchun karta ma'lumotlarini ko'rsatadi va chek kutishni boshlaydi."""
    user_id = message.from_user.id

    pending = await payment_service.get_pending_for(db, user_id, movie.id)
    if pending is not None:
        await message.answer(_pending_notice(pending), reply_markup=main_menu())
        return

    card = await settings_service.get_card(db)
    if card is None:
        logger.warning(
            "Karta kiritilmagan: foydalanuvchi %s pullik kinoni (kod=%s) sotib ololmadi.",
            user_id,
            movie.code,
        )
        await message.answer(
            "😔 Hozircha bu kino uchun to‘lov qabul qilinmayapti. Iltimos, keyinroq urinib ko‘ring.",
            reply_markup=main_menu(),
        )
        return

    await state.set_state(UserStates.waiting_receipt)
    await state.update_data(
        movie_id=movie.id, movie_code=movie.code, movie_title=movie.title, amount=movie.price
    )
    await message.answer(
        _payment_prompt(movie, card), reply_markup=cancel_menu("Chek rasmini yuboring…")
    )


async def send_payment_to_admin(
    bot: Bot, admin_id: int, payment: Payment, user: UserInfo | None
) -> bool:
    """Chekni tasdiqlash/rad etish tugmalari bilan adminga yuboradi."""
    caption = payment_caption(payment, user)
    markup = payment_keyboard(payment.id) if payment.status == STATUS_PENDING else None
    try:
        await bot.send_photo(
            admin_id, payment.receipt_file_id, caption=caption, reply_markup=markup
        )
        return True
    except TelegramBadRequest:
        # Chek rasmi ochilmasa ham admin buyurtmani ko'rib chiqa olishi kerak.
        logger.exception("Chek rasmini yuborib bo'lmadi: buyurtma №%s", payment.id)
        try:
            await bot.send_message(
                admin_id,
                caption + "\n\n⚠️ Chek rasmini ko‘rsatib bo‘lmadi.",
                reply_markup=markup,
            )
            return True
        except TelegramAPIError:
            return False
    except TelegramAPIError:
        logger.warning("Admin %s ga buyurtma №%s ni yuborib bo'lmadi.", admin_id, payment.id)
        return False


@user_router.message(UserStates.waiting_receipt, F.photo)
async def receive_receipt(
    message: Message, bot: Bot, db: Database, config: Config, state: FSMContext
) -> None:
    data = await state.get_data()
    await state.clear()
    user = message.from_user

    # Kino shu orada o'chirilgan bo'lishi mumkin — chek baribir adminga yetib boradi.
    movie = await movie_service.get_movie(db, data.get("movie_id", 0))
    payment, created = await payment_service.create_payment(
        db,
        user_id=user.id,
        movie_id=movie.id if movie else None,
        movie_code=movie.code if movie else data.get("movie_code", "—"),
        movie_title=movie.title if movie else data.get("movie_title", "—"),
        amount=data.get("amount", movie.price if movie else 0),
        receipt_file_id=message.photo[-1].file_id,
    )
    if not created:
        await message.answer(_pending_notice(payment), reply_markup=main_menu())
        return

    logger.info(
        "Yangi buyurtma №%s: foydalanuvchi=%s, kino=%s, summa=%s",
        payment.id,
        user.id,
        payment.movie_code,
        payment.amount,
    )
    await message.answer(
        f"{RECEIPT_SENT_TEXT}\n\n🧾 Buyurtma raqami: <b>№{payment.id}</b>",
        reply_markup=main_menu(),
    )

    info = UserInfo(id=user.id, username=user.username, full_name=user.full_name)
    delivered = 0
    for admin_id in sorted(config.admin_ids):
        delivered += await send_payment_to_admin(bot, admin_id, payment, info)
    if not delivered:
        logger.error(
            "Buyurtma №%s haqida hech bir adminga xabar yuborib bo'lmadi. "
            "U «To'lovlar» bo'limida ko'rinadi.",
            payment.id,
        )


@user_router.message(UserStates.waiting_receipt)
async def receipt_expected(message: Message) -> None:
    await message.answer(
        "📸 Iltimos, to‘lov chekini <b>rasm</b> (skrinshot) ko‘rinishida yuboring.\n\n"
        "To‘lovdan voz kechish uchun «❌ Bekor qilish» tugmasini bosing."
    )


# ── Admin: kutilayotgan to'lovlar ro'yxati ──────────────────────────────


async def show_pending(message: Message, bot: Bot, db: Database) -> None:
    """Kutilayotgan to'lovlarni cheklari bilan adminga yuboradi."""
    total = await payment_service.count_pending(db)
    if total == 0:
        await message.answer("✅ Kutilayotgan to‘lovlar yo‘q.", reply_markup=admin_menu())
        return

    await message.answer(f"🧾 <b>Kutilayotgan to‘lovlar: {total} ta</b>")
    payments = await payment_service.list_pending(db, limit=PENDING_BATCH)
    for payment in payments:
        user = await user_service.get_user(db, payment.user_id)
        await send_payment_to_admin(bot, message.chat.id, payment, user)

    if total > len(payments):
        await message.answer(
            f"Yana <b>{total - len(payments)}</b> ta to‘lov bor. Yuqoridagilarni ko‘rib "
            f"chiqqach, «🧾 To‘lovlar» tugmasini qayta bosing."
        )


# ── Admin: tasdiqlash va rad etish ──────────────────────────────────────


async def _refresh_admin_message(callback: CallbackQuery, db: Database, payment: Payment) -> None:
    """Chek xabaridagi tugmalarni olib tashlab, yakuniy holatni yozadi."""
    message = callback.message
    if not isinstance(message, Message):
        return
    user = await user_service.get_user(db, payment.user_id)
    caption = payment_caption(payment, user)
    try:
        if message.photo:
            await message.edit_caption(caption=caption, reply_markup=None)
        else:
            await message.edit_text(caption, reply_markup=None)
    except TelegramAPIError:
        pass


async def _already_reviewed(callback: CallbackQuery, db: Database, payment: Payment) -> None:
    status = "tasdiqlangan" if payment.status == STATUS_APPROVED else "rad etilgan"
    await callback.answer(f"Bu to‘lov allaqachon {status}.", show_alert=True)
    await _refresh_admin_message(callback, db, payment)


@admin_router.callback_query(PaymentCB.filter(F.action == PAYMENT_APPROVE))
async def approve_payment(
    callback: CallbackQuery, callback_data: PaymentCB, bot: Bot, db: Database
) -> None:
    payment = await payment_service.get_payment(db, callback_data.id)
    if payment is None:
        await callback.answer("Bu buyurtma topilmadi.", show_alert=True)
        return
    if payment.status != STATUS_PENDING:
        await _already_reviewed(callback, db, payment)
        return

    movie = await movie_service.get_movie(db, payment.movie_id) if payment.movie_id else None
    if movie is None:
        await callback.answer(
            "⚠️ Bu kino o‘chirilgan — kinoni yuborib bo‘lmaydi. To‘lovni rad eting.",
            show_alert=True,
        )
        return

    # Atomar o'tish: ikki admin (yoki ikki marta bosish) bo'lsa, faqat bittasi o'tadi.
    if not await payment_service.approve(db, payment.id, callback.from_user.id):
        payment = await payment_service.get_payment(db, payment.id)
        await _already_reviewed(callback, db, payment)
        return

    payment = await payment_service.get_payment(db, payment.id)
    logger.info("Buyurtma №%s tasdiqlandi: admin=%s", payment.id, callback.from_user.id)

    delivered = True
    try:
        await bot.send_message(payment.user_id, APPROVED_TEXT)
        await movie_service.send_movie(bot, payment.user_id, movie, protect=True)
        await movie_service.increment_views(db, movie.id)
    except TelegramAPIError:
        delivered = False
        logger.exception(
            "Buyurtma №%s tasdiqlandi, lekin kinoni foydalanuvchi %s ga yuborib bo'lmadi.",
            payment.id,
            payment.user_id,
        )

    await _refresh_admin_message(callback, db, payment)
    if delivered:
        await callback.answer("✅ Tasdiqlandi — kino foydalanuvchiga yuborildi.")
    else:
        await callback.answer(
            "✅ Tasdiqlandi, lekin kinoni yuborib bo‘lmadi (foydalanuvchi botni bloklagan "
            "bo‘lishi mumkin). U kino kodini qayta yuborsa, kinoni oladi.",
            show_alert=True,
        )


@admin_router.callback_query(PaymentCB.filter(F.action == PAYMENT_REJECT))
async def reject_payment(
    callback: CallbackQuery, callback_data: PaymentCB, bot: Bot, db: Database
) -> None:
    payment = await payment_service.get_payment(db, callback_data.id)
    if payment is None:
        await callback.answer("Bu buyurtma topilmadi.", show_alert=True)
        return
    if not await payment_service.reject(db, payment.id, callback.from_user.id):
        await _already_reviewed(callback, db, payment)
        return

    payment = await payment_service.get_payment(db, payment.id)
    logger.info("Buyurtma №%s rad etildi: admin=%s", payment.id, callback.from_user.id)

    notified = True
    try:
        await bot.send_message(
            payment.user_id,
            REJECTED_TEXT.format(title=html.quote(payment.movie_title), order=payment.id),
        )
    except TelegramAPIError:
        notified = False
        logger.warning(
            "Buyurtma №%s rad etildi, lekin foydalanuvchi %s ga xabar yetmadi.",
            payment.id,
            payment.user_id,
        )

    await _refresh_admin_message(callback, db, payment)
    if notified:
        await callback.answer("❌ Rad etildi — foydalanuvchiga xabar yuborildi.")
    else:
        await callback.answer(
            "❌ Rad etildi, lekin foydalanuvchiga xabar yetmadi.", show_alert=True
        )
