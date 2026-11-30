"""Admin paneli klaviaturalari va callback ma'lumotlari."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from config import Config
from keyboards.user import BTN_CANCEL, main_menu
from services.channel_service import Channel
from services.movie_service import Movie

# ── Asosiy menyu tugmalari ──────────────────────────────────────────────
BTN_ADD_MOVIE = "🎬 Kino qo‘shish"
BTN_ALL_MOVIES = "📂 Barcha kinolar"
BTN_EDIT_MOVIE = "✏️ Kinoni tahrirlash"
BTN_DELETE_MOVIE = "🗑 Kinoni o‘chirish"
BTN_PAYMENTS = "🧾 To‘lovlar"
BTN_CARD = "💳 Karta raqami"
BTN_CHANNELS = "📢 Kanallar"
BTN_USERS = "👥 Foydalanuvchilar"
BTN_STATS = "📊 Statistika"

# ── Jarayon ichidagi tugmalar ───────────────────────────────────────────
BTN_SKIP = "⏭ O‘tkazib yuborish"
BTN_EMPTY = "🧹 Bo‘sh qoldirish"

# ── Kino qo'shish jarayonidagi inline tugmalar ──────────────────────────
CB_ADD_FREE = "madd:free"
CB_ADD_PAID = "madd:paid"
CB_ADD_CONFIRM = "madd:ok"
CB_ADD_CANCEL = "madd:no"
ADD_CALLBACKS = frozenset({CB_ADD_FREE, CB_ADD_PAID, CB_ADD_CONFIRM, CB_ADD_CANCEL})
CB_NOOP = "noop"

# ── Kino kartochkasidagi amallar ────────────────────────────────────────
ACTION_VIEW = "view"
ACTION_SEND = "send"
ACTION_EDIT = "edit"
ACTION_DELETE = "del"
ACTION_DELETE_OK = "delok"

# ── Tahrirlanadigan maydonlar ───────────────────────────────────────────
FIELD_TITLE = "title"
FIELD_DESCRIPTION = "descr"
FIELD_CODE = "code"
FIELD_FILE = "file"
FIELD_PRICE = "price"
FIELD_FREE = "free"


class MovieListCB(CallbackData, prefix="mlist"):
    page: int = 0


class MovieCB(CallbackData, prefix="movie"):
    action: str
    id: int
    page: int = 0


class EditFieldCB(CallbackData, prefix="medit"):
    field: str
    id: int


# ── To'lovni ko'rib chiqish ─────────────────────────────────────────────
PAYMENT_APPROVE = "ok"
PAYMENT_REJECT = "no"


class PaymentCB(CallbackData, prefix="pay"):
    action: str
    id: int


# ── Majburiy obuna kanallari ────────────────────────────────────────────
CHANNEL_LIST = "list"
CHANNEL_VIEW = "view"
CHANNEL_ADD = "add"
CHANNEL_REPLACE = "repl"
CHANNEL_DELETE = "del"
CHANNEL_DELETE_OK = "delok"


class ChannelCB(CallbackData, prefix="chan"):
    action: str
    id: int = 0


def _button(text: str, callback: CallbackData | str) -> InlineKeyboardButton:
    data = callback if isinstance(callback, str) else callback.pack()
    return InlineKeyboardButton(text=text, callback_data=data)


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ── Reply klaviaturalar ─────────────────────────────────────────────────


def admin_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_ADD_MOVIE), KeyboardButton(text=BTN_ALL_MOVIES)],
            [KeyboardButton(text=BTN_EDIT_MOVIE), KeyboardButton(text=BTN_DELETE_MOVIE)],
            [KeyboardButton(text=BTN_PAYMENTS), KeyboardButton(text=BTN_CARD)],
            [KeyboardButton(text=BTN_CHANNELS), KeyboardButton(text=BTN_USERS)],
            [KeyboardButton(text=BTN_STATS)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Bo‘limni tanlang yoki kino kodini yuboring…",
    )


def menu_for(config: Config, user_id: int) -> ReplyKeyboardMarkup:
    """Admin uchun admin menyusi, qolganlar uchun oddiy menyu."""
    return admin_menu() if config.is_admin(user_id) else main_menu()


def payment_keyboard(payment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _button(
                    "✅ To‘lovni tasdiqlash",
                    PaymentCB(action=PAYMENT_APPROVE, id=payment_id),
                )
            ],
            [
                _button(
                    "❌ To‘lovni rad etish",
                    PaymentCB(action=PAYMENT_REJECT, id=payment_id),
                )
            ],
        ]
    )


def cancel_menu(*extra: str) -> ReplyKeyboardMarkup:
    """Jarayon davomidagi klaviatura: qo'shimcha tugmalar (bo'lsa) + «Bekor qilish»."""
    rows = [[KeyboardButton(text=text)] for text in extra]
    rows.append([KeyboardButton(text=BTN_CANCEL)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


# ── Kanallar ────────────────────────────────────────────────────────────


def channel_list_keyboard(channels: list[Channel], *, can_add: bool) -> InlineKeyboardMarkup:
    rows = [
        [
            _button(
                f"{number}. {_short(channel.title, 36)}",
                ChannelCB(action=CHANNEL_VIEW, id=channel.id),
            )
        ]
        for number, channel in enumerate(channels, start=1)
    ]
    if can_add:
        rows.append([_button("➕ Kanal qo‘shish", ChannelCB(action=CHANNEL_ADD))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def channel_card_keyboard(channel: Channel) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔗 Kanalni ochish", url=channel.url)],
            [
                _button(
                    "🔄 Boshqa kanalga almashtirish",
                    ChannelCB(action=CHANNEL_REPLACE, id=channel.id),
                )
            ],
            [_button("🗑 O‘chirish", ChannelCB(action=CHANNEL_DELETE, id=channel.id))],
            [_button("⬅️ Kanallar ro‘yxati", ChannelCB(action=CHANNEL_LIST))],
        ]
    )


def channel_delete_keyboard(channel: Channel) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _button(
                    "🗑 Ha, o‘chirilsin",
                    ChannelCB(action=CHANNEL_DELETE_OK, id=channel.id),
                ),
                _button("↩️ Yo‘q", ChannelCB(action=CHANNEL_VIEW, id=channel.id)),
            ]
        ]
    )


# ── Kino qo'shish ───────────────────────────────────────────────────────


def movie_type_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_button("🆓 Bepul", CB_ADD_FREE), _button("💰 Pullik", CB_ADD_PAID)]]
    )


def add_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_button("✅ Tasdiqlash", CB_ADD_CONFIRM), _button("❌ Bekor qilish", CB_ADD_CANCEL)]
        ]
    )


# ── Ro'yxat va kartochka ────────────────────────────────────────────────


def movie_list_keyboard(movies: list[Movie], page: int, pages: int) -> InlineKeyboardMarkup:
    rows = [
        [
            _button(
                f"{'💰' if movie.is_paid else '🆓'} {movie.code} · {_short(movie.title, 34)}",
                MovieCB(action=ACTION_VIEW, id=movie.id, page=page),
            )
        ]
        for movie in movies
    ]
    if pages > 1:
        nav: list[InlineKeyboardButton] = []
        if page > 0:
            nav.append(_button("◀️", MovieListCB(page=page - 1)))
        nav.append(_button(f"{page + 1} / {pages}", CB_NOOP))
        if page < pages - 1:
            nav.append(_button("▶️", MovieListCB(page=page + 1)))
        rows.append(nav)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_list_keyboard(page: int = 0) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_button("⬅️ Ro‘yxatga qaytish", MovieListCB(page=page))]]
    )


def movie_card_keyboard(movie: Movie, page: int = 0) -> InlineKeyboardMarkup:
    def cb(action: str) -> MovieCB:
        return MovieCB(action=action, id=movie.id, page=page)

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_button("▶️ Videoni ko‘rish", cb(ACTION_SEND))],
            [_button("✏️ Tahrirlash", cb(ACTION_EDIT)), _button("🗑 O‘chirish", cb(ACTION_DELETE))],
            [_button("⬅️ Ro‘yxatga qaytish", MovieListCB(page=page))],
        ]
    )


def movie_edit_keyboard(movie: Movie, page: int = 0) -> InlineKeyboardMarkup:
    def field(name: str) -> EditFieldCB:
        return EditFieldCB(field=name, id=movie.id)

    if movie.is_paid:
        type_row = [
            _button("💵 Narxini o‘zgartirish", field(FIELD_PRICE)),
            _button("🆓 Bepul qilish", field(FIELD_FREE)),
        ]
    else:
        type_row = [_button("💰 Pullik qilish", field(FIELD_PRICE))]

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_button("📝 Nomi", field(FIELD_TITLE)), _button("📄 Ma’lumoti", field(FIELD_DESCRIPTION))],
            [_button("🔢 Kodi", field(FIELD_CODE)), _button("🎞 Videosi", field(FIELD_FILE))],
            type_row,
            [_button("⬅️ Orqaga", MovieCB(action=ACTION_VIEW, id=movie.id, page=page))],
        ]
    )


def movie_delete_keyboard(movie: Movie, page: int = 0) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _button(
                    "🗑 Ha, o‘chirilsin",
                    MovieCB(action=ACTION_DELETE_OK, id=movie.id, page=page),
                ),
                _button("↩️ Yo‘q", MovieCB(action=ACTION_VIEW, id=movie.id, page=page)),
            ]
        ]
    )
