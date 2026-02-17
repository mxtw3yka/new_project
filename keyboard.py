from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
import prompts

def get_mode_names():
    """Возвращает список названий режимов для кнопок"""
    return [mode_data.get('title', mode_key) for mode_key, mode_data in prompts.MODES.items()]

# Создаем основную клавиатуру
kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text='Ревью Кода'), KeyboardButton(text='Добавление комментариев')],
        [KeyboardButton(text='Объяснить код')],
        [KeyboardButton(text='📁 Мой код'), KeyboardButton(text='❓ Помощь')]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)
upload_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text='📎 Загрузить файл')]
    ],
    resize_keyboard=True,
    one_time_keyboard=True
)
def create_quick_actions_keyboard(mode: str) -> InlineKeyboardMarkup:
    """Создает клавиатуру быстрых действий на основе данных из prompts"""
    # Находим данные режима по названию или ключу
    mode_data = prompts.get_mode_by_key_or_title(mode)
    actions = mode_data.get('actions', {})
    
    if not actions:
        return None
    
    keyboard = []
    for action_key, action_data in actions.items():
        keyboard.append([
            InlineKeyboardButton(
                text=action_data.get('button_text', action_key),
                callback_data=f"quick_{action_key}"
            )
        ])
    
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def create_feedback_keyboard(message_id: int = None) -> InlineKeyboardMarkup:
    """Создает кнопки обратной связи"""
    # Если message_id не передан, создаем кнопки без него
    if message_id is None:
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="👍", callback_data="feedback_good"),
            InlineKeyboardButton(text="👎", callback_data="feedback_bad")
        ]])
    
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="👍", callback_data=f"feedback_good_{message_id}"),
        InlineKeyboardButton(text="👎", callback_data=f"feedback_bad_{message_id}")
    ]])