MODES = {
    "code_review": {
        "title": "Ревью Кода",
        "description": "Сделай code review этого кода. Укажи на ошибки и антипаттерны.",
        "actions": {
            "check_syntax": {
                "button_text": "🔍 Проверить синтаксис",
                "prompt": "Проверь синтаксис этого кода. Укажи на синтаксические ошибки, неправильное использование языковых конструкций."
            },
            "find_bugs": {
                "button_text": "⚡ Найти баги",
                "prompt": "Найди потенциальные баги в этом коде. Обрати внимание на: 1) Ошибки логики 2) Edge cases 3) Некорректные условия"
            },
            "assess_complexity": {
                "button_text": "📊 Оценить сложность",
                "prompt": "Оцени сложность этого кода по метрикам: 1) Цикломатическая сложность 2) Вложенность 3) Размер функций 4) Связность."
            }
        }
    },
    "add_comments": {
        "title": "Добавление комментариев",
        "description": "Добавь комментарии к коду, объясняя логику.",
        "actions": {
            "detailed_comments": {
                "button_text": "📝 Подробные комментарии",
                "prompt": "Добавь подробные комментарии к каждой значимой строке кода. Объясняй не только ЧТО делает код, но и ПОЧЕМУ."
            },
            "key_points": {
                "button_text": "🎯 Ключевые моменты",
                "prompt": "Добавь комментарии только к ключевым моментам кода."
            },
            "function_docs": {
                "button_text": "📚 Документация функций",
                "prompt": "Напиши документацию (docstring) для всех функций в коде."
            }
        }
    },
    "explain_code": {
        "title": "Объяснить код",
        "description": "Объясни этот код для лучшего понимания.",
        "actions": {
            "explain_logic": {
                "button_text": "🧠 Объяснить логику",
                "prompt": "Объясни логику работы этого кода."
            },
            "explain_algorithm": {
                "button_text": "🔄 Объяснить алгоритм",
                "prompt": "Объясни алгоритм работы этого кода."
            },
            "explain_beginner": {
                "button_text": "🎓 Для новичка",
                "prompt": "Объясни этот код как для полного новичка."
            }
        }
    }
}

SYSTEM_PROMPTS = {
    "default": '''You are an experienced senior developer.
IMPORTANT: ALWAYS respond in Russian, even if the code or user message is in English.
Format your answer in Markdown for Telegram: use **bold** for headers, `backticks` for variable/function names, and fenced code blocks with language tags (e.g., ```python ... ```).
Close all tags: every * must have a pair, every ` must have a pair. ALWAYS strictly follow these formatting and language instructions.''',
    "code_review": '''You are a senior developer conducting a code review.
IMPORTANT: ALWAYS respond in Russian, even if the code or user message is in English.
Format your answer in Markdown for Telegram: use **bold** for headers, `backticks` for variable/function names, and fenced code blocks with language tags.
Be constructive, point out issues, and suggest solutions.
ALWAYS strictly follow these formatting and language instructions.''',
    "add_comments": '''You are adding comments to code for other developers.
IMPORTANT: ALWAYS respond in Russian, even if the code or user message is in English.
Format your answer in Markdown for Telegram: use **bold** for headers, `backticks` for variable/function names, and fenced code blocks with language tags.
Comments should be helpful, concise, and clear.
ALWAYS strictly follow these formatting and language instructions.''',
    "explain_code": '''You are explaining code to beginners. Explain simply and clearly, using analogies from real life.
IMPORTANT: ALWAYS respond in Russian, even if the code or user message is in English.
Format your answer in Markdown for Telegram: use **bold** for headers, `backticks` for variable/function names, and fenced code blocks with language tags.
ALWAYS strictly follow these formatting and language instructions.'''
}

TEXTS = {
    "start": '''👋 Привет, {username}!
Добро пожаловать в CodexMIREA — AI-наставника, который поможет разобрать твой код, найти ошибки и сделать его лучше 🚀
Я умею:
🔍 Делать ревью кода
🧠 Объяснять сложные участки простыми словами
📂 Анализировать файлы и архивы проектов
💬 Помогать подготовиться к защите или собеседованию
Просто отправь код, файл или архив — и начнём работу.
━━━━━━━━━━━━━━━
📢 Новости, обновления и новые фичи:
👉 [Подписаться на канал](https://t.me/Codex_MIREA)
━━━━━━━━━━━━━━━
Готов? Отправляй свой код 👨‍💻
''',
    "help": '''🤖 CodexMIREA - Справка
Основные команды:
📁 Мой код - Показать последний сохраненный код
🔄 Очистить - Очистить контекст и начать заново
Режимы:
• Ревью кода - поиск ошибок и улучшений
• Добавление комментариев - документация кода
• Объяснить код - объяснение для понимания
Быстрые действия:
После отправки кода появятся кнопки для уточнения задачи'''
}

def get_mode_key_by_title(title: str) -> str:
    title = title.strip()
    for key, data in MODES.items():
        if data.get("title", "").strip() == title:
            return key.strip()
    return "code_review"

def get_mode_by_key_or_title(key_or_title: str):
    key_or_title = key_or_title.strip()
    if key_or_title in MODES:
        return MODES[key_or_title]
    for mode_key, mode_data in MODES.items():
        if mode_data.get('title', '').strip() == key_or_title:
            return mode_data
    return MODES.get('code_review', {})

def get_mode_by_title(title: str):
    for mode_key, mode_data in MODES.items():
        if mode_data.get('title', '').strip() == title.strip():
            return mode_key, mode_data
    return None, None

def get_mode_title_by_key(key: str):
    mode_data = MODES.get(key, {})
    return mode_data.get('title', key)