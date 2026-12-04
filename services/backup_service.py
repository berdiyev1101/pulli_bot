"""Bazani yopiq Telegram kanalda saqlash (Render kabi vaqtinchalik diskli serverlar uchun).

Render'ning bepul tarifida disk vaqtinchalik: server qayta ishga tushganda
``kino_bot.db`` o'chib ketadi. Shuning uchun:

* bot ishlayotganda baza o'zgarsa, har ``interval`` soniyada uning nusxasi
  yopiq kanaldagi BITTA qadalgan (pinned) xabarga yuklanadi — xabar yangisi
  bilan almashtiriladi, kanal to'lib ketmaydi;
* bot to'xtatilayotganda (Render SIGTERM yuboradi) oxirgi nusxa yuklanadi;
* bot ishga tushganda baza yo'q bo'lsa, qadalgan xabardagi nusxa yuklab olinadi.

Kompyuterda BACKUP_CHAT_ID yozilmasa, bu modul umuman ishlamaydi.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import FSInputFile, InputMediaDocument, Message

from database import Database

logger = logging.getLogger(__name__)

BACKUP_PREFIX = "kino_bot_backup"
CAPTION = "💾 Baza zaxirasi (avtomatik). Bu xabarni o‘chirmang va qadashdan olmang!"
# Telegram bot yuklab olishi mumkin bo'lgan eng katta fayl hajmi.
MAX_DOWNLOAD = 20 * 1024 * 1024


def _is_backup(message: Message | None) -> bool:
    return bool(
        message is not None
        and message.document is not None
        and (message.document.file_name or "").startswith(BACKUP_PREFIX)
    )


def _snapshot(source: Path, target: Path) -> None:
    """Ishlab turgan bazadan to'liq va izchil nusxa oladi (SQLite backup API)."""
    src = sqlite3.connect(source)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _check_database(path: Path) -> None:
    """Yuklab olingan fayl haqiqiy va buzilmagan SQLite baza ekanini tekshiradi."""
    conn = sqlite3.connect(path)
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
    finally:
        conn.close()
    if not result or result[0] != "ok" or "movies" not in tables:
        raise ValueError("Zaxira fayli buzilgan yoki kino bazasi emas.")


async def find_backup(bot: Bot, chat_id: int) -> Message | None:
    """Kanalda qadalgan zaxira xabarini qaytaradi (bo'lmasa None)."""
    chat = await bot.get_chat(chat_id)
    pinned = chat.pinned_message
    return pinned if _is_backup(pinned) else None


async def restore(bot: Bot, chat_id: int, db_path: Path) -> bool:
    """Baza yo'q bo'lsa, uni kanaldagi zaxiradan tiklaydi.

    Mavjud baza hech qachon ustidan yozilmaydi. Tiklangan bo'lsa True qaytaradi.
    """
    if db_path.exists():
        return False

    message = await find_backup(bot, chat_id)
    if message is None:
        logger.warning("Kanalda baza zaxirasi topilmadi — bot bo'sh baza bilan boshlaydi.")
        return False

    document = message.document
    if document.file_size and document.file_size > MAX_DOWNLOAD:
        raise RuntimeError("Zaxira fayli 20 MB dan katta — Telegram uni yuklab bermaydi.")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    temp = db_path.with_name(db_path.name + ".download")
    await bot.download(document.file_id, destination=temp)
    try:
        _check_database(temp)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    temp.replace(db_path)
    logger.warning("Baza Telegram zaxirasidan tiklandi (%s).", document.file_name)
    return True


class TelegramBackup:
    """Baza o'zgarganda uning nusxasini kanalga yuklab boradi."""

    def __init__(self, bot: Bot, db: Database, chat_id: int, interval: float = 60) -> None:
        self.bot = bot
        self.db = db
        self.chat_id = chat_id
        self.interval = interval
        self._message_id: int | None = None
        self._saved_changes: int | None = None
        self.last_file_name: str | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Kanalda allaqachon qadalgan zaxira bo'lsa, keyingi nusxalar shu xabarga yoziladi."""
        message = await find_backup(self.bot, self.chat_id)
        if message is not None:
            self._message_id = message.message_id
        # Tiklangan baza zaxiradagi bilan bir xil — darhol qayta yuklash shart emas.
        self._saved_changes = self.db.changes if message is not None else None

    async def backup(self, force: bool = False) -> bool:
        """Baza o'zgargan bo'lsa (yoki force), nusxani kanalga yuklaydi."""
        async with self._lock:
            changes = self.db.changes
            if not force and changes == self._saved_changes:
                return False

            with tempfile.TemporaryDirectory() as tmp:
                stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S")
                file_name = f"{BACKUP_PREFIX}_{stamp}.db"
                target = Path(tmp) / file_name
                await asyncio.to_thread(_snapshot, self.db.path, target)
                await self._upload(target, file_name)

            self._saved_changes = changes
            self.last_file_name = file_name
            logger.info("Baza zaxirasi kanalga yuklandi: %s", file_name)
            return True

    async def _upload(self, path: Path, file_name: str) -> None:
        file = FSInputFile(path, filename=file_name)
        if self._message_id is not None:
            try:
                await self.bot.edit_message_media(
                    media=InputMediaDocument(media=file, caption=CAPTION),
                    chat_id=self.chat_id,
                    message_id=self._message_id,
                )
                return
            except TelegramAPIError as exc:
                # Xabar o'chirilgan bo'lishi mumkin — yangisini yuborib qadaymiz.
                logger.warning("Zaxira xabarini yangilab bo'lmadi (%s), yangisi yuboriladi.", exc)

        message = await self.bot.send_document(
            self.chat_id, file, caption=CAPTION, disable_notification=True
        )
        await self.bot.pin_chat_message(
            self.chat_id, message.message_id, disable_notification=True
        )
        self._message_id = message.message_id

    async def run(self) -> None:
        """Fon vazifasi: har ``interval`` soniyada o'zgarishlarni yuklaydi."""
        while True:
            await asyncio.sleep(self.interval)
            try:
                await self.backup()
            except Exception:
                logger.exception("Baza zaxirasini yuklab bo'lmadi, keyinroq qayta uriniladi.")
