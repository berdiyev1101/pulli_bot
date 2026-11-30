"""Foydalanuvchi holatlari (FSM)."""

from aiogram.fsm.state import State, StatesGroup


class UserStates(StatesGroup):
    waiting_code = State()
    waiting_receipt = State()
