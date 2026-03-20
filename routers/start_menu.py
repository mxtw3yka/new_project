from aiogram import Router, types, F, Bot
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from context.context_manager import ContextManager
from logger import main_logger, request_logger
from states import UserState
import prompts
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from keyboard import cancel_inline_kb, main_menu
from aiogram.exceptions import TelegramBadRequest
from routers.ui_flow_helpers import deactivate_previous_response_markup
from aiogram.filters import StateFilter
from routers.feedback_support import cleanup_feedback_before_new_action

router = Router()

@router.message(Command('start'), StateFilter("*"))
async def cmd_start(message: types.Message, state: FSMContext, context_manager: ContextManager, bot: Bot):
    await cleanup_feedback_before_new_action(bot, message.from_user.id, state,)
    main_logger.info(f'Пользователь {message.from_user.id} запустил бота')
    request_logger.info(f"Command: /start from user_id: {message.from_user.id}")
    user = message.from_user
    if user.last_name:
        username = f"{user.first_name} {user.last_name}"
    elif user.username:
        username = f"@{user.username}"
    else:
        username = user.first_name or "Коллега"
    data = await state.get_data()
    archive_file = data.get('archive_file')
    archive_name = data.get('archive_name')
    await state.clear()
    await state.set_state(UserState.waiting_for_code)
    if archive_file and archive_name:
        await state.update_data(
            archive_file=archive_file,
            archive_name=archive_name
        )
    context = await context_manager.get_context(message.from_user.id)
    has_context = context is not None and context.code is not None
    content_kind = (context.metadata or {}).get("detected_kind", "code") if has_context else None

    menu_msg = await message.answer(
        prompts.TEXTS['start'].format(username=username),
        reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
        parse_mode="Markdown"
    )
    await state.update_data(main_menu_msg_id=menu_msg.message_id)

@router.callback_query(F.data == "help")
async def show_help_inline(c: types.CallbackQuery, bot: Bot, state: FSMContext):
    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        c.from_user.id,
        state,
        preserve_ids={data.get("main_menu_msg_id"), c.message.message_id}
    )
    text = prompts.TEXTS['help']
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_main")]
    ])
    try:
        await c.message.edit_text(text, parse_mode="Markdown", reply_markup=kb)
    except Exception:
        await c.message.answer(text, parse_mode="Markdown", reply_markup=kb)
    await c.answer()

@router.callback_query(F.data == "upload_file")
async def start_file_upload(c: types.CallbackQuery, state: FSMContext, bot: Bot):
    await c.answer()
    await state.set_state(UserState.waiting_for_file)
    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        c.from_user.id,
        state,
        preserve_ids={data.get("main_menu_msg_id"), c.message.message_id},
    )
    main_logger.info(f'Текущее состояние: {await state.get_state()}')
    text = (
        "📤 Пришлите файл с кодом или архив.\n\n"
        "Поддерживаемые форматы: .py .js .java .cpp .go .rs .txt .zip .tar.gz .rar\n"
        "Максимум 10 МБ"
    )
    try:
        await c.message.edit_text(text, reply_markup=cancel_inline_kb())
    except Exception:
        await c.message.answer(text, reply_markup=cancel_inline_kb())

@router.callback_query(F.data.in_(['back_main', 'cancel']))
async def back_or_cancel(c: types.CallbackQuery, state: FSMContext, context_manager: ContextManager, bot: Bot):
    await c.answer()
    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        c.from_user.id,
        state,
        preserve_ids={data.get("main_menu_msg_id"), c.message.message_id},
    )
    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
        bot=bot
    )

    archive_file = data.get('archive_file')
    archive_name = data.get('archive_name')
    last_download_message_id = data.get('last_download_message_id')
    context = await context_manager.get_context(c.from_user.id)
    await state.clear()
    await state.set_state(UserState.waiting_for_code)

    if archive_file and archive_name:
        await state.update_data(
            archive_file=archive_file,
            archive_name=archive_name,
            last_download_message_id=last_download_message_id,
        )
    elif last_download_message_id:
        await state.update_data(last_download_message_id=last_download_message_id)
    user = c.from_user
    username = f"{user.first_name} {user.last_name}" if user.last_name else (f"@{user.username}" if user.username else user.first_name or "Коллега")
    text = prompts.TEXTS['start'].format(username=username)
    context = await context_manager.get_context(c.from_user.id)
    has_context = context is not None and context.code is not None
    content_kind = (context.metadata or {}).get("detected_kind", "code") if has_context else None
    menu_msg = None
    try:
        if last_download_message_id and c.message.message_id < last_download_message_id:
            try:
                await c.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            menu_msg = await c.message.answer(
                text,
                reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                parse_mode="Markdown"
            )
        else:
            menu_msg = await c.message.edit_text(
                text,
                reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                parse_mode="Markdown"
            )

    except TelegramBadRequest:
        menu_msg = await c.message.answer(
            text,
            reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
            parse_mode="Markdown"
        )
    await state.update_data(main_menu_msg_id=menu_msg.message_id)


