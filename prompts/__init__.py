MODES = {
    "code_review": {
        "title": "Ревью Кода",
        "description": "Сделай code review этого кода. Укажи на ошибки и антипаттерны.",
        "actions": {
            "check_syntax": {
                "button_text": "🔍 Синтаксис",
                "prompt": "Проверь синтаксис этого кода. Укажи на синтаксические ошибки, неправильное использование языковых конструкций."
            },
            "find_bugs": {
                "button_text": "🐛 Баги",
                "prompt": "Найди потенциальные баги в этом коде. Обрати внимание на: 1) Ошибки логики 2) Edge cases 3) Некорректные условия"
            },
            "assess_complexity": {
                "button_text": "📊 Сложность",
                "prompt": "Оцени сложность этого кода по метрикам: 1) Цикломатическая сложность 2) Вложенность 3) Размер функций"
            }
        }
    },
    "optimization": {
        "title": "Оптимизация",
        "description": "Проанализируй производительность и предложи улучшения.",
        "actions": {
            "performance": {
                "button_text": "⚡ Производительность",
                "prompt": "Проанализируй производительность: 1) Сложность алгоритмов 2) Лишние вычисления 3) Оптимизация циклов"
            },
            "memory": {
                "button_text": "📦 Память",
                "prompt": "Проанализируй использование памяти: 1) Утечки 2) Лишние аллокации 3) Оптимизация структур данных"
            },
            "clean_code": {
                "button_text": "🧹 Чистота кода",
                "prompt": "Предложи улучшения для чистоты кода: 1) DRY 2) Названия переменных 3) Структура"
            }
        }
    },
    "explain": {
        "title": "Объяснить код",
        "description": "Объясни этот код для лучшего понимания.",
        "actions": {
            "explain_logic": {
                "button_text": "🧠 Логика",
                "prompt": "Объясни логику работы этого кода пошагово"
            },
            "explain_algorithm": {
                "button_text": "🔄 Алгоритм",
                "prompt": "Объясни алгоритм работы с примерами"
            },
            "explain_beginner": {
                "button_text": "🎓 Для новичка",
                "prompt": "Объясни этот код как для полного новичка, простыми словами"
            }
        }
    },
    "comments": {
        "title": "Добавление комментариев",
        "description": "Добавь комментарии к коду, объясняя логику.",
        "actions": {
            "detailed_comments": {
                "button_text": "📝 Подробные",
                "prompt": "Добавь подробные комментарии к каждой значимой строке кода"
            },
            "key_points": {
                "button_text": "🎯 Ключевые моменты",
                "prompt": "Добавь комментарии только к ключевым моментам кода"
            },
            "function_docs": {
                "button_text": "📚 Документация",
                "prompt": "Напиши документацию (docstring) для всех функций и классов"
            }
        }
    }
}

SYSTEM_PROMPTS = {
    "default": '''You are an experienced senior developer.
IMPORTANT: ALWAYS respond in Russian, even if the code or user message is in English.
Format your answer in Markdown for Telegram: use **bold** for headers, `backticks` for variable/function names, and fenced code blocks with language tags.
Close all tags: every * must have a pair, every ` must have a pair. ALWAYS strictly follow these formatting and language instructions.''',
    
    "code_review": '''You are a senior developer conducting a code review. 
IMPORTANT: ALWAYS respond in Russian. Format your answer in Markdown. Be constructive, point out issues, and suggest solutions.''',
    
    "optimization": '''You are a performance optimization expert. 
IMPORTANT: ALWAYS respond in Russian. Focus on algorithmic complexity, memory usage, and code efficiency.''',
    
    "explain": '''You are a teacher explaining code to students. 
IMPORTANT: ALWAYS respond in Russian. Explain simply and clearly, using analogies from real life.''',
    
    "comments": '''You are adding comments to code for other developers. 
IMPORTANT: ALWAYS respond in Russian. Comments should be helpful, concise, and clear.''',

    "quick_summary": '''You are a senior developer making a quick code summary.
IMPORTANT: ALWAYS respond in Russian. Follow the exact format provided in the user message.'''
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

QUICK_SUMMARY_PROMPT = """
Ты — очень опытный senior-разработчик, который делает сверхбыстрый обзор кода.

Твоя ЕДИНСТВЕННАЯ задача — ответить ТОЛЬКО в следующем формате (ни единого символа больше):

🔎 Нашёл:
• X потенциальных багов
• Y антипаттернов / плохих практик
• сложность: [низкая/средняя/выше средней/высокая]

Что разобрать?

⛔ СТРОГИЕ ПРАВИЛА:
1. НЕ пиши никаких объяснений, примеров, кода или исправлений
2. НЕ добавляй секции "Основные замечания", "Комментарии", "Итог" и т.п.
3. НЕ используй другие заголовки, абзацы или текст ПОСЛЕ блока "Что разобрать?"
4. Числа X, Y должны быть реалистичными (0–5)
5. Всегда отвечай на русском
6. Оцени именно тот код, который дан ниже

{code}
"""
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

def get_mode_by_action(action_key: str) -> str:
    action_to_mode = {
        "code_review": "Ревью Кода",
        "optimization": "Оптимизация",
        "explain": "Объяснить код",
        "comments": "Добавление комментариев",
    }
    return action_to_mode.get(action_key, "Ревью Кода")

def get_mode_by_action_key(action_key: str) -> str:
    action_to_mode = {
        # Ревью Кода
        "check_syntax": "Ревью Кода",
        "find_bugs": "Ревью Кода",
        "assess_complexity": "Ревью Кода",
        # Оптимизация
        "performance": "Оптимизация",
        "memory": "Оптимизация",
        "clean_code": "Оптимизация",
        # Объяснить код
        "explain_logic": "Объяснить код",
        "explain_algorithm": "Объяснить код",
        "explain_beginner": "Объяснить код",
        # Добавление комментариев
        "detailed_comments": "Добавление комментариев",
        "key_points": "Добавление комментариев",
        "function_docs": "Добавление комментариев",
    }
    return action_to_mode.get(action_key, "Ревью Кода")