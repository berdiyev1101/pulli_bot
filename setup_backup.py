"""Render uchun bir martalik sozlash: baza zaxirasi saqlanadigan kanalni ulash.

Qadamlar:
    1. Telegramda yangi YOPIQ (private) kanal yarating, masalan "Kino bot zaxira".
    2. Botni shu kanalga ADMIN qilib qo'shing ("Xabar joylash", "Tahrirlash",
       "Qadash" ruxsatlari yoqilgan bo'lsin).
    3. Bot boshqa joyda ishlamayotgan paytda ishga tushiring:
           python setup_backup.py
       (kanal ID raqami ma'lum bo'lsa: python setup_backup.py -1001234567890)

Skript kanal ID raqamini topadi, kompyuterdagi bazani kanalga yuklaydi,
zaxiradan tiklash ishlashini tekshiradi va Render'ga yoziladigan
BACKUP_CHAT_ID qiymatini chiqarib beradi.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

from aiogram import Bot
from aiogram.enums import ChatMemberStatus, ChatType

from config import config
from database import Database
from services import backup_service

WAIT_SECONDS = 120


async def find_channel(bot: Bot) -> int | None:
    """Bot yaqinda admin qilingan kanalni topadi.

    offset berilmaydi — navbatdagi foydalanuvchi xabarlari o'chib ketmaydi.
    """
    print(f"Bot admin qilingan kanal qidirilmoqda ({WAIT_SECONDS} soniyagacha)...")
    for _ in range(WAIT_SECONDS // 10):
        updates = await bot.get_updates(timeout=10, allowed_updates=["my_chat_member"])
        for update in reversed(updates):
            member = update.my_chat_member
            if (
                member is not None
                and member.chat.type == ChatType.CHANNEL
                and member.new_chat_member.status == ChatMemberStatus.ADMINISTRATOR
            ):
                print(f"Topildi: «{member.chat.title}»")
                return member.chat.id
    return None


async def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if not config.db_path.exists():
        print(f"[XATO] Baza topilmadi: {config.db_path}")
        return 1

    bot = Bot(config.bot_token)
    try:
        if len(sys.argv) > 1:
            chat_id = int(sys.argv[1])
        else:
            await bot.delete_webhook()
            chat_id = await find_channel(bot)
            if chat_id is None:
                print(
                    "[XATO] Kanal topilmadi. Botni kanalga admin qilib qo'shing va "
                    "skriptni qayta ishga tushiring (yoki kanal ID raqamini yozing)."
                )
                return 1

        me = await bot.get_me()
        member = await bot.get_chat_member(chat_id, me.id)
        if member.status != ChatMemberStatus.ADMINISTRATOR:
            print("[XATO] Bot bu kanalda admin emas.")
            return 1

        db = Database(config.db_path)
        await db.connect()
        try:
            backup = backup_service.TelegramBackup(bot, db, chat_id)
            await backup.start()
            await backup.backup(force=True)
            await asyncio.sleep(1.5)
            # Ikkinchi marta: xabar yangisi bilan almashtirilishini tekshiramiz.
            await backup.backup(force=True)
            expected = backup.last_file_name
        finally:
            await db.close()

        pinned = await backup_service.find_backup(bot, chat_id)
        if pinned is None or pinned.document.file_name != expected:
            print("[XATO] Qadalgan xabar eng oxirgi zaxirani ko'rsatmayapti.")
            return 1

        with tempfile.TemporaryDirectory() as tmp:
            restored = Path(tmp) / "kino_bot.db"
            if not await backup_service.restore(bot, chat_id, restored):
                print("[XATO] Zaxiradan tiklab bo'lmadi.")
                return 1

        print("[OK] Baza kanalga yuklandi va undan tiklash tekshirildi.")
        print()
        print("Render'dagi Environment bo'limiga yozing:")
        print(f"    BACKUP_CHAT_ID = {chat_id}")
        return 0
    finally:
        await bot.session.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
