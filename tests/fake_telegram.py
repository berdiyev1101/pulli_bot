"""Testlar uchun soxta Telegram.

Haqiqiy Telegram serveriga hech narsa yuborilmaydi: bot "yuborgan" barcha
so'rovlar ``FakeSession.requests`` ro'yxatida to'planadi va testlar ularni
tekshiradi. Foydalanuvchi xabarlari ``message_update`` / ``callback_update``
orqali yasaladi va dispatcherga beriladi.

Ishga tushirish (loyiha papkasidan):
    python -m unittest discover -s tests -t . -v
"""

from __future__ import annotations

import itertools
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, AsyncGenerator

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import GetMe, TelegramMethod
from aiogram.types import AcceptedGiftTypes, ChatMemberAdministrator, Update

from config import Config
from database import Database
from main import build_dispatcher
from services import channel_service, movie_service, settings_service
from services.movie_service import Movie

ADMIN_ID = 1
USER_ID = 100
OTHER_USER_ID = 200
BOT_ID = 42  # test tokenidagi bot ID

# Telegram javobida majburiy bo'lgan, testlar uchun ahamiyatsiz maydonlar.
_ADMIN_RIGHTS = {
    name: False
    for name, field in ChatMemberAdministrator.model_fields.items()
    if field.is_required() and name not in ("user", "status")
}
_BOT_INFO = {
    **{
        name: False
        for name, field in GetMe.__returning__.model_fields.items()
        if field.is_required()
    },
    "id": BOT_ID,
    "is_bot": True,
    "first_name": "Bot",
    "username": "test_bot",
}
_CHAT_FULL_INFO_EXTRA = {
    "accent_color_id": 0,
    "max_reaction_count": 11,
    "accepted_gift_types": {
        name: False
        for name, field in AcceptedGiftTypes.model_fields.items()
        if field.is_required()
    },
}

_TEST_TOKEN = "42:TEST-TOKEN-faqat-testlar-uchun-0000000000"
# handlers/errors.py foydalanuvchiga ko'rsatadigan matnlar (xabar va tugma ogohlantirishi).
_ERROR_MARKS = ("Kutilmagan xatolik", "Xatolik yuz berdi")
_MESSAGE_METHODS = {
    "SendMessage",
    "SendVideo",
    "SendDocument",
    "SendPhoto",
    "EditMessageText",
    "EditMessageCaption",
    "EditMessageReplyMarkup",
}

_ids = itertools.count(1)
_dispatcher: Dispatcher | None = None


def user_dict(user_id: int, username: str | None = None, name: str = "Test") -> dict[str, Any]:
    data: dict[str, Any] = {"id": user_id, "is_bot": False, "first_name": name}
    if username:
        data["username"] = username
    return data


def message_update(
    user_id: int,
    text: str | None = None,
    *,
    username: str | None = None,
    name: str = "Test",
    **extra: Any,
) -> Update:
    """Foydalanuvchidan kelgan xabar. ``extra`` orqali photo/video qo'shish mumkin."""
    message: dict[str, Any] = {
        "message_id": next(_ids),
        "date": 1_700_000_000,
        "chat": {"id": user_id, "type": "private"},
        "from": user_dict(user_id, username, name),
    }
    if text is not None:
        message["text"] = text
    message.update(extra)
    return Update.model_validate({"update_id": next(_ids), "message": message})


PHOTO = [{"file_id": "photo-file-id", "file_unique_id": "p1", "width": 100, "height": 100}]


def callback_update(
    user_id: int, data: str, *, username: str | None = None, photo: bool = False
) -> Update:
    """Foydalanuvchi inline tugmani bosgani. photo=True — tugma rasm ostida turgan."""
    message: dict[str, Any] = {
        "message_id": next(_ids),
        "date": 1_700_000_000,
        "chat": {"id": user_id, "type": "private"},
        "from": {"id": 42, "is_bot": True, "first_name": "Bot"},
    }
    if photo:
        message["photo"] = PHOTO
        message["caption"] = "tugmali rasm"
    else:
        message["text"] = "tugmali xabar"
    return Update.model_validate(
        {
            "update_id": next(_ids),
            "callback_query": {
                "id": str(next(_ids)),
                "from": user_dict(user_id, username),
                "chat_instance": "test",
                "data": data,
                "message": message,
            },
        }
    )
VIDEO = {"file_id": "new-video-id", "file_unique_id": "v1", "width": 1280, "height": 720, "duration": 5400}
MKV_DOCUMENT = {
    "file_id": "mkv-doc-id",
    "file_unique_id": "d1",
    "file_name": "kino.mkv",
    "mime_type": "video/x-matroska",
}
PDF_DOCUMENT = {
    "file_id": "pdf-doc-id",
    "file_unique_id": "d2",
    "file_name": "hujjat.pdf",
    "mime_type": "application/pdf",
}


class FakeSession(BaseSession):
    """Telegram serveri o'rnida javob beradigan sessiya."""

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[TelegramMethod[Any]] = []
        # (kanal chat_id, user_id) -> "member" | "left" | "creator"
        self.members: dict[tuple[int, int], str] = {}
        # Bu kanallar uchun getChatMember xato qaytaradi (bot admin emas holati).
        self.broken_chats: set[int] = set()
        # Bu foydalanuvchilar botni bloklagan — ularga hech narsa yuborib bo'lmaydi.
        self.blocked_chats: set[int] = set()
        # Telegramda "mavjud" kanallar: "@username" yoki "chat_id" -> ma'lumot.
        self.chats: dict[str, dict[str, Any]] = {}

    def add_chat(
        self, chat_id: int, title: str, username: str | None = None, *, bot_admin: bool = True
    ) -> None:
        """Telegramda kanal "yaratadi". bot_admin — bot unda administratormi."""
        info: dict[str, Any] = {"id": chat_id, "type": "channel", "title": title}
        if username:
            info["username"] = username
            self.chats[f"@{username.lower()}"] = info
        self.chats[str(chat_id)] = info
        if bot_admin:
            self.members[(chat_id, BOT_ID)] = "administrator"

    async def close(self) -> None:
        return None

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes, None]:
        yield b""

    async def make_request(
        self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None
    ) -> Any:
        self.requests.append(method)
        status, body = self._respond(method)
        response = self.check_response(
            bot=bot, method=method, status_code=status, content=json.dumps(body)
        )
        return response.result

    def _respond(self, method: TelegramMethod[Any]) -> tuple[int, dict[str, Any]]:
        name = type(method).__name__

        if name == "GetChatMember":
            if method.chat_id in self.broken_chats:
                return 400, {
                    "ok": False,
                    "error_code": 400,
                    "description": "Bad Request: member list is inaccessible",
                }
            status = self.members.get((method.chat_id, method.user_id), "left")
            member: dict[str, Any] = {"status": status, "user": user_dict(method.user_id)}
            if status == "creator":
                member["is_anonymous"] = False
            elif status == "administrator":
                member.update(_ADMIN_RIGHTS)
            return 200, {"ok": True, "result": member}

        if name == "GetChat":
            chat = self.chats.get(str(method.chat_id).lower())
            if chat is None:
                return 400, {
                    "ok": False,
                    "error_code": 400,
                    "description": "Bad Request: chat not found",
                }
            return 200, {"ok": True, "result": {**chat, **_CHAT_FULL_INFO_EXTRA}}

        if name == "ExportChatInviteLink":
            return 200, {"ok": True, "result": f"https://t.me/+invite{abs(method.chat_id)}"}

        if name == "GetChatMemberCount":
            return 200, {"ok": True, "result": 1234}

        if name in _MESSAGE_METHODS:
            if getattr(method, "chat_id", None) in self.blocked_chats:
                return 403, {
                    "ok": False,
                    "error_code": 403,
                    "description": "Forbidden: bot was blocked by the user",
                }
            message: dict[str, Any] = {
                "message_id": next(_ids),
                "date": 1_700_000_000,
                "chat": {"id": getattr(method, "chat_id", None) or 0, "type": "private"},
            }
            return 200, {"ok": True, "result": message}

        if name == "GetMe":
            return 200, {"ok": True, "result": _BOT_INFO}

        return 200, {"ok": True, "result": True}


class BotTestCase(unittest.IsolatedAsyncioTestCase):
    """Har bir test uchun toza baza, toza FSM xotirasi va soxta Telegram."""

    async def asyncSetUp(self) -> None:
        global _dispatcher

        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.config = Config(
            bot_token=_TEST_TOKEN,
            admin_ids=frozenset({ADMIN_ID}),
            default_channels=(),
            db_path=Path(self._tmp.name) / "test.db",
            log_level="INFO",
        )
        self.db = Database(self.config.db_path)
        await self.db.connect()

        self.session = FakeSession()
        self.bot = Bot(
            token=_TEST_TOKEN,
            session=self.session,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )

        # Routerlar faqat bitta dispatcherga ulanishi mumkin, shuning uchun
        # dispatcher bir marta yaratiladi va har bir testda qayta sozlanadi.
        if _dispatcher is None:
            _dispatcher = build_dispatcher(self.db, self.config)
        self.dp = _dispatcher
        self.dp["db"] = self.db
        self.dp["config"] = self.config
        self.dp.fsm.storage = MemoryStorage()
        channel_service._last_alert.clear()

    async def asyncTearDown(self) -> None:
        await self.db.close()
        self._tmp.cleanup()

    # ── Foydalanuvchi harakatlari ───────────────────────────────────────

    async def send(self, user_id: int, text: str | None = None, **extra: Any) -> None:
        """Foydalanuvchi botga xabar yuboradi."""
        await self.dp.feed_update(self.bot, message_update(user_id, text, **extra))
        self.assert_no_crash()

    async def click(self, user_id: int, data: str, *, photo: bool = False) -> None:
        """Foydalanuvchi inline tugmani bosadi."""
        await self.dp.feed_update(self.bot, callback_update(user_id, data, photo=photo))
        self.assert_no_crash()

    # ── Bot nima qilganini tekshirish ───────────────────────────────────

    def calls(self, method_name: str, chat_id: int | None = None) -> list[Any]:
        """Bot yuborgan so'rovlar, masalan calls("SendVideo", USER_ID)."""
        return [
            request
            for request in self.session.requests
            if type(request).__name__ == method_name
            and (chat_id is None or getattr(request, "chat_id", None) == chat_id)
        ]

    def texts(self, chat_id: int) -> list[str]:
        """Bot shu chatga yuborgan matnli xabarlar."""
        return [request.text for request in self.calls("SendMessage", chat_id)]

    def last_text(self, chat_id: int) -> str:
        texts = self.texts(chat_id)
        self.assertTrue(texts, f"Bot {chat_id} ga hech qanday xabar yubormadi")
        return texts[-1]

    def last_message(self, chat_id: int) -> Any:
        messages = self.calls("SendMessage", chat_id)
        self.assertTrue(messages, f"Bot {chat_id} ga hech qanday xabar yubormadi")
        return messages[-1]

    def reset(self) -> None:
        """Shu paytgacha to'plangan so'rovlarni tozalaydi."""
        self.session.requests.clear()

    def assert_no_crash(self) -> None:
        """Umumiy xato handleri ishga tushmaganini tekshiradi (xabar yoki ogohlantirish)."""
        for request in self.session.requests:
            text = getattr(request, "text", None) or ""
            for mark in _ERROR_MARKS:
                self.assertNotIn(mark, text, "Handler ichida kutilmagan xato yuz berdi")

    # ── Tayyorlov yordamchilari ─────────────────────────────────────────

    async def add_channel(self, chat_id: int, title: str, username: str) -> None:
        await channel_service.add_channel(
            self.db, chat_id, title, username, f"https://t.me/{username}"
        )

    def subscribe(self, user_id: int, *chat_ids: int) -> None:
        for chat_id in chat_ids:
            self.session.members[(chat_id, user_id)] = "member"

    async def add_movie(
        self,
        code: str,
        title: str = "Test kino",
        *,
        description: str = "Qisqacha ma'lumot",
        is_paid: bool = False,
        price: int = 0,
        file_type: str = "video",
        file_id: str = "video-file-id",
    ) -> Movie:
        return await movie_service.add_movie(
            self.db,
            code=code,
            title=title,
            description=description,
            file_id=file_id,
            file_type=file_type,
            is_paid=is_paid,
            price=price,
        )

    async def set_card(
        self, number: str = "8600123456789012", holder: str = "ALIYEV VALI"
    ) -> None:
        await settings_service.set_card(self.db, number, holder)

    async def state_of(self, user_id: int) -> str | None:
        """Foydalanuvchining hozirgi FSM holati (masalan "AddMovie:title")."""
        key = StorageKey(bot_id=self.bot.id, chat_id=user_id, user_id=user_id)
        return await self.dp.fsm.storage.get_state(key)
