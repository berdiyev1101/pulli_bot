"""Kinolar bilan ishlash: saqlash, qidirish, tahrirlash, matn tayyorlash va yuborish."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import aiosqlite
from aiogram import Bot, html
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

from database import Database

FILE_VIDEO = "video"
FILE_DOCUMENT = "document"

TITLE_MAX = 100
DESCRIPTION_MAX = 600
PRICE_MAX = 100_000_000

_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_PRICE_RE = re.compile(r"^(\d{1,12})(?:so[‘’'`ʻ]?m|sum|сум)?$")
_CAPTION_LIMIT = 1024
_UPDATABLE = frozenset(
    {"code", "title", "description", "file_id", "file_type", "is_paid", "price"}
)


class DuplicateCodeError(Exception):
    """Bunday kodli kino allaqachon mavjud."""


@dataclass(frozen=True, slots=True)
class Movie:
    id: int
    code: str
    title: str
    description: str
    file_id: str
    file_type: str
    is_paid: bool
    price: int
    views: int
    created_at: str


@dataclass(frozen=True, slots=True)
class MovieCounts:
    total: int
    free: int
    paid: int


def _from_row(row: aiosqlite.Row) -> Movie:
    return Movie(
        id=row["id"],
        code=row["code"],
        title=row["title"],
        description=row["description"],
        file_id=row["file_id"],
        file_type=row["file_type"],
        is_paid=bool(row["is_paid"]),
        price=row["price"],
        views=row["views"],
        created_at=row["created_at"],
    )


def _is_unique_violation(exc: aiosqlite.IntegrityError) -> bool:
    return "UNIQUE" in str(exc).upper()


# ── Kiritilgan ma'lumotni tekshirish ────────────────────────────────────


def normalize_code(text: str) -> str | None:
    """Kodni tozalaydi. Ko'rinishi noto'g'ri bo'lsa None qaytaradi.

    Kod: 1-32 ta belgi, faqat lotin harflari, raqamlar, "-" va "_".
    """
    code = text.strip()
    return code if _CODE_RE.fullmatch(code) else None


def clean_title(text: str) -> str | None:
    """Nomni bir qatorga keltiradi. Bo'sh yoki juda uzun bo'lsa None."""
    title = " ".join(text.split())
    return title if 1 <= len(title) <= TITLE_MAX else None


def clean_description(text: str) -> str | None:
    """Ma'lumot matnini tozalaydi. Bo'sh yoki juda uzun bo'lsa None."""
    description = text.strip()
    return description if 1 <= len(description) <= DESCRIPTION_MAX else None


def parse_price(text: str) -> int | None:
    """"25000", "25 000", "25.000 so‘m" -> 25000. Noto'g'ri bo'lsa None."""
    cleaned = re.sub(r"[\s.,_]", "", text.strip().lower())
    match = _PRICE_RE.fullmatch(cleaned)
    if not match:
        return None
    price = int(match.group(1))
    return price if 1 <= price <= PRICE_MAX else None


def format_price(amount: int) -> str:
    """25000 -> "25 000 so‘m"."""
    return f"{amount:,}".replace(",", " ") + " so‘m"


def movie_caption(movie: Movie) -> str:
    """Kino ostiga yoziladigan matn (Telegram cheklovi: 1024 belgi)."""
    title = f"🎬 <b>{html.quote(movie.title)}</b>"
    footer = f"🔢 Kod: <code>{html.quote(movie.code)}</code>"

    description = movie.description.strip()
    if not description:
        return f"{title}\n\n{footer}"

    room = _CAPTION_LIMIT - len(title) - len(footer) - 4
    quoted = html.quote(description)
    if len(quoted) > room:
        quoted = html.quote(description[: max(room - 60, 0)].rstrip()) + "…"
    return f"{title}\n\n{quoted}\n\n{footer}"


# ── Baza so'rovlari ─────────────────────────────────────────────────────


async def add_movie(
    db: Database,
    *,
    code: str,
    title: str,
    description: str,
    file_id: str,
    file_type: str,
    is_paid: bool,
    price: int,
) -> Movie:
    """Yangi kino qo'shadi. Kod band bo'lsa DuplicateCodeError chiqaradi."""
    try:
        movie_id = await db.insert(
            "INSERT INTO movies (code, title, description, file_id, file_type, is_paid, price) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (code, title, description, file_id, file_type, int(is_paid), price if is_paid else 0),
        )
    except aiosqlite.IntegrityError as exc:
        if _is_unique_violation(exc):
            raise DuplicateCodeError(code) from exc
        raise

    movie = await get_movie(db, movie_id)
    if movie is None:
        raise RuntimeError("Kino saqlandi, lekin qayta o'qib bo'lmadi.")
    return movie


async def get_movie(db: Database, movie_id: int) -> Movie | None:
    row = await db.fetchone("SELECT * FROM movies WHERE id = ?", (movie_id,))
    return _from_row(row) if row else None


async def get_movie_by_code(db: Database, code: str) -> Movie | None:
    row = await db.fetchone("SELECT * FROM movies WHERE code = ?", (code,))
    return _from_row(row) if row else None


async def list_movies(db: Database, *, limit: int, offset: int = 0) -> list[Movie]:
    """Kinolar ro'yxati, eng yangisi birinchi."""
    rows = await db.fetchall(
        "SELECT * FROM movies ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
    )
    return [_from_row(row) for row in rows]


async def count_movies(db: Database) -> MovieCounts:
    row = await db.fetchone(
        "SELECT COUNT(*) AS total, COALESCE(SUM(is_paid), 0) AS paid FROM movies"
    )
    total, paid = row["total"], row["paid"]
    return MovieCounts(total=total, free=total - paid, paid=paid)


async def update_movie(db: Database, movie_id: int, **fields: Any) -> bool:
    """Kino maydonlarini yangilaydi. Yangi kod band bo'lsa DuplicateCodeError."""
    unknown = set(fields) - _UPDATABLE
    if unknown or not fields:
        raise ValueError(f"Yangilab bo'lmaydigan maydonlar: {sorted(unknown) or 'bo`sh'}")

    assignments = ", ".join(f"{name} = ?" for name in fields)
    values = [int(v) if isinstance(v, bool) else v for v in fields.values()]
    try:
        changed = await db.execute(
            f"UPDATE movies SET {assignments} WHERE id = ?", (*values, movie_id)
        )
    except aiosqlite.IntegrityError as exc:
        if _is_unique_violation(exc):
            raise DuplicateCodeError(fields.get("code")) from exc
        raise
    return changed > 0


async def delete_movie(db: Database, movie_id: int) -> bool:
    return await db.execute("DELETE FROM movies WHERE id = ?", (movie_id,)) > 0


async def increment_views(db: Database, movie_id: int) -> None:
    await db.execute("UPDATE movies SET views = views + 1 WHERE id = ?", (movie_id,))


# ── Yuborish ────────────────────────────────────────────────────────────


async def send_movie(
    bot: Bot,
    chat_id: int,
    movie: Movie,
    reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None,
    *,
    protect: bool = False,
) -> None:
    """Kino faylini foydalanuvchiga yuboradi (video yoki hujjat sifatida).

    protect=True bo'lsa, Telegram bu xabarni boshqalarga uzatish va saqlab
    olishni taqiqlaydi (pullik kinolar uchun).
    """
    caption = movie_caption(movie)
    send = bot.send_document if movie.file_type == FILE_DOCUMENT else bot.send_video
    await send(
        chat_id,
        movie.file_id,
        caption=caption,
        reply_markup=reply_markup,
        protect_content=protect,
    )
