import re

from aiogram import F, Router, types
from aiogram.exceptions import TelegramBadRequest

from keyboard import profile_history_kb, profile_kb, profile_secondary_kb
from routers.typing_helpers import require_callback_data, require_callback_message, require_user
from services.profile_history_store import ProfileHistoryStore
from services.request_limits_store import RequestLimitsStore

router = Router()


@router.callback_query(F.data == "profile")
async def show_profile(
    c: types.CallbackQuery,
) -> None:
    msg = require_callback_message(c)
    require_user(c.from_user)

    await c.answer()

    text = (
        "👤 Профиль\n\n"
        "🕘 История просмотров\n"
        "Возвращайтесь к прошлым разборам и ответам\n\n"
        "💳 Лимиты\n"
        "Показывают текущий доступ и будущие ограничения\n\n"
        "⭐ Подписка\n"
        "Позже здесь появятся расширенные возможности"
    )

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
            "Когда вы получите первые разборы, они появятся в этом разделе."
        )
        try:
            await msg.edit_text(text, reply_markup=profile_secondary_kb(back_to="profile"))
        except TelegramBadRequest:
            await msg.answer(text, reply_markup=profile_secondary_kb(back_to="profile"))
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
            reply_markup=profile_history_kb(entries)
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
            parse_mode='Markdown'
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
        f"Сброс: {info.reset_at.strftime('%d.%m %H:%M')}\n\n"
        "Токены: скоро"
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