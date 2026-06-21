from aiogram import Bot, F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext

import prompts
from context.context_manager import ContextManager
from feedback.log_feedback import FeedbackLogger
from keyboard import feedback_reasons_kb, main_menu, quick_actions_keyboard
from logger import main_logger
from prompts import FOLLOWUP_HEADERS
from routers.feedback_support import (
    cleanup_feedback_ui,
    register_feedback_ui_messages,
    reset_feedback_pending,
)
from routers.typing_helpers import (
    context_metadata,
    require_callback_data,
    require_callback_message,
    require_user,
    valid_message_ids,
)
from routers.ui_flow_helpers import remove_feedback_buttons
from states import UserState

router = Router()


@router.callback_query(F.data.startswith("feedback_good_"))
async def handle_good_fb(
    c: types.CallbackQuery,
    feedback_logger: FeedbackLogger,
    state: FSMContext,
):
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    data = await state.get_data()
    response_text = msg.text or msg.caption or ""
    new_markup = remove_feedback_buttons(msg.reply_markup)

    await c.answer("Спасибо, записал 👍")

    try:
        await msg.edit_reply_markup(reply_markup=new_markup)
    except Exception:
        main_logger.exception(
            "feedback good: failed to remove buttons user_id=%s message_id=%s",
            user.id,
            msg.message_id,
        )

    await feedback_logger.log_feedback(
        user_id=user.id,
        query=data.get("feedback_query_preview", ""),
        response=response_text,
        rating="good",
        metadata={
            "response_message_id": msg.message_id,
            "mode_key": data.get("last_mode_key"),
            "action_key": data.get("last_action_key"),
            "button_text": data.get("last_button_text"),
            "content_kind": data.get("last_content_kind"),
            "is_download_preview": data.get("last_is_download_preview", False),
        },
    )


@router.callback_query(F.data.startswith("feedback_bad_"))
async def handle_bad_fb(c: types.CallbackQuery, state: FSMContext, bot: Bot):
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer("Спасибо, это полезно 🙏")

    data = await state.get_data()
    quick_action_msg_id = data.get("quick_action_msg_id")
    main_menu_msg_id = data.get("main_menu_msg_id")
    response_message_id = msg.message_id
    response_text = msg.text or msg.caption or ""

    await cleanup_feedback_ui(
        bot,
        user.id,
        state,
        preserve_ids=valid_message_ids(
            quick_action_msg_id,
            main_menu_msg_id,
        ),
    )

    try:
        await msg.edit_reply_markup(
            reply_markup=remove_feedback_buttons(msg.reply_markup)
        )
    except Exception:
        main_logger.exception(
            "feedback bad: failed to remove buttons user_id=%s message_id=%s",
            user.id,
            response_message_id,
        )

    await state.update_data(
        pending_feedback_rating="bad",
        pending_response_message_id=response_message_id,
        pending_response_preview=response_text,
        feedback_host_msg_id=None,
        feedback_host_kind=None,
    )

    if isinstance(quick_action_msg_id, int) and quick_action_msg_id != response_message_id:
        try:
            await bot.edit_message_text(
                chat_id=user.id,
                message_id=quick_action_msg_id,
                text="🙏 Спасибо, это полезно. Что именно стоит улучшить?",
                reply_markup=feedback_reasons_kb(response_message_id),
            )
            await state.update_data(
                feedback_host_msg_id=quick_action_msg_id,
                feedback_host_kind="quick_action",
            )
            await register_feedback_ui_messages(state, quick_action_msg_id)
            return
        except Exception:
            main_logger.exception(
                "feedback bad: failed to edit feedback host user_id=%s host_message_id=%s",
                user.id,
                quick_action_msg_id,
            )

    prompt_msg = await msg.answer(
        "🙏 Спасибо, это полезно. Что именно стоит улучшить?",
        reply_markup=feedback_reasons_kb(response_message_id),
    )
    await state.update_data(
        feedback_host_msg_id=prompt_msg.message_id,
        feedback_host_kind="standalone",
    )
    await register_feedback_ui_messages(state, prompt_msg.message_id)


@router.callback_query(F.data.startswith("feedback_reason:"))
async def feedback_reason(
    c: types.CallbackQuery,
    state: FSMContext,
    feedback_logger: FeedbackLogger,
    bot: Bot,
):
    msg = require_callback_message(c)
    user = require_user(c.from_user)
    callback_data = require_callback_data(c)

    _, _, reason_code = callback_data.split(":", 2)

    data = await state.get_data()
    feedback_host_msg_id = data.get("feedback_host_msg_id")
    feedback_host_kind = data.get("feedback_host_kind")
    response_message_id = data.get("pending_response_message_id")
    mode_key = data.get("last_mode_key")

    if reason_code != "other":
        try:
            await msg.edit_reply_markup(reply_markup=None)
        except Exception:
            main_logger.exception(
                "feedback reason: failed to clear reason markup user_id=%s message_id=%s",
                user.id,
                msg.message_id,
            )

        await feedback_logger.log_feedback(
            user_id=user.id,
            query=data.get("feedback_query_preview", ""),
            response=data.get("pending_response_preview", ""),
            rating="bad",
            feedback_text="",
            reason_code=reason_code,
            metadata={
                "response_message_id": response_message_id,
                "mode_key": mode_key,
                "action_key": data.get("last_action_key"),
                "button_text": data.get("last_button_text"),
                "content_kind": data.get("last_content_kind"),
                "is_download_preview": data.get("last_is_download_preview", False),
            },
        )

        if feedback_host_kind == "quick_action" and isinstance(feedback_host_msg_id, int) and isinstance(mode_key, str):
            followup_text = FOLLOWUP_HEADERS.get(mode_key, "👇 Что делаем дальше?")
            try:
                await bot.edit_message_text(
                    chat_id=user.id,
                    message_id=feedback_host_msg_id,
                    text=followup_text,
                    reply_markup=quick_actions_keyboard(mode_key),
                    parse_mode="Markdown",
                )
            except Exception:
                main_logger.exception(
                    "feedback reason: failed to restore quick actions user_id=%s message_id=%s mode=%s",
                    user.id,
                    feedback_host_msg_id,
                    mode_key,
                )
        elif feedback_host_kind == "standalone" and isinstance(feedback_host_msg_id, int):
            try:
                await bot.delete_message(
                    chat_id=user.id,
                    message_id=feedback_host_msg_id,
                )
                main_logger.info(
                    "feedback reason: deleted standalone feedback host user_id=%s message_id=%s reason_code=%s",
                    user.id,
                    feedback_host_msg_id,
                    reason_code,
                )
            except Exception:
                main_logger.exception(
                    "feedback reason: failed to delete standalone feedback host user_id=%s message_id=%s reason_code=%s",
                    user.id,
                    feedback_host_msg_id,
                    reason_code,
                )

        await state.set_state(UserState.waiting_for_code)
        await reset_feedback_pending(state, drop_ui=True)
        await c.answer("Спасибо, записал 👍")
        return

    await state.update_data(
        pending_reason_code=reason_code,
        feedback_host_msg_id=msg.message_id,
    )
    await register_feedback_ui_messages(state, msg.message_id)
    await state.set_state(UserState.waiting_for_feedback)

    try:
        edited = await msg.edit_text("Понял. Напишите пару слов о том, что было не так.")
        if not isinstance(edited, types.Message):
            fallback_msg = await msg.answer("Понял. Напишите пару слов о том, что было не так.")
            await state.update_data(
                pending_reason_code=reason_code,
                feedback_host_msg_id=fallback_msg.message_id,
                feedback_host_kind="standalone",
            )
            await register_feedback_ui_messages(state, fallback_msg.message_id)
    except Exception:
        main_logger.exception(
            "feedback reason: failed to edit prompt to detailed feedback user_id=%s message_id=%s",
            user.id,
            msg.message_id,
        )
        try:
            fallback_msg = await msg.answer("Понял. Напишите пару слов о том, что было не так.")
            await state.update_data(
                pending_reason_code=reason_code,
                feedback_host_msg_id=fallback_msg.message_id,
                feedback_host_kind="standalone",
            )
            await register_feedback_ui_messages(state, fallback_msg.message_id)
        except Exception:
            main_logger.exception(
                "feedback reason: failed to send fallback detailed feedback prompt user_id=%s",
                user.id,
            )

    await c.answer()


@router.message(UserState.waiting_for_feedback, F.text)
async def handle_detailed_feedback(
    message: types.Message,
    state: FSMContext,
    feedback_logger: FeedbackLogger,
    bot: Bot,
):
    user = require_user(message.from_user)
    data = await state.get_data()
    feedback_text = (message.text or "").strip()

    if not feedback_text:
        notice = await message.answer("Пожалуйста, опишите проблему текстом.")
        await register_feedback_ui_messages(state, notice.message_id)
        return

    await feedback_logger.log_feedback(
        user_id=user.id,
        query=data.get("feedback_query_preview", ""),
        response=data.get("pending_response_preview", ""),
        rating="bad",
        feedback_text=feedback_text,
        reason_code=data.get("pending_reason_code", ""),
        metadata={
            "response_message_id": data.get("pending_response_message_id"),
            "mode_key": data.get("last_mode_key"),
            "action_key": data.get("last_action_key"),
            "button_text": data.get("last_button_text"),
            "content_kind": data.get("last_content_kind"),
            "is_download_preview": data.get("last_is_download_preview", False),
        },
    )

    try:
        await message.delete()
    except Exception:
        main_logger.exception(
            "feedback text: failed to delete user feedback message user_id=%s message_id=%s",
            user.id,
            message.message_id,
        )

    feedback_host_msg_id = data.get("feedback_host_msg_id")
    feedback_host_kind = data.get("feedback_host_kind")
    mode_key = data.get("last_mode_key")

    if feedback_host_kind == "quick_action" and isinstance(feedback_host_msg_id, int) and isinstance(mode_key, str):
        followup_text = FOLLOWUP_HEADERS.get(mode_key, "👇 Что делаем дальше?")
        try:
            await bot.edit_message_text(
                chat_id=user.id,
                message_id=feedback_host_msg_id,
                text=followup_text,
                reply_markup=quick_actions_keyboard(mode_key),
                parse_mode="Markdown",
            )
        except Exception:
            main_logger.exception(
                "feedback text: failed to restore quick actions user_id=%s message_id=%s mode=%s",
                user.id,
                feedback_host_msg_id,
                mode_key,
            )
    elif feedback_host_kind == "standalone" and isinstance(feedback_host_msg_id, int):
        try:
            await bot.delete_message(
                chat_id=user.id,
                message_id=feedback_host_msg_id,
            )
            main_logger.info(
                "feedback text: deleted standalone feedback host user_id=%s message_id=%s",
                user.id,
                feedback_host_msg_id,
            )
        except Exception:
            main_logger.exception(
                "feedback text: failed to delete standalone feedback host user_id=%s message_id=%s",
                user.id,
                feedback_host_msg_id,
            )

    await state.set_state(UserState.waiting_for_code)
    await reset_feedback_pending(state, drop_ui=True)


@router.message(UserState.waiting_for_feedback)
async def handle_non_text_feedback(message: types.Message, state: FSMContext):
    notice = await message.answer("Пожалуйста, опишите проблему текстом.")
    await register_feedback_ui_messages(state, notice.message_id)


@router.callback_query(F.data == "feedback_back_to_menu")
async def handle_back_to_menu(
    c: types.CallbackQuery,
    context_manager: ContextManager,
    state: FSMContext,
    bot: Bot,
):
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    data = await state.get_data()
    main_menu_msg_id = data.get("main_menu_msg_id")
    response_message_id = data.get("pending_response_message_id")
    feedback_host_msg_id = data.get("feedback_host_msg_id")

    username = (
        f"{user.first_name} {user.last_name}"
        if user.last_name
        else (f"@{user.username}" if user.username else user.first_name or "Коллега")
    )

    context = await context_manager.get_context(user.id)
    has_context = context is not None and context.code is not None
    content_kind = context_metadata(context).get("detected_kind", "code") if has_context else None
    text = prompts.TEXTS["start"].format(username=username)

    if isinstance(response_message_id, int):
        try:
            await bot.edit_message_reply_markup(
                chat_id=user.id,
                message_id=response_message_id,
                reply_markup=None,
            )
        except Exception:
            main_logger.exception(
                "feedback back: failed to clear response markup user_id=%s response_message_id=%s",
                user.id,
                response_message_id,
            )

    if isinstance(main_menu_msg_id, int) and msg.message_id > main_menu_msg_id:
        await cleanup_feedback_ui(
            bot,
            user.id,
            state,
            preserve_ids=valid_message_ids(main_menu_msg_id),
        )

        ids_to_delete = valid_message_ids(msg.message_id, feedback_host_msg_id)

        for msg_id in ids_to_delete:
            if msg_id == main_menu_msg_id:
                continue
            try:
                await bot.delete_message(chat_id=user.id, message_id=msg_id)
                main_logger.info(
                    "feedback back: deleted stale feedback host user_id=%s message_id=%s",
                    user.id,
                    msg_id,
                )
            except Exception:
                main_logger.exception(
                    "feedback back: failed to delete stale feedback host user_id=%s message_id=%s",
                    user.id,
                    msg_id,
                )

        await state.set_state(UserState.waiting_for_code)
        await reset_feedback_pending(state, drop_ui=True)
        await c.answer("Главное меню уже открыто выше 👆")
        return

    await cleanup_feedback_ui(
        bot,
        user.id,
        state,
        preserve_ids=valid_message_ids(msg.message_id),
    )

    menu_msg: types.Message | None = None

    try:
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

        if msg.message_id != menu_msg.message_id:
            try:
                await bot.delete_message(chat_id=user.id, message_id=msg.message_id)
            except Exception:
                main_logger.exception(
                    "feedback back: failed to delete obsolete menu host user_id=%s message_id=%s",
                    user.id,
                    msg.message_id,
                )

    if menu_msg is None:
        menu_msg = await msg.answer(
            text,
            reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
            parse_mode="Markdown",
        )

    await state.update_data(main_menu_msg_id=menu_msg.message_id)
    await state.set_state(UserState.waiting_for_code)
    await reset_feedback_pending(state, drop_ui=True)
    await c.answer()