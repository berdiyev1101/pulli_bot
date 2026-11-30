"""6-bosqich testlari: majburiy obuna kanallarini boshqarish va statistika."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from handlers.admin_channels import MAX_CHANNELS
from keyboards.admin import (
    BTN_ADD_MOVIE,
    BTN_CHANNELS,
    BTN_STATS,
    BTN_USERS,
    CHANNEL_ADD,
    CHANNEL_DELETE,
    CHANNEL_DELETE_OK,
    CHANNEL_REPLACE,
    CHANNEL_VIEW,
    ChannelCB,
    PAYMENT_APPROVE,
    PAYMENT_REJECT,
    PaymentCB,
)
from keyboards.user import BTN_CANCEL
from services import channel_service
from tests.fake_telegram import ADMIN_ID, OTHER_USER_ID, PHOTO, USER_ID, BotTestCase

# Haqiqiy kanal ID lari "-100" bilan boshlanib, kamida 5 ta raqam bilan davom etadi.
PUBLIC_ID = -1001000000001
PRIVATE_ID = -1001000000002
OUTSIDE_ID = -1001000000003
THIRD_USER_ID = 300

ADD = ChannelCB(action=CHANNEL_ADD).pack()


def _inline_data(markup: InlineKeyboardMarkup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data]


def _forwarded_from(chat_id: int, title: str) -> dict:
    return {
        "type": "channel",
        "date": 1_700_000_000,
        "chat": {"id": chat_id, "type": "channel", "title": title},
        "message_id": 7,
    }


class ChannelTestCase(BotTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.session.add_chat(PUBLIC_ID, "Kino kanali", "kino_kanal")
        self.session.add_chat(PRIVATE_ID, "Yopiq kanal")

    async def channels(self) -> list[channel_service.Channel]:
        return await channel_service.list_channels(self.db)

    async def add_via_bot(self, reference: str) -> None:
        await self.click(ADMIN_ID, ADD)
        await self.send(ADMIN_ID, reference)


class AddChannelTests(ChannelTestCase):
    async def test_empty_list_offers_add_button(self) -> None:
        await self.send(ADMIN_ID, BTN_CHANNELS)

        message = self.last_message(ADMIN_ID)
        self.assertIn("Hozircha kanal yo‘q", message.text)
        self.assertEqual(_inline_data(message.reply_markup), [ADD])

    async def test_add_public_channel_by_username(self) -> None:
        await self.click(ADMIN_ID, ADD)
        self.assertEqual(await self.state_of(ADMIN_ID), "ChannelStates:add")
        self.assertIn("@test_bot", self.last_text(ADMIN_ID))

        await self.send(ADMIN_ID, "@kino_kanal")
        channel = (await self.channels())[0]
        self.assertEqual(
            (channel.chat_id, channel.title, channel.username, channel.url),
            (PUBLIC_ID, "Kino kanali", "kino_kanal", "https://t.me/kino_kanal"),
        )
        self.assertIsNone(await self.state_of(ADMIN_ID))
        self.assertIn("qo‘shildi", " ".join(self.texts(ADMIN_ID)))
        self.assertIn("Kino kanali", self.last_text(ADMIN_ID), "Ro'yxat qayta ko'rsatiladi")

    async def test_add_by_link_in_any_letter_case(self) -> None:
        await self.add_via_bot("https://t.me/Kino_Kanal")
        self.assertEqual([c.chat_id for c in await self.channels()], [PUBLIC_ID])

    async def test_add_private_channel_by_forwarded_post(self) -> None:
        await self.click(ADMIN_ID, ADD)
        await self.send(
            ADMIN_ID, "post matni", forward_origin=_forwarded_from(PRIVATE_ID, "Yopiq kanal")
        )

        channel = (await self.channels())[0]
        self.assertEqual((channel.chat_id, channel.username), (PRIVATE_ID, None))
        self.assertTrue(channel.url.startswith("https://t.me/+"), channel.url)

    async def test_add_private_channel_by_id(self) -> None:
        await self.add_via_bot(str(PRIVATE_ID))
        self.assertEqual([c.chat_id for c in await self.channels()], [PRIVATE_ID])

    async def test_channel_where_bot_is_not_admin_is_refused(self) -> None:
        self.session.add_chat(OUTSIDE_ID, "Begona kanal", "begona", bot_admin=False)
        await self.add_via_bot("@begona")

        self.assertEqual(await self.channels(), [])
        self.assertIn("admin emas", self.last_text(ADMIN_ID))
        self.assertEqual(await self.state_of(ADMIN_ID), "ChannelStates:add")

        await self.send(ADMIN_ID, "@kino_kanal")
        self.assertEqual(len(await self.channels()), 1, "Tuzatib qayta yuborish mumkin")

    async def test_unknown_channel_and_invite_link_are_refused(self) -> None:
        await self.click(ADMIN_ID, ADD)
        await self.send(ADMIN_ID, "@yoq_kanal")
        self.assertIn("topilmadi", self.last_text(ADMIN_ID))

        await self.send(ADMIN_ID, "https://t.me/+AbCdEf123")
        self.assertIn("Yopiq kanal havolasi", self.last_text(ADMIN_ID))

        await self.send(ADMIN_ID, photo=PHOTO)
        self.assertEqual(await self.channels(), [])
        self.assertEqual(await self.state_of(ADMIN_ID), "ChannelStates:add")

    async def test_same_channel_cannot_be_added_twice(self) -> None:
        await self.add_via_bot("@kino_kanal")
        await self.add_via_bot("@kino_kanal")

        self.assertEqual(len(await self.channels()), 1)
        self.assertIn("allaqachon", self.last_text(ADMIN_ID))

    async def test_channel_limit(self) -> None:
        for number in range(MAX_CHANNELS):
            await channel_service.add_channel(
                self.db, -2000 - number, f"Kanal {number}", None, "https://t.me/+x"
            )
        await self.send(ADMIN_ID, BTN_CHANNELS)
        self.assertNotIn(ADD, _inline_data(self.last_message(ADMIN_ID).reply_markup))

        await self.click(ADMIN_ID, ADD)
        self.assertTrue(self.calls("AnswerCallbackQuery")[-1].show_alert)
        self.assertIsNone(await self.state_of(ADMIN_ID))

    async def test_cancel_and_menu_button_stop_adding(self) -> None:
        await self.click(ADMIN_ID, ADD)
        await self.send(ADMIN_ID, BTN_CANCEL)
        self.assertIsNone(await self.state_of(ADMIN_ID))

        await self.click(ADMIN_ID, ADD)
        await self.send(ADMIN_ID, BTN_ADD_MOVIE)
        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:video")
        self.assertEqual(await self.channels(), [])

    async def test_new_channel_becomes_mandatory_for_users(self) -> None:
        await self.send(USER_ID, "/start")
        self.assertIn("xush kelibsiz", self.last_text(USER_ID))

        await self.add_via_bot("@kino_kanal")
        await self.send(USER_ID, "/start")
        self.assertIn("kanallarga obuna bo‘ling", self.last_text(USER_ID))

        self.subscribe(USER_ID, PUBLIC_ID)
        await self.send(USER_ID, "/start")
        self.assertIn("xush kelibsiz", self.last_text(USER_ID))


class ManageChannelTests(ChannelTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.add_via_bot("@kino_kanal")
        self.channel = (await self.channels())[0]
        self.reset()

    def cb(self, action: str) -> str:
        return ChannelCB(action=action, id=self.channel.id).pack()

    async def test_list_shows_channel_and_bot_status(self) -> None:
        await self.send(ADMIN_ID, BTN_CHANNELS)
        text = self.last_text(ADMIN_ID)
        self.assertIn("1. ✅ <b>Kino kanali</b> — @kino_kanal", text)
        self.assertNotIn("tekshirilmayapti", text)

        self.session.members[(PUBLIC_ID, 42)] = "left"
        await self.send(ADMIN_ID, BTN_CHANNELS)
        text = self.last_text(ADMIN_ID)
        self.assertIn("1. ⚠️ <b>Kino kanali</b>", text)
        self.assertIn("tekshirilmayapti", text)

    async def test_card_shows_details(self) -> None:
        await self.click(ADMIN_ID, self.cb(CHANNEL_VIEW))

        card = self.calls("EditMessageText")[-1]
        for expected in ("Kino kanali", "https://t.me/kino_kanal", str(PUBLIC_ID), "1 234"):
            self.assertIn(expected, card.text)
        self.assertEqual(
            _inline_data(card.reply_markup)[:2],
            [self.cb(CHANNEL_REPLACE), self.cb(CHANNEL_DELETE)],
        )

    async def test_replace_channel_keeps_one_entry(self) -> None:
        await self.click(ADMIN_ID, self.cb(CHANNEL_REPLACE))
        self.assertEqual(await self.state_of(ADMIN_ID), "ChannelStates:replace")

        await self.send(ADMIN_ID, str(PRIVATE_ID))
        channels = await self.channels()
        self.assertEqual(
            [(c.id, c.chat_id, c.title) for c in channels],
            [(self.channel.id, PRIVATE_ID, "Yopiq kanal")],
        )
        self.assertIsNone(await self.state_of(ADMIN_ID))

    async def test_replace_with_channel_already_in_list_is_refused(self) -> None:
        await self.add_via_bot(str(PRIVATE_ID))
        await self.click(ADMIN_ID, self.cb(CHANNEL_REPLACE))
        await self.send(ADMIN_ID, str(PRIVATE_ID))

        self.assertEqual(
            [c.chat_id for c in await self.channels()], [PUBLIC_ID, PRIVATE_ID]
        )
        self.assertIn("allaqachon", self.last_text(ADMIN_ID))

    async def test_delete_requires_confirmation_and_lifts_requirement(self) -> None:
        await self.send(USER_ID, "/start")
        self.assertIn("kanallarga obuna bo‘ling", self.last_text(USER_ID))

        await self.click(ADMIN_ID, self.cb(CHANNEL_DELETE))
        self.assertEqual(len(await self.channels()), 1, "Tasdiqlashsiz o'chirilmasligi kerak")

        await self.click(ADMIN_ID, self.cb(CHANNEL_DELETE_OK))
        self.assertEqual(await self.channels(), [])

        await self.send(USER_ID, "/start")
        self.assertIn("xush kelibsiz", self.last_text(USER_ID))

    async def test_buttons_of_deleted_channel_show_alert(self) -> None:
        await channel_service.delete_channel(self.db, self.channel.id)
        for action in (CHANNEL_VIEW, CHANNEL_REPLACE, CHANNEL_DELETE, CHANNEL_DELETE_OK):
            await self.click(ADMIN_ID, self.cb(action))
            self.assertTrue(self.calls("AnswerCallbackQuery")[-1].show_alert, action)

    async def test_user_cannot_manage_channels(self) -> None:
        self.subscribe(USER_ID, PUBLIC_ID)
        await self.send(USER_ID, BTN_CHANNELS)
        self.assertNotIn("Majburiy obuna kanallari", " ".join(self.texts(USER_ID)))
        self.reset()

        for data in (ADD, self.cb(CHANNEL_DELETE_OK), self.cb(CHANNEL_REPLACE), self.cb(CHANNEL_VIEW)):
            await self.click(USER_ID, data)

        self.assertEqual(len(await self.channels()), 1)
        self.assertIsNone(await self.state_of(USER_ID))
        self.assertEqual(
            [type(r).__name__ for r in self.session.requests if type(r).__name__ != "GetChatMember"],
            [],
            "Bot oddiy foydalanuvchining bunday bosishlariga javob bermasligi kerak",
        )


class StatisticsTests(BotTestCase):
    async def test_empty_statistics(self) -> None:
        await self.send(ADMIN_ID, BTN_STATS)

        text = self.last_text(ADMIN_ID)
        for expected in (
            "Jami foydalanuvchilar: <b>1</b>",
            "Jami kinolar: <b>0</b>",
            "Kutilayotgan: <b>0</b>",
            "Umumiy tushum: <b>0 so‘m</b>",
        ):
            self.assertIn(expected, text)

    async def test_general_statistics(self) -> None:
        await self.set_card()
        await self.add_movie("1", "Bepul 1")
        await self.add_movie("2", "Bepul 2")
        await self.add_movie("500", "Pullik", is_paid=True, price=25000)

        payment_ids = []
        for user_id in (USER_ID, OTHER_USER_ID, THIRD_USER_ID):
            await self.send(user_id, "500")
            await self.send(user_id, photo=PHOTO)
            payment_ids.append(await self.db.fetchval("SELECT MAX(id) FROM payments"))
        await self.click(ADMIN_ID, PaymentCB(action=PAYMENT_APPROVE, id=payment_ids[0]).pack())
        await self.click(ADMIN_ID, PaymentCB(action=PAYMENT_REJECT, id=payment_ids[1]).pack())

        await self.send(ADMIN_ID, BTN_STATS)
        text = self.last_text(ADMIN_ID)
        for expected in (
            "Jami foydalanuvchilar: <b>4</b>",
            "Jami kinolar: <b>3</b>",
            "Bepul kinolar: <b>2</b>",
            "Pullik kinolar: <b>1</b>",
            "Kutilayotgan: <b>1</b>",
            "Tasdiqlangan: <b>1</b>",
            "Rad etilgan: <b>1</b>",
            "Bugun: <b>25 000 so‘m</b>",
            "Oxirgi 30 kun: <b>25 000 so‘m</b>",
            "Umumiy tushum: <b>25 000 so‘m</b>",
        ):
            self.assertIn(expected, text)

    async def test_revenue_periods(self) -> None:
        await self.send(USER_ID, "/start")
        for amount, reviewed in ((10000, "datetime('now')"), (7000, "datetime('now', '-10 days')"), (3000, "datetime('now', '-60 days')")):
            await self.db.execute(
                "INSERT INTO payments (user_id, movie_code, movie_title, amount, "
                "receipt_file_id, status, reviewed_at) "
                f"VALUES (?, '1', 'Kino', ?, 'r', 'approved', {reviewed})",
                (USER_ID, amount),
            )

        await self.send(ADMIN_ID, BTN_STATS)
        text = self.last_text(ADMIN_ID)
        self.assertIn("Bugun: <b>10 000 so‘m</b>", text)
        self.assertIn("Oxirgi 30 kun: <b>17 000 so‘m</b>", text)
        self.assertIn("Umumiy tushum: <b>20 000 so‘m</b>", text)

    async def test_user_statistics(self) -> None:
        await self.send(USER_ID, "/start", username="ali", name="Ali")
        await self.send(OTHER_USER_ID, "/start", name="<Vali>")
        await self.db.execute(
            "INSERT INTO users (id, full_name, joined_at, last_seen_at) "
            "VALUES (900, 'Eski foydalanuvchi', datetime('now', '-40 days'), datetime('now', '-40 days'))"
        )
        await self.db.execute(
            "INSERT INTO payments (user_id, movie_code, movie_title, amount, receipt_file_id, status) "
            "VALUES (?, '1', 'Kino', 5000, 'r', 'approved')",
            (USER_ID,),
        )

        await self.send(ADMIN_ID, BTN_USERS)
        text = self.last_text(ADMIN_ID)
        for expected in (
            "Jami foydalanuvchilar: <b>4</b>",
            "Bugun: <b>3</b>",
            "Oxirgi 7 kun: <b>3</b>",
            "Oxirgi 30 kun: <b>3</b>",
            "Oxirgi 24 soat: <b>3</b>",
            "Kino sotib olganlar: <b>1</b>",
            "Ali (@ali)",
            "&lt;Vali&gt;",
        ):
            self.assertIn(expected, text)

    async def test_user_cannot_see_statistics(self) -> None:
        await self.send(USER_ID, BTN_STATS)
        await self.send(USER_ID, BTN_USERS)

        shown = " ".join(self.texts(USER_ID))
        self.assertNotIn("statistika", shown.lower())
        self.assertNotIn("Jami foydalanuvchilar", shown)
