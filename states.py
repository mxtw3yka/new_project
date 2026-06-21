from aiogram.fsm.state import State, StatesGroup


class UserState(StatesGroup):
    waiting_for_code = State()
    waiting_for_action = State()
    waiting_for_feedback = State()
    waiting_for_file = State()
    waiting_for_defense_answer = State()