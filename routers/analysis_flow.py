import uuid

from aiogram import Bot, F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.utils.chat_action import ChatActionSender

import prompts
from application.usecase.run_action_use_case import RunActionCommand, RunActionUseCase
from application.usecase.text_submit_usecase import SubmitTextCommand, SubmitTextUseCase
from context.context_manager import ContextManager
from keyboard import feedback_kb, main_menu, quick_actions_keyboard
from prompts import FOLLOWUP_HEADERS, MODE_HEADERS
from routers.analysis_helper import (
    build_response_preview,
    escape_markdown_text,
    extract_pure_code_from_response,
    get_extension_by_language,
    should_offer_full_response_download,
)
from routers.feedback_support import cleanup_feedback_before_new_action
from routers.typing_helpers import (
    context_metadata,
    require_callback_data,
    require_callback_message,
    require_user,
    valid_message_ids,
)
from routers.ui_flow_helpers import (
    deactivate_previous_response_markup,
    merge_inline_keyboards,
    start_callback_status,
)
from states import UserState
from utils.download import (
    build_full_response_download_kb,
    handle_full_response_download_callback,
    store_full_response_download,
)
from utils.markdown import escape_markdown_outside_code_blocks
from utils.splitter import MessageSplitter

router = Router()


@router.message(StateFilter(UserState.waiting_for_code), F.text, ~F.text.startswith("/"))
async def handle_code_and_summary(
    message: types.Message,
    state: FSMContext,
    bot: Bot,
    submit_text_use_case: SubmitTextUseCase,
):
    user = require_user(message.from_user)

    await cleanup_feedback_before_new_action(
        bot,
        user.id,
        state,
    )

    user_text = message.text or ""
    data = await state.get_data()
    selected_mode_raw = data.get("selected_mode")
    selected_mode = (
        selected_mode_raw
        if isinstance(selected_mode_raw, str) and selected_mode_raw.strip()
        else "code_review"
    )

    cmd = SubmitTextCommand(
        user_id=user.id,
        text=user_text,
        selected_mode=selected_mode,
    )

    waiting_msg = await message.answer("⏳ Анализирую код...")

    async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
        result = await submit_text_use_case.execute(cmd)

    if result.kind == "invalid_input":
        await waiting_msg.edit_text("Пустой ввод. Отправь код или технический фрагмент.")
        return

    if result.kind == "short_input":
        await waiting_msg.edit_text("Слишком короткий фрагмент. Отправь больше контекста.")
        return

    if result.kind == "command_input":
        await waiting_msg.edit_text("Это похоже на команду, а не на код для анализа.")
        return

    if result.kind == "not_code":
        await waiting_msg.edit_text("Это не похоже на технический контент или код.")
        return

    if result.kind == "summary_error":
        await waiting_msg.edit_text(
            result.error_message or "Не удалось подготовить краткий обзор."
        )
        return

    try:
        await waiting_msg.edit_text(
            f"✅ Код получен\n\n📊 Краткая сводка:\n{result.summary_text}",
            parse_mode="Markdown",
        )
    except TelegramBadRequest:
        await waiting_msg.edit_text(
            escape_markdown_outside_code_blocks(result.summary_text or ""),
            parse_mode="Markdown",
        )

    await state.update_data(
        archive_file=None,
        archive_name=None,
        archive_summaries=None,
        active_file_name=None,
    )

    mode_key = result.mode or selected_mode or "code_review"
    text = MODE_HEADERS.get(mode_key, "👇 Что делаем дальше?")
    menu_msg = await message.answer(
        text,
        reply_markup=quick_actions_keyboard(mode_key),
    )
    await state.update_data(
        analysis_msg_id=menu_msg.message_id,
        selected_mode=mode_key,
        detected_kind=result.detected_kind or "code",
    )
    await state.set_state(UserState.waiting_for_action)


@router.callback_query(F.data.startswith("analysis:"))
async def process_analysis_selection(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager: ContextManager,
    bot: Bot,
):
    msg = require_callback_message(c)
    user = require_user(c.from_user)
    callback_data = require_callback_data(c)

    _, mode_key = callback_data.split(":", 1)
    mode_key = mode_key.strip()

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

    if mode_key == "back_main":
        await c.answer()
        data = await state.get_data()
        last_download_message_id = data.get("last_download_message_id")

        await state.clear()
        await state.set_state(UserState.waiting_for_code)

        if last_download_message_id:
            await state.update_data(last_download_message_id=last_download_message_id)

        username = (
            f"{user.first_name} {user.last_name}"
            if user.last_name
            else (f"@{user.username}" if user.username else user.first_name or "Коллега")
        )

        text = prompts.TEXTS["start"].format(username=username)
        context = await context_manager.get_context(user.id)
        has_context = context is not None and context.code is not None
        content_kind = context_metadata(context).get("detected_kind", "code") if has_context else None

        try:
            if last_download_message_id and msg.message_id < last_download_message_id:
                try:
                    await msg.edit_reply_markup(reply_markup=None)
                except Exception:
                    pass
                await msg.answer(
                    text,
                    reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                    parse_mode="Markdown",
                )
            else:
                edited = await msg.edit_text(
                    text,
                    reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                    parse_mode="Markdown",
                )
                if not isinstance(edited, types.Message):
                    await msg.answer(
                        text,
                        reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                        parse_mode="Markdown",
                    )
        except TelegramBadRequest:
            await msg.answer(
                text,
                reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                parse_mode="Markdown",
            )
        return

    if mode_key not in prompts.MODES:
        await c.answer("Направление не найдено", show_alert=True)
        return

    await deactivate_previous_response_markup(
        state=state,
        chat_id=user.id,
        bot=bot,
    )

    context = await context_manager.get_context(user.id)
    if not context or not context.code:
        await c.answer("❌ Нет сохранённого кода. Сначала отправьте код.", show_alert=True)
        return

    await state.update_data(selected_mode=mode_key)

    await context_manager.save_context(
        user.id,
        context.code,
        mode_key,
        language=context.language,
        is_from_file=context.is_from_file,
        metadata=context.metadata,
    )

    text = MODE_HEADERS.get(mode_key, "👇 Что делаем дальше?")
    kb = quick_actions_keyboard(mode_key)

    data = await state.get_data()
    last_download_message_id = data.get("last_download_message_id")

    try:
        if last_download_message_id and msg.message_id < last_download_message_id:
            try:
                await msg.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await msg.answer(
                text,
                parse_mode="Markdown",
                reply_markup=kb,
            )
        else:
            edited = await msg.edit_text(
                text,
                parse_mode="Markdown",
                reply_markup=kb,
            )
            if not isinstance(edited, types.Message):
                await msg.answer(
                    text,
                    parse_mode="Markdown",
                    reply_markup=kb,
                )
    except Exception:
        await msg.answer(
            text,
            parse_mode="Markdown",
            reply_markup=kb,
        )

    await c.answer()


@router.callback_query(F.data.startswith("action:"))
async def process_quick_action(
    c: types.CallbackQuery,
    state: FSMContext,
    bot: Bot,
    run_action_use_case: RunActionUseCase,
    message_splitter: MessageSplitter,
):
    msg = require_callback_message(c)
    user = require_user(c.from_user)
    callback_data = require_callback_data(c)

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

    await deactivate_previous_response_markup(
        state=state,
        chat_id=user.id,
        bot=bot,
    )

    await c.answer()

    _, action_key = callback_data.split(":", 1)

    cmd = RunActionCommand(
        user_id=user.id,
        action_key=action_key,
    )

    status = await start_callback_status(c, state, "⏳ Выполняю...")

    async with ChatActionSender.typing(bot=bot, chat_id=msg.chat.id):
        result = await run_action_use_case.execute(cmd)

    if result.kind == "missing_context":
        await status.edit_text(
            result.error_message or "Сначала отправь код или технический контент для анализа."
        )
        return

    if result.kind == "unknown_action":
        await status.edit_text(result.error_message or "Неизвестное действие.")
        return

    if result.kind == "process_error":
        await status.edit_text(result.error_message or "Ошибка при выполнении действия.")
        return

    if result.kind == "action_error":
        await status.edit_text(result.error_message or "Не удалось получить ответ.")
        return

    mode_key = result.mode or "code_review"

    mode_data = prompts.get_mode_by_key_or_title(mode_key) or {}

    title_raw = mode_data.get("title")
    mode_title = title_raw if isinstance(title_raw, str) else mode_key

    actions_raw = mode_data.get("actions")
    actions_map = actions_raw if isinstance(actions_raw, dict) else {}

    action_raw = actions_map.get(action_key, {})
    action_data = action_raw if isinstance(action_raw, dict) else {}

    button_raw = action_data.get("button_text")
    button_text = button_raw if isinstance(button_raw, str) else action_key

    safe_mode = mode_title.replace("*", "").replace("_", "")
    safe_action = button_text.replace("*", "").replace("_", "")
    response_text = result.response_text or ""

    if should_offer_full_response_download(mode_key, action_key, button_text):
        pure_language, pure_code = extract_pure_code_from_response(response_text)

        if pure_code is not None:
            ext = get_extension_by_language(pure_language or result.language)
            filename = f"{action_key}_response.{ext}"
            file_content = pure_code
        else:
            filename = f"{action_key}_response.md"
            file_content = response_text

        request_id = uuid.uuid4().hex[:8]
        download_id = await store_full_response_download(
            state=state,
            request_id=request_id,
            filename=filename,
            content=file_content,
            mode_title=safe_mode,
            action_title=safe_action,
        )

        preview = build_response_preview(response_text)

        safe_mode_md = escape_markdown_text(safe_mode)
        safe_action_md = escape_markdown_text(safe_action)

        preview_text = (
            f"✅ *Ответ готов*\n\n"
            f"*Режим:* {safe_mode_md}\n"
            f"*Действие:* {safe_action_md}\n\n"
            f"*Короткое превью:*\n"
            f"{preview}\n\n"
            f"Полную версию удобнее скачать файлом."
        )

        final_markup = merge_inline_keyboards(
            build_full_response_download_kb(download_id),
            feedback_kb(status.message_id),
        )

        try:
            await status.edit_text(
                preview_text,
                parse_mode="Markdown",
                reply_markup=final_markup,
            )
        except TelegramBadRequest:
            await status.edit_text(
                escape_markdown_outside_code_blocks(preview_text),
                parse_mode="Markdown",
                reply_markup=final_markup,
            )

        followup_text = FOLLOWUP_HEADERS.get(mode_key, "👇 Что делаем дальше?")
        quick_msg = await msg.answer(
            followup_text,
            reply_markup=quick_actions_keyboard(mode_key),
            parse_mode="Markdown",
        )

        await state.update_data(
            last_preview_message_id=status.message_id,
            active_response_id=download_id,
            last_mode_key=mode_key,
            last_action_key=action_key,
            last_button_text=button_text,
            last_content_kind=result.detected_kind,
            last_is_download_preview=True,
            feedback_query_preview=result.query_preview or "",
            quick_action_msg_id=quick_msg.message_id,
        )
        return

    header = f"✅ Анализ выполнен!\n\n*Режим*: {safe_mode}\n*Действие*: {safe_action}\n\n"
    full_text = header + response_text
    parts = message_splitter.split_message(full_text)

    last_msg = None

    for i, part in enumerate(parts):
        text_part = f"[Часть {i + 1}/{len(parts)}]\n\n{part}" if len(parts) > 1 else part

        try:
            if i == 0:
                try:
                    edited = await status.edit_text(text_part, parse_mode="Markdown")
                except TelegramBadRequest:
                    edited = await status.edit_text(
                        escape_markdown_outside_code_blocks(text_part),
                        parse_mode="Markdown",
                    )

                last_msg = edited if hasattr(edited, "edit_reply_markup") else status
            else:
                try:
                    sent = await msg.answer(text_part, parse_mode="Markdown")
                except TelegramBadRequest:
                    sent = await msg.answer(
                        escape_markdown_outside_code_blocks(text_part),
                        parse_mode="Markdown",
                    )
                last_msg = sent
        except Exception:
            last_msg = await msg.answer(
                escape_markdown_outside_code_blocks(text_part),
                parse_mode="Markdown",
            )

    if last_msg is not None and hasattr(last_msg, "message_id") and hasattr(last_msg, "edit_reply_markup"):
        try:
            await last_msg.edit_reply_markup(reply_markup=feedback_kb(last_msg.message_id))
        except Exception:
            pass

    followup_text = FOLLOWUP_HEADERS.get(mode_key, "👇 Что делаем дальше?")
    quick_msg = await msg.answer(
        followup_text,
        reply_markup=quick_actions_keyboard(mode_key),
        parse_mode="Markdown",
    )

    await state.update_data(
        last_mode_key=mode_key,
        last_action_key=action_key,
        last_button_text=button_text,
        last_content_kind=result.detected_kind,
        last_is_download_preview=False,
        feedback_query_preview=result.query_preview or "",
        quick_action_msg_id=quick_msg.message_id,
    )


@router.callback_query(F.data.startswith("download_full_response:"))
async def download_full_response_handler(c: types.CallbackQuery, state: FSMContext):
    await handle_full_response_download_callback(c, state)


@router.message(StateFilter(UserState.waiting_for_code), ~F.text)
async def handle_non_text_in_code_state(message: types.Message):
    await message.answer(
        "Отправьте текстовый код. Если хотите загрузить файл, сначала выберите загрузку файла в меню."
    )