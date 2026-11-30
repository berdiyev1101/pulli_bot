"""Ma'lumotlar bazasining zaxira nusxasini oladi.

Ishga tushirish:
    python backup_db.py

Natija: backups/kino_bot_YYYY-MM-DD_HH-MM.db
Bot ishlab turgan paytda ham xavfsiz (SQLite'ning o'z backup mexanizmi ishlatiladi).
Eng oxirgi KEEP ta nusxa saqlanadi, eskilari o'chiriladi.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime

from config import BASE_DIR, config

KEEP = 14


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if not config.db_path.exists():
        print(f"[XATO] Baza topilmadi: {config.db_path}")
        return 1

    backup_dir = BASE_DIR / "backups"
    backup_dir.mkdir(exist_ok=True)
    target = backup_dir / f"kino_bot_{datetime.now():%Y-%m-%d_%H-%M}.db"

    source = sqlite3.connect(config.db_path)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    print(f"[OK] Zaxira nusxa olindi: {target}")

    old_copies = sorted(backup_dir.glob("kino_bot_*.db"))[:-KEEP]
    for old in old_copies:
        old.unlink()
    if old_copies:
        print(f"[OK] Eski nusxalar o'chirildi: {len(old_copies)} ta")
    return 0


if __name__ == "__main__":
    sys.exit(main())
