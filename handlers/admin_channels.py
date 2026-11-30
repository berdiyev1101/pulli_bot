"""Admin: majburiy obuna kanallarini boshqarish (qo'shish, almashtirish, o'chirish).

Bo'lim admin panelidagi «📢 Kanallar» tugmasi orqali ochiladi (tugma handleri
``handlers/admin.py`` da — u ``show_channels`` ni chaqiradi).
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, F, Router, html
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, LinkPreviewOptions, Message

from database import Database
from filters import IsAdmin
from keyboards.admin import (
    CHANNEL_ADD,
    CHANNEL_DELETE,
    CHANNEL_DELETE_OK,
    CHANNEL_LIST,
    CHANNEL_REPLACE,
    CHANNEL_VIEW,
    ChannelCB,
    admin_menu,
    cancel_menu,
    channel_card_keyboard,
    channel_delete_keyboard,
    channel_list_keyboard,
)
from services import channel_service
from services.channel_service import Channel, ChannelError
from states.admin_states import ChannelStates

logger = logging.getLogger(__name__)

router = Router(name="admin_channels")
router.message.filter(F.chat.type == ChatType.PRIVATE, IsAdmin())
router.callback_query.filter(IsAdmin())

MAX_CHANNELS = 10
_CHANNEL_GONE = "Bu kanal ro‘yxatda topilmadi."
# Kanal havolasi xabar ostida katta ko'rinish (preview) bo'lib ochilmasin.
_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


# ── Matnlar ─────────────────────────────────────────────────────────────


async def _list_view(bot: Bot, db: Database) -> tuple[str, InlineKeyboardMarkup]:
    channels = await channel_service.list_channels(db)
    can_add = len(channels) < MAX_CHANNELS

    if not channels:
        text = (
            "📢 <b>Majburiy obuna kanallari</b>\n\n"
            "Hozircha kanal yo‘q — foydalanuvchilar botdan obunasiz foydalana oladi.\n\n"
            "Kanal qo‘shish uchun quyidagi tugmani bosing 👇"
        )
        return text, channel_list_keyboard(channels, can_add=can_add)

    statuses = await asyncio.gather(
        *(channel_service.is_bot_admin(bot, channel.chat_id) for channel in channels)
    )
    lines = ["📢 <b>Majburiy obuna kanallari</b>", ""]
    for number, (channel, is_admin) in enumerate(zip(channels, statuses), start=1):
        mark = "✅" if is_admin else "⚠️"
        link = f"@{channel.username}" if channel.username else "yopiq kanal"
        lines.append(f"{number}. {mark} <b>{html.quote(channel.title)}</b> — {link}")
    lines += ["", "✅ — bot kanalda admin, obuna tekshirilmoqda"]
    if not all(statuses):
        lines.append("⚠️ — bot admin emas, bu kanal <b>tekshirilmayapti</b>")
    lines += ["", "Boshqarish uchun kanalni tanlang 👇"]
    if not can_add:
        lines.append(f"\nEng ko‘pi bilan {MAX_CHANNELS} ta kanal qo‘shish mumkin.")
    return "\n".join(lines), channel_list_keyboard(channels, can_add=can_add)


async def _card_text(bot: Bot, channel: Channel) -> str:
    is_admin = await channel_service.is_bot_admin(bot, channel.chat_id)
    status = (
        "✅ admin — obuna tekshirilmoqda"
        if is_admin
        else "⚠️ admin emas — bu kanal tekshirilmayapti. Botni kanalga administrator qiling."
    )
    lines = [
        f"📢 <b>{html.quote(channel.title)}</b>",
        "",
        f"🔗 Havola: {html.quote(channel.url)}",
        f"🆔 ID: <code>{channel.chat_id}</code>",
        f"🤖 Bot holati: {status}",
    ]
    try:
        members = await bot.get_chat_member_count(channel.chat_id)
        lines.append(f"👥 A’zolar: <b>{members:,}</b>".replace(",", " "))
    except TelegramAPIError:
        pass
    return "\n".join(lines)


async def _add_prompt(bot: Bot, *, replacing: Channel | None = None) -> str:
    me = await bot.me()
    head = (
        f"🔄 <b>«{html.quote(replacing.title)}» kanalini almashtirish</b>"
        if replacing
        else "➕ <b>Kanal qo‘shish</b>"
    )
    return (
        f"{head}\n\n"
        f"1️⃣ Avval botni (@{me.username}) yangi kanalga <b>administrator</b> qilib qo‘shing.\n\n"
        f"2️⃣ Keyin kanalni shu yerga yuboring — quyidagilardan biri:\n"
        f"• username: <code>@kanal_nomi</code>\n"
        f"• havola: <code>https://t.me/kanal_nomi</code>\n"
        f"• yopiq kanal bo‘lsa — undagi istalgan postni shu yerga <b>uzating</b> (forward)"
    )


def _channel_reference(message: Message) -> str | None:
    """Xabardan kanal manzilini ajratadi: uzatilgan post yoki yozilgan matn."""
    origin = message.forward_origin
    chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
    if chat is not None:
        return str(chat.id)
    if message.text:
        return message.text.strip()
    return None


# ── Ko'rsatish ──────────────────────────────────────────────────────────


async def _show(
    callback: CallbackQuery, bot: Bot, text: str, markup: InlineKeyboardMarkup | None
) -> None:
    message = callback.message
    if isinstance(message, Message) and message.text is not None:
        try:
            await message.edit_text(text, reply_markup=markup, link_preview_options=_NO_PREVIEW)
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc):
                return
    await bot.send_message(
        callback.from_user.id, text, reply_markup=markup, link_preview_options=_NO_PREVIEW
    )


async def _channel_or_alert(
    callback: CallbackQuery, db: Database, channel_id: int
) -> Channel | None:
    channel = await channel_service.get_channel(db, channel_id)
    if channel is None:
        await callback.answer(_CHANNEL_GONE, show_alert=True)
    return channel


async def show_channels(message: Message, bot: Bot, db: Database) -> None:
    text, markup = await _list_view(bot, db)
    await message.answer(text, reply_markup=markup, link_preview_options=_NO_PREVIEW)


@router.callback_query(ChannelCB.filter(F.action == CHANNEL_LIST))
async def channel_list(callback: CallbackQuery, bot: Bot, db: Database) -> None:
    text, markup = await _list_view(bot, db)
    await callback.answer()
    await _show(callback, bot, text, markup)


@router.callback_query(ChannelCB.filter(F.action == CHANNEL_VIEW))
async def channel_card(
    callback: CallbackQuery, callback_data: ChannelCB, bot: Bot, db: Database
) -> None:
    channel = await _channel_or_alert(callback, db, callback_data.id)
    if channel is None:
        return
    await callback.answer()
    await _show(callback, bot, await _card_text(bot, channel), channel_card_keyboard(channel))


# ── Qo'shish va almashtirish ────────────────────────────────────────────


@router.callback_query(ChannelCB.filter(F.action == CHANNEL_ADD))
async def channel_add_start(
    callback: CallbackQuery, bot: Bot, db: Database, state: FSMContext
) -> None:
    if len(await channel_service.list_channels(db)) >= MAX_CHANNELS:
        await callback.answer(
            f"Eng ko‘pi bilan {MAX_CHANNELS} ta kanal qo‘shish mumkin.", show_alert=True
        )
        return
    await state.clear()
    await state.set_state(ChannelStates.add)
    await callback.answer()
    await bot.send_message(
        callback.from_user.id, await _add_prompt(bot), reply_markup=cancel_menu()
    )


@router.callback_query(ChannelCB.filter(F.action == CHANNEL_REPLACE))
async def channel_replace_start(
    callback: CallbackQuery,
    callback_data: ChannelCB,
    bot: Bot,
    db: Database,
    state: FSMContext,
) -> None:
    channel = await _channel_or_alert(callback, db, callback_data.id)
    if channel is None:
        return
    await state.clear()
    await state.set_state(ChannelStates.replace)
    await state.update_data(channel_id=channel.id)
    await callback.answer()
    await bot.send_message(
        callback.from_user.id,
        await _add_prompt(bot, replacing=channel),
        reply_markup=cancel_menu(),
    )


async def _resolve_or_explain(
    message: Message, bot: Bot
) -> tuple[int, str, str | None, str] | None:
    """Yuborilgan kanalni aniqlaydi; bo'lmasa adminga sababini tushuntiradi."""
    reference = _channel_reference(message)
    if reference is None:
        await message.answer(
            "⚠️ Kanal username’ini, havolasini yoki kanaldan uzatilgan postni yuboring."
        )
        return None
    try:
        return await channel_service.resolve_channel(bot, reference)
    except ChannelError as exc:
        await message.answer(
            f"⚠️ {html.quote(str(exc))}\n\n"
            f"Tuzatib, qayta yuboring yoki «❌ Bekor qilish» tugmasini bosing."
        )
        return None


@router.message(ChannelStates.add)
async def channel_add(message: Message, bot: Bot, db: Database, state: FSMContext) -> None:
    resolved = await _resolve_or_explain(message, bot)
    if resolved is None:
        return
    chat_id, title, username, url = resolved

    if len(await channel_service.list_channels(db)) >= MAX_CHANNELS:
        await state.clear()
        await message.answer(
            f"⚠️ Eng ko‘pi bilan {MAX_CHANNELS} ta kanal qo‘shish mumkin.",
            reply_markup=admin_menu(),
        )
        return
    try:
        await channel_service.add_channel(db, chat_id, title, username, url)
    except ChannelError as exc:
        await message.answer(f"⚠️ {html.quote(str(exc))}\n\nBoshqa kanal yuboring.")
        return

    await state.clear()
    logger.info("Kanal qo'shildi: %s (%s), admin=%s", title, chat_id, message.from_user.id)
    await message.answer(
        f"✅ «<b>{html.quote(title)}</b>» kanali qo‘shildi.\n\n"
        f"Endi foydalanuvchilar botdan foydalanish uchun unga ham obuna bo‘lishi shart.",
        reply_markup=admin_menu(),
    )
    await show_channels(message, bot, db)


@router.message(ChannelStates.replace)
async def channel_replace(message: Message, bot: Bot, db: Database, state: FSMContext) -> None:
    data = await state.get_data()
    channel = await channel_service.get_channel(db, data.get("channel_id", 0))
    if channel is None:
        await state.clear()
        await message.answer(f"⚠️ {_CHANNEL_GONE}", reply_markup=admin_menu())
        return

    resolved = await _resolve_or_explain(message, bot)
    if resolved is None:
        return
    chat_id, title, username, url = resolved
    try:
        await channel_service.update_channel(db, channel.id, chat_id, title, username, url)
    except ChannelError as exc:
        await message.answer(f"⚠️ {html.quote(str(exc))}\n\nBoshqa kanal yuboring.")
        return

    await state.clear()
    logger.info(
        "Kanal almashtirildi: %s -> %s, admin=%s", channel.chat_id, chat_id, message.from_user.id
    )
    await message.answer(
        f"✅ «<b>{html.quote(channel.title)}</b>» o‘rniga «<b>{html.quote(title)}</b>» "
        f"kanali qo‘yildi.",
        reply_markup=admin_menu(),
    )
    await show_channels(message, bot, db)


# ── O'chirish ───────────────────────────────────────────────────────────


@router.callback_query(ChannelCB.filter(F.action == CHANNEL_DELETE))
async def channel_delete_ask(
    callback: CallbackQuery, callback_data: ChannelCB, bot: Bot, db: Database
) -> None:
    channel = await _channel_or_alert(callback, db, callback_data.id)
    if channel is None:
        return
    await callback.answer()
    await _show(
        callback,
        bot,
        f"🗑 <b>Kanalni o‘chirish</b>\n\n"
        f"«<b>{html.quote(channel.title)}</b>» majburiy obuna ro‘yxatidan o‘chirilsinmi?\n\n"
        f"Shundan keyin foydalanuvchilardan bu kanalga obuna talab qilinmaydi.",
        channel_delete_keyboard(channel),
    )


@router.callback_query(ChannelCB.filter(F.action == CHANNEL_DELETE_OK))
async def channel_delete_confirm(
    callback: CallbackQuery, callback_data: ChannelCB, bot: Bot, db: Database
) -> None:
    channel = await _channel_or_alert(callback, db, callback_data.id)
    if channel is None:
        return
    await channel_service.delete_channel(db, channel.id)
    logger.info(
        "Kanal o'chirildi: %s (%s), admin=%s", channel.title, channel.chat_id, callback.from_user.id
    )
    await callback.answer(f"🗑 «{channel.title}» o‘chirildi"[:200])
    text, markup = await _list_view(bot, db)
    await _show(callback, bot, text, markup)
