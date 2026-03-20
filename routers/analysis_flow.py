from aiogram.exceptions import TelegramBadRequest
from aiogram import types, Router, F, Bot
from aiogram.filters import StateFilter
from states import UserState
from aiogram.fsm.context import FSMContext
from services.code_processor import CodeProcessor
from context.context_manager import ContextManager
from services.analysis_service import AnalysisService
from utils.splitter import MessageSplitter
from aiogram.utils.chat_action import ChatActionSender
from utils.markdown import escape_markdown_outside_code_blocks
from keyboard import quick_analysis_keyboard, main_menu, quick_actions_keyboard, feedback_kb
import prompts
from routers.ui_flow_helpers import deactivate_previous_response_markup, merge_inline_keyboards, start_callback_status
import uuid
from routers.analysis_helper import should_offer_full_response_download, escape_markdown_text, extract_pure_code_from_response, get_extension_by_language, build_response_preview
from utils.download import store_full_response_download, build_full_response_download_kb, handle_full_response_download_callback
from prompts import MODE_HEADERS, FOLLOWUP_HEADERS
from routers.feedback_support import cleanup_feedback_before_new_action
router = Router()

@router.message(StateFilter(UserState.waiting_for_code), F.text, ~F.text.startswith("/"))
async def handle_code_and_summary(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager,
    bot: Bot
):  
    await cleanup_feedback_before_new_action(
        bot,
        message.from_user.id,
        state,
    )
    analysis_service = AnalysisService(code_processor, context_manager)
    user_text = message.text
    user_id = message.from_user.id
    waiting_msg = await message.answer("⏳ Анализирую код...")
    async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
        summary_result = await analysis_service.submit_text_code(user_text, user_id)
    if not summary_result['ok']:
        if summary_result['kind'] == 'invalid_input':
            await waiting_msg.edit_text(summary_result['message'])
            return
        elif summary_result['kind'] == 'short_input':
            await waiting_msg.edit_text(summary_result['message'])
            return
        elif summary_result['kind'] == 'command_input':
            await waiting_msg.edit_text(summary_result['message'])
            return
        elif summary_result['kind'] == 'summary_error':
            await waiting_msg.edit_text(summary_result["message"])
            return
        elif summary_result["kind"] == 'not_code':
            await waiting_msg.edit_text(summary_result["message"])
            return
        else:
            await waiting_msg.edit_text('Неизвестная ошибка')
            return

    try:
        await waiting_msg.edit_text(f"✅ Код получен\n\n📊 Краткая сводка:\n{summary_result['summary_text']}", parse_mode="Markdown")
    except TelegramBadRequest:
        await waiting_msg.edit_text(
            escape_markdown_outside_code_blocks(summary_result['summary_text']),
            parse_mode="Markdown"
        )
    await state.update_data(
        archive_file=None,
        archive_name=None,
        archive_summaries=None,
        active_file_name=None,
    )

    mode_key = summary_result.get("mode_key", "code_review")
    text = MODE_HEADERS.get(mode_key, "👇 Что делаем дальше?")
    msg = await message.answer(
        text,
        reply_markup=quick_actions_keyboard(mode_key)
    )
    await state.update_data(analysis_msg_id=msg.message_id, selected_mode=mode_key,)
    await state.update_data(detected_kind=summary_result.get("detected_kind", "code"))
    await state.set_state(UserState.waiting_for_action)

@router.callback_query(F.data.startswith("analysis:"))
async def process_analysis_selection(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager: ContextManager, 
    bot: Bot
):
    _, mode_key = c.data.split(":", 1)
    mode_key = mode_key.strip()
    data = await state.get_data()
    await cleanup_feedback_before_new_action(
    bot,
    c.from_user.id,
    state,
    preserve_ids={data.get("main_menu_msg_id"), c.message.message_id},
)
    if mode_key == "back_main":
        await c.answer()
        data = await state.get_data()
        last_download_message_id = data.get("last_download_message_id")

        await state.clear()
        await state.set_state(UserState.waiting_for_code)

        if last_download_message_id:
            await state.update_data(last_download_message_id=last_download_message_id)

        user = c.from_user
        username = (
            f"{user.first_name} {user.last_name}"
            if user.last_name
            else (f"@{user.username}" if user.username else user.first_name or "Коллега")
        )

        text = prompts.TEXTS["start"].format(username=username)
        context = await context_manager.get_context(c.from_user.id)
        has_context = context is not None and context.code is not None
        content_kind = (context.metadata or {}).get("detected_kind", "code") if has_context else None
        try:
            if last_download_message_id and c.message.message_id < last_download_message_id:
                try:
                    await c.message.edit_reply_markup(reply_markup=None)
                except Exception:
                    pass
                await c.message.answer(
                    text,
                    reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                    parse_mode="Markdown"
                )
            else:
                await c.message.edit_text(
                    text,
                    reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                    parse_mode="Markdown"
                )
        except TelegramBadRequest:
            await c.message.answer(
                text,
                reply_markup=main_menu(has_context=has_context),
                parse_mode="Markdown"
            )
        return

    if mode_key not in prompts.MODES:
        await c.answer("Направление не найдено", show_alert=True)
        return

    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
        bot=bot
    )

    context = await context_manager.get_context(c.from_user.id)
    if not context or not context.code:
        await c.answer("❌ Нет сохранённого кода. Сначала отправьте код.", show_alert=True)
        return

    await state.update_data(selected_mode=mode_key)

    await context_manager.save_context(
        c.from_user.id,
        context.code,
        mode_key,
        language=context.language,
        is_from_file=context.is_from_file,
        metadata=context.metadata
    )
    text = MODE_HEADERS.get(mode_key, "👇 Что делаем дальше?")
    mode_title = prompts.get_mode_title_by_key(mode_key)
    kb = quick_actions_keyboard(mode_title)

    data = await state.get_data()
    last_download_message_id = data.get("last_download_message_id")

    try:
        if last_download_message_id and c.message.message_id < last_download_message_id:
            try:
                await c.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await c.message.answer(
                text,
                parse_mode="Markdown",
                reply_markup=kb
            )
        else:
            await c.message.edit_text(
                text,
                parse_mode="Markdown",
                reply_markup=kb
            )
    except Exception:
        await c.message.answer(
            text,
            parse_mode="Markdown",
            reply_markup=kb
        )

    await c.answer()

@router.callback_query(F.data.startswith("action:"))
async def process_quick_action(
    c: types.CallbackQuery,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager,
    message_splitter: MessageSplitter,
    bot: Bot
):  
    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        c.from_user.id,
        state,
        preserve_ids={data.get("main_menu_msg_id"), c.message.message_id},
    )
    user_id = c.from_user.id
    analysis_service = AnalysisService(code_processor, context_manager)
    _, action_key = c.data.split(":", 1)
    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
        bot=bot
    )
    await c.answer()
    status = await start_callback_status(c, state, "⏳ Выполняю...")
    async with ChatActionSender.typing(bot=bot, chat_id=c.message.chat.id):
        result = await analysis_service.run_action_on_saved_code(user_id, action_key)
    if not result['ok']:
        if result['kind'] == 'missing_context':
            await status.edit_text(result['message'])
            return
        elif result["kind"] == 'unknown_action':
            await status.edit_text(result['message'])
            return
        elif result['kind'] == 'process_error':
            await status.edit_text(result['message'])
            return
        elif result["kind"] == 'action_error':
            await status.edit_text(result["message"])
            return
        else:
            await status.edit_text('Неизвестная ошибка')
            return
        
    context = await context_manager.get_context(user_id)
    safe_mode = result['mode_title'].replace('*', '').replace('_', '')
    safe_action = result['button_text'].replace('*', '').replace('_', '')

    if should_offer_full_response_download(result['mode_key'], action_key, result["button_text"]):
        pure_language, pure_code = extract_pure_code_from_response(result['message'])
        if pure_code is not None:
            ext = get_extension_by_language(pure_language or result['language'])
            filename = f"{action_key}_response.{ext}"
            file_content = pure_code
        else:
            filename = f"{action_key}_response.md"
            file_content = result['message']

        request_id = uuid.uuid4().hex[:8]
        download_id = await store_full_response_download(
            state=state,
            request_id=request_id,
            filename=filename,
            content=file_content,
            mode_title=safe_mode,
            action_title=safe_action,
        )

        preview = build_response_preview(result["message"])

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

        await state.update_data(
            last_preview_message_id=status.message_id,
            active_response_id=download_id,
            last_mode_key=result["mode_key"],
            last_action_key=action_key,
            last_button_text=result["button_text"],
            last_content_kind=(context.metadata or {}).get("detected_kind"),
            last_is_download_preview=True,
            feedback_query_preview=(context.code or "")[:500],
        )

        actions_kb = quick_actions_keyboard(result['mode_key'])
        mode_key = result["mode_key"]
        text = FOLLOWUP_HEADERS.get(mode_key, "👇 Что делаем дальше?")
        quick_msg = await c.message.answer(
            text,
            reply_markup=actions_kb,
            parse_mode="Markdown"
        )
        await state.update_data(quick_action_msg_id=quick_msg.message_id)
        return

    header = f"✅ Анализ выполнен!\n\n*Режим*: {safe_mode}\n*Действие*: {safe_action}\n\n"
    full_text = header + result['message']
    parts = message_splitter.split_message(full_text)
    last_msg = None

    for i, part in enumerate(parts):
        text_part = f"[Часть {i+1}/{len(parts)}]\n\n{part}" if len(parts) > 1 else part
        try:
            if i == 0:
                try:
                    sent = await status.edit_text(
                        text_part,
                        parse_mode="Markdown",
                    )
                except TelegramBadRequest:
                    sent = await status.edit_text(
                        escape_markdown_outside_code_blocks(text_part),
                        parse_mode="Markdown",
                    )
            else:
                try:
                    sent = await c.message.answer(
                        text_part,
                        parse_mode="Markdown",
                    )
                except TelegramBadRequest:
                    sent = await c.message.answer(
                        escape_markdown_outside_code_blocks(text_part),
                        parse_mode="Markdown",
                    )

            last_msg = sent
        except Exception:
            last_msg = await c.message.answer(
                escape_markdown_outside_code_blocks(text_part),
                parse_mode="Markdown",
            )

    if last_msg:
        try:
            await last_msg.edit_reply_markup(
                reply_markup=feedback_kb(last_msg.message_id)
            )
        except Exception:
            pass
    mode_key = result["mode_key"]
    text = FOLLOWUP_HEADERS.get(mode_key, "👇 Что делаем дальше?")
    actions_kb = quick_actions_keyboard(result['mode_key'])
    quick_msg = await c.message.answer(
        text,
        reply_markup=actions_kb,
        parse_mode="Markdown"
    )
    await state.update_data(
        last_mode_key=result["mode_key"],
        last_action_key=action_key,
        last_button_text=result["button_text"],
        last_content_kind=(context.metadata or {}).get("detected_kind"),
        last_is_download_preview=False,
        feedback_query_preview=(context.code or "")[:500],
        quick_action_msg_id=quick_msg.message_id,)

@router.callback_query(F.data.startswith("download_full_response:"))
async def download_full_response_handler(c: types.CallbackQuery, state: FSMContext):
    await handle_full_response_download_callback(c, state)

@router.message(StateFilter(UserState.waiting_for_code), ~F.text)
async def handle_non_text_in_code_state(message: types.Message):
    await message.answer(
        "Отправьте текстовый код. "
        "Если хотите загрузить файл, сначала выберите загрузку файла в меню."
    )