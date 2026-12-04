"""Render uchun: bazani Telegram kanalga zaxiralash/tiklash va tekshiruv sahifasi."""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import aiohttp
from aiogram.exceptions import TelegramBadRequest

import config as config_module
import main
from database import Database
from services import backup_service

CHAT_ID = -1009999999999
_TOKEN = "42:TEST-TOKEN-faqat-testlar-uchun-0000000000"


def _message(message_id: int, file_name: str | None, file_id: str = "file-1"):
    document = (
        None
        if file_name is None
        else SimpleNamespace(file_name=file_name, file_id=file_id, file_size=1000)
    )
    return SimpleNamespace(message_id=message_id, document=document)


def _fake_bot(pinned=None) -> mock.AsyncMock:
    bot = mock.AsyncMock()
    bot.get_chat.return_value = SimpleNamespace(pinned_message=pinned)
    bot.send_document.return_value = SimpleNamespace(message_id=77)
    return bot


class DatabaseTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name)
        self.db = Database(self.root / "kino_bot.db")
        await self.db.connect()

    async def asyncTearDown(self) -> None:
        await self.db.close()
        self.tmp.cleanup()

    async def add_setting(self, value: str) -> None:
        await self.db.execute(
            "INSERT INTO settings (key, value) VALUES ('k', ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (value,),
        )


class ChangeCounterTests(DatabaseTestCase):
    async def test_writes_are_counted(self) -> None:
        self.assertEqual(self.db.changes, 0)
        await self.add_setting("1")
        await self.db.insert(
            "INSERT INTO users (id, full_name) VALUES (?, ?)", (5, "Ali")
        )
        self.assertEqual(self.db.changes, 2)

    async def test_update_without_effect_is_not_counted(self) -> None:
        await self.db.execute("UPDATE settings SET value = 'x' WHERE key = 'yoq'")
        self.assertEqual(self.db.changes, 0)

    async def test_reads_are_not_counted(self) -> None:
        await self.db.fetchall("SELECT * FROM movies")
        self.assertEqual(self.db.changes, 0)


class TelegramBackupTests(DatabaseTestCase):
    async def make_backup(self, pinned=None) -> backup_service.TelegramBackup:
        self.bot = _fake_bot(pinned)
        backup = backup_service.TelegramBackup(self.bot, self.db, CHAT_ID)
        await backup.start()
        return backup

    async def test_first_backup_is_sent_and_pinned(self) -> None:
        backup = await self.make_backup()
        self.assertTrue(await backup.backup())

        self.bot.send_document.assert_awaited_once()
        args, kwargs = self.bot.send_document.call_args
        self.assertEqual(args[0], CHAT_ID)
        self.assertTrue(args[1].filename.startswith(backup_service.BACKUP_PREFIX))
        self.assertTrue(kwargs["disable_notification"])
        self.bot.pin_chat_message.assert_awaited_once_with(
            CHAT_ID, 77, disable_notification=True
        )

    async def test_nothing_is_uploaded_without_changes(self) -> None:
        backup = await self.make_backup()
        await backup.backup()
        self.assertFalse(await backup.backup())
        self.assertEqual(self.bot.send_document.await_count, 1)
        self.bot.edit_message_media.assert_not_awaited()

    async def test_next_backups_replace_the_same_message(self) -> None:
        backup = await self.make_backup()
        await backup.backup()
        await self.add_setting("yangi")
        self.assertTrue(await backup.backup())

        self.assertEqual(self.bot.send_document.await_count, 1)
        self.bot.edit_message_media.assert_awaited_once()
        kwargs = self.bot.edit_message_media.call_args.kwargs
        self.assertEqual((kwargs["chat_id"], kwargs["message_id"]), (CHAT_ID, 77))

    async def test_existing_pinned_backup_is_reused(self) -> None:
        pinned = _message(55, f"{backup_service.BACKUP_PREFIX}_eski.db")
        backup = await self.make_backup(pinned)

        # Tiklangandan keyin o'zgarish bo'lmasa, qayta yuklanmaydi.
        self.assertFalse(await backup.backup())
        await self.add_setting("1")
        await backup.backup()
        self.assertEqual(self.bot.edit_message_media.call_args.kwargs["message_id"], 55)
        self.bot.send_document.assert_not_awaited()

    async def test_foreign_pinned_message_is_ignored(self) -> None:
        backup = await self.make_backup(_message(55, "boshqa_fayl.pdf"))
        await backup.backup()
        self.bot.edit_message_media.assert_not_awaited()
        self.bot.send_document.assert_awaited_once()

    async def test_deleted_message_falls_back_to_new_one(self) -> None:
        backup = await self.make_backup(
            _message(55, f"{backup_service.BACKUP_PREFIX}_eski.db")
        )
        self.bot.edit_message_media.side_effect = TelegramBadRequest(
            method=mock.Mock(), message="message to edit not found"
        )
        await self.add_setting("1")
        self.assertTrue(await backup.backup())
        self.bot.send_document.assert_awaited_once()
        self.bot.pin_chat_message.assert_awaited_once()

    async def test_uploaded_snapshot_contains_the_data(self) -> None:
        await self.add_setting("saqlanadi")
        copy = self.root / "yuklangan.db"

        async def capture(_chat_id, file, **_kwargs):
            shutil.copyfile(file.path, copy)
            return SimpleNamespace(message_id=77)

        backup = await self.make_backup()
        self.bot.send_document.side_effect = capture
        await backup.backup()

        conn = sqlite3.connect(copy)
        try:
            value = conn.execute("SELECT value FROM settings WHERE key='k'").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(value, "saqlanadi")


class RestoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name)
        self.target = self.root / "server" / "kino_bot.db"

        # Haqiqiy baza ko'rinishidagi zaxira fayli.
        self.source = self.root / "zaxira.db"
        db = Database(self.source)
        await db.connect()
        await db.insert(
            "INSERT INTO movies (code, title, file_id) VALUES ('7', 'Kino', 'f')"
        )
        await db.close()

    async def asyncTearDown(self) -> None:
        self.tmp.cleanup()

    def bot_with(self, source: Path, pinned_name: str | None = None) -> mock.AsyncMock:
        name = pinned_name or f"{backup_service.BACKUP_PREFIX}_1.db"
        bot = _fake_bot(_message(55, name))

        async def download(_file_id, destination):
            shutil.copyfile(source, destination)

        bot.download.side_effect = download
        return bot

    async def test_database_is_restored_from_pinned_backup(self) -> None:
        self.assertTrue(
            await backup_service.restore(self.bot_with(self.source), CHAT_ID, self.target)
        )
        conn = sqlite3.connect(self.target)
        try:
            title = conn.execute("SELECT title FROM movies").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(title, "Kino")

    async def test_existing_database_is_never_overwritten(self) -> None:
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(b"mavjud")
        bot = self.bot_with(self.source)
        self.assertFalse(await backup_service.restore(bot, CHAT_ID, self.target))
        self.assertEqual(self.target.read_bytes(), b"mavjud")
        bot.get_chat.assert_not_awaited()

    async def test_no_backup_means_fresh_start(self) -> None:
        bot = _fake_bot(pinned=None)
        self.assertFalse(await backup_service.restore(bot, CHAT_ID, self.target))
        self.assertFalse(self.target.exists())

    async def test_corrupted_backup_is_rejected(self) -> None:
        broken = self.root / "buzuq.db"
        broken.write_bytes(b"bu baza emas" * 100)
        with self.assertRaises(Exception):
            await backup_service.restore(self.bot_with(broken), CHAT_ID, self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse(any(self.target.parent.glob("*.download")))


class HealthServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_page_answers_ok(self) -> None:
        with socket_port() as port:
            runner = await main.start_web_server(port)
        try:
            async with aiohttp.ClientSession() as session:
                for path in ("/", "/health"):
                    async with session.get(f"http://127.0.0.1:{port}{path}") as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertEqual(await resp.text(), "OK")
                async with session.head(f"http://127.0.0.1:{port}/") as resp:
                    self.assertEqual(resp.status, 200)
        finally:
            await runner.cleanup()


class socket_port:
    """Bo'sh port topadi."""

    def __enter__(self) -> int:
        import socket

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    def __exit__(self, *_exc) -> None:
        return None


class RenderConfigTests(unittest.TestCase):
    def load(self, env: dict[str, str]):
        missing = Path(tempfile.gettempdir()) / "yoq-papka" / ".env"
        with mock.patch.object(config_module, "ENV_FILE", missing), mock.patch.dict(
            os.environ, {"BOT_TOKEN": _TOKEN, **env}, clear=True
        ):
            return config_module.load_config()

    def test_render_values_are_read(self) -> None:
        cfg = self.load({"BACKUP_CHAT_ID": str(CHAT_ID), "PORT": "10000"})
        self.assertEqual(cfg.backup_chat_id, CHAT_ID)
        self.assertEqual(cfg.web_port, 10000)

    def test_values_are_optional(self) -> None:
        cfg = self.load({})
        self.assertIsNone(cfg.backup_chat_id)
        self.assertIsNone(cfg.web_port)

    def test_backup_chat_must_be_a_channel_id(self) -> None:
        for bad in ("abc", "12345"):
            with self.subTest(bad=bad), self.assertRaises(config_module.ConfigError):
                self.load({"BACKUP_CHAT_ID": bad})

    def test_bad_port_is_rejected(self) -> None:
        with self.assertRaises(config_module.ConfigError):
            self.load({"PORT": "99999"})


if __name__ == "__main__":
    unittest.main()
