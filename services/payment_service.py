"""To'lovlar (buyurtmalar) bilan ishlash.

Har bir chek alohida buyurtma ID oladi. Holat faqat bir yo'nalishda o'zgaradi:
    pending -> approved   yoki   pending -> rejected
Bu bitta atomar UPDATE bilan bajariladi, shuning uchun bitta to'lovni ikki
marta tasdiqlab (yoki tasdiqlangandan keyin rad etib) bo'lmaydi.
"""

from __future__ import annotations

from dataclasses import dataclass

import aiosqlite

from database import Database

STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class Payment:
    id: int
    user_id: int
    movie_id: int | None  # kino o'chirilgan bo'lsa None
    movie_code: str
    movie_title: str
    amount: int
    receipt_file_id: str
    status: str
    created_at: str
    reviewed_at: str | None
    reviewed_by: int | None


def _from_row(row: aiosqlite.Row) -> Payment:
    return Payment(
        id=row["id"],
        user_id=row["user_id"],
        movie_id=row["movie_id"],
        movie_code=row["movie_code"],
        movie_title=row["movie_title"],
        amount=row["amount"],
        receipt_file_id=row["receipt_file_id"],
        status=row["status"],
        created_at=row["created_at"],
        reviewed_at=row["reviewed_at"],
        reviewed_by=row["reviewed_by"],
    )


async def get_payment(db: Database, payment_id: int) -> Payment | None:
    row = await db.fetchone("SELECT * FROM payments WHERE id = ?", (payment_id,))
    return _from_row(row) if row else None


async def get_pending_for(db: Database, user_id: int, movie_id: int) -> Payment | None:
    """Foydalanuvchining shu kino uchun tekshirilayotgan to'lovi (bo'lsa)."""
    row = await db.fetchone(
        "SELECT * FROM payments WHERE user_id = ? AND movie_id = ? AND status = ?",
        (user_id, movie_id, STATUS_PENDING),
    )
    return _from_row(row) if row else None


async def has_access(db: Database, user_id: int, movie_id: int) -> bool:
    """Foydalanuvchi shu kinoni sotib olganmi (tasdiqlangan to'lovi bormi)."""
    found = await db.fetchval(
        "SELECT 1 FROM payments WHERE user_id = ? AND movie_id = ? AND status = ? LIMIT 1",
        (user_id, movie_id, STATUS_APPROVED),
    )
    return found is not None


async def create_payment(
    db: Database,
    *,
    user_id: int,
    movie_id: int | None,
    movie_code: str,
    movie_title: str,
    amount: int,
    receipt_file_id: str,
) -> tuple[Payment, bool]:
    """Yangi buyurtma yaratadi.

    Qaytaradi: (to'lov, yangi yaratildimi). Agar shu kino uchun tekshirilayotgan
    to'lov allaqachon bo'lsa, o'shani qaytaradi va ikkinchisini yaratmaydi.
    """
    try:
        payment_id = await db.insert(
            "INSERT INTO payments "
            "(user_id, movie_id, movie_code, movie_title, amount, receipt_file_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, movie_id, movie_code, movie_title, amount, receipt_file_id),
        )
    except aiosqlite.IntegrityError:
        existing = (
            await get_pending_for(db, user_id, movie_id) if movie_id is not None else None
        )
        if existing is None:
            raise
        return existing, False

    payment = await get_payment(db, payment_id)
    if payment is None:
        raise RuntimeError("To'lov saqlandi, lekin qayta o'qib bo'lmadi.")
    return payment, True


async def _review(db: Database, payment_id: int, admin_id: int, status: str) -> bool:
    changed = await db.execute(
        "UPDATE payments SET status = ?, reviewed_at = CURRENT_TIMESTAMP, reviewed_by = ? "
        "WHERE id = ? AND status = ?",
        (status, admin_id, payment_id, STATUS_PENDING),
    )
    return changed == 1


async def approve(db: Database, payment_id: int, admin_id: int) -> bool:
    """To'lovni tasdiqlaydi. Faqat kutilayotgan to'lov uchun True qaytaradi."""
    return await _review(db, payment_id, admin_id, STATUS_APPROVED)


async def reject(db: Database, payment_id: int, admin_id: int) -> bool:
    """To'lovni rad etadi. Faqat kutilayotgan to'lov uchun True qaytaradi."""
    return await _review(db, payment_id, admin_id, STATUS_REJECTED)


async def list_pending(db: Database, *, limit: int) -> list[Payment]:
    """Kutilayotgan to'lovlar, eng eskisi birinchi."""
    rows = await db.fetchall(
        "SELECT * FROM payments WHERE status = ? ORDER BY id LIMIT ?",
        (STATUS_PENDING, limit),
    )
    return [_from_row(row) for row in rows]


async def count_pending(db: Database) -> int:
    return await db.fetchval(
        "SELECT COUNT(*) FROM payments WHERE status = ?", (STATUS_PENDING,), 0
    )


async def count_pending_for_movie(db: Database, movie_id: int) -> int:
    return await db.fetchval(
        "SELECT COUNT(*) FROM payments WHERE movie_id = ? AND status = ?",
        (movie_id, STATUS_PENDING),
        0,
    )
