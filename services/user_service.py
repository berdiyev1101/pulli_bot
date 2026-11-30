"""Foydalanuvchilar bilan ishlash."""

from __future__ import annotations

from dataclasses import dataclass

from database import Database


@dataclass(frozen=True, slots=True)
class UserInfo:
    id: int
    username: str | None
    full_name: str


async def upsert_user(
    db: Database, user_id: int, username: str | None, full_name: str
) -> None:
    """Foydalanuvchini bazaga qo'shadi yoki ma'lumotlarini yangilaydi."""
    await db.execute(
        """
        INSERT INTO users (id, username, full_name)
        VALUES (?, ?, ?)
        ON CONFLICT (id) DO UPDATE SET
            username     = excluded.username,
            full_name    = excluded.full_name,
            last_seen_at = CURRENT_TIMESTAMP
        """,
        (user_id, username, full_name),
    )


async def get_user(db: Database, user_id: int) -> UserInfo | None:
    row = await db.fetchone(
        "SELECT id, username, full_name FROM users WHERE id = ?", (user_id,)
    )
    if row is None:
        return None
    return UserInfo(id=row["id"], username=row["username"], full_name=row["full_name"])
