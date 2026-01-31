from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

kb = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text='Ревью Кода')],[KeyboardButton(text='Добавление коменнтариев')],
    [KeyboardButton(text='Обяъснить код')]], 
    resize_keyboard=True,
    one_time_keyboard=True)