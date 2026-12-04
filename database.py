"""SQLite ma'lumotlar bazasi: ulanish, jadvallar va umumiy so'rov yordamchilari.

Bu modul faqat past darajadagi ishni bajaradi. Kino, to'lov, kanal kabi
aniq so'rovlar ``services/`` papkasidagi modullarda yoziladi.

Ulanish autocommit rejimida ishlaydi: har bir so'rov o'zi darhol saqlanadi,
shuning uchun bitta UPDATE/INSERT har doim atomar bo'ladi.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Sequence

import aiosqlite

logger = logging.getLogger(__name__)

Params = Sequence[Any]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT,
    full_name     TEXT    NOT NULL DEFAULT '',
    joined_at     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen_at  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS movies (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    title        TEXT    NOT NULL,
    description  TEXT    NOT NULL DEFAULT '',
    file_id      TEXT    NOT NULL,
    file_type    TEXT    NOT NULL DEFAULT 'video'
                 CHECK (file_type IN ('video', 'document')),
    is_paid      INTEGER NOT NULL DEFAULT 0 CHECK (is_paid IN (0, 1)),
    price        INTEGER NOT NULL DEFAULT 0 CHECK (price >= 0),
    views        INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS payments (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          INTEGER NOT NULL REFERENCES users (id),
    movie_id         INTEGER REFERENCES movies (id) ON DELETE SET NULL,
    movie_code       TEXT    NOT NULL,
    movie_title      TEXT    NOT NULL,
    amount           INTEGER NOT NULL CHECK (amount >= 0),
    receipt_file_id  TEXT    NOT NULL,
    status           TEXT    NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at      TEXT,
    reviewed_by      INTEGER
);

CREATE INDEX IF NOT EXISTS idx_payments_status ON payments (status);
CREATE INDEX IF NOT EXISTS idx_payments_user_movie ON payments (user_id, movie_id);
-- Bitta foydalanuvchi bitta kino uchun bir vaqtda faqat bitta kutilayotgan to'lovga ega bo'ladi.
CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_one_pending
    ON payments (user_id, movie_id) WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS channels (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id     INTEGER NOT NULL UNIQUE,
    title       TEXT    NOT NULL,
    username    TEXT,
    url         TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""


class Database:
    """Bitta umumiy SQLite ulanishi ustidagi yupqa qobiq."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._conn: aiosqlite.Connection | None = None
        # Bazaga yozilgan o'zgarishlar hisoblagichi (zaxira nusxa olish uchun).
        self.changes = 0

    @property
    def path(self) -> Path:
        return self._path

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Ma'lumotlar bazasi ulanmagan. Avval connect() chaqiring.")
        return self._conn

    async def connect(self) -> None:
        """Bazaga ulanadi va jadvallar yo'q bo'lsa yaratadi."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._path, isolation_level=None)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON")
        await self._conn.execute("PRAGMA journal_mode = WAL")
        await self._conn.execute("PRAGMA busy_timeout = 5000")
        await self._conn.executescript(SCHEMA)
        logger.info("Ma'lumotlar bazasi tayyor: %s", self._path)

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
            logger.info("Ma'lumotlar bazasi yopildi.")

    async def execute(self, sql: str, params: Params = ()) -> int:
        """INSERT/UPDATE/DELETE bajaradi. O'zgargan qatorlar sonini qaytaradi."""
        cursor = await self.conn.execute(sql, params)
        try:
            if cursor.rowcount > 0:
                self.changes += 1
            return cursor.rowcount
        finally:
            await cursor.close()

    async def insert(self, sql: str, params: Params = ()) -> int:
        """INSERT bajaradi. Yangi qatorning ID raqamini qaytaradi."""
        cursor = await self.conn.execute(sql, params)
        try:
            self.changes += 1
            return cursor.lastrowid or 0
        finally:
            await cursor.close()

    async def fetchone(self, sql: str, params: Params = ()) -> aiosqlite.Row | None:
        cursor = await self.conn.execute(sql, params)
        try:
            return await cursor.fetchone()
        finally:
            await cursor.close()

    async def fetchall(self, sql: str, params: Params = ()) -> list[aiosqlite.Row]:
        cursor = await self.conn.execute(sql, params)
        try:
            return list(await cursor.fetchall())
        finally:
            await cursor.close()

    async def fetchval(self, sql: str, params: Params = (), default: Any = None) -> Any:
        """Natijaning birinchi qatoridagi birinchi ustunni qaytaradi."""
        row = await self.fetchone(sql, params)
        if row is None or row[0] is None:
            return default
        return row[0]
