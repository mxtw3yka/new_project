from typing import Any

from aiogram import Bot, types
from aiogram.fsm.context import FSMContext

import prompts
from routers.typing_helpers import require_callback_message


async def deactivate_previous_response_markup(*, state: FSMContext, chat_id: int, bot: Bot) -> None:
    data = await state.get_data()
    old_preview_message_id = data.get("last_preview_message_id")

    if old_preview_message_id:
        try:
            await bot.edit_message_reply_markup(
                chat_id=chat_id,
                message_id=old_preview_message_id,
                reply_markup=None,
            )
        except Exception:
            pass

    await state.update_data(
        active_response_id=None,
        last_preview_message_id=None,
    )


async def start_callback_status(
    c: types.CallbackQuery,
    state: FSMContext,
    text: str,
) -> types.Message:
    data = await state.get_data()
    last_download_message_id = data.get("last_download_message_id")

    msg = require_callback_message(c)

    if last_download_message_id and msg.message_id < last_download_message_id:
        try:
            await msg.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return await msg.answer(text, parse_mode="Markdown")

    edited = await msg.edit_text(text, parse_mode="Markdown")
    assert isinstance(edited, types.Message)
    return edited


def remove_feedback_buttons(
    markup: types.InlineKeyboardMarkup | None,
) -> types.InlineKeyboardMarkup | None:
    if not markup or not markup.inline_keyboard:
        return None

    filtered_rows = []

    for row in markup.inline_keyboard:
        filtered_row = [
            button
            for button in row
            if not (button.callback_data and button.callback_data.startswith("feedback_"))
        ]
        if filtered_row:
            filtered_rows.append(filtered_row)

    return types.InlineKeyboardMarkup(inline_keyboard=filtered_rows) if filtered_rows else None


def merge_inline_keyboards(
    *keyboards: types.InlineKeyboardMarkup | None,
) -> types.InlineKeyboardMarkup | None:
    rows = []
    for kb in keyboards:
        if not kb or not kb.inline_keyboard:
            continue
        rows.extend(kb.inline_keyboard)
    return types.InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def get_current_source(context: Any) -> str | None:
    if not context or not getattr(context, "metadata", None):
        return None
    return context.metadata.get("source_file")


def build_code_preview(code: str, max_len: int = 400) -> str:
    if not code:
        return ""
    preview = code[:max_len] + "..." if len(code) > max_len else code
    return preview.replace("`", "\\`")


def build_my_code_text(
    context: Any, archive_name: str | None = None, preview_len: int = 400
) -> str:
    mode_title = prompts.get_mode_title_by_key(context.mode) if context.mode else "Не выбран"
    preview = build_code_preview(context.code, max_len=preview_len)
    text_parts = [
        "📁 Текущий контекст\n",
        f"*Режим*: {mode_title}",
        f"*Язык*: {context.language or 'Не определён'}",
        f"*Объём*: {len(context.code)} символов",
        f"*Сохранён*: {context.timestamp.strftime('%H:%M:%S')}",
    ]

    if context.is_from_file:
        source_file_name = get_current_source(context)
        if source_file_name and archive_name:
            text_parts.append(f"*Архив*: {archive_name}")
            text_parts.append(f"*Открыт файл*: {source_file_name}")
        elif source_file_name:
            text_parts.append(f"*Файл*: {source_file_name}")
        else:
            text_parts.append("*Источник*: файл")
    else:
        text_parts.append("*Источник*: сообщение")

    text_parts.append("")
    text_parts.append("*Фрагмент:*")
    text_parts.append(f"```\n{preview}\n```")
    return "\n".join(text_parts)
