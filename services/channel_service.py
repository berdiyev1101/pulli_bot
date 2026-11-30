"""Majburiy obuna kanallari bilan ishlash."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Iterable

import aiosqlite
from aiogram import Bot, html
from aiogram.enums import ChatMemberStatus, ChatType
from aiogram.exceptions import TelegramAPIError

from config import normalize_channel
from database import Database
from services import settings_service

logger = logging.getLogger(__name__)

_SEEDED_KEY = "channels_seeded"

_MEMBER_STATUSES = frozenset(
    {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}
)
# Bitta kanal bo'yicha adminlarga ogohlantirish shu oraliqda bir martadan ko'p yuborilmaydi.
_ALERT_INTERVAL = 30 * 60
_last_alert: dict[int, float] = {}


class ChannelError(Exception):
    """Kanalni qo'shib bo'lmaydigan holat. Matni adminga ko'rsatishga yaroqli."""


@dataclass(frozen=True, slots=True)
class Channel:
    id: int
    chat_id: int
    title: str
    username: str | None
    url: str


def _from_row(row: aiosqlite.Row) -> Channel:
    return Channel(
        id=row["id"],
        chat_id=row["chat_id"],
        title=row["title"],
        username=row["username"],
        url=row["url"],
    )


async def list_channels(db: Database) -> list[Channel]:
    rows = await db.fetchall("SELECT * FROM channels ORDER BY id")
    return [_from_row(row) for row in rows]


async def get_channel(db: Database, channel_id: int) -> Channel | None:
    row = await db.fetchone("SELECT * FROM channels WHERE id = ?", (channel_id,))
    return _from_row(row) if row else None


async def add_channel(
    db: Database, chat_id: int, title: str, username: str | None, url: str
) -> int:
    """Kanalni bazaga qo'shadi. Allaqachon mavjud bo'lsa ChannelError chiqaradi."""
    try:
        return await db.insert(
            "INSERT INTO channels (chat_id, title, username, url) VALUES (?, ?, ?, ?)",
            (chat_id, title, username, url),
        )
    except aiosqlite.IntegrityError as exc:
        raise ChannelError("Bu kanal allaqachon ro'yxatda bor.") from exc


async def update_channel(
    db: Database, channel_id: int, chat_id: int, title: str, username: str | None, url: str
) -> bool:
    """Ro'yxatdagi kanalni boshqasiga almashtiradi (yoki ma'lumotini yangilaydi)."""
    try:
        changed = await db.execute(
            "UPDATE channels SET chat_id = ?, title = ?, username = ?, url = ? WHERE id = ?",
            (chat_id, title, username, url, channel_id),
        )
    except aiosqlite.IntegrityError as exc:
        raise ChannelError("Bu kanal allaqachon ro'yxatda bor.") from exc
    return changed > 0


async def delete_channel(db: Database, channel_id: int) -> bool:
    return await db.execute("DELETE FROM channels WHERE id = ?", (channel_id,)) > 0


async def is_bot_admin(bot: Bot, chat_id: int) -> bool:
    """Bot shu kanalda administratormi (obunani tekshira oladimi)."""
    try:
        member = await bot.get_chat_member(chat_id, bot.id)
    except TelegramAPIError:
        return False
    return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)


async def resolve_channel(bot: Bot, reference: str) -> tuple[int, str, str | None, str]:
    """Kanal manzilidan (@username, havola yoki ID) uning ma'lumotlarini aniqlaydi.

    Qaytaradi: (chat_id, nomi, username, obuna havolasi).
    Kanal topilmasa yoki bot unda admin bo'lmasa ChannelError chiqaradi.
    """
    try:
        target = normalize_channel(reference)
    except ValueError as exc:
        raise ChannelError(str(exc)) from exc

    try:
        chat = await bot.get_chat(target)
    except TelegramAPIError as exc:
        raise ChannelError(
            f"Kanal topilmadi: {target}. Manzil to'g'riligini va bot kanalga "
            "qo'shilganini tekshiring."
        ) from exc

    if chat.type not in (ChatType.CHANNEL, ChatType.SUPERGROUP):
        raise ChannelError("Bu kanal yoki guruh emas.")

    if not await is_bot_admin(bot, chat.id):
        raise ChannelError(
            f"Bot «{chat.title}» kanalida admin emas. Avval botni kanalga "
            "administrator qilib qo'shing, keyin qayta urinib ko'ring."
        )

    if chat.username:
        url = f"https://t.me/{chat.username}"
    else:
        url = chat.invite_link or ""
        if not url:
            try:
                url = await bot.export_chat_invite_link(chat.id)
            except TelegramAPIError as exc:
                raise ChannelError(
                    "Yopiq kanal uchun taklif havolasini olib bo'lmadi. Botga "
                    "«Foydalanuvchilarni taklif qilish» huquqini bering."
                ) from exc

    return chat.id, chat.title or target, chat.username, url


async def _alert_admins(bot: Bot, channel: Channel, admin_ids: Iterable[int]) -> None:
    now = time.monotonic()
    last = _last_alert.get(channel.chat_id)
    if last is not None and now - last < _ALERT_INTERVAL:
        return
    _last_alert[channel.chat_id] = now

    text = (
        f"⚠️ <b>Obunani tekshirib bo‘lmayapti</b>\n\n"
        f"Kanal: <b>{html.quote(channel.title)}</b>\n"
        f"Bot bu kanalda admin emas yoki kanal o‘chirilgan. Hozircha bu kanal "
        f"tekshiruvsiz o‘tkazib yuborilmoqda.\n\n"
        f"Botni kanalga qayta administrator qiling yoki kanalni ro‘yxatdan o‘chiring."
    )
    for admin_id in admin_ids:
        try:
            await bot.send_message(admin_id, text)
        except TelegramAPIError:
            logger.warning("Admin %s ga ogohlantirish yuborib bo'lmadi.", admin_id)


async def _is_subscribed(
    bot: Bot, channel: Channel, user_id: int, admin_ids: Iterable[int]
) -> bool:
    try:
        member = await bot.get_chat_member(channel.chat_id, user_id)
    except TelegramAPIError as exc:
        # Bot kanaldan chiqarilgan bo'lsa, hamma foydalanuvchini bloklab qo'ymaslik
        # uchun bu kanal o'tkazib yuboriladi va adminlar ogohlantiriladi.
        logger.error(
            "Obunani tekshirib bo'lmadi: kanal=%s (%s), xato=%s",
            channel.title,
            channel.chat_id,
            exc,
        )
        await _alert_admins(bot, channel, admin_ids)
        return True

    if member.status in _MEMBER_STATUSES:
        return True
    if member.status == ChatMemberStatus.RESTRICTED:
        return bool(getattr(member, "is_member", False))
    return False


async def check_subscriptions(
    bot: Bot, db: Database, user_id: int, admin_ids: Iterable[int] = ()
) -> list[tuple[Channel, bool]]:
    """Har bir majburiy kanal uchun (kanal, obuna bo'lganmi) juftligini qaytaradi."""
    channels = await list_channels(db)
    if not channels:
        return []
    admin_ids = tuple(admin_ids)
    results = await asyncio.gather(
        *(_is_subscribed(bot, channel, user_id, admin_ids) for channel in channels)
    )
    return list(zip(channels, results))


async def seed_default_channels(bot: Bot, db: Database, references: tuple[str, ...]) -> None:
    """.env dagi DEFAULT_CHANNELS ni bazaga bir martagina yozadi.

    Keyingi ishga tushirishlarda hech narsa qilmaydi — kanallar admin
    paneldan boshqariladi va admin o'chirgan kanal qayta paydo bo'lmaydi.
    """
    if await settings_service.get_setting(db, _SEEDED_KEY):
        return

    for reference in references:
        try:
            chat_id, title, username, url = await resolve_channel(bot, reference)
            await add_channel(db, chat_id, title, username, url)
            logger.info("Majburiy obuna kanali qo'shildi: %s (%s)", title, chat_id)
        except ChannelError as exc:
            logger.warning("Kanal qo'shilmadi (%s): %s", reference, exc)

    await settings_service.set_setting(db, _SEEDED_KEY, "1")
