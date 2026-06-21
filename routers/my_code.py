from aiogram import Bot, F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext

import prompts
from keyboard import main_menu, my_code_kb, my_code_with_archive_kb
from routers.feedback_support import cleanup_feedback_before_new_action
from routers.typing_helpers import (
    require_callback_data,
    require_callback_message,
    require_user,
    valid_message_ids,
)
from routers.ui_flow_helpers import (
    build_my_code_text,
    deactivate_previous_response_markup,
    get_current_source,
)
from services.content_detector import ContentDetector
from services.language_detection_service import LanguageDetectionService
from states import UserState
from utils.markdown import escape_markdown_outside_code_blocks

router = Router()
content_detector = ContentDetector()
language_detection_service = LanguageDetectionService()


@router.callback_query(F.data == "my_code")
async def show_my_code(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager,
    bot: Bot,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    context = await context_manager.get_context(user.id)
    if not context or not context.code:
        await c.answer("Нет сохранённого кода", show_alert=True)
        return

    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        user.id,
        state,
        preserve_ids=valid_message_ids(
            data.get("main_menu_msg_id"),
            msg.message_id,
        ),
    )

    archive_files = data.get("archive_file")
    archive_name = data.get("archive_name")
    text = build_my_code_text(context, archive_name)

    if archive_files and archive_name:
        reply_markup = my_code_with_archive_kb(
            current_filename=get_current_source(context),
            archive_files=archive_files,
            archive_name=archive_name,
        )
    else:
        reply_markup = my_code_kb()

    edited_message: types.Message | None = None
    try:
        edited = await msg.edit_text(
            text,
            parse_mode="Markdown",
            reply_markup=reply_markup,
        )
        if isinstance(edited, types.Message):
            edited_message = edited
    except TelegramBadRequest:
        safe_text = escape_markdown_outside_code_blocks(text)
        edited = await msg.edit_text(
            safe_text,
            parse_mode="Markdown",
            reply_markup=reply_markup,
        )
        if isinstance(edited, types.Message):
            edited_message = edited

    if edited_message is None:
        edited_message = await msg.answer(
            text,
            parse_mode="Markdown",
            reply_markup=reply_markup,
        )

    await state.update_data(my_code_msg_id=edited_message.message_id)
    await c.answer()


@router.callback_query(F.data.startswith("switch_file_idx:"))
async def switch_file_from_archive(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager,
    bot: Bot,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)
    callback_data = require_callback_data(c)

    data = await state.get_data()
    files = data.get("archive_file")
    archive_name = data.get("archive_name")

    if not files or not archive_name:
        await c.answer("Архив уже не активен", show_alert=True)
        return

    try:
        idx = int(callback_data.split(":", 1)[1])
        selected_name, selected_code = files[idx]
    except (ValueError, IndexError):
        await c.answer("Не удалось открыть файл из арихва", show_alert=True)
        return

    current_context = await context_manager.get_context(user.id)
    if not current_context:
        await c.answer("Контекст не найден", show_alert=True)
        return

    detection = content_detector.detect(
        selected_code,
        filename=selected_name,
    )

    selected_language = (
        detection.language_hint
        or language_detection_service.detect(selected_code, filename=selected_name)
        or "text"
    )

    prev_metadata = current_context.metadata or {}

    await context_manager.save_context(
        user_id=user.id,
        code=selected_code,
        mode=current_context.mode,
        language=selected_language,
        is_from_file=True,
        metadata={
            **prev_metadata,
            "source_file": selected_name,
            "detected_kind": detection.kind,
            "detected_confidence": detection.confidence,
            "detected_reasons": detection.reasons,
        },
    )

    updated_context = await context_manager.get_context(user.id)
    text = build_my_code_text(updated_context, archive_name)

    reply_markup = my_code_with_archive_kb(
        current_filename=selected_name,
        archive_files=files,
        archive_name=archive_name,
    )

    my_code_msg_id = data.get("my_code_msg_id")
    target_message_id = my_code_msg_id or msg.message_id

    try:
        await bot.edit_message_text(
            chat_id=user.id,
            message_id=target_message_id,
            text=text,
            parse_mode="Markdown",
            reply_markup=reply_markup,
        )
    except TelegramBadRequest:
        safe_text = escape_markdown_outside_code_blocks(text)
        await bot.edit_message_text(
            chat_id=user.id,
            message_id=target_message_id,
            text=safe_text,
            parse_mode="Markdown",
            reply_markup=reply_markup,
        )

    await state.update_data(
        my_code_msg_id=target_message_id,
        active_file_name=selected_name,
        detected_kind=detection.kind,
    )
    await c.answer(f"Открыл: {selected_name}")


@router.callback_query(F.data == "clear_code")
async def clear_code_cb(
    c: types.CallbackQuery,
    context_manager,
    state: FSMContext,
    bot: Bot,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        user.id,
        state,
        preserve_ids=valid_message_ids(
            data.get("main_menu_msg_id"),
            msg.message_id,
        ),
    )

    analysis_msg_id = data.get("analysis_msg_id")
    last_download_message_id = data.get("last_download_message_id")

    await context_manager.clear_context(user.id)

    await deactivate_previous_response_markup(
        state=state,
        chat_id=user.id,
        bot=bot,
    )

    if analysis_msg_id:
        try:
            await bot.delete_message(user.id, analysis_msg_id)
        except Exception:
            pass

    await state.clear()
    await state.set_state(UserState.waiting_for_code)

    if last_download_message_id:
        await state.update_data(last_download_message_id=last_download_message_id)

    await c.answer("✅ Контекст очищен", show_alert=False)

    if user.last_name:
        username = f"{user.first_name} {user.last_name}"
    elif user.username:
        username = f"@{user.username}"
    else:
        username = user.first_name or "Коллега"

    text = prompts.TEXTS["start"].format(username=username)

    try:
        if last_download_message_id and msg.message_id < last_download_message_id:
            try:
                await msg.edit_reply_markup(reply_markup=None)
            except Exception:
                pass

            await msg.answer(
                text,
                reply_markup=main_menu(has_context=False),
                parse_mode="Markdown",
            )
        else:
            edited = await msg.edit_text(
                text,
                reply_markup=main_menu(has_context=False),
                parse_mode="Markdown",
            )
            if not isinstance(edited, types.Message):
                await msg.answer(
                    text,
                    reply_markup=main_menu(has_context=False),
                    parse_mode="Markdown",
                )
    except Exception:
        await msg.answer(
            text,
            reply_markup=main_menu(has_context=False),
            parse_mode="Markdown",
        )