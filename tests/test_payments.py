"""5-bosqich testlari: to'lov kartasi, chek yuborish, tasdiqlash va rad etish."""

from __future__ import annotations

from dataclasses import replace

from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

from keyboards.admin import (
    ACTION_DELETE,
    BTN_ADD_MOVIE,
    BTN_CARD,
    BTN_PAYMENTS,
    CB_ADD_CONFIRM,
    CB_ADD_PAID,
    PAYMENT_APPROVE,
    PAYMENT_REJECT,
    MovieCB,
    PaymentCB,
)
from keyboards.user import BTN_CANCEL, BTN_ENTER_CODE
from services import movie_service, payment_service, settings_service
from services.payment_service import (
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
    Payment,
)
from tests.fake_telegram import (
    ADMIN_ID,
    OTHER_USER_ID,
    PHOTO,
    USER_ID,
    VIDEO,
    BotTestCase,
)

SECOND_ADMIN_ID = 2


def _reply_buttons(markup: ReplyKeyboardMarkup) -> list[str]:
    return [b.text for row in markup.keyboard for b in row]


def _inline_data(markup: InlineKeyboardMarkup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row]


def approve_cb(payment_id: int) -> str:
    return PaymentCB(action=PAYMENT_APPROVE, id=payment_id).pack()


def reject_cb(payment_id: int) -> str:
    return PaymentCB(action=PAYMENT_REJECT, id=payment_id).pack()


class CardSettingsTests(BotTestCase):
    async def test_admin_sets_card(self) -> None:
        await self.send(ADMIN_ID, BTN_CARD)
        self.assertIn("karta kiritilmagan", self.last_text(ADMIN_ID))
        self.assertEqual(await self.state_of(ADMIN_ID), "CardSettings:number")

        await self.send(ADMIN_ID, "8600 1234 5678 9012")
        self.assertEqual(await self.state_of(ADMIN_ID), "CardSettings:holder")
        self.assertIsNone(await settings_service.get_card(self.db), "Hali saqlanmasligi kerak")

        await self.send(ADMIN_ID, "aliyev   vali")
        card = await settings_service.get_card(self.db)
        self.assertEqual((card.number, card.holder), ("8600123456789012", "aliyev vali"))
        self.assertIsNone(await self.state_of(ADMIN_ID))

        message = self.last_message(ADMIN_ID)
        self.assertIn("8600 1234 5678 9012", message.text)
        self.assertIn(BTN_CARD, _reply_buttons(message.reply_markup))

    async def test_invalid_card_numbers_are_rejected(self) -> None:
        await self.send(ADMIN_ID, BTN_CARD)
        for bad in ("1234", "abcd efgh ijkl mnop", "8600 1234 5678 901", "86001234567890123"):
            await self.send(ADMIN_ID, bad)
            self.assertEqual(await self.state_of(ADMIN_ID), "CardSettings:number", bad)
        await self.send(ADMIN_ID, photo=PHOTO)
        self.assertEqual(await self.state_of(ADMIN_ID), "CardSettings:number")
        self.assertIsNone(await settings_service.get_card(self.db))

    async def test_changing_card_shows_current_one_and_replaces_it(self) -> None:
        await self.set_card("8600123456789012", "ALIYEV VALI")
        await self.send(ADMIN_ID, BTN_CARD)
        self.assertIn("8600 1234 5678 9012", self.last_text(ADMIN_ID))
        self.assertIn("ALIYEV VALI", self.last_text(ADMIN_ID))

        await self.send(ADMIN_ID, "9860-1111-2222-3333")
        await self.send(ADMIN_ID, "KARIMOV ANVAR")
        card = await settings_service.get_card(self.db)
        self.assertEqual((card.number, card.holder), ("9860111122223333", "KARIMOV ANVAR"))

    async def test_cancel_keeps_old_card(self) -> None:
        await self.set_card()
        await self.send(ADMIN_ID, BTN_CARD)
        await self.send(ADMIN_ID, "9860 1111 2222 3333")
        await self.send(ADMIN_ID, BTN_CANCEL)

        self.assertEqual((await settings_service.get_card(self.db)).number, "8600123456789012")

    async def test_user_cannot_change_card(self) -> None:
        await self.send(USER_ID, BTN_CARD)
        await self.send(USER_ID, "8600 1234 5678 9012")
        await self.send(USER_ID, "HACKER")

        self.assertIsNone(await settings_service.get_card(self.db))

    async def test_admin_start_warns_only_while_card_is_missing(self) -> None:
        await self.send(ADMIN_ID, "/start")
        self.assertIn("To‘lov kartasi kiritilmagan", self.last_text(ADMIN_ID))

        await self.set_card()
        await self.send(ADMIN_ID, "/start")
        self.assertNotIn("kiritilmagan", self.last_text(ADMIN_ID))

    async def test_saving_paid_movie_without_card_warns_admin(self) -> None:
        await self.send(ADMIN_ID, BTN_ADD_MOVIE)
        await self.send(ADMIN_ID, video=VIDEO)
        await self.send(ADMIN_ID, "Pullik kino")
        await self.send(ADMIN_ID, "Ma'lumot")
        await self.send(ADMIN_ID, "500")
        await self.click(ADMIN_ID, CB_ADD_PAID)
        await self.send(ADMIN_ID, "25000")
        await self.click(ADMIN_ID, CB_ADD_CONFIRM)

        self.assertIn("To‘lov kartasi kiritilmagan", self.last_text(ADMIN_ID))


class PaymentTestCase(BotTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.set_card()
        self.movie = await self.add_movie(
            "500", "Pullik kino", description="Zo'r kino", is_paid=True, price=25000
        )

    async def payments(self) -> list[Payment]:
        rows = await self.db.fetchall("SELECT id FROM payments ORDER BY id")
        return [await payment_service.get_payment(self.db, row["id"]) for row in rows]

    async def pay(self, user_id: int = USER_ID, **user: str) -> Payment:
        """Foydalanuvchi kodni yuboradi va chek rasmini jo'natadi."""
        await self.send(user_id, "500", **user)
        await self.send(user_id, photo=PHOTO, **user)
        return (await self.payments())[-1]

    async def status(self, payment: Payment) -> str:
        return (await payment_service.get_payment(self.db, payment.id)).status

    def movie_sends(self, chat_id: int = USER_ID) -> list:
        return self.calls("SendVideo", chat_id) + self.calls("SendDocument", chat_id)


class UserPaymentTests(PaymentTestCase):
    async def test_paid_movie_shows_price_card_and_asks_for_receipt(self) -> None:
        await self.send(USER_ID, "500")

        message = self.last_message(USER_ID)
        for expected in (
            "Pullik kino",
            "Zo'r kino",
            "25 000 so‘m",
            "8600 1234 5678 9012",
            "ALIYEV VALI",
            "chek rasmini",
        ):
            self.assertIn(expected, message.text)
        self.assertEqual(_reply_buttons(message.reply_markup), [BTN_CANCEL])
        self.assertEqual(await self.state_of(USER_ID), "UserStates:waiting_receipt")
        self.assertEqual(self.movie_sends(), [])
        self.assertEqual(await self.payments(), [])

    async def test_without_card_payment_is_not_offered(self) -> None:
        await self.db.execute("DELETE FROM settings")
        await self.send(USER_ID, "500")

        self.assertIn("to‘lov qabul qilinmayapti", self.last_text(USER_ID))
        self.assertIsNone(await self.state_of(USER_ID))
        self.assertEqual(self.movie_sends(), [])

    async def test_text_or_video_instead_of_receipt_is_not_accepted(self) -> None:
        await self.send(USER_ID, "500")
        await self.send(USER_ID, "to'ladim")
        await self.send(USER_ID, video=VIDEO)

        self.assertIn("rasm", self.last_text(USER_ID))
        self.assertEqual(await self.state_of(USER_ID), "UserStates:waiting_receipt")
        self.assertEqual(await self.payments(), [])

    async def test_receipt_creates_pending_order_and_confirms_to_user(self) -> None:
        payment = await self.pay()

        self.assertEqual(
            (payment.user_id, payment.movie_id, payment.movie_code, payment.movie_title),
            (USER_ID, self.movie.id, "500", "Pullik kino"),
        )
        self.assertEqual(
            (payment.amount, payment.receipt_file_id, payment.status),
            (25000, "photo-file-id", STATUS_PENDING),
        )
        text = self.last_text(USER_ID)
        self.assertIn("To‘lov chekingiz adminga yuborildi", text)
        self.assertIn(f"№{payment.id}", text)
        self.assertIn(BTN_ENTER_CODE, _reply_buttons(self.last_message(USER_ID).reply_markup))
        self.assertIsNone(await self.state_of(USER_ID))

    async def test_admin_receives_receipt_with_all_details(self) -> None:
        payment = await self.pay(username="ali_user", name="Ali")

        photos = self.calls("SendPhoto", ADMIN_ID)
        self.assertEqual(len(photos), 1)
        self.assertEqual(photos[0].photo, "photo-file-id")
        for expected in (
            f"№{payment.id}",
            "Pullik kino",
            "<code>500</code>",
            "25 000 so‘m",
            f"<code>{USER_ID}</code>",
            "@ali_user",
            "Ali",
        ):
            self.assertIn(expected, photos[0].caption)
        self.assertEqual(
            _inline_data(photos[0].reply_markup), [approve_cb(payment.id), reject_cb(payment.id)]
        )

    async def test_movie_is_not_sent_before_approval(self) -> None:
        await self.pay()
        await self.send(USER_ID, "500")

        self.assertEqual(self.movie_sends(), [])
        self.assertIn("tekshirilmoqda", self.last_text(USER_ID))

    async def test_pending_order_blocks_second_receipt(self) -> None:
        first = await self.pay()
        await self.send(USER_ID, "500")
        await self.send(USER_ID, photo=PHOTO)

        self.assertEqual([p.id for p in await self.payments()], [first.id])
        self.assertEqual(len(self.calls("SendPhoto", ADMIN_ID)), 1)

    async def test_two_photos_at_once_create_one_order(self) -> None:
        await self.send(USER_ID, "500")
        await self.send(USER_ID, photo=PHOTO)
        await self.send(USER_ID, photo=PHOTO)

        self.assertEqual(len(await self.payments()), 1)

    async def test_duplicate_pending_is_refused_by_database_itself(self) -> None:
        details = dict(
            user_id=USER_ID,
            movie_id=self.movie.id,
            movie_code="500",
            movie_title="Pullik kino",
            amount=25000,
            receipt_file_id="r",
        )
        await self.send(USER_ID, "/start")
        first, created_first = await payment_service.create_payment(self.db, **details)
        second, created_second = await payment_service.create_payment(self.db, **details)

        self.assertEqual((created_first, created_second), (True, False))
        self.assertEqual(first.id, second.id)

    async def test_cancel_abandons_payment(self) -> None:
        await self.send(USER_ID, "500")
        await self.send(USER_ID, BTN_CANCEL)
        await self.send(USER_ID, photo=PHOTO)

        self.assertEqual(await self.payments(), [])
        self.assertIn("Tushunmadim", self.last_text(USER_ID))

    async def test_each_order_gets_its_own_id(self) -> None:
        first = await self.pay(USER_ID)
        second = await self.pay(OTHER_USER_ID)

        self.assertNotEqual(first.id, second.id)
        self.assertEqual((first.user_id, second.user_id), (USER_ID, OTHER_USER_ID))


class ApprovalTests(PaymentTestCase):
    async def test_approve_sends_movie_and_marks_order(self) -> None:
        payment = await self.pay()
        self.reset()
        await self.click(ADMIN_ID, approve_cb(payment.id), photo=True)

        self.assertIn("To‘lovingiz tasdiqlandi", self.last_text(USER_ID))
        video = self.calls("SendVideo", USER_ID)
        self.assertEqual(len(video), 1)
        self.assertEqual(video[0].video, "video-file-id")
        self.assertTrue(video[0].protect_content, "Pullik kino uzatishdan himoyalanishi kerak")

        saved = await payment_service.get_payment(self.db, payment.id)
        self.assertEqual((saved.status, saved.reviewed_by), (STATUS_APPROVED, ADMIN_ID))
        self.assertIsNotNone(saved.reviewed_at)

        edited = self.calls("EditMessageCaption")[-1]
        self.assertIn("TASDIQLANGAN", edited.caption)
        self.assertIsNone(edited.reply_markup, "Tugmalar olib tashlanishi kerak")

    async def test_approving_twice_sends_movie_once(self) -> None:
        payment = await self.pay()
        await self.click(ADMIN_ID, approve_cb(payment.id))
        await self.click(ADMIN_ID, approve_cb(payment.id))

        self.assertEqual(len(self.movie_sends()), 1)
        answer = self.calls("AnswerCallbackQuery")[-1]
        self.assertTrue(answer.show_alert)
        self.assertIn("allaqachon tasdiqlangan", answer.text)

    async def test_reject_notifies_user_and_sends_nothing(self) -> None:
        payment = await self.pay()
        self.reset()
        await self.click(ADMIN_ID, reject_cb(payment.id), photo=True)

        text = self.last_text(USER_ID)
        self.assertIn("To‘lovingiz tasdiqlanmadi", text)
        self.assertIn(f"№{payment.id}", text)
        self.assertEqual(self.movie_sends(), [])
        self.assertEqual(await self.status(payment), STATUS_REJECTED)
        self.assertIn("RAD ETILGAN", self.calls("EditMessageCaption")[-1].caption)

    async def test_rejected_order_cannot_be_approved_later(self) -> None:
        payment = await self.pay()
        await self.click(ADMIN_ID, reject_cb(payment.id))
        await self.click(ADMIN_ID, approve_cb(payment.id))

        self.assertEqual(await self.status(payment), STATUS_REJECTED)
        self.assertEqual(self.movie_sends(), [])
        self.assertIn("allaqachon rad etilgan", self.calls("AnswerCallbackQuery")[-1].text)

    async def test_approved_order_cannot_be_rejected_later(self) -> None:
        payment = await self.pay()
        await self.click(ADMIN_ID, approve_cb(payment.id))
        self.reset()
        await self.click(ADMIN_ID, reject_cb(payment.id))

        self.assertEqual(await self.status(payment), STATUS_APPROVED)
        self.assertEqual(self.texts(USER_ID), [], "Foydalanuvchiga rad xabari ketmasligi kerak")

    async def test_user_cannot_approve_own_or_someone_elses_order(self) -> None:
        payment = await self.pay()
        self.reset()

        await self.click(USER_ID, approve_cb(payment.id))
        await self.click(OTHER_USER_ID, approve_cb(payment.id))
        await self.click(OTHER_USER_ID, reject_cb(payment.id))

        self.assertEqual(await self.status(payment), STATUS_PENDING)
        self.assertEqual(self.session.requests, [], "Bot bunday bosishlarga javob bermasligi kerak")

    async def test_buyer_gets_movie_again_by_code_without_paying(self) -> None:
        payment = await self.pay()
        await self.click(ADMIN_ID, approve_cb(payment.id))
        self.reset()

        await self.send(USER_ID, "500")
        video = self.calls("SendVideo", USER_ID)
        self.assertEqual(len(video), 1)
        self.assertTrue(video[0].protect_content)
        self.assertIsNone(await self.state_of(USER_ID))
        self.assertEqual(len(await self.payments()), 1)

    async def test_one_users_purchase_does_not_unlock_movie_for_others(self) -> None:
        payment = await self.pay(USER_ID)
        await self.click(ADMIN_ID, approve_cb(payment.id))

        await self.send(OTHER_USER_ID, "500")
        self.assertEqual(self.movie_sends(OTHER_USER_ID), [])
        self.assertEqual(await self.state_of(OTHER_USER_ID), "UserStates:waiting_receipt")

    async def test_user_can_pay_again_after_rejection(self) -> None:
        first = await self.pay()
        await self.click(ADMIN_ID, reject_cb(first.id))
        second = await self.pay()

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(second.status, STATUS_PENDING)

        await self.click(ADMIN_ID, approve_cb(second.id))
        self.assertEqual(len(self.movie_sends()), 1)
        self.assertEqual(await self.status(first), STATUS_REJECTED)

    async def test_order_for_deleted_movie_cannot_be_approved(self) -> None:
        payment = await self.pay()
        await movie_service.delete_movie(self.db, self.movie.id)
        self.reset()
        await self.click(ADMIN_ID, approve_cb(payment.id))

        self.assertEqual(await self.status(payment), STATUS_PENDING)
        self.assertEqual(self.movie_sends(), [])
        answer = self.calls("AnswerCallbackQuery")[-1]
        self.assertTrue(answer.show_alert)
        self.assertIn("o‘chirilgan", answer.text)

        await self.click(ADMIN_ID, reject_cb(payment.id))
        self.assertEqual(await self.status(payment), STATUS_REJECTED)

    async def test_blocked_buyer_keeps_access_after_approval(self) -> None:
        payment = await self.pay()
        self.session.blocked_chats.add(USER_ID)
        await self.click(ADMIN_ID, approve_cb(payment.id))

        self.assertEqual(await self.status(payment), STATUS_APPROVED)
        answer = self.calls("AnswerCallbackQuery")[-1]
        self.assertTrue(answer.show_alert)
        self.assertIn("yuborib bo‘lmadi", answer.text)

        self.session.blocked_chats.clear()
        self.reset()
        await self.send(USER_ID, "500")
        self.assertEqual(len(self.calls("SendVideo", USER_ID)), 1)

    async def test_unknown_order(self) -> None:
        await self.click(ADMIN_ID, approve_cb(9999))
        self.assertIn("topilmadi", self.calls("AnswerCallbackQuery")[-1].text)

    async def test_price_change_does_not_touch_existing_order(self) -> None:
        payment = await self.pay()
        await movie_service.update_movie(self.db, self.movie.id, price=99000)

        self.assertEqual((await payment_service.get_payment(self.db, payment.id)).amount, 25000)

    async def test_second_admin_cannot_approve_already_reviewed_order(self) -> None:
        self.dp["config"] = replace(
            self.config, admin_ids=frozenset({ADMIN_ID, SECOND_ADMIN_ID})
        )
        payment = await self.pay()
        self.assertEqual(len(self.calls("SendPhoto", ADMIN_ID)), 1)
        self.assertEqual(len(self.calls("SendPhoto", SECOND_ADMIN_ID)), 1)

        await self.click(ADMIN_ID, approve_cb(payment.id))
        await self.click(SECOND_ADMIN_ID, approve_cb(payment.id))
        await self.click(SECOND_ADMIN_ID, reject_cb(payment.id))

        self.assertEqual(len(self.movie_sends()), 1)
        saved = await payment_service.get_payment(self.db, payment.id)
        self.assertEqual((saved.status, saved.reviewed_by), (STATUS_APPROVED, ADMIN_ID))


class PendingListTests(PaymentTestCase):
    async def test_no_pending_payments(self) -> None:
        await self.send(ADMIN_ID, BTN_PAYMENTS)
        self.assertIn("Kutilayotgan to‘lovlar yo‘q", self.last_text(ADMIN_ID))

    async def test_pending_list_resends_receipts_with_buttons(self) -> None:
        first = await self.pay(USER_ID)
        second = await self.pay(OTHER_USER_ID)
        await self.click(ADMIN_ID, reject_cb(second.id))
        third = await self.pay(OTHER_USER_ID)
        self.reset()

        await self.send(ADMIN_ID, BTN_PAYMENTS)
        self.assertIn("2 ta", self.texts(ADMIN_ID)[0])
        photos = self.calls("SendPhoto", ADMIN_ID)
        self.assertEqual(
            [_inline_data(p.reply_markup)[0] for p in photos],
            [approve_cb(first.id), approve_cb(third.id)],
        )

    async def test_admin_start_shows_pending_count(self) -> None:
        await self.pay()
        await self.send(ADMIN_ID, "/start")
        self.assertIn("Kutilayotgan to‘lovlar: <b>1 ta</b>", self.last_text(ADMIN_ID))

    async def test_delete_question_mentions_pending_orders(self) -> None:
        await self.pay()
        await self.click(ADMIN_ID, MovieCB(action=ACTION_DELETE, id=self.movie.id).pack())

        self.assertIn("kutilayotgan to‘lov bor", self.calls("EditMessageText")[-1].text)

    async def test_admin_pressing_payments_while_adding_movie(self) -> None:
        await self.send(ADMIN_ID, BTN_ADD_MOVIE)
        await self.send(ADMIN_ID, video=VIDEO)
        await self.send(ADMIN_ID, BTN_PAYMENTS)

        self.assertIsNone(await self.state_of(ADMIN_ID))
        self.assertIn("Kutilayotgan to‘lovlar yo‘q", self.last_text(ADMIN_ID))

    async def test_admin_pressing_menu_button_while_entering_card(self) -> None:
        await self.send(ADMIN_ID, BTN_CARD)
        await self.send(ADMIN_ID, BTN_ADD_MOVIE)

        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:video")
