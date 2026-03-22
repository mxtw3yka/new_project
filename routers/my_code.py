from aiogram import Router, F, Bot, types
from aiogram.fsm.context import FSMContext
from aiogram.exceptions import TelegramBadRequest
from states import UserState
import prompts
from keyboard import my_code_kb, my_code_with_archive_kb, main_menu
from utils.markdown import escape_markdown_outside_code_blocks
from routers.ui_flow_helpers import (
    get_current_source,
    build_my_code_text,
    deactivate_previous_response_markup
)
from routers.feedback_support import cleanup_feedback_before_new_action
from services.content_detector import ContentDetector
from services.language_detection_service import LanguageDetectionService


router = Router()
content_detector = ContentDetector()
language_detection_service = LanguageDetectionService()

@router.callback_query(F.data == "my_code")
async def show_my_code(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager,
    bot: Bot
):
    context = await context_manager.get_context(c.from_user.id)
    if not context or not context.code:
        await c.answer("Нет сохранённого кода", show_alert=True)
        return

    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        c.from_user.id,
        state,
        preserve_ids={data.get("main_menu_msg_id"), c.message.message_id},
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

    try:
        msg = await c.message.edit_text(
            text,
            parse_mode="Markdown",
            reply_markup=reply_markup,
        )
    except TelegramBadRequest:
        safe_text = escape_markdown_outside_code_blocks(text)
        msg = await c.message.edit_text(
            safe_text,
            parse_mode="Markdown",
            reply_markup=reply_markup,
        )

    await state.update_data(my_code_msg_id=msg.message_id)
    await c.answer()


@router.callback_query(F.data.startswith("switch_file_idx:"))
async def switch_file_from_archive(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager,
    bot: Bot,
):
    data = await state.get_data()
    files = data.get("archive_file")
    archive_name = data.get("archive_name")

    if not files or not archive_name:
        await c.answer("Архив не найден", show_alert=True)
        return

    try:
        idx = int(c.data.split(":", 1)[1])
        selected_name, selected_code = files[idx]
    except (ValueError, IndexError):
        await c.answer("Файл не найден", show_alert=True)
        return

    current_context = await context_manager.get_context(c.from_user.id)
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
        user_id=c.from_user.id,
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

    updated_context = await context_manager.get_context(c.from_user.id)
    text = build_my_code_text(updated_context, archive_name)

    reply_markup = my_code_with_archive_kb(
        current_filename=selected_name,
        archive_files=files,
        archive_name=archive_name,
    )

    my_code_msg_id = data.get("my_code_msg_id")
    target_message_id = my_code_msg_id or c.message.message_id

    try:
        await bot.edit_message_text(
            chat_id=c.from_user.id,
            message_id=target_message_id,
            text=text,
            parse_mode="Markdown",
            reply_markup=reply_markup,
        )
    except TelegramBadRequest:
        safe_text = escape_markdown_outside_code_blocks(text)
        await bot.edit_message_text(
            chat_id=c.from_user.id,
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
    await c.answer(f"Выбран файл: {selected_name}")

@router.callback_query(F.data == "clear_code")
async def clear_code_cb(
    c: types.CallbackQuery,
    context_manager,
    state: FSMContext,
    bot: Bot,
):
    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        c.from_user.id,
        state,
        preserve_ids={data.get("main_menu_msg_id"), c.message.message_id},
    )
    analysis_msg_id = data.get("analysis_msg_id")
    last_download_message_id = data.get("last_download_message_id")

    await context_manager.clear_context(c.from_user.id)

    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
        bot=bot,
    )

    if analysis_msg_id:
        try:
            await bot.delete_message(c.from_user.id, analysis_msg_id)
        except Exception:
            pass

    await state.clear()
    await state.set_state(UserState.waiting_for_code)

    if last_download_message_id:
        await state.update_data(last_download_message_id=last_download_message_id)

    await c.answer("✅ Контекст очищен!", show_alert=False)

    user = c.from_user
    username = (
        f"{user.first_name} {user.last_name}"
        if user.last_name
        else (f"@{user.username}" if user.username else user.first_name or "Коллега")
    )

    text = prompts.TEXTS["start"].format(username=username)

    try:
        if last_download_message_id and c.message.message_id < last_download_message_id:
            try:
                await c.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass

            await c.message.answer(
                text,
                reply_markup=main_menu(has_context=False),
                parse_mode="Markdown",
            )
        else:
            await c.message.edit_text(
                text,
                reply_markup=main_menu(has_context=False),
                parse_mode="Markdown",
            )
    except Exception:
        await c.message.answer(
            text,
            reply_markup=main_menu(has_context=False),
            parse_mode="Markdown",
        )