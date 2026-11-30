"""4-bosqich testlari: admin paneli — kino qo'shish, ro'yxat, tahrirlash, o'chirish."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

from keyboards.admin import (
    ACTION_DELETE,
    ACTION_DELETE_OK,
    ACTION_EDIT,
    ACTION_SEND,
    ACTION_VIEW,
    BTN_ADD_MOVIE,
    BTN_ALL_MOVIES,
    BTN_CARD,
    BTN_CHANNELS,
    BTN_DELETE_MOVIE,
    BTN_EDIT_MOVIE,
    BTN_EMPTY,
    BTN_PAYMENTS,
    BTN_SKIP,
    BTN_STATS,
    BTN_USERS,
    CB_ADD_CANCEL,
    CB_ADD_CONFIRM,
    CB_ADD_FREE,
    CB_ADD_PAID,
    FIELD_CODE,
    FIELD_DESCRIPTION,
    FIELD_FILE,
    FIELD_FREE,
    FIELD_PRICE,
    FIELD_TITLE,
    EditFieldCB,
    MovieCB,
    MovieListCB,
)
from keyboards.user import BTN_CANCEL, BTN_ENTER_CODE
from services import movie_service
from tests.fake_telegram import (
    ADMIN_ID,
    MKV_DOCUMENT,
    PDF_DOCUMENT,
    PHOTO,
    USER_ID,
    VIDEO,
    BotTestCase,
)


def _reply_buttons(markup: ReplyKeyboardMarkup) -> list[str]:
    return [b.text for row in markup.keyboard for b in row]


def _inline_texts(markup: InlineKeyboardMarkup) -> list[str]:
    return [b.text for row in markup.inline_keyboard for b in row]


def _inline_data(markup: InlineKeyboardMarkup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row]


class AdminTestCase(BotTestCase):
    async def movie_count(self) -> int:
        return (await movie_service.count_movies(self.db)).total

    async def fill_add_form(
        self,
        *,
        title: str = "Yulduzlar jangi",
        description: str | None = "Fantastik jangari",
        code: str = "125",
    ) -> None:
        """Kino qo'shishning tur tanlashgacha bo'lgan qismini bajaradi."""
        await self.send(ADMIN_ID, BTN_ADD_MOVIE)
        await self.send(ADMIN_ID, video=VIDEO)
        await self.send(ADMIN_ID, title)
        await self.send(ADMIN_ID, description if description is not None else BTN_SKIP)
        await self.send(ADMIN_ID, code)


class AdminAccessTests(AdminTestCase):
    async def test_admin_start_shows_admin_menu(self) -> None:
        await self.send(ADMIN_ID, "/start")

        message = self.last_message(ADMIN_ID)
        self.assertIn("Admin paneli", message.text)
        self.assertEqual(
            _reply_buttons(message.reply_markup),
            [
                BTN_ADD_MOVIE,
                BTN_ALL_MOVIES,
                BTN_EDIT_MOVIE,
                BTN_DELETE_MOVIE,
                BTN_PAYMENTS,
                BTN_CARD,
                BTN_CHANNELS,
                BTN_USERS,
                BTN_STATS,
            ],
        )

    async def test_user_start_never_shows_admin_menu(self) -> None:
        await self.send(USER_ID, "/start")

        message = self.last_message(USER_ID)
        self.assertNotIn("Admin paneli", message.text)
        self.assertNotIn(BTN_ADD_MOVIE, _reply_buttons(message.reply_markup))

    async def test_user_cannot_start_adding_movie(self) -> None:
        await self.send(USER_ID, BTN_ADD_MOVIE)
        await self.send(USER_ID, video=VIDEO)

        self.assertIsNone(await self.state_of(USER_ID))
        self.assertNotIn("Yangi kino", " ".join(self.texts(USER_ID)))
        self.assertEqual(await self.movie_count(), 0)

    async def test_user_cannot_use_admin_buttons(self) -> None:
        movie = await self.add_movie("125", "Asl nom")

        for data in (
            MovieCB(action=ACTION_DELETE_OK, id=movie.id).pack(),
            MovieCB(action=ACTION_DELETE, id=movie.id).pack(),
            MovieCB(action=ACTION_EDIT, id=movie.id).pack(),
            MovieCB(action=ACTION_VIEW, id=movie.id).pack(),
            EditFieldCB(field=FIELD_FREE, id=movie.id).pack(),
            EditFieldCB(field=FIELD_TITLE, id=movie.id).pack(),
            MovieListCB(page=0).pack(),
            CB_ADD_CONFIRM,
        ):
            await self.click(USER_ID, data)

        self.assertEqual(self.session.requests, [], "Bot oddiy foydalanuvchiga javob bermasligi kerak")
        self.assertIsNone(await self.state_of(USER_ID))
        self.assertEqual((await movie_service.get_movie(self.db, movie.id)).title, "Asl nom")

    async def test_user_cannot_see_paid_video_through_admin_send_button(self) -> None:
        movie = await self.add_movie("500", is_paid=True, price=25000)
        await self.click(USER_ID, MovieCB(action=ACTION_SEND, id=movie.id).pack())

        self.assertEqual(self.calls("SendVideo"), [])


class AddMovieTests(AdminTestCase):
    async def test_add_free_movie_full_flow(self) -> None:
        await self.fill_add_form()
        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:type")
        self.assertEqual(
            _inline_data(self.last_message(ADMIN_ID).reply_markup), [CB_ADD_FREE, CB_ADD_PAID]
        )

        await self.click(ADMIN_ID, CB_ADD_FREE)
        preview = self.calls("SendVideo", ADMIN_ID)[-1]
        self.assertEqual(preview.video, "new-video-id")
        for expected in ("Yulduzlar jangi", "Fantastik jangari", "125", "Bepul"):
            self.assertIn(expected, preview.caption)
        self.assertEqual(_inline_data(preview.reply_markup), [CB_ADD_CONFIRM, CB_ADD_CANCEL])
        self.assertEqual(await self.movie_count(), 0, "Tasdiqlashdan oldin saqlanmasligi kerak")

        await self.click(ADMIN_ID, CB_ADD_CONFIRM)
        movie = await movie_service.get_movie_by_code(self.db, "125")
        self.assertEqual(
            (movie.title, movie.description, movie.file_id, movie.file_type, movie.is_paid, movie.price),
            ("Yulduzlar jangi", "Fantastik jangari", "new-video-id", "video", False, 0),
        )
        self.assertIn("saqlandi", self.last_text(ADMIN_ID))
        self.assertIn(BTN_ADD_MOVIE, _reply_buttons(self.last_message(ADMIN_ID).reply_markup))
        self.assertIsNone(await self.state_of(ADMIN_ID))

    async def test_add_paid_movie_asks_price_and_saves_it(self) -> None:
        await self.fill_add_form(code="500")
        await self.click(ADMIN_ID, CB_ADD_PAID)
        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:price")
        self.assertIn("narxini", self.last_text(ADMIN_ID))

        await self.send(ADMIN_ID, "25 000")
        preview = self.calls("SendVideo", ADMIN_ID)[-1]
        self.assertIn("Pullik", preview.caption)
        self.assertIn("25 000 so‘m", preview.caption)
        self.assertEqual(await self.movie_count(), 0)

        await self.click(ADMIN_ID, CB_ADD_CONFIRM)
        movie = await movie_service.get_movie_by_code(self.db, "500")
        self.assertEqual((movie.is_paid, movie.price), (True, 25000))

    async def test_cancel_button_on_preview_saves_nothing(self) -> None:
        await self.fill_add_form()
        await self.click(ADMIN_ID, CB_ADD_FREE)
        await self.click(ADMIN_ID, CB_ADD_CANCEL)

        self.assertEqual(await self.movie_count(), 0)
        self.assertIsNone(await self.state_of(ADMIN_ID))
        self.assertIn("saqlanmadi", self.last_text(ADMIN_ID))

    async def test_cancel_text_button_stops_flow(self) -> None:
        await self.send(ADMIN_ID, BTN_ADD_MOVIE)
        await self.send(ADMIN_ID, video=VIDEO)
        await self.send(ADMIN_ID, BTN_CANCEL)

        self.assertIsNone(await self.state_of(ADMIN_ID))
        self.assertIn(BTN_ADD_MOVIE, _reply_buttons(self.last_message(ADMIN_ID).reply_markup))

    async def test_description_can_be_skipped(self) -> None:
        await self.fill_add_form(description=None)
        await self.click(ADMIN_ID, CB_ADD_FREE)
        await self.click(ADMIN_ID, CB_ADD_CONFIRM)

        self.assertEqual((await movie_service.get_movie_by_code(self.db, "125")).description, "")

    async def test_duplicate_code_is_rejected(self) -> None:
        await self.add_movie("125", "Eski kino")
        await self.fill_add_form(code="125")

        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:code")
        self.assertIn("band", self.last_text(ADMIN_ID))
        self.assertIn("Eski kino", self.last_text(ADMIN_ID))

        await self.send(ADMIN_ID, "126")
        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:type")

    async def test_duplicate_code_differs_only_by_case(self) -> None:
        await self.add_movie("AB12")
        await self.fill_add_form(code="ab12")
        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:code")

    async def test_code_taken_between_preview_and_confirm(self) -> None:
        await self.fill_add_form(code="125")
        await self.click(ADMIN_ID, CB_ADD_FREE)
        await self.add_movie("125", "Boshqa kino")

        await self.click(ADMIN_ID, CB_ADD_CONFIRM)
        self.assertEqual(await self.movie_count(), 1)
        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:code")

    async def test_text_or_photo_instead_of_video_is_rejected(self) -> None:
        await self.send(ADMIN_ID, BTN_ADD_MOVIE)
        await self.send(ADMIN_ID, "bu video emas")
        await self.send(ADMIN_ID, photo=PHOTO)
        await self.send(ADMIN_ID, document=PDF_DOCUMENT)

        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:video")
        self.assertIn("video emas", self.last_text(ADMIN_ID))

    async def test_video_file_document_is_accepted(self) -> None:
        await self.send(ADMIN_ID, BTN_ADD_MOVIE)
        await self.send(ADMIN_ID, document=MKV_DOCUMENT)
        await self.send(ADMIN_ID, "Fayl kino")
        await self.send(ADMIN_ID, BTN_SKIP)
        await self.send(ADMIN_ID, "77")
        await self.click(ADMIN_ID, CB_ADD_FREE)

        self.assertEqual(self.calls("SendDocument", ADMIN_ID)[-1].document, "mkv-doc-id")
        await self.click(ADMIN_ID, CB_ADD_CONFIRM)
        movie = await movie_service.get_movie_by_code(self.db, "77")
        self.assertEqual((movie.file_id, movie.file_type), ("mkv-doc-id", "document"))

    async def test_invalid_inputs_keep_the_same_step(self) -> None:
        await self.send(ADMIN_ID, BTN_ADD_MOVIE)
        await self.send(ADMIN_ID, video=VIDEO)
        await self.send(ADMIN_ID, "x" * 101)
        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:title")

        await self.send(ADMIN_ID, "Yaxshi nom")
        await self.send(ADMIN_ID, "y" * 601)
        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:description")

        await self.send(ADMIN_ID, BTN_SKIP)
        await self.send(ADMIN_ID, "kod bo'sh joy bilan")
        self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:code")

        await self.send(ADMIN_ID, "9")
        await self.click(ADMIN_ID, CB_ADD_PAID)
        for bad_price in ("abc", "0", "-500", "", "999999999999"):
            await self.send(ADMIN_ID, bad_price)
            self.assertEqual(await self.state_of(ADMIN_ID), "AddMovie:price", bad_price)
        self.assertEqual(await self.movie_count(), 0)

    async def test_price_formats(self) -> None:
        for text, expected in (
            ("25000", 25000),
            ("25 000", 25000),
            ("25.000", 25000),
            ("25,000 so‘m", 25000),
            ("15000 sum", 15000),
        ):
            self.assertEqual(movie_service.parse_price(text), expected, text)

    async def test_stale_confirm_button_does_nothing(self) -> None:
        await self.click(ADMIN_ID, CB_ADD_CONFIRM)

        answer = self.calls("AnswerCallbackQuery")[-1]
        self.assertTrue(answer.show_alert)
        self.assertIn("eskirgan", answer.text)
        self.assertEqual(await self.movie_count(), 0)

    async def test_confirm_twice_saves_once(self) -> None:
        await self.fill_add_form()
        await self.click(ADMIN_ID, CB_ADD_FREE)
        await self.click(ADMIN_ID, CB_ADD_CONFIRM)
        await self.click(ADMIN_ID, CB_ADD_CONFIRM)

        self.assertEqual(await self.movie_count(), 1)

    async def test_user_gets_movie_added_by_admin(self) -> None:
        await self.fill_add_form(code="125")
        await self.click(ADMIN_ID, CB_ADD_FREE)
        await self.click(ADMIN_ID, CB_ADD_CONFIRM)
        self.reset()

        await self.send(USER_ID, "125")
        video = self.calls("SendVideo", USER_ID)
        self.assertEqual(len(video), 1)
        self.assertEqual(video[0].video, "new-video-id")
        self.assertIn(BTN_ENTER_CODE, _reply_buttons(video[0].reply_markup))


class MovieListTests(AdminTestCase):
    async def test_empty_list(self) -> None:
        await self.send(ADMIN_ID, BTN_ALL_MOVIES)
        self.assertIn("birorta ham kino qo‘shilmagan", self.last_text(ADMIN_ID))

    async def test_list_shows_counts_and_movies(self) -> None:
        await self.add_movie("1", "Bepul kino")
        await self.add_movie("2", "Pullik kino", is_paid=True, price=10000)
        await self.send(ADMIN_ID, BTN_ALL_MOVIES)

        message = self.last_message(ADMIN_ID)
        self.assertIn("Jami: <b>2</b>", message.text)
        self.assertIn("Bepul: <b>1</b>", message.text)
        self.assertIn("Pullik: <b>1</b>", message.text)
        self.assertEqual(
            _inline_texts(message.reply_markup), ["💰 2 · Pullik kino", "🆓 1 · Bepul kino"]
        )

    async def test_pagination(self) -> None:
        for number in range(1, 11):
            await self.add_movie(str(number), f"Kino {number}")
        await self.send(ADMIN_ID, BTN_ALL_MOVIES)

        first = self.last_message(ADMIN_ID).reply_markup
        self.assertEqual(len(first.inline_keyboard), 9, "8 ta kino + sahifalash qatori")
        self.assertEqual(_inline_texts(first)[-2:], ["1 / 2", "▶️"])

        await self.click(ADMIN_ID, MovieListCB(page=1).pack())
        second = self.calls("EditMessageText")[-1].reply_markup
        self.assertEqual(_inline_texts(second), ["🆓 2 · Kino 2", "🆓 1 · Kino 1", "◀️", "2 / 2"])

    async def test_card_shows_details_and_actions(self) -> None:
        movie = await self.add_movie("500", "Pullik kino", is_paid=True, price=25000)
        await self.click(ADMIN_ID, MovieCB(action=ACTION_VIEW, id=movie.id).pack())

        card = self.calls("EditMessageText")[-1]
        for expected in ("Pullik kino", "500", "25 000 so‘m", "Ko‘rishlar: 0"):
            self.assertIn(expected, card.text)
        self.assertEqual(len(_inline_data(card.reply_markup)), 4)

    async def test_send_button_sends_video_to_admin(self) -> None:
        movie = await self.add_movie("500", is_paid=True, price=25000)
        await self.click(ADMIN_ID, MovieCB(action=ACTION_SEND, id=movie.id).pack())

        self.assertEqual(len(self.calls("SendVideo", ADMIN_ID)), 1)

    async def test_admin_can_check_movie_by_code_and_keeps_admin_menu(self) -> None:
        await self.add_movie("500", is_paid=True, price=25000)
        await self.send(ADMIN_ID, "500")

        video = self.calls("SendVideo", ADMIN_ID)
        self.assertEqual(len(video), 1)
        self.assertIn(BTN_ADD_MOVIE, _reply_buttons(video[0].reply_markup))
        self.assertEqual(await self.db.fetchval("SELECT views FROM movies WHERE code = '500'"), 0)

    async def test_card_of_deleted_movie_shows_alert(self) -> None:
        await self.click(ADMIN_ID, MovieCB(action=ACTION_VIEW, id=999).pack())

        answer = self.calls("AnswerCallbackQuery")[-1]
        self.assertTrue(answer.show_alert)
        self.assertIn("topilmadi", answer.text)


class EditMovieTests(AdminTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.movie = await self.add_movie("125", "Eski nom", description="Eski ma'lumot")

    async def current(self) -> movie_service.Movie:
        return await movie_service.get_movie(self.db, self.movie.id)

    async def choose(self, field: str) -> None:
        await self.click(ADMIN_ID, EditFieldCB(field=field, id=self.movie.id).pack())

    async def test_edit_entry_by_code_opens_edit_menu(self) -> None:
        await self.send(ADMIN_ID, BTN_EDIT_MOVIE)
        self.assertEqual(await self.state_of(ADMIN_ID), "EditMovie:ask_code")

        await self.send(ADMIN_ID, "999")
        self.assertIn("topilmadi", self.last_text(ADMIN_ID))
        self.assertEqual(await self.state_of(ADMIN_ID), "EditMovie:ask_code")

        await self.send(ADMIN_ID, "125")
        message = self.last_message(ADMIN_ID)
        self.assertIn("Eski nom", message.text)
        self.assertIn(
            EditFieldCB(field=FIELD_TITLE, id=self.movie.id).pack(),
            _inline_data(message.reply_markup),
        )
        self.assertIsNone(await self.state_of(ADMIN_ID))

    async def test_edit_title(self) -> None:
        await self.choose(FIELD_TITLE)
        await self.send(ADMIN_ID, "Yangi   nom")

        self.assertEqual((await self.current()).title, "Yangi nom")
        self.assertIsNone(await self.state_of(ADMIN_ID))
        self.assertIn("Yangi nom", self.last_text(ADMIN_ID))

    async def test_edit_description_and_clear_it(self) -> None:
        await self.choose(FIELD_DESCRIPTION)
        await self.send(ADMIN_ID, "Yangi ma'lumot")
        self.assertEqual((await self.current()).description, "Yangi ma'lumot")

        await self.choose(FIELD_DESCRIPTION)
        await self.send(ADMIN_ID, BTN_EMPTY)
        self.assertEqual((await self.current()).description, "")

    async def test_edit_code(self) -> None:
        await self.choose(FIELD_CODE)
        await self.send(ADMIN_ID, "777")

        self.assertEqual((await self.current()).code, "777")
        self.assertIsNone(await movie_service.get_movie_by_code(self.db, "125"))

    async def test_edit_code_to_taken_code_is_rejected(self) -> None:
        await self.add_movie("200", "Boshqa kino")
        await self.choose(FIELD_CODE)
        await self.send(ADMIN_ID, "200")

        self.assertEqual((await self.current()).code, "125")
        self.assertEqual(await self.state_of(ADMIN_ID), "EditMovie:code")
        self.assertIn("boshqa kinoga berilgan", self.last_text(ADMIN_ID))

    async def test_replace_video(self) -> None:
        await self.choose(FIELD_FILE)
        await self.send(ADMIN_ID, "matn")
        self.assertEqual(await self.state_of(ADMIN_ID), "EditMovie:file")

        await self.send(ADMIN_ID, document=MKV_DOCUMENT)
        movie = await self.current()
        self.assertEqual((movie.file_id, movie.file_type), ("mkv-doc-id", "document"))

    async def test_make_paid_then_change_price_then_make_free(self) -> None:
        await self.choose(FIELD_PRICE)
        await self.send(ADMIN_ID, "abc")
        self.assertFalse((await self.current()).is_paid)

        await self.send(ADMIN_ID, "30000")
        movie = await self.current()
        self.assertEqual((movie.is_paid, movie.price), (True, 30000))

        await self.choose(FIELD_PRICE)
        await self.send(ADMIN_ID, "45 000")
        self.assertEqual((await self.current()).price, 45000)

        await self.choose(FIELD_FREE)
        movie = await self.current()
        self.assertEqual((movie.is_paid, movie.price), (False, 0))

    async def test_editing_movie_deleted_meanwhile(self) -> None:
        await self.choose(FIELD_TITLE)
        await movie_service.delete_movie(self.db, self.movie.id)
        await self.send(ADMIN_ID, "Yangi nom")

        self.assertIn("topilmadi", self.last_text(ADMIN_ID))
        self.assertIsNone(await self.state_of(ADMIN_ID))

    async def test_menu_button_interrupts_editing(self) -> None:
        await self.choose(FIELD_TITLE)
        await self.send(ADMIN_ID, BTN_ALL_MOVIES)

        self.assertIsNone(await self.state_of(ADMIN_ID))
        self.assertEqual((await self.current()).title, "Eski nom")


class DeleteMovieTests(AdminTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.movie = await self.add_movie("125", "O'chiriladigan kino")

    async def test_delete_by_code_requires_confirmation(self) -> None:
        await self.send(ADMIN_ID, BTN_DELETE_MOVIE)
        await self.send(ADMIN_ID, "125")

        question = self.last_message(ADMIN_ID)
        self.assertIn("Rostdan ham", question.text)
        self.assertEqual(await self.movie_count(), 1, "Tasdiqlashsiz o'chirilmasligi kerak")

        await self.click(ADMIN_ID, _inline_data(question.reply_markup)[0])
        self.assertEqual(await self.movie_count(), 0)
        self.assertIn("o‘chirildi", self.calls("EditMessageText")[-1].text)

    async def test_answering_no_keeps_movie(self) -> None:
        await self.send(ADMIN_ID, BTN_DELETE_MOVIE)
        await self.send(ADMIN_ID, "125")
        await self.click(ADMIN_ID, _inline_data(self.last_message(ADMIN_ID).reply_markup)[1])

        self.assertEqual(await self.movie_count(), 1)

    async def test_deleted_code_can_be_reused_and_user_no_longer_finds_old_movie(self) -> None:
        await self.click(ADMIN_ID, MovieCB(action=ACTION_DELETE_OK, id=self.movie.id).pack())
        await self.send(USER_ID, "125")
        self.assertIn("topilmadi", self.last_text(USER_ID))

        await self.add_movie("125", "Yangi kino")
        self.assertEqual(await self.movie_count(), 1)

    async def test_delete_twice_is_safe(self) -> None:
        data = MovieCB(action=ACTION_DELETE_OK, id=self.movie.id).pack()
        await self.click(ADMIN_ID, data)
        await self.click(ADMIN_ID, data)

        self.assertTrue(self.calls("AnswerCallbackQuery")[-1].show_alert)

    async def test_no_movies_to_edit_or_delete(self) -> None:
        await movie_service.delete_movie(self.db, self.movie.id)
        await self.send(ADMIN_ID, BTN_DELETE_MOVIE)
        self.assertIsNone(await self.state_of(ADMIN_ID))

        await self.send(ADMIN_ID, BTN_EDIT_MOVIE)
        self.assertIsNone(await self.state_of(ADMIN_ID))
