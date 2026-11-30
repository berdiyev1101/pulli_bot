"""7-bosqich testlari: serverda (.env faylisiz) ishlash va eski bazani ko'chirish."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import config as config_module
import main

_TOKEN = "42:TEST-TOKEN-faqat-testlar-uchun-0000000000"


class ConfigWithoutEnvFileTests(unittest.TestCase):
    def load(self, env: dict[str, str]):
        missing = Path(tempfile.gettempdir()) / "yoq-papka" / ".env"
        with mock.patch.object(config_module, "ENV_FILE", missing), mock.patch.dict(
            os.environ, env, clear=True
        ):
            return config_module.load_config()

    def test_reads_server_variables_without_env_file(self) -> None:
        cfg = self.load(
            {"BOT_TOKEN": _TOKEN, "ADMIN_IDS": "5,6", "DEFAULT_CHANNELS": "https://t.me/kanal1"}
        )
        self.assertEqual(cfg.bot_token, _TOKEN)
        self.assertEqual(cfg.admin_ids, frozenset({5, 6}))
        self.assertEqual(cfg.default_channels, ("@kanal1",))

    # Har ikkala tizimda (Windows va Linux) to'liq hisoblanadigan yo'llar.
    VOLUME = Path(tempfile.gettempdir()) / "data"
    OTHER = Path(tempfile.gettempdir()) / "x" / "baza.db"

    def test_database_goes_to_railway_volume(self) -> None:
        cfg = self.load({"BOT_TOKEN": _TOKEN, "RAILWAY_VOLUME_MOUNT_PATH": str(self.VOLUME)})
        self.assertEqual(cfg.db_path, self.VOLUME / "kino_bot.db")

    def test_explicit_db_path_wins(self) -> None:
        cfg = self.load(
            {
                "BOT_TOKEN": _TOKEN,
                "RAILWAY_VOLUME_MOUNT_PATH": str(self.VOLUME),
                "DB_PATH": str(self.OTHER),
            }
        )
        self.assertEqual(cfg.db_path, self.OTHER)

    def test_missing_token_has_clear_error(self) -> None:
        with self.assertRaises(config_module.ConfigError) as ctx:
            self.load({})
        self.assertIn("Variables", str(ctx.exception))


class SeedDatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self.tmp.name)
        self.seed = root / "kino_bot.seed"
        with sqlite3.connect(self.seed) as conn:
            conn.execute("CREATE TABLE belgi (qiymat TEXT)")
            conn.execute("INSERT INTO belgi VALUES ('eski')")
        conn.close()
        self.cfg = replace(config_module.config, db_path=root / "volume" / "kino_bot.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def restore(self) -> None:
        with mock.patch.object(main, "SEED_DB", self.seed):
            main.restore_seed_database(self.cfg)

    def value(self) -> str:
        conn = sqlite3.connect(self.cfg.db_path)
        try:
            return conn.execute("SELECT qiymat FROM belgi").fetchone()[0]
        finally:
            conn.close()

    def test_seed_is_copied_when_database_is_missing(self) -> None:
        self.restore()
        self.assertEqual(self.value(), "eski")

    def test_existing_database_is_never_overwritten(self) -> None:
        self.restore()
        conn = sqlite3.connect(self.cfg.db_path)
        conn.execute("UPDATE belgi SET qiymat = 'yangi'")
        conn.commit()
        conn.close()

        self.restore()
        self.assertEqual(self.value(), "yangi")

    def test_no_seed_means_nothing_happens(self) -> None:
        self.seed.unlink()
        self.restore()
        self.assertFalse(self.cfg.db_path.exists())
