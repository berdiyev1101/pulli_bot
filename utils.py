"""Kichik umumiy yordamchi funksiyalar."""

from __future__ import annotations

from datetime import datetime, timedelta

# Baza vaqtni UTC da saqlaydi. O'zbekiston vaqti: UTC+5 (yozgi vaqtga o'tish yo'q).
_TASHKENT_OFFSET = timedelta(hours=5)


def format_datetime(utc_text: str | None) -> str:
    """Bazadagi "2026-11-29 12:50:27" (UTC) -> "29.11.2026 17:50" (Toshkent vaqti)."""
    if not utc_text:
        return "—"
    try:
        moment = datetime.strptime(utc_text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return utc_text
    return (moment + _TASHKENT_OFFSET).strftime("%d.%m.%Y %H:%M")
