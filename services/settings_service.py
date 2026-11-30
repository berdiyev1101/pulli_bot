"""Bot sozlamalari (kalit -> qiymat): karta raqami, karta egasi va boshqalar."""

from __future__ import annotations

import re
from dataclasses import dataclass

from database import Database

KEY_CARD_NUMBER = "card_number"
KEY_CARD_HOLDER = "card_holder"

CARD_DIGITS = 16
HOLDER_MAX = 60


@dataclass(frozen=True, slots=True)
class Card:
    number: str  # faqat raqamlar, bo'sh joysiz
    holder: str

    @property
    def formatted(self) -> str:
        """"8600123456789012" -> "8600 1234 5678 9012"."""
        return " ".join(self.number[i : i + 4] for i in range(0, len(self.number), 4))


def parse_card_number(text: str) -> str | None:
    """Karta raqamini tozalaydi (bo'sh joy va chiziqchalar olib tashlanadi).

    16 ta raqamdan iborat bo'lmasa None qaytaradi.
    """
    digits = re.sub(r"[\s-]", "", text.strip())
    return digits if re.fullmatch(rf"\d{{{CARD_DIGITS}}}", digits) else None


def clean_holder(text: str) -> str | None:
    """Karta egasi ismini bir qatorga keltiradi. Juda qisqa yoki uzun bo'lsa None."""
    holder = " ".join(text.split())
    return holder if 3 <= len(holder) <= HOLDER_MAX else None


async def get_setting(db: Database, key: str, default: str | None = None) -> str | None:
    return await db.fetchval("SELECT value FROM settings WHERE key = ?", (key,), default)


async def set_setting(db: Database, key: str, value: str) -> None:
    await db.execute(
        """
        INSERT INTO settings (key, value) VALUES (?, ?)
        ON CONFLICT (key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


async def get_card(db: Database) -> Card | None:
    """To'lov kartasi. Hali kiritilmagan bo'lsa None."""
    number = await get_setting(db, KEY_CARD_NUMBER)
    holder = await get_setting(db, KEY_CARD_HOLDER)
    if not number or not holder:
        return None
    return Card(number=number, holder=holder)


async def set_card(db: Database, number: str, holder: str) -> None:
    await set_setting(db, KEY_CARD_NUMBER, number)
    await set_setting(db, KEY_CARD_HOLDER, holder)
