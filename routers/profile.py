import re
from typing import Any

from aiogram import F, Router, types
from aiogram.exceptions import TelegramBadRequest

from keyboard import profile_history_kb, profile_kb, profile_secondary_kb
from routers.typing_helpers import require_callback_data, require_callback_message, require_user
from services.profile_history_store import ProfileHistoryStore
from services.request_limits_store import RequestLimitsStore
from services.study_progress_store import StudyProgressStore

router = Router()


def _read_stat(obj: Any, *names: str, default: Any = 0) -> Any:
    if obj is None:
        return default

    if isinstance(obj, dict):
        for name in names:
            if name in obj:
                return obj[name]
        return default

    for name in names:
        if hasattr(obj, name):
            return getattr(obj, name)

    return default


async def _load_progress_stats(
    study_progress_store: StudyProgressStore,
    user_id: int,
) -> Any:
    for method_name in (
        "get_stats",
        "get_progress",
        "get_summary",
        "get_overview",
    ):
        method = getattr(study_progress_store, method_name, None)
        if callable(method):
            result = await method(user_id)
            if result is not None:
                return result
    return {}


def _normalize_categories(value: Any) -> list[str]:
    if value is None:
        return []

    if isinstance(value, str):
        value = [value]

    if not isinstance(value, list | tuple | set):
        return []

    result: list[str] = []
    for item in value:
        text = str(item).strip()
        if text and text not in result:
            result.append(text)

    return result


def _normalize_dict(value: Any) -> dict[str, int]:
    if isinstance(value, dict):
        result: dict[str, int] = {}
        for key, raw in value.items():
            name = str(key).strip()
            if not name:
                continue
            try:
                result[name] = int(raw)
            except Exception:
                result[name] = 0
        return result
    return {}


def resolve_level(
    *,
    progress_points: float,
    strong_progress_points: float,
    categories_covered_count: int,
) -> str:
    if (
        progress_points >= 25.0
        and strong_progress_points >= 12.0
        and categories_covered_count >= 4
    ):
        return "Senior"

    if (
        progress_points >= 10.0
        and strong_progress_points >= 4.0
        and categories_covered_count >= 3
    ):
        return "Middle"

    return "Junior"


def _fmt_points(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.1f}"


def build_next_level_hint(
    *,
    current_level: str,
    progress_points: float,
    strong_progress_points: float,
    categories_covered_count: int,
) -> str:
    if current_level == "Senior":
        return "Уровень уже высокий. Продолжай держать форму на новых вопросах и сложных кейсах."

    if current_level == "Middle":
        need_points = max(0.0, 25.0 - progress_points)
        need_strong = max(0.0, 12.0 - strong_progress_points)
        need_categories = max(0, 4 - categories_covered_count)

        senior_parts: list[str] = []
        if need_points:
            senior_parts.append(f"ещё {_fmt_points(need_points)} очков по вопросам")
        if need_strong:
            senior_parts.append(f"ещё {_fmt_points(need_strong)} очков сильных ответов")
        if need_categories:
            senior_parts.append(f"ещё {need_categories} тем(ы)")

        return f"До Senior: {', '.join(senior_parts) if senior_parts else 'немного больше регулярной практики'}."

    need_points = max(0.0, 10.0 - progress_points)
    need_strong = max(0.0, 4.0 - strong_progress_points)
    need_categories = max(0, 3 - categories_covered_count)

    middle_parts: list[str] = []
    if need_points:
        middle_parts.append(f"ещё {_fmt_points(need_points)} очков по вопросам")
    if need_strong:
        middle_parts.append(f"ещё {_fmt_points(need_strong)} очков сильных ответов")
    if need_categories:
        middle_parts.append(f"ещё {need_categories} тем(ы)")

    return f"До Middle: {', '.join(middle_parts) if middle_parts else 'ещё немного практики'}."


def _category_ru(name: str) -> str:
    mapping = {
        "purpose": "суть",
        "logic": "логика",
        "risks": "слабые места",
        "improvements": "улучшения",
        "structure": "структура",
    }
    return mapping.get(name, name)


def _strongest_category(category_strong: dict[str, int]) -> str:
    if not category_strong:
        return "Пока нет"
    name = max(category_strong, key=lambda key: category_strong.get(key, 0))
    return _category_ru(name)


def _weakest_category(category_totals: dict[str, int], category_strong: dict[str, int]) -> str:
    if not category_totals:
        return "Пока нет"

    def score(name: str) -> tuple[float, int]:
        total = max(1, int(category_totals.get(name, 0)))
        strong = int(category_strong.get(name, 0))
        return (strong / total, total)

    name = min(category_totals, key=score)
    return _category_ru(name)


async def _render_profile_text(
    study_progress_store: StudyProgressStore,
    user_id: int,
) -> str:
    stats = await _load_progress_stats(study_progress_store, user_id)

    sessions_started = int(_read_stat(stats, "sessions_started", default=0) or 0)
    answers_reviewed = int(_read_stat(stats, "answers_reviewed", default=0) or 0)
    strong_answers = int(_read_stat(stats, "strong_answers", default=0) or 0)
    progress_points = float(_read_stat(stats, "progress_points", default=0.0) or 0.0)
    strong_progress_points = float(_read_stat(stats, "strong_progress_points", default=0.0) or 0.0)
    current_streak = int(_read_stat(stats, "current_streak", default=0) or 0)
    longest_streak = int(_read_stat(stats, "longest_streak", default=0) or 0)
    categories_covered = _normalize_categories(_read_stat(stats, "categories_covered", default=[]))
    categories_covered_count = len(categories_covered)
    category_totals = _normalize_dict(_read_stat(stats, "category_totals", default={}))
    category_strong = _normalize_dict(_read_stat(stats, "category_strong", default={}))

    current_level = resolve_level(
        progress_points=progress_points,
        strong_progress_points=strong_progress_points,
        categories_covered_count=categories_covered_count,
    )

    next_hint = build_next_level_hint(
        current_level=current_level,
        progress_points=progress_points,
        strong_progress_points=strong_progress_points,
        categories_covered_count=categories_covered_count,
    )

    return (
        "👤 Профиль\n\n"
        f"Уровень: {current_level}\n"
        f"🔥 Серия тренировок: {current_streak} дн.\n"
        f"🏆 Лучший стрик: {longest_streak} дн.\n\n"
        f"🎓 Тренировок начато: {sessions_started}\n"
        f"🧠 Уникальных вопросов: {answers_reviewed}\n"
        f"💪 Уверенных ответов: {strong_answers}\n"
        f"✅ Сильнее всего: {_strongest_category(category_strong)}\n"
        f"🎯 Подтянуть: {_weakest_category(category_totals, category_strong)}\n\n"
        f"Следующий шаг:\n{next_hint}"
    )


@router.callback_query(F.data == "profile")
@router.callback_query(F.data == "profile_progress")
async def show_profile(
    c: types.CallbackQuery,
    study_progress_store: StudyProgressStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

    text = await _render_profile_text(study_progress_store, user.id)

    try:
        await msg.edit_text(text, reply_markup=profile_kb())
    except TelegramBadRequest:
        await msg.answer(text, reply_markup=profile_kb())


@router.callback_query(F.data == "profile_history")
async def show_profile_history(
    c: types.CallbackQuery,
    profile_history_store: ProfileHistoryStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

    entries = await profile_history_store.list_entries(user.id, limit=10)

    if not entries:
        text = (
            "🕘 История просмотров\n\n"
            "Пока здесь пусто.\n"
            "Когда появятся первые разборы, они будут доступны в этом разделе."
        )
        try:
            await msg.edit_text(
                text,
                reply_markup=profile_secondary_kb(back_to="profile"),
            )
        except TelegramBadRequest:
            await msg.answer(
                text,
                reply_markup=profile_secondary_kb(back_to="profile"),
            )
        return

    lines = ["🕘 История просмотров", ""]

    for idx, entry in enumerate(entries, start=1):
        ts = entry.created_at.strftime("%d.%m %H:%M")
        preview = make_history_preview(entry.preview_text, limit=100)

        lines.append(f"{idx}. {ts}")
        lines.append(f"{entry.action_title} • {entry.source_label}")
        lines.append(preview)
        lines.append("")

    text = "\n".join(lines).strip()

    try:
        await msg.edit_text(
            text,
            reply_markup=profile_history_kb(entries),
        )
    except TelegramBadRequest:
        await msg.answer(
            text,
            reply_markup=profile_history_kb(entries),
        )


@router.callback_query(F.data.startswith("history_open:"))
async def open_history_entry(
    c: types.CallbackQuery,
    profile_history_store: ProfileHistoryStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)
    callback_data = require_callback_data(c)

    await c.answer()

    _, entry_id = callback_data.split(":", 1)
    entry = await profile_history_store.get_entry(user.id, entry_id)

    if entry is None:
        await c.answer("Запись истории не найдена", show_alert=True)
        return

    text = (
        f"📄 {entry.action_title}\n"
        f"Источник: {entry.source_label}\n"
        f"Время: {entry.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
        f"{entry.response_text}"
    )

    try:
        await msg.edit_text(
            text,
            reply_markup=profile_secondary_kb(back_to="profile_history"),
        )
    except TelegramBadRequest:
        await msg.answer(
            text,
            reply_markup=profile_secondary_kb(back_to="profile_history"),
        )


@router.callback_query(F.data == "profile_limits")
async def show_profile_limits(
    c: types.CallbackQuery,
    request_limits_store: RequestLimitsStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

    info = await request_limits_store.get_info(user.id)

    text = (
        "💳 Лимиты\n\n"
        "Тариф: Free\n"
        f"Использовано сегодня: {info.used} / {info.limit}\n"
        f"Осталось: {info.remaining}\n"
        f"Сброс: {info.reset_at.strftime('%d.%m %H:%M')}"
    )

    try:
        await msg.edit_text(
            text,
            reply_markup=profile_secondary_kb(back_to="profile"),
        )
    except TelegramBadRequest:
        await msg.answer(
            text,
            reply_markup=profile_secondary_kb(back_to="profile"),
        )


@router.callback_query(F.data == "profile_subscription")
async def show_profile_subscription(c: types.CallbackQuery) -> None:
    msg = require_callback_message(c)
    await c.answer()

    text = (
        "⭐ Подписка\n\n"
        "Пока здесь базовый экран-заглушка.\n"
        "Когда добавишь тарифы, сюда можно вывести преимущества платного плана."
    )

    try:
        await msg.edit_text(text, reply_markup=profile_secondary_kb(back_to="profile"))
    except TelegramBadRequest:
        await msg.answer(text, reply_markup=profile_secondary_kb(back_to="profile"))


def make_history_preview(text: str, limit: int = 100) -> str:
    if not text:
        return "Без превью"

    text = text.strip()
    text = re.sub(r"```[a-zA-Z0-9_+-]*\n?", "", text)
    text = text.replace("```", "")
    text = re.sub(r"\s+", " ", text).strip()

    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"

    return text
