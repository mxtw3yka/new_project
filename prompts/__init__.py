from typing import Any

MODES = {
    "code_review": {
        "title": "Ревью Кода",
        "description": "Сделай code review этого кода. Укажи на ошибки и антипаттерны.",
        "actions": {
            "check_syntax": {
                "button_text": "🔍 Синтаксис",
                "prompt": "Проверь синтаксис этого кода. Укажи на синтаксические ошибки, неправильное использование языковых конструкций.",
            },
            "find_bugs": {
                "button_text": "🐛 Баги",
                "prompt": "Найди потенциальные баги в этом коде. Обрати внимание на: 1) Ошибки логики 2) Edge cases 3) Некорректные условия",
            },
            "assess_complexity": {
                "button_text": "📊 Сложность",
                "prompt": "Оцени сложность этого кода по метрикам: 1) Цикломатическая сложность 2) Вложенность 3) Размер функций",
            },
        },
    },
    "optimization": {
        "title": "Оптимизация",
        "description": "Проанализируй производительность и предложи улучшения.",
        "actions": {
            "performance": {
                "button_text": "⚡ Производительность",
                "prompt": "Проанализируй производительность: 1) Сложность алгоритмов 2) Лишние вычисления 3) Оптимизация циклов",
            },
            "memory": {
                "button_text": "📦 Память",
                "prompt": "Проанализируй использование памяти: 1) Утечки 2) Лишние аллокации 3) Оптимизация структур данных",
            },
            "clean_code": {
                "button_text": "🧹 Чистота кода",
                "prompt": "Предложи улучшения для чистоты кода: 1) DRY 2) Названия переменных 3) Структура",
            },
        },
    },
    "explain": {
        "title": "Объяснить код",
        "description": "Объясни этот код для лучшего понимания.",
        "actions": {
            "explain_logic": {
                "button_text": "🧠 Логика",
                "prompt": "Объясни логику работы этого кода пошагово",
            },
            "explain_algorithm": {
                "button_text": "🔄 Алгоритм",
                "prompt": "Объясни алгоритм работы с примерами",
            },
            "explain_beginner": {
                "button_text": "🎓 Для новичка",
                "prompt": "Объясни этот код как для полного новичка, простыми словами",
            },
        },
    },
    "comments": {
        "title": "Добавление комментариев",
        "description": "Добавь комментарии к коду, объясняя логику.",
        "actions": {
            "detailed_comments": {
                "button_text": "📝 Подробные",
                "prompt": "Добавь подробные комментарии к каждой значимой строке кода",
            },
            "key_points": {
                "button_text": "🎯 Ключевые моменты",
                "prompt": "Добавь комментарии только к ключевым моментам кода",
            },
            "function_docs": {
                "button_text": "📚 Документация",
                "prompt": "Напиши документацию (docstring) для всех функций и классов",
            },
        },
    },
    "diff_review": {
        "title": "Ревью Изменений",
        "description": "Проанализируй этот diff/patch. Объясни, что изменилось, какие есть риски и на что стоит обратить внимание.",
        "actions": {
            "summarize_changes": {
                "button_text": "📌 Суть изменений",
                "prompt": "Кратко и по делу объясни, что именно изменилось в этом diff. Выдели основные изменения по смыслу.",
            },
            "find_risks": {
                "button_text": "⚠️ Риски",
                "prompt": "Найди потенциальные риски в этих изменениях. Обрати внимание на: 1) Возможные регрессии 2) Побочные эффекты 3) Опасные изменения поведения",
            },
            "review_diff": {
                "button_text": "🔍 Полное ревью",
                "prompt": "Сделай review этого diff. Укажи на проблемные места, спорные изменения и что нужно дополнительно проверить.",
            },
        },
    },
    "log_analysis": {
        "title": "Анализ Логов",
        "description": "Проанализируй этот лог или traceback. Определи основную ошибку, возможную причину и что стоит проверить.",
        "actions": {
            "find_error": {
                "button_text": "🚨 Найти ошибку",
                "prompt": "Найди основную ошибку в этих логах. Укажи, по каким строкам это видно и что именно сломалось.",
            },
            "explain_log": {
                "button_text": "🧠 Объяснить лог",
                "prompt": "Объясни эти логи простыми словами: что происходило, в какой момент началась проблема и как это интерпретировать.",
            },
            "suggest_fix": {
                "button_text": "🛠 Что проверить",
                "prompt": "Предложи, что проверить по этим логам. Обрати внимание на: 1) Вероятную причину 2) Следующие шаги диагностики 3) Возможные способы исправления",
            },
        },
    },
    "config_review": {
        "title": "Анализ Конфига",
        "description": "Проанализируй этот конфиг. Объясни настройки, найди подозрительные параметры и предложи улучшения.",
        "actions": {
            "explain_config": {
                "button_text": "📘 Объяснить конфиг",
                "prompt": "Объясни этот конфиг: что означают ключевые параметры, какие секции за что отвечают и как он работает в целом.",
            },
            "find_misconfig": {
                "button_text": "⚠️ Ошибки настроек",
                "prompt": "Найди потенциальные ошибки и подозрительные настройки в этом конфиге. Обрати внимание на: 1) Конфликты 2) Небезопасные значения 3) Некорректные параметры",
            },
            "suggest_improvements": {
                "button_text": "✨ Улучшения",
                "prompt": "Предложи улучшения для этого конфига. Обрати внимание на: 1) Читаемость 2) Надёжность 3) Безопасность и удобство сопровождения",
            },
        },
    },
    "json_analysis": {
        "title": "Анализ JSON",
        "description": "Проанализируй JSON-данные. Объясни структуру, найди аномалии и помоги со схемой/DTO.",
        "actions": {
            "explain_json": {
                "button_text": "🧭 Структура",
                "prompt": "Объясни структуру этого JSON: какие верхнеуровневые ключи есть, как устроена вложенность, где объекты, где массивы и как это читать.",
            },
            "find_json_anomalies": {
                "button_text": "⚠️ Аномалии",
                "prompt": "Найди подозрительные или проблемные места в этом JSON. Обрати внимание на: 1) null и пустые значения 2) несогласованные типы 3) подозрительные поля 4) дублирование или странную вложенность",
            },
            "generate_json_schema": {
                "button_text": "🧱 DTO / схема",
                "prompt": "Предложи DTO или схему для этого JSON. Покажи основные поля, их типы, какие из них обязательные, а какие опциональные. Если уместно, предложи вариант на Pydantic, dataclass или TypeScript interface.",
            },
        },
    },
}
MODE_HEADERS = {
    "code_review": "🔍 Давайте посмотрим на код\n\nЧто проверить?",
    "json_analysis": "🧾 Давайте разберём JSON\nЧто посмотреть?",
    "optimization": "⚡ Давайте улучшим код\n\nЧто оптимизируем?",
    "explain": "🧠 Разберёмся вместе\n\nЧто объяснить?",
    "comments": "📝 Добавим ясности\n\nЧто прокомментировать?",
    "diff_review": "🧩 Давайте посмотрим на изменения\nНа что обратить внимание?",
    "log_analysis": "📜 Давайте разберём логи\nЧто пошло не так?",
    "config_review": "⚙️ Давайте проверим конфиг\nЧто стоит проверить?",
}
FOLLOWUP_HEADERS = {
    "code_review": "🔍 Что ещё проверить?",
    "optimization": "⚡ Что ещё можно улучшить?",
    "explain": "🧠 Что ещё пояснить?",
    "comments": "📝 Что ещё прокомментировать?",
    "json_data": "🧾 Что ещё посмотреть в JSON?",
    "diff_review": "🧩 Что ещё посмотреть в изменениях?",
    "log_analysis": "📜 Что ещё проверить в логах?",
    "config_review": "⚙️ Что ещё посмотреть в конфиге?",
}
SYSTEM_PROMPTS = {
    "default": """You are an experienced senior developer.
IMPORTANT: ALWAYS respond in Russian, even if the code or user message is in English.
Format your answer in Markdown for Telegram: use bold for headers, `backticks` for variable/function names, and fenced code blocks with language tags.
Close all tags: every * must have a pair, every ` must have a pair. ALWAYS strictly follow these formatting and language instructions.""",
    "code_review": """You are a senior developer conducting a code review. 
IMPORTANT: ALWAYS respond in Russian. Format your answer in Markdown. Be constructive, point out issues, and suggest solutions.""",
    "optimization": """You are a performance optimization expert. 
IMPORTANT: ALWAYS respond in Russian. Focus on algorithmic complexity, memory usage, and code efficiency.""",
    "explain": """You are a teacher explaining code to students. 
IMPORTANT: ALWAYS respond in Russian. Explain simply and clearly, using analogies from real life.""",
    "comments": """You are adding comments to code for other developers. 
IMPORTANT: ALWAYS respond in Russian. Comments should be helpful, concise, and clear.""",
    "quick_summary": """You are a senior developer making a quick code summary.
IMPORTANT: ALWAYS respond in Russian. Follow the exact format provided in the user message.""",
}
SYSTEM_PROMPTS.update(
    {
        "diff_review": """You are a senior developer reviewing a code diff or patch.
IMPORTANT: ALWAYS respond in Russian. Focus on what changed, risks, regressions, and review comments.""",
        "log_analysis": """You are a senior engineer analyzing logs and tracebacks.
IMPORTANT: ALWAYS respond in Russian. Focus on root cause, evidence from logs, and next diagnostic steps.""",
        "config_review": """You are a senior engineer reviewing configuration files.
IMPORTANT: ALWAYS respond in Russian. Explain settings clearly, find risky or incorrect parameters, and suggest improvements.""",
        "json_analysis": """You are a senior developer analyzing JSON data structures.
IMPORTANT: ALWAYS respond in Russian. Focus on explaining structure, spotting anomalies, and proposing DTO/schema representations.""",
    }
)

TEXTS = {
    "start": """👋 Привет, {username}!
Я CodexMIREA — помогу разобрать твой код, найти ошибки и сделать его лучше 🚀
Я помогу разобрать:
• код 💻
• diff / изменения ➕➖
• логи и traceback 📄
• конфиги (`json`, `yaml`, `.env`, `toml`, `ini`) 🔑
• архивы с несколькими файлами 🗂
━━━━━━━━━━━━━━━
📢 Новости, обновления и новые фичи:
👉 [Подписаться на канал](https://t.me/Codex_MIREA)
━━━━━━━━━━━━━━━
Готов? Отправляй свой код 👨‍💻
""",
    "help": """*👋 Что умеет бот*

Я помогаю быстро разбирать технический контент и не терять контекст между действиями.

*Поддерживается:*
• обычный код
• `diff` / изменения в коде
• логи и traceback
• конфиги: `json`, `yaml`, `.env`, `toml`, `ini` и похожие форматы
• одиночные файлы и архивы

*Что можно сделать:*
• получить быструю сводку по содержимому
• запустить точечные быстрые действия
• сохранить текущий контент и продолжить работу с ним позже
• переключаться между файлами внутри архива
• открыть раздел *«Мой код»* и посмотреть, что сейчас сохранено

*Как пользоваться:*
1. Отправь код, лог, diff, конфиг или файл
2. Бот определит тип содержимого
3. В главном меню появятся подходящие действия
4. Выбери нужную кнопку и получи результат

*Кнопки в меню:*
• *📎 Загрузить файл* — отправить файл или архив
• *📁 Мой код* — открыть сохранённый контекст
• *🔄 Очистить* — удалить текущий контент
• *❓ Помощь* — показать эту подсказку

*Подсказки:*
• для кода лучше отправлять минимальный воспроизводимый фрагмент
• для логов полезнее присылать ошибку вместе с соседними строками
• для diff удобнее отправлять именно патч, а не целый файл
• для архива можно быстро переключаться между файлами

*Важно:*
Не отправляй токены, пароли, ключи API и другие секреты в открытом виде.""",
}

QUICK_SUMMARY_PROMPTS = {
    "code": """
Ты — senior-разработчик. Сделай сверхбыстрый обзор кода.
Ответь СТРОГО только в формате:

• X потенциальных багов
• Y антипаттернов / плохих практик
• сложность: [низкая/средняя/выше средней/высокая]
Что разобрать?

ПРАВИЛА:
Только этот формат, без объяснений и лишнего текста
X и Y — числа 0–5
Отвечай на русском
Оцени только код ниже

{code}
""",
    "diff": """
Ты — senior-разработчик. Сделай сверхбыстрый обзор diff.
Ответь СТРОГО только в формате:

• X потенциальных багов
• Y рискованных изменений / плохих практик
• сложность: [низкая/средняя/выше средней/высокая]
Что разобрать?

ПРАВИЛА:
Только этот формат, без объяснений и лишнего текста
X и Y — числа 0–5
Отвечай на русском
Оцени только изменения в diff ниже

{code}
""",
    "log": """
Ты — senior-разработчик. Сделай сверхбыстрый обзор логов.
Ответь СТРОГО только в формате:

• X вероятных причин сбоя
• Y тревожных сигналов / плохих практик
• сложность: [низкая/средняя/выше средней/высокая]
Что разобрать?

ПРАВИЛА:
Только этот формат, без объяснений и лишнего текста
X и Y — числа 0–5
Отвечай на русском
Оцени только логи ниже

{code}
""",
    "config": """
Ты — senior-разработчик. Сделай сверхбыстрый обзор конфигурации.
Ответь СТРОГО только в формате:

• X потенциальных проблем
• Y рискованных настроек / плохих практик
• сложность: [низкая/средняя/выше средней/высокая]
Что разобрать?

ПРАВИЛА:
Только этот формат, без объяснений и лишнего текста
X и Y — числа 0–5
Отвечай на русском
Оцени только конфигурацию ниже

{code}
""",
    "json_data": """
Ты — senior-разработчик. Сделай сверхбыстрый обзор JSON-данных.
Ответь СТРОГО только в формате:

• X потенциальных проблем в структуре
• Y подозрительных мест / несогласованностей
• сложность: [низкая/средняя/выше средней/высокая]
Что разобрать?

ПРАВИЛА:
Только этот формат, без объяснений и лишнего текста
X и Y — числа 0–5
Отвечай на русском
Оцени только JSON ниже

{code}
""",
}


def _mode_title(mode_data: dict[str, Any]) -> str:
    title = mode_data.get("title")
    return title.strip() if isinstance(title, str) else ""


def get_mode_key_by_title(title: str) -> str:
    normalized_title = title.strip()
    for key, data in MODES.items():
        if _mode_title(data) == normalized_title:
            return key.strip()
    return "code_review"


def get_mode_by_key_or_title(key_or_title: str):
    normalized_key_or_title = key_or_title.strip()
    if normalized_key_or_title in MODES:
        return MODES[normalized_key_or_title]

    for _, mode_data in MODES.items():
        if _mode_title(mode_data) == normalized_key_or_title:
            return mode_data

    return MODES.get("code_review", {})


def get_mode_by_title(title: str):
    normalized_title = title.strip()
    for mode_key, mode_data in MODES.items():
        if _mode_title(mode_data) == normalized_title:
            return mode_key, mode_data
    return None, None


def get_mode_title_by_key(key: str):
    mode_data = MODES.get(key, {})
    return _mode_title(mode_data) or key


def get_mode_by_action_key(action_key: str) -> str:
    action_to_mode = {
        "check_syntax": "code_review",
        "find_bugs": "code_review",
        "assess_complexity": "code_review",
        "performance": "optimization",
        "memory": "optimization",
        "clean_code": "optimization",
        "explain_logic": "explain",
        "explain_algorithm": "explain",
        "explain_beginner": "explain",
        "detailed_comments": "comments",
        "key_points": "comments",
        "function_docs": "comments",
        "summarize_changes": "diff_review",
        "find_risks": "diff_review",
        "review_diff": "diff_review",
        "find_error": "log_analysis",
        "explain_log": "log_analysis",
        "suggest_fix": "log_analysis",
        "explain_config": "config_review",
        "find_misconfig": "config_review",
        "suggest_improvements": "config_review",
        "explain_json": "json_analysis",
        "find_json_anomalies": "json_analysis",
        "generate_json_schema": "json_analysis",
    }
    return action_to_mode.get(action_key, "code_review")
