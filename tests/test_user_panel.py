"""3-bosqich testlari: majburiy obuna va foydalanuvchi paneli."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

from keyboards.user import BTN_ABOUT, BTN_CANCEL, BTN_ENTER_CODE, CB_CHECK_SUBSCRIPTION
from tests.fake_telegram import ADMIN_ID, PHOTO, USER_ID, BotTestCase

CHANNEL_1 = -1001
CHANNEL_2 = -1002


def _url_buttons(markup: InlineKeyboardMarkup) -> list[str]:
    return [b.url for row in markup.inline_keyboard for b in row if b.url]


def _callback_buttons(markup: InlineKeyboardMarkup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data]


def _reply_buttons(markup: ReplyKeyboardMarkup) -> list[str]:
    return [b.text for row in markup.keyboard for b in row]


class SubscriptionTests(BotTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.add_channel(CHANNEL_1, "Birinchi kanal", "kanal1")
        await self.add_channel(CHANNEL_2, "Ikkinchi kanal", "kanal2")

    async def test_unsubscribed_user_sees_requirement_not_menu(self) -> None:
        await self.send(USER_ID, "/start")

        message = self.last_message(USER_ID)
        self.assertIn("kanallarga obuna bo‘ling", message.text)
        self.assertNotIn("❌", message.text, "Kanallar ro'yxati matnda chiqmasligi kerak")
        self.assertEqual(
            [b.text for row in message.reply_markup.inline_keyboard for b in row if b.url],
            ["➕ Kanalga obuna bo‘lish", "➕ Kanalga obuna bo‘lish"],
        )
        self.assertEqual(
            _url_buttons(message.reply_markup),
            ["https://t.me/kanal1", "https://t.me/kanal2"],
        )
        self.assertEqual(_callback_buttons(message.reply_markup), [CB_CHECK_SUBSCRIPTION])
        self.assertNotIn("xush kelibsiz", " ".join(self.texts(USER_ID)))

    async def test_channel_names_are_hidden_from_user(self) -> None:
        self.subscribe(USER_ID, CHANNEL_1)
        await self.send(USER_ID, "/start")
        await self.click(USER_ID, CB_CHECK_SUBSCRIPTION)

        shown = [self.last_message(USER_ID), self.calls("EditMessageText")[-1]]
        visible = " ".join(
            [message.text for message in shown]
            + [b.text for m in shown for row in m.reply_markup.inline_keyboard for b in row]
            + [self.calls("AnswerCallbackQuery")[-1].text]
        )
        self.assertNotIn("Birinchi kanal", visible)
        self.assertNotIn("Ikkinchi kanal", visible)
        self.assertNotIn("1-kanal", visible)
        self.assertNotIn("2-kanal", visible)

    async def test_partly_subscribed_user_sees_only_missing_channel_button(self) -> None:
        self.subscribe(USER_ID, CHANNEL_1)
        await self.send(USER_ID, "/start")

        message = self.last_message(USER_ID)
        self.assertIn("kanallarga obuna bo‘ling", message.text)
        self.assertEqual(_url_buttons(message.reply_markup), ["https://t.me/kanal2"])

    async def test_check_button_keeps_blocking_and_leaves_missing_channel_button(self) -> None:
        self.subscribe(USER_ID, CHANNEL_1)
        await self.click(USER_ID, CB_CHECK_SUBSCRIPTION)

        answer = self.calls("AnswerCallbackQuery")[-1]
        self.assertTrue(answer.show_alert)
        self.assertIn("obuna bo‘lmagansiz", answer.text)
        edited = self.calls("EditMessageText")[-1]
        self.assertIn("obuna bo‘lmagansiz", edited.text)
        self.assertEqual(_url_buttons(edited.reply_markup), ["https://t.me/kanal2"])
        self.assertEqual(self.texts(USER_ID), [], "Asosiy menyu ochilmasligi kerak")

    async def test_check_button_opens_menu_after_subscribing_to_all(self) -> None:
        self.subscribe(USER_ID, CHANNEL_1, CHANNEL_2)
        await self.click(USER_ID, CB_CHECK_SUBSCRIPTION)

        message = self.last_message(USER_ID)
        self.assertIn("xush kelibsiz", message.text)
        self.assertIn(BTN_ENTER_CODE, _reply_buttons(message.reply_markup))
        self.assertEqual(len(self.calls("DeleteMessage")), 1)

    async def test_subscribed_user_gets_menu_immediately(self) -> None:
        self.subscribe(USER_ID, CHANNEL_1, CHANNEL_2)
        await self.send(USER_ID, "/start")

        message = self.last_message(USER_ID)
        self.assertIn("xush kelibsiz", message.text)
        self.assertEqual(_reply_buttons(message.reply_markup), [BTN_ENTER_CODE, BTN_ABOUT])

    async def test_unsubscribed_user_cannot_get_free_movie(self) -> None:
        await self.add_movie("125")
        await self.send(USER_ID, "125")

        self.assertEqual(self.calls("SendVideo"), [])
        self.assertIn("obuna bo‘ling", self.last_text(USER_ID))

    async def test_user_who_left_channel_is_blocked_again(self) -> None:
        self.subscribe(USER_ID, CHANNEL_1, CHANNEL_2)
        await self.send(USER_ID, "/start")
        self.reset()

        self.session.members[(CHANNEL_2, USER_ID)] = "left"
        await self.send(USER_ID, BTN_ENTER_CODE)

        self.assertIn("obuna bo‘ling", self.last_text(USER_ID))

    async def test_admin_is_not_checked(self) -> None:
        await self.send(ADMIN_ID, "/start")

        self.assertEqual(self.calls("GetChatMember"), [])
        self.assertIn("Admin paneli", self.last_text(ADMIN_ID))

    async def test_broken_channel_is_skipped_and_admin_alerted_once(self) -> None:
        self.subscribe(USER_ID, CHANNEL_1)
        self.session.broken_chats.add(CHANNEL_2)

        await self.send(USER_ID, "/start")
        await self.send(USER_ID, BTN_ABOUT)

        self.assertIn("xush kelibsiz", self.texts(USER_ID)[0])
        alerts = self.texts(ADMIN_ID)
        self.assertEqual(len(alerts), 1, "Admin faqat bir marta ogohlantirilishi kerak")
        self.assertIn("Ikkinchi kanal", alerts[0])


class UserPanelTests(BotTestCase):
    """Majburiy kanal yo'q — foydalanuvchi to'g'ridan-to'g'ri menyuga kiradi."""

    async def test_no_channels_means_no_restriction(self) -> None:
        await self.send(USER_ID, "/start")
        self.assertIn("xush kelibsiz", self.last_text(USER_ID))

    async def test_start_saves_user_and_escapes_name(self) -> None:
        await self.send(USER_ID, "/start", username="ali", name="<Ali>")

        row = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (USER_ID,))
        self.assertEqual((row["username"], row["full_name"]), ("ali", "<Ali>"))
        self.assertIn("&lt;Ali&gt;", self.last_text(USER_ID))

    async def test_enter_code_then_unknown_code(self) -> None:
        await self.send(USER_ID, BTN_ENTER_CODE)
        prompt = self.last_message(USER_ID)
        self.assertIn("Kino kodini yuboring", prompt.text)
        self.assertEqual(_reply_buttons(prompt.reply_markup), [BTN_CANCEL])

        await self.send(USER_ID, "999")
        self.assertIn("999", self.last_text(USER_ID))
        self.assertIn("topilmadi", self.last_text(USER_ID))

    async def test_free_movie_is_sent_as_video(self) -> None:
        await self.add_movie("125", "Yulduzlar jangi", description="Fantastika")
        await self.send(USER_ID, BTN_ENTER_CODE)
        await self.send(USER_ID, "125")

        video = self.calls("SendVideo", USER_ID)
        self.assertEqual(len(video), 1)
        self.assertEqual(video[0].video, "video-file-id")
        self.assertIn("Yulduzlar jangi", video[0].caption)
        self.assertIn("Fantastika", video[0].caption)
        self.assertEqual(
            await self.db.fetchval("SELECT views FROM movies WHERE code = '125'"), 1
        )

    async def test_code_can_be_sent_without_pressing_button(self) -> None:
        await self.add_movie("125")
        await self.send(USER_ID, " 125 ")
        self.assertEqual(len(self.calls("SendVideo", USER_ID)), 1)

    async def test_code_is_case_insensitive(self) -> None:
        await self.add_movie("AB12")
        await self.send(USER_ID, "ab12")
        self.assertEqual(len(self.calls("SendVideo", USER_ID)), 1)

    async def test_document_movie_is_sent_as_document(self) -> None:
        await self.add_movie("7", file_type="document", file_id="doc-file-id")
        await self.send(USER_ID, "7")

        self.assertEqual(self.calls("SendVideo"), [])
        self.assertEqual(self.calls("SendDocument", USER_ID)[0].document, "doc-file-id")

    async def test_paid_movie_is_never_sent_before_payment(self) -> None:
        await self.set_card()
        await self.add_movie("500", "Pullik kino", is_paid=True, price=25000)
        await self.send(USER_ID, "500")

        self.assertEqual(self.calls("SendVideo"), [])
        self.assertEqual(self.calls("SendDocument"), [])
        text = self.last_text(USER_ID)
        self.assertIn("Pullik kino", text)
        self.assertIn("25 000 so‘m", text)

    async def test_invalid_code_is_rejected(self) -> None:
        await self.send(USER_ID, "bu kod emas!")
        self.assertIn("Kod noto‘g‘ri", self.last_text(USER_ID))

    async def test_unknown_command(self) -> None:
        await self.send(USER_ID, "/help")
        self.assertIn("Noma’lum buyruq", self.last_text(USER_ID))

    async def test_cancel_returns_to_main_menu(self) -> None:
        await self.send(USER_ID, BTN_ENTER_CODE)
        await self.send(USER_ID, BTN_CANCEL)

        message = self.last_message(USER_ID)
        self.assertIn("Bekor qilindi", message.text)
        self.assertIn(BTN_ENTER_CODE, _reply_buttons(message.reply_markup))

    async def test_about(self) -> None:
        await self.send(USER_ID, BTN_ABOUT)
        self.assertIn("Bot haqida", self.last_text(USER_ID))

    async def test_photo_without_context_gets_hint(self) -> None:
        await self.send(USER_ID, photo=PHOTO)
        self.assertIn("Tushunmadim", self.last_text(USER_ID))
