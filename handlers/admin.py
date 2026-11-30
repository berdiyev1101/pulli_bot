"""Admin paneli: menyu va kinolarni boshqarish (qo'shish, ro'yxat, tahrirlash, o'chirish).

Bu routerdagi barcha handlerlar ``IsAdmin`` filtri ortida turadi — oddiy
foydalanuvchi ularning birortasiga ham yeta olmaydi.

Handlerlar tartibi muhim: avval menyu tugmalari (ular istalgan jarayonni
to'xtatib, yangisini boshlaydi), keyin jarayon bosqichlari.

Admin menyusidagi BARCHA tugmalar shu faylda turadi (boshqa bo'limlarniki ham),
va bu router boshqa admin routerlaridan oldin ulanadi. Shunda admin biror
jarayon o'rtasida boshqa tugmani bossa, u matn sifatida emas, tugma sifatida
qabul qilinadi.
"""

from __future__ import annotations

import logging
import math

from aiogram import Bot, F, Router, html
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from database import Database
from filters import IsAdmin
from handlers import admin_channels, admin_settings, admin_stats, payments
from keyboards.admin import (
    ACTION_DELETE,
    ACTION_DELETE_OK,
    ACTION_EDIT,
    ACTION_SEND,
    ACTION_VIEW,
    ADD_CALLBACKS,
    BTN_ADD_MOVIE,
    BTN_ALL_MOVIES,
    BTN_CARD,
    BTN_CHANNELS,
    BTN_DELETE_MOVIE,
    BTN_EDIT_MOVIE,
    BTN_EMPTY,
    BTN_PAYMENTS,
    BTN_SKIP,
    BTN_STATS,
    BTN_USERS,
    CB_ADD_CANCEL,
    CB_ADD_CONFIRM,
    CB_ADD_FREE,
    CB_ADD_PAID,
    CB_NOOP,
    FIELD_CODE,
    FIELD_DESCRIPTION,
    FIELD_FILE,
    FIELD_FREE,
    FIELD_PRICE,
    FIELD_TITLE,
    EditFieldCB,
    MovieCB,
    MovieListCB,
    add_confirm_keyboard,
    admin_menu,
    back_to_list_keyboard,
    cancel_menu,
    movie_card_keyboard,
    movie_delete_keyboard,
    movie_edit_keyboard,
    movie_list_keyboard,
    movie_type_keyboard,
)
from keyboards.user import BTN_CANCEL
from services import movie_service, payment_service, settings_service
from services.movie_service import (
    DESCRIPTION_MAX,
    FILE_DOCUMENT,
    FILE_VIDEO,
    TITLE_MAX,
    DuplicateCodeError,
    Movie,
)
from states.admin_states import AddMovie, DeleteMovie, EditMovie
from utils import format_datetime

logger = logging.getLogger(__name__)

router = Router(name="admin")
router.message.filter(F.chat.type == ChatType.PRIVATE, IsAdmin())
router.callback_query.filter(IsAdmin())

PAGE_SIZE = 8

_VIDEO_EXTENSIONS = (
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts", ".wmv", ".flv", ".mpeg", ".mpg", ".3gp",
)  # fmt: skip

_ASK_TEXT = "⚠️ Iltimos, matn ko‘rinishida yuboring."
_BAD_TITLE = f"⚠️ Nom 1 tadan {TITLE_MAX} tagacha belgidan iborat bo‘lishi kerak. Qayta kiriting."
_BAD_DESCRIPTION = (
    f"⚠️ Ma’lumot {DESCRIPTION_MAX} ta belgidan oshmasligi kerak. Qisqartirib, qayta kiriting."
)
_BAD_CODE = (
    "⚠️ Kod noto‘g‘ri ko‘rinishda.\n\n"
    "Kod 1–32 ta belgidan iborat bo‘lib, faqat lotin harflari, raqamlar, «-» va «_» "
    "ishlatiladi. Masalan: <code>125</code>"
)
_BAD_PRICE = (
    "⚠️ Narx noto‘g‘ri.\n\nFaqat musbat son kiriting (so‘mda). Masalan: <code>25000</code>"
)
_BAD_VIDEO = (
    "⚠️ Bu video emas.\n\nKino videosini yuboring (video yoki video-fayl ko‘rinishida)."
)
_MOVIE_GONE = "Bu kino topilmadi — o‘chirilgan bo‘lishi mumkin."


# ── Yordamchi funksiyalar ───────────────────────────────────────────────


def extract_movie_file(message: Message) -> tuple[str, str] | None:
    """Xabardan kino faylini ajratadi: (file_id, file_type) yoki None."""
    if message.video:
        return message.video.file_id, FILE_VIDEO
    document = message.document
    if document:
        mime = (document.mime_type or "").lower()
        name = (document.file_name or "").lower()
        if mime.startswith("video/") or name.endswith(_VIDEO_EXTENSIONS):
            return document.file_id, FILE_DOCUMENT
    return None


def _details(title: str, description: str, code: str, is_paid: bool, price: int) -> str:
    parts = [f"🎬 <b>{html.quote(title)}</b>"]
    if description:
        parts.append(html.quote(description))
    kind = (
        f"📌 Turi: 💰 Pullik\n💵 Narxi: <b>{movie_service.format_price(price)}</b>"
        if is_paid
        else "📌 Turi: 🆓 Bepul"
    )
    parts.append(f"🔢 Kod: <code>{html.quote(code)}</code>\n{kind}")
    return "\n\n".join(parts)


def movie_card_text(movie: Movie) -> str:
    return (
        _details(movie.title, movie.description, movie.code, movie.is_paid, movie.price)
        + f"\n👁 Ko‘rishlar: {movie.views}"
        + f"\n📅 Qo‘shilgan: {format_datetime(movie.created_at)}"
    )


async def _show(
    callback: CallbackQuery, bot: Bot, text: str, markup: InlineKeyboardMarkup | None
) -> None:
    """Tugma bosilgan xabarni yangilaydi; iloji bo'lmasa yangi xabar yuboradi."""
    message = callback.message
    if isinstance(message, Message) and message.text is not None:
        try:
            await message.edit_text(text, reply_markup=markup)
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc):
                return
    await bot.send_message(callback.from_user.id, text, reply_markup=markup)


async def _remove_buttons(callback: CallbackQuery) -> None:
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramAPIError:
            pass


async def _movie_or_alert(callback: CallbackQuery, db: Database, movie_id: int) -> Movie | None:
    movie = await movie_service.get_movie(db, movie_id)
    if movie is None:
        await callback.answer(_MOVIE_GONE, show_alert=True)
    return movie


async def _movie_by_code_input(message: Message, db: Database) -> Movie | None:
    code = movie_service.normalize_code(message.text or "")
    movie = await movie_service.get_movie_by_code(db, code) if code else None
    if movie is None:
        await message.answer("😔 Bunday kodli kino topilmadi. Kodni tekshirib, qayta yuboring.")
    return movie


async def _list_view(db: Database, page: int) -> tuple[str, InlineKeyboardMarkup | None]:
    counts = await movie_service.count_movies(db)
    if counts.total == 0:
        return (
            "📂 <b>Barcha kinolar</b>\n\n"
            "Hozircha birorta ham kino qo‘shilmagan.\n"
            "«🎬 Kino qo‘shish» tugmasi orqali qo‘shing.",
            None,
        )

    pages = math.ceil(counts.total / PAGE_SIZE)
    page = min(max(page, 0), pages - 1)
    movies = await movie_service.list_movies(db, limit=PAGE_SIZE, offset=page * PAGE_SIZE)
    text = (
        "📂 <b>Barcha kinolar</b>\n\n"
        f"Jami: <b>{counts.total}</b> ta\n"
        f"🆓 Bepul: <b>{counts.free}</b> ta   |   💰 Pullik: <b>{counts.paid}</b> ta\n\n"
        "Kerakli kinoni tanlang 👇"
    )
    return text, movie_list_keyboard(movies, page, pages)


# ── Menyu ───────────────────────────────────────────────────────────────


@router.message(CommandStart())
async def admin_start(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    text = (
        f"👑 <b>Admin paneli</b>\n\n"
        f"Assalomu alaykum, <b>{html.quote(message.from_user.full_name)}</b>!\n"
        f"Quyidagi menyudan kerakli bo‘limni tanlang 👇\n\n"
        f"💡 Kinoni tekshirish uchun uning kodini shunchaki yozib yuboring."
    )
    pending = await payment_service.count_pending(db)
    if pending:
        text += f"\n\n🧾 Kutilayotgan to‘lovlar: <b>{pending} ta</b>"
    if await settings_service.get_card(db) is None:
        text += f"\n\n{admin_settings.CARD_MISSING_WARNING}"
    await message.answer(text, reply_markup=admin_menu())


@router.message(F.text == BTN_CANCEL)
async def admin_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("↩️ Bekor qilindi.", reply_markup=admin_menu())


@router.message(F.text == BTN_ADD_MOVIE)
async def add_movie_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(AddMovie.video)
    await message.answer(
        "🎬 <b>Yangi kino qo‘shish</b>\n\n<b>1/5.</b> Kino videosini yuboring.",
        reply_markup=cancel_menu(),
    )


@router.message(F.text == BTN_ALL_MOVIES)
async def all_movies(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    text, markup = await _list_view(db, page=0)
    await message.answer(text, reply_markup=markup)


@router.message(F.text == BTN_EDIT_MOVIE)
async def edit_movie_start(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    if (await movie_service.count_movies(db)).total == 0:
        await message.answer("Hozircha tahrirlash uchun kino yo‘q.", reply_markup=admin_menu())
        return
    await state.set_state(EditMovie.ask_code)
    await message.answer(
        "✏️ <b>Kinoni tahrirlash</b>\n\n"
        "Tahrirlanadigan kino kodini yuboring.\n\n"
        "💡 Kodni bilmasangiz, «📂 Barcha kinolar» bo‘limidan tanlang.",
        reply_markup=admin_menu(),
    )


@router.message(F.text == BTN_DELETE_MOVIE)
async def delete_movie_start(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    if (await movie_service.count_movies(db)).total == 0:
        await message.answer("Hozircha o‘chirish uchun kino yo‘q.", reply_markup=admin_menu())
        return
    await state.set_state(DeleteMovie.ask_code)
    await message.answer(
        "🗑 <b>Kinoni o‘chirish</b>\n\n"
        "O‘chiriladigan kino kodini yuboring.\n\n"
        "💡 Kodni bilmasangiz, «📂 Barcha kinolar» bo‘limidan tanlang.",
        reply_markup=admin_menu(),
    )


@router.message(F.text == BTN_PAYMENTS)
async def pending_payments(message: Message, bot: Bot, db: Database, state: FSMContext) -> None:
    await state.clear()
    await payments.show_pending(message, bot, db)


@router.message(F.text == BTN_CARD)
async def card_settings(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    await admin_settings.start_card_change(message, db, state)


@router.message(F.text == BTN_CHANNELS)
async def channels(message: Message, bot: Bot, db: Database, state: FSMContext) -> None:
    await state.clear()
    await admin_channels.show_channels(message, bot, db)


@router.message(F.text == BTN_USERS)
async def user_statistics(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    await admin_stats.show_users(message, db)


@router.message(F.text == BTN_STATS)
async def general_statistics(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    await admin_stats.show_general(message, db)


# ── Kino qo'shish ───────────────────────────────────────────────────────


@router.message(AddMovie.video)
async def add_movie_video(message: Message, state: FSMContext) -> None:
    file = extract_movie_file(message)
    if file is None:
        await message.answer(_BAD_VIDEO)
        return
    file_id, file_type = file
    await state.update_data(file_id=file_id, file_type=file_type)
    await state.set_state(AddMovie.title)
    await message.answer("✅ Video qabul qilindi.\n\n<b>2/5.</b> Kino nomini kiriting.")


@router.message(AddMovie.title)
async def add_movie_title(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer(_ASK_TEXT)
        return
    title = movie_service.clean_title(message.text)
    if title is None:
        await message.answer(_BAD_TITLE)
        return
    await state.update_data(title=title)
    await state.set_state(AddMovie.description)
    await message.answer(
        "<b>3/5.</b> Kino haqida qisqacha ma’lumot kiriting.\n\n"
        "Bu ixtiyoriy — kerak bo‘lmasa «⏭ O‘tkazib yuborish» tugmasini bosing.",
        reply_markup=cancel_menu(BTN_SKIP),
    )


@router.message(AddMovie.description)
async def add_movie_description(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer(_ASK_TEXT)
        return
    if message.text == BTN_SKIP:
        description = ""
    else:
        description = movie_service.clean_description(message.text)
        if description is None:
            await message.answer(_BAD_DESCRIPTION)
            return
    await state.update_data(description=description)
    await state.set_state(AddMovie.code)
    await message.answer(
        "<b>4/5.</b> Kino uchun maxsus kod kiriting.\n\n"
        "Foydalanuvchilar kinoni shu kod orqali topadi. Masalan: <code>125</code>",
        reply_markup=cancel_menu(),
    )


@router.message(AddMovie.code)
async def add_movie_code(message: Message, db: Database, state: FSMContext) -> None:
    if not message.text:
        await message.answer(_ASK_TEXT)
        return
    code = movie_service.normalize_code(message.text)
    if code is None:
        await message.answer(_BAD_CODE)
        return
    existing = await movie_service.get_movie_by_code(db, code)
    if existing is not None:
        await message.answer(
            f"⚠️ <code>{html.quote(code)}</code> kodi band — u "
            f"«<b>{html.quote(existing.title)}</b>» kinosiga berilgan.\n\nBoshqa kod kiriting."
        )
        return
    await state.update_data(code=code)
    await state.set_state(AddMovie.type)
    await message.answer("<b>5/5.</b> Kino turini tanlang:", reply_markup=movie_type_keyboard())


@router.message(AddMovie.type)
async def add_movie_type_hint(message: Message) -> None:
    await message.answer("👆 Yuqoridagi «🆓 Bepul» yoki «💰 Pullik» tugmasini bosing.")


async def _send_preview(bot: Bot, chat_id: int, state: FSMContext) -> None:
    """Saqlashdan oldin adminga kinoning to'liq ko'rinishini yuboradi."""
    data = await state.get_data()
    await state.set_state(AddMovie.confirm)
    caption = (
        "👀 <b>Tekshirib ko‘ring</b>\n\n"
        + _details(
            data["title"], data["description"], data["code"], data["is_paid"], data["price"]
        )
        + "\n\nHammasi to‘g‘rimi?"
    )
    send = bot.send_document if data["file_type"] == FILE_DOCUMENT else bot.send_video
    await send(chat_id, data["file_id"], caption=caption, reply_markup=add_confirm_keyboard())


@router.callback_query(AddMovie.type, F.data == CB_ADD_FREE)
async def add_movie_free(callback: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.update_data(is_paid=False, price=0)
    await callback.answer()
    await _show(callback, bot, "<b>5/5.</b> Kino turi: 🆓 Bepul", None)
    await _send_preview(bot, callback.from_user.id, state)


@router.callback_query(AddMovie.type, F.data == CB_ADD_PAID)
async def add_movie_paid(callback: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.set_state(AddMovie.price)
    await callback.answer()
    await _show(callback, bot, "<b>5/5.</b> Kino turi: 💰 Pullik", None)
    await bot.send_message(
        callback.from_user.id,
        "💵 Kino narxini so‘mda kiriting.\n\nMasalan: <code>25000</code>",
    )


@router.message(AddMovie.price)
async def add_movie_price(message: Message, bot: Bot, state: FSMContext) -> None:
    price = movie_service.parse_price(message.text or "")
    if price is None:
        await message.answer(_BAD_PRICE)
        return
    await state.update_data(is_paid=True, price=price)
    await _send_preview(bot, message.chat.id, state)


@router.message(AddMovie.confirm)
async def add_movie_confirm_hint(message: Message) -> None:
    await message.answer("👆 «✅ Tasdiqlash» yoki «❌ Bekor qilish» tugmasini bosing.")


@router.callback_query(AddMovie.confirm, F.data == CB_ADD_CONFIRM)
async def add_movie_confirm(
    callback: CallbackQuery, bot: Bot, db: Database, state: FSMContext
) -> None:
    data = await state.get_data()
    try:
        movie = await movie_service.add_movie(
            db,
            code=data["code"],
            title=data["title"],
            description=data["description"],
            file_id=data["file_id"],
            file_type=data["file_type"],
            is_paid=data["is_paid"],
            price=data["price"],
        )
    except DuplicateCodeError:
        # Tasdiqlashgacha bo'lgan vaqtda shu kod boshqa kinoga berib yuborilgan.
        await state.set_state(AddMovie.code)
        await callback.answer("Bu kod band bo‘lib qoldi.", show_alert=True)
        await _remove_buttons(callback)
        await bot.send_message(
            callback.from_user.id,
            f"⚠️ <code>{html.quote(data['code'])}</code> kodi band bo‘lib qoldi. "
            f"Boshqa kod kiriting.",
            reply_markup=cancel_menu(),
        )
        return

    await state.clear()
    await callback.answer("✅ Saqlandi")
    await _remove_buttons(callback)
    logger.info("Kino qo'shildi: id=%s, kod=%s, admin=%s", movie.id, movie.code, callback.from_user.id)
    text = (
        f"✅ <b>Kino bazaga saqlandi!</b>\n\n"
        f"🎬 {html.quote(movie.title)}\n"
        f"🔢 Kod: <code>{html.quote(movie.code)}</code>\n\n"
        f"Endi foydalanuvchilar shu kod orqali kinoni topa oladi."
    )
    if movie.is_paid and await settings_service.get_card(db) is None:
        text += f"\n\n{admin_settings.CARD_MISSING_WARNING}"
    await bot.send_message(callback.from_user.id, text, reply_markup=admin_menu())


@router.callback_query(AddMovie.confirm, F.data == CB_ADD_CANCEL)
async def add_movie_cancel(callback: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    await callback.answer("Bekor qilindi")
    await _remove_buttons(callback)
    await bot.send_message(
        callback.from_user.id, "↩️ Kino saqlanmadi.", reply_markup=admin_menu()
    )


@router.callback_query(F.data.in_(ADD_CALLBACKS))
async def add_movie_stale_button(callback: CallbackQuery) -> None:
    await callback.answer("⌛ Bu tugma eskirgan. Jarayonni qaytadan boshlang.", show_alert=True)


@router.callback_query(F.data == CB_NOOP)
async def noop(callback: CallbackQuery) -> None:
    await callback.answer()


# ── Ro'yxat va kartochka ────────────────────────────────────────────────


@router.callback_query(MovieListCB.filter())
async def movie_list_page(
    callback: CallbackQuery, callback_data: MovieListCB, bot: Bot, db: Database
) -> None:
    text, markup = await _list_view(db, callback_data.page)
    await callback.answer()
    await _show(callback, bot, text, markup)


@router.callback_query(MovieCB.filter(F.action == ACTION_VIEW))
async def movie_card(
    callback: CallbackQuery, callback_data: MovieCB, bot: Bot, db: Database
) -> None:
    movie = await _movie_or_alert(callback, db, callback_data.id)
    if movie is None:
        return
    await callback.answer()
    await _show(
        callback, bot, movie_card_text(movie), movie_card_keyboard(movie, callback_data.page)
    )


@router.callback_query(MovieCB.filter(F.action == ACTION_SEND))
async def movie_send(
    callback: CallbackQuery, callback_data: MovieCB, bot: Bot, db: Database
) -> None:
    movie = await _movie_or_alert(callback, db, callback_data.id)
    if movie is None:
        return
    try:
        await movie_service.send_movie(bot, callback.from_user.id, movie)
    except TelegramAPIError:
        logger.exception("Videoni yuborib bo'lmadi: kino id=%s", movie.id)
        await callback.answer(
            "⚠️ Videoni yuborib bo‘lmadi. «Tahrirlash → Videosi» orqali qayta yuklang.",
            show_alert=True,
        )
        return
    await callback.answer()


# ── Tahrirlash ──────────────────────────────────────────────────────────


@router.message(EditMovie.ask_code)
async def edit_movie_by_code(message: Message, db: Database, state: FSMContext) -> None:
    movie = await _movie_by_code_input(message, db)
    if movie is None:
        return
    await state.clear()
    await message.answer(movie_card_text(movie), reply_markup=movie_edit_keyboard(movie))


@router.callback_query(MovieCB.filter(F.action == ACTION_EDIT))
async def movie_edit_menu(
    callback: CallbackQuery, callback_data: MovieCB, bot: Bot, db: Database
) -> None:
    movie = await _movie_or_alert(callback, db, callback_data.id)
    if movie is None:
        return
    await callback.answer()
    await _show(
        callback, bot, movie_card_text(movie), movie_edit_keyboard(movie, callback_data.page)
    )


@router.callback_query(EditFieldCB.filter())
async def edit_field(
    callback: CallbackQuery,
    callback_data: EditFieldCB,
    bot: Bot,
    db: Database,
    state: FSMContext,
) -> None:
    movie = await _movie_or_alert(callback, db, callback_data.id)
    if movie is None:
        return

    if callback_data.field == FIELD_FREE:
        await movie_service.update_movie(db, movie.id, is_paid=False, price=0)
        movie = await movie_service.get_movie(db, movie.id)
        await callback.answer("✅ Kino bepul qilindi")
        await _show(callback, bot, movie_card_text(movie), movie_edit_keyboard(movie))
        return

    title = html.quote(movie.title)
    prompts = {
        FIELD_TITLE: (
            EditMovie.title,
            f"📝 Yangi nomni kiriting.\n\nHozirgi nomi: <b>{title}</b>",
            cancel_menu(),
        ),
        FIELD_DESCRIPTION: (
            EditMovie.description,
            f"📄 «<b>{title}</b>» uchun yangi ma’lumotni kiriting.\n\n"
            f"Ma’lumotni butunlay olib tashlash uchun «{BTN_EMPTY}» tugmasini bosing.",
            cancel_menu(BTN_EMPTY),
        ),
        FIELD_CODE: (
            EditMovie.code,
            f"🔢 «<b>{title}</b>» uchun yangi kodni kiriting.\n\n"
            f"Hozirgi kodi: <code>{html.quote(movie.code)}</code>",
            cancel_menu(),
        ),
        FIELD_FILE: (
            EditMovie.file,
            f"🎞 «<b>{title}</b>» uchun yangi videoni yuboring.",
            cancel_menu(),
        ),
        FIELD_PRICE: (
            EditMovie.price,
            f"💵 «<b>{title}</b>» uchun narxni so‘mda kiriting.\n\nMasalan: <code>25000</code>"
            + (
                f"\nHozirgi narxi: <b>{movie_service.format_price(movie.price)}</b>"
                if movie.is_paid
                else ""
            ),
            cancel_menu(),
        ),
    }
    prompt = prompts.get(callback_data.field)
    if prompt is None:
        await callback.answer()
        return

    target_state, text, markup = prompt
    await state.clear()
    await state.set_state(target_state)
    await state.update_data(movie_id=movie.id)
    await callback.answer()
    await bot.send_message(callback.from_user.id, text, reply_markup=markup)


async def _editing_movie(message: Message, db: Database, state: FSMContext) -> Movie | None:
    """Tahrirlanayotgan kinoni qaytaradi; u o'chirilgan bo'lsa jarayonni to'xtatadi."""
    data = await state.get_data()
    movie = await movie_service.get_movie(db, data.get("movie_id", 0))
    if movie is None:
        await state.clear()
        await message.answer(f"⚠️ {_MOVIE_GONE}", reply_markup=admin_menu())
    return movie


async def _finish_edit(
    message: Message, db: Database, state: FSMContext, movie_id: int, note: str
) -> None:
    await state.clear()
    movie = await movie_service.get_movie(db, movie_id)
    await message.answer(f"✅ {note}", reply_markup=admin_menu())
    if movie is not None:
        await message.answer(movie_card_text(movie), reply_markup=movie_edit_keyboard(movie))


@router.message(EditMovie.title)
async def edit_title(message: Message, db: Database, state: FSMContext) -> None:
    if not message.text:
        await message.answer(_ASK_TEXT)
        return
    title = movie_service.clean_title(message.text)
    if title is None:
        await message.answer(_BAD_TITLE)
        return
    movie = await _editing_movie(message, db, state)
    if movie is None:
        return
    await movie_service.update_movie(db, movie.id, title=title)
    await _finish_edit(message, db, state, movie.id, "Kino nomi yangilandi.")


@router.message(EditMovie.description)
async def edit_description(message: Message, db: Database, state: FSMContext) -> None:
    if not message.text:
        await message.answer(_ASK_TEXT)
        return
    if message.text == BTN_EMPTY:
        description = ""
    else:
        description = movie_service.clean_description(message.text)
        if description is None:
            await message.answer(_BAD_DESCRIPTION)
            return
    movie = await _editing_movie(message, db, state)
    if movie is None:
        return
    await movie_service.update_movie(db, movie.id, description=description)
    await _finish_edit(message, db, state, movie.id, "Kino ma’lumoti yangilandi.")


@router.message(EditMovie.code)
async def edit_code(message: Message, db: Database, state: FSMContext) -> None:
    if not message.text:
        await message.answer(_ASK_TEXT)
        return
    code = movie_service.normalize_code(message.text)
    if code is None:
        await message.answer(_BAD_CODE)
        return
    movie = await _editing_movie(message, db, state)
    if movie is None:
        return
    try:
        await movie_service.update_movie(db, movie.id, code=code)
    except DuplicateCodeError:
        await message.answer(
            f"⚠️ <code>{html.quote(code)}</code> kodi boshqa kinoga berilgan. Boshqa kod kiriting."
        )
        return
    await _finish_edit(message, db, state, movie.id, "Kino kodi yangilandi.")


@router.message(EditMovie.file)
async def edit_file(message: Message, db: Database, state: FSMContext) -> None:
    file = extract_movie_file(message)
    if file is None:
        await message.answer(_BAD_VIDEO)
        return
    movie = await _editing_movie(message, db, state)
    if movie is None:
        return
    file_id, file_type = file
    await movie_service.update_movie(db, movie.id, file_id=file_id, file_type=file_type)
    await _finish_edit(message, db, state, movie.id, "Kino videosi yangilandi.")


@router.message(EditMovie.price)
async def edit_price(message: Message, db: Database, state: FSMContext) -> None:
    price = movie_service.parse_price(message.text or "")
    if price is None:
        await message.answer(_BAD_PRICE)
        return
    movie = await _editing_movie(message, db, state)
    if movie is None:
        return
    await movie_service.update_movie(db, movie.id, is_paid=True, price=price)
    await _finish_edit(
        message,
        db,
        state,
        movie.id,
        f"Kino pullik: narxi {movie_service.format_price(price)}.",
    )


# ── O'chirish ───────────────────────────────────────────────────────────


async def _delete_question(db: Database, movie: Movie) -> str:
    text = "🗑 <b>Kinoni o‘chirish</b>\n\n" + movie_card_text(movie)
    pending = await payment_service.count_pending_for_movie(db, movie.id)
    if pending:
        text += (
            f"\n\n🧾 Bu kino uchun <b>{pending} ta</b> kutilayotgan to‘lov bor. Kino "
            f"o‘chirilsa, ularni tasdiqlab bo‘lmaydi — avval «🧾 To‘lovlar» bo‘limida "
            f"ko‘rib chiqing."
        )
    return text + "\n\n⚠️ Rostdan ham o‘chirilsinmi? Bu amalni ortga qaytarib bo‘lmaydi."


@router.message(DeleteMovie.ask_code)
async def delete_movie_by_code(message: Message, db: Database, state: FSMContext) -> None:
    movie = await _movie_by_code_input(message, db)
    if movie is None:
        return
    await state.clear()
    await message.answer(
        await _delete_question(db, movie), reply_markup=movie_delete_keyboard(movie)
    )


@router.callback_query(MovieCB.filter(F.action == ACTION_DELETE))
async def movie_delete_ask(
    callback: CallbackQuery, callback_data: MovieCB, bot: Bot, db: Database
) -> None:
    movie = await _movie_or_alert(callback, db, callback_data.id)
    if movie is None:
        return
    await callback.answer()
    await _show(
        callback,
        bot,
        await _delete_question(db, movie),
        movie_delete_keyboard(movie, callback_data.page),
    )


@router.callback_query(MovieCB.filter(F.action == ACTION_DELETE_OK))
async def movie_delete_confirm(
    callback: CallbackQuery, callback_data: MovieCB, bot: Bot, db: Database
) -> None:
    movie = await _movie_or_alert(callback, db, callback_data.id)
    if movie is None:
        return
    await movie_service.delete_movie(db, movie.id)
    logger.info("Kino o'chirildi: id=%s, kod=%s, admin=%s", movie.id, movie.code, callback.from_user.id)
    await callback.answer("🗑 O‘chirildi")
    await _show(
        callback,
        bot,
        f"🗑 «<b>{html.quote(movie.title)}</b>» (kod: <code>{html.quote(movie.code)}</code>) "
        f"o‘chirildi.",
        back_to_list_keyboard(callback_data.page),
    )
