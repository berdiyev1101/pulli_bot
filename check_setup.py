"""1-bosqich tekshiruvi: muhit, token, kanallar va admin ID.

Ishga tushirish:
    python check_setup.py

Skript hech narsani o'zgartirmaydi — faqat tekshiradi va natijani chiqaradi.
"""

from __future__ import annotations

import asyncio
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OK = "[OK]   "
BAD = "[XATO] "
WARN = "[!]    "


def _fail(message: str) -> "None":
    print(BAD + message)
    sys.exit(1)


if sys.version_info < (3, 10):
    _fail(f"Python 3.10 yoki undan yuqori kerak. Sizda: {sys.version.split()[0]}")

try:
    import aiogram
    import aiosqlite  # noqa: F401
    from aiogram import Bot
    from aiogram.enums import ChatMemberStatus
    from aiogram.exceptions import (
        TelegramAPIError,
        TelegramConflictError,
        TelegramNetworkError,
        TelegramUnauthorizedError,
    )
    from aiogram.types import User
except ImportError as exc:
    _fail(
        f"Kutubxona o'rnatilmagan: {exc.name}\n"
        "        Buyruq: pip install -r requirements.txt"
    )

try:
    from config import ConfigError, config
except Exception as exc:  # ConfigError ham shu yerga tushadi
    _fail(f"Konfiguratsiya xatosi: {exc}")


async def check_token(bot: Bot) -> User:
    try:
        me = await bot.get_me()
    except TelegramUnauthorizedError:
        _fail("BOT_TOKEN noto'g'ri yoki bekor qilingan. @BotFather'dan yangisini oling.")
    except TelegramNetworkError as exc:
        _fail(f"Telegram serveriga ulanib bo'lmadi (internet/VPN ni tekshiring): {exc}")
    print(f"{OK}Token to'g'ri. Bot: @{me.username} (id={me.id}, nomi: {me.full_name})")
    return me


async def check_channels(bot: Bot, me: User) -> bool:
    if not config.default_channels:
        print(f"{WARN}DEFAULT_CHANNELS bo'sh — majburiy obuna kanali ko'rsatilmagan.")
        return True

    all_ok = True
    for channel in config.default_channels:
        try:
            chat = await bot.get_chat(channel)
        except TelegramAPIError as exc:
            print(f"{BAD}Kanal topilmadi: {channel} ({exc.message})")
            all_ok = False
            continue

        link = f"@{chat.username}" if chat.username else "yopiq kanal"
        print(f"{OK}Kanal topildi: {chat.title} ({link}), id={chat.id}")

        try:
            member = await bot.get_chat_member(chat.id, me.id)
            is_admin = member.status in (
                ChatMemberStatus.ADMINISTRATOR,
                ChatMemberStatus.CREATOR,
            )
        except TelegramAPIError:
            is_admin = False

        if is_admin:
            print(f"{OK}Bot bu kanalda admin — obunani tekshira oladi.")
        else:
            print(
                f"{BAD}Bot {channel} kanalida ADMIN EMAS.\n"
                f"        Kanal -> Boshqarish -> Administratorlar -> Admin qo'shish -> @{me.username}"
            )
            all_ok = False
    return all_ok


async def check_admin(bot: Bot) -> bool:
    if config.admin_ids:
        ids = ", ".join(str(i) for i in sorted(config.admin_ids))
        print(f"{OK}ADMIN_IDS belgilangan: {ids}")
        return True

    print(f"{WARN}ADMIN_IDS bo'sh — admin hali belgilanmagan.")
    try:
        updates = await bot.get_updates(limit=100, timeout=0)
    except TelegramConflictError:
        print("        Bot hozir boshqa joyda ishlab turibdi, ID ni avtomatik aniqlab bo'lmadi.")
        updates = []
    except TelegramAPIError as exc:
        print(f"        ID ni avtomatik aniqlab bo'lmadi: {exc.message}")
        updates = []

    senders: dict[int, str] = {}
    for update in updates:
        message = update.message
        if message and message.from_user and not message.from_user.is_bot:
            user = message.from_user
            username = f"@{user.username}" if user.username else "username yo'q"
            senders[user.id] = f"{user.full_name} ({username})"

    if senders:
        print("        Botga yozgan foydalanuvchilar:")
        for user_id, label in senders.items():
            print(f"          ID: {user_id}  —  {label}")
        print("        O'zingizning ID raqamingizni .env faylidagi ADMIN_IDS ga yozing.")
    else:
        print(
            "        Telegram'da botga /start yuboring va bu skriptni qayta ishga tushiring —\n"
            "        ID raqamingiz shu yerda chiqadi."
        )
    return False


async def main() -> int:
    print(f"{OK}Python {sys.version.split()[0]}, aiogram {aiogram.__version__}")
    print(f"{OK}.env o'qildi. Baza fayli: {config.db_path}")

    bot = Bot(token=config.bot_token)
    try:
        me = await check_token(bot)
        channels_ok = await check_channels(bot, me)
        admin_ok = await check_admin(bot)
    finally:
        await bot.session.close()

    print("-" * 60)
    if channels_ok and admin_ok:
        print("1-bosqich to'liq tayyor. Keyingi bosqichga o'tish mumkin.")
        return 0
    print("Yuqoridagi [XATO] va [!] bandlarini to'g'rilab, skriptni qayta ishga tushiring.")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
