"""Statistika: foydalanuvchilar, kinolar, to'lovlar va tushum.

Baza vaqtni UTC da saqlaydi; "bugun" Toshkent vaqti (UTC+5) bo'yicha hisoblanadi.
"""

from __future__ import annotations

from dataclasses import dataclass

from database import Database
from services import movie_service
from services.payment_service import STATUS_APPROVED, STATUS_PENDING, STATUS_REJECTED

_LOCAL = "'+5 hours'"
_TODAY = f"date('now', {_LOCAL})"


@dataclass(frozen=True, slots=True)
class GeneralStats:
    users: int
    movies_total: int
    movies_free: int
    movies_paid: int
    payments_pending: int
    payments_approved: int
    payments_rejected: int
    revenue_today: int
    revenue_month: int
    revenue_total: int


@dataclass(frozen=True, slots=True)
class RecentUser:
    id: int
    username: str | None
    full_name: str
    joined_at: str


@dataclass(frozen=True, slots=True)
class UserStats:
    total: int
    new_today: int
    new_week: int
    new_month: int
    active_day: int
    active_week: int
    buyers: int
    recent: list[RecentUser]


async def get_general_stats(db: Database) -> GeneralStats:
    movies = await movie_service.count_movies(db)

    by_status = {
        row["status"]: row["total"]
        for row in await db.fetchall(
            "SELECT status, COUNT(*) AS total FROM payments GROUP BY status"
        )
    }
    revenue = await db.fetchone(
        f"""
        SELECT
            COALESCE(SUM(amount), 0) AS total,
            COALESCE(SUM(CASE WHEN date(reviewed_at, {_LOCAL}) = {_TODAY}
                              THEN amount END), 0) AS today,
            COALESCE(SUM(CASE WHEN reviewed_at >= datetime('now', '-30 days')
                              THEN amount END), 0) AS month
        FROM payments
        WHERE status = ?
        """,
        (STATUS_APPROVED,),
    )

    return GeneralStats(
        users=await db.fetchval("SELECT COUNT(*) FROM users", default=0),
        movies_total=movies.total,
        movies_free=movies.free,
        movies_paid=movies.paid,
        payments_pending=by_status.get(STATUS_PENDING, 0),
        payments_approved=by_status.get(STATUS_APPROVED, 0),
        payments_rejected=by_status.get(STATUS_REJECTED, 0),
        revenue_today=revenue["today"],
        revenue_month=revenue["month"],
        revenue_total=revenue["total"],
    )


async def get_user_stats(db: Database, *, recent_limit: int = 5) -> UserStats:
    counts = await db.fetchone(
        f"""
        SELECT
            COUNT(*) AS total,
            COALESCE(SUM(date(joined_at, {_LOCAL}) = {_TODAY}), 0) AS new_today,
            COALESCE(SUM(joined_at >= datetime('now', '-7 days')), 0) AS new_week,
            COALESCE(SUM(joined_at >= datetime('now', '-30 days')), 0) AS new_month,
            COALESCE(SUM(last_seen_at >= datetime('now', '-1 day')), 0) AS active_day,
            COALESCE(SUM(last_seen_at >= datetime('now', '-7 days')), 0) AS active_week
        FROM users
        """
    )
    buyers = await db.fetchval(
        "SELECT COUNT(DISTINCT user_id) FROM payments WHERE status = ?",
        (STATUS_APPROVED,),
        0,
    )
    recent = await db.fetchall(
        "SELECT id, username, full_name, joined_at FROM users "
        "ORDER BY joined_at DESC, id DESC LIMIT ?",
        (recent_limit,),
    )

    return UserStats(
        total=counts["total"],
        new_today=counts["new_today"],
        new_week=counts["new_week"],
        new_month=counts["new_month"],
        active_day=counts["active_day"],
        active_week=counts["active_week"],
        buyers=buyers,
        recent=[
            RecentUser(
                id=row["id"],
                username=row["username"],
                full_name=row["full_name"],
                joined_at=row["joined_at"],
            )
            for row in recent
        ],
    )
