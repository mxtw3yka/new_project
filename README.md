# CodexMIREA

Telegram-бот для разбора технического контента через LLM: кода, diff/patch, логов, конфигов, JSON и архивов с несколькими файлами.

## Что умеет

- принимает код текстом или файлом;
- поддерживает `diff` / `patch`, логи, traceback, конфиги, JSON;
- умеет разбирать архивы (`.zip`, `.rar`, `.tar`, `.gz`, `.tar.gz`);
- сохраняет пользовательский контекст в Redis;
- делает быстрый summary перед основным анализом;
- поддерживает быстрые действия по режимам;
- умеет переключаться между файлами внутри архива;
- логирует ошибки и пользовательский feedback.

## Основные режимы

- **Ревью кода**
- **Оптимизация**
- **Объяснить код**
- **Добавление комментариев**
- **Ревью изменений**
- **Анализ логов**
- **Анализ конфига**
- **Анализ JSON**

## Стек

- Python
- aiogram 3
- OpenAI API
- Redis
- pytest / pytest-asyncio

## Структура проекта

```text
.
├── bot.py                     # Точка входа
├── config.py                  # Загрузка конфигурации из .env
├── generate.py                # Вызов LLM
├── keyboard.py                # Telegram-клавиатуры
├── logger.py                  # Настройка логирования
├── prompts/                   # Промпты, режимы и тексты
├── routers/                   # Telegram handlers / flow-слой
├── services/                  # Бизнес-логика и use-case сценарии
├── context/                   # Работа с пользовательским контекстом
├── feedback/                  # Логирование feedback
├── utils/                     # Вспомогательные утилиты
├── tests/                     # Тесты
├── requirements.txt           # Runtime зависимости
└── requirements-dev.txt       # Dev/test зависимости
```

## Требования

- Python **3.10+**
- Redis
- Telegram Bot Token
- OpenAI API key

Для поддержки `.rar`:
- на Windows можно использовать `UnRAR.exe` в проекте или `unrar` в `PATH`;
- на Linux/macOS нужен установленный `unrar` / `unar`, доступный из системы.

## Установка

### 1. Клонирование проекта

```bash
git clone <your_repo_url>
cd <your_project_dir>
```

### 2. Виртуальное окружение

```bash
python -m venv .venv
```

Windows:

```bash
.venv\Scripts\activate
```

Linux/macOS:

```bash
source .venv/bin/activate
```

### 3. Установка зависимостей

Для запуска бота:

```bash
pip install -r requirements.txt
```

Для разработки и тестов:

```bash
pip install -r requirements-dev.txt
```

## Конфигурация

Создай файл `.env` в корне проекта на основе `.env.example`.

Минимально необходимые переменные:

```env
BOT_TOKEN=your_telegram_bot_token
API_TOKEN=your_openai_api_key
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
```

Полный список переменных есть в файле [`.env.example`](./.env.example).

### Описание переменных

- `BOT_TOKEN` — токен Telegram-бота
- `API_TOKEN` — API-ключ LLM
- `ADMIN_IDS` — список Telegram ID через запятую
- `LOGGING_LEVEL` — уровень логирования
- `MAX_MESSAGE_LEN` — лимит длины текста для обычного ввода
- `MIN_MESSAGE_LEN` — минимальная длина текста для анализа
- `REDIS_HOST` / `REDIS_PORT` / `REDIS_DB` / `REDIS_PASSWORD` — настройки Redis
- `CACHE_TTL` — TTL кэша ответов LLM
- `CACHE_PREFIX` — префикс ключей Redis
- `LLM_TIMEOUT` — timeout запросов к LLM
- `PROXY_URL` — прокси для Telegram/OpenAI, если нужен

## Запуск

Убедись, что Redis запущен, а `.env` заполнен.

```bash
python bot.py
```

## Тесты

```bash
pytest
```

Если нужен подробный вывод:

```bash
pytest -v
```

## Что было исправлено в зависимостях

Старый `requirements.txt` был неудобен по двум причинам:

1. он был сохранён в неподходящей кодировке;
2. в нём были зафиксированы транзитивные зависимости, но отсутствовали некоторые прямые импорты проекта.

Теперь зависимости разделены так:

- `requirements.txt` — только runtime;
- `requirements-dev.txt` — runtime + тестовые пакеты.

Добавлены недостающие прямые зависимости:

- `python-dotenv`
- `redis`
- `rarfile`
- `fakeredis` (для тестов)

## Почему нужен `.env.example`

Файл `.env.example` хранится **в корне репозитория** рядом с `README.md` и `config.py`.

Он нужен, чтобы:

- новым разработчикам было сразу понятно, какие переменные окружения обязательны;
- не приходилось вручную искать список переменных по коду;
- было проще настраивать CI/CD, dev/stage/prod окружения;
- не хранить реальные секреты в репозитории.

В репозиторий коммитится только `.env.example`, а реальный `.env` остаётся локальным и должен быть в `.gitignore`.

## Полезные замечания

- Если архив содержит много файлов, в контекст сохраняется активный файл и summary по валидным техническим файлам.
- Не отправляй реальные токены, пароли и ключи в тестовых примерах.
- Для больших ответов проект использует разбиение сообщений и fallback по Markdown.

## Ближайшие улучшения

- Docker / docker-compose для локального старта;
- CI для автопрогона тестов;
- разделение настроек на `base/dev/test`;
- более строгая фиксация версий через lock-файл.
