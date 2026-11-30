"""Admin: umumiy statistika va foydalanuvchilar statistikasi.

Bu bo'limlar admin panelidagi «📊 Statistika» va «👥 Foydalanuvchilar» tugmalari
orqali ochiladi (tugma handlerlari ``handlers/admin.py`` da).
"""

from __future__ import annotations

from aiogram import html
from aiogram.types import Message

from database import Database
from keyboards.admin import admin_menu
from services import stats_service
from services.movie_service import format_price
from utils import format_datetime


def _number(value: int) -> str:
    """12345 -> "12 345"."""
    return f"{value:,}".replace(",", " ")


async def show_general(message: Message, db: Database) -> None:
    stats = await stats_service.get_general_stats(db)
    await message.answer(
        "📊 <b>Umumiy statistika</b>\n\n"
        f"👥 Jami foydalanuvchilar: <b>{_number(stats.users)}</b>\n\n"
        f"🎬 Jami kinolar: <b>{_number(stats.movies_total)}</b>\n"
        f"    🆓 Bepul kinolar: <b>{_number(stats.movies_free)}</b>\n"
        f"    💰 Pullik kinolar: <b>{_number(stats.movies_paid)}</b>\n\n"
        "🧾 <b>To‘lovlar</b>\n"
        f"    ⏳ Kutilayotgan: <b>{_number(stats.payments_pending)}</b>\n"
        f"    ✅ Tasdiqlangan: <b>{_number(stats.payments_approved)}</b>\n"
        f"    ❌ Rad etilgan: <b>{_number(stats.payments_rejected)}</b>\n\n"
        "💵 <b>Tushum</b>\n"
        f"    Bugun: <b>{format_price(stats.revenue_today)}</b>\n"
        f"    Oxirgi 30 kun: <b>{format_price(stats.revenue_month)}</b>\n"
        f"    Umumiy tushum: <b>{format_price(stats.revenue_total)}</b>",
        reply_markup=admin_menu(),
    )


async def show_users(message: Message, db: Database) -> None:
    stats = await stats_service.get_user_stats(db)
    lines = [
        "👥 <b>Foydalanuvchilar statistikasi</b>",
        "",
        f"Jami foydalanuvchilar: <b>{_number(stats.total)}</b>",
        "",
        "🆕 <b>Yangi qo‘shilganlar</b>",
        f"    Bugun: <b>{_number(stats.new_today)}</b>",
        f"    Oxirgi 7 kun: <b>{_number(stats.new_week)}</b>",
        f"    Oxirgi 30 kun: <b>{_number(stats.new_month)}</b>",
        "",
        "🟢 <b>Faol foydalanuvchilar</b>",
        f"    Oxirgi 24 soat: <b>{_number(stats.active_day)}</b>",
        f"    Oxirgi 7 kun: <b>{_number(stats.active_week)}</b>",
        "",
        f"🛒 Kino sotib olganlar: <b>{_number(stats.buyers)}</b>",
    ]
    if stats.recent:
        lines += ["", "🕒 <b>Oxirgi qo‘shilganlar</b>"]
        for number, user in enumerate(stats.recent, start=1):
            name = html.quote(user.full_name or "Noma’lum")
            username = f" (@{user.username})" if user.username else ""
            lines.append(
                f"{number}. {name}{username} — {format_datetime(user.joined_at)}"
            )
    await message.answer("\n".join(lines), reply_markup=admin_menu())
