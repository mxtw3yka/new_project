from aiogram import Bot, F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import prompts
from context.context_manager import ContextManager
from keyboard import cancel_inline_kb, main_menu
from logger import main_logger, request_logger
from routers.feedback_support import cleanup_feedback_before_new_action
from routers.typing_helpers import (
    context_metadata,
    require_callback_message,
    require_user,
    valid_message_ids,
)
from routers.ui_flow_helpers import deactivate_previous_response_markup
from states import UserState

router = Router()


@router.message(Command("start"), StateFilter("*"))
async def cmd_start(
    message: types.Message,
    state: FSMContext,
    context_manager: ContextManager,
    bot: Bot,
) -> None:
    user = require_user(message.from_user)

    await cleanup_feedback_before_new_action(
        bot,
        user.id,
        state,
    )
    main_logger.info("Пользователь %s запустил бота", user.id)
    request_logger.info("Command: /start from user_id: %s", user.id)

    if user.last_name:
        username = f"{user.first_name} {user.last_name}"
    elif user.username:
        username = f"@{user.username}"
    else:
        username = user.first_name or "Коллега"

    data = await state.get_data()
    archive_file = data.get("archive_file")
    archive_name = data.get("archive_name")

    await state.clear()
    await state.set_state(UserState.waiting_for_code)

    if archive_file and archive_name:
        await state.update_data(
            archive_file=archive_file,
            archive_name=archive_name,
        )

    context = await context_manager.get_context(user.id)
    has_context = context is not None and context.code is not None
    content_kind = context_metadata(context).get("detected_kind", "code") if has_context else None

    menu_msg = await message.answer(
        prompts.TEXTS["start"].format(username=username),
        reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
        parse_mode="Markdown",
    )
    await state.update_data(main_menu_msg_id=menu_msg.message_id)


@router.callback_query(F.data == "help")
async def show_help_inline(c: types.CallbackQuery, bot: Bot, state: FSMContext) -> None:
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

    text = prompts.TEXTS["help"]
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🏠 В меню", callback_data="back_main")],
        ]
    )

    try:
        edited = await msg.edit_text(text, parse_mode="Markdown", reply_markup=kb)
        if not isinstance(edited, types.Message):
            await msg.answer(text, parse_mode="Markdown", reply_markup=kb)
    except Exception:
        await msg.answer(text, parse_mode="Markdown", reply_markup=kb)

    await c.answer()


@router.callback_query(F.data == "upload_file")
async def start_file_upload(c: types.CallbackQuery, state: FSMContext, bot: Bot) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()
    await state.set_state(UserState.waiting_for_file)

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

    main_logger.info("Текущее состояние: %s", await state.get_state())

    text = (
        "📤 Пришлите файл с кодом или архив.\n\n"
        "Поддерживаемые форматы: .py .js .java .cpp .go .rs .txt .zip .tar.gz .rar\n"
        "Максимум 10 МБ"
    )

    try:
        edited = await msg.edit_text(text, reply_markup=cancel_inline_kb())
        if not isinstance(edited, types.Message):
            await msg.answer(text, reply_markup=cancel_inline_kb())
    except Exception:
        await msg.answer(text, reply_markup=cancel_inline_kb())


@router.callback_query(F.data.in_(["back_main", "cancel"]))
async def back_or_cancel(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager: ContextManager,
    bot: Bot,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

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

    archive_file = data.get("archive_file")
    archive_name = data.get("archive_name")
    last_download_message_id = data.get("last_download_message_id")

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

    if user.last_name:
        username = f"{user.first_name} {user.last_name}"
    elif user.username:
        username = f"@{user.username}"
    else:
        username = user.first_name or "Коллега"

    text = prompts.TEXTS["start"].format(username=username)

    context = await context_manager.get_context(user.id)
    has_context = context is not None and context.code is not None
    content_kind = context_metadata(context).get("detected_kind", "code") if has_context else None

    menu_msg: types.Message | None = None

    try:
        if last_download_message_id and msg.message_id < last_download_message_id:
            try:
                await msg.edit_reply_markup(reply_markup=None)
            except Exception:
                pass

            menu_msg = await msg.answer(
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
            if isinstance(edited, types.Message):
                menu_msg = edited
    except TelegramBadRequest:
        menu_msg = await msg.answer(
            text,
            reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
            parse_mode="Markdown",
        )

    if menu_msg is None:
        menu_msg = await msg.answer(
            text,
            reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
            parse_mode="Markdown",
        )

    await state.update_data(main_menu_msg_id=menu_msg.message_id)