"""Admin holatlari (FSM)."""

from aiogram.fsm.state import State, StatesGroup


class AddMovie(StatesGroup):
    """Kino qo'shish bosqichlari."""

    video = State()
    title = State()
    description = State()
    code = State()
    type = State()
    price = State()
    confirm = State()


class EditMovie(StatesGroup):
    """Kinoni tahrirlash: avval kod so'raladi, keyin tanlangan maydon."""

    ask_code = State()
    title = State()
    description = State()
    code = State()
    file = State()
    price = State()


class DeleteMovie(StatesGroup):
    ask_code = State()


class CardSettings(StatesGroup):
    """To'lov kartasini kiritish: avval raqam, keyin karta egasi."""

    number = State()
    holder = State()


class ChannelStates(StatesGroup):
    """Majburiy obuna kanalini qo'shish yoki almashtirish."""

    add = State()
    replace = State()
