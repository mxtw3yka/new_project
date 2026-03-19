from aiogram import types, Router, F, Bot
from states import UserState
from aiogram.fsm.context import FSMContext
from routers.ui_flow_helpers import remove_feedback_buttons
from feedback.log_feedback import FeedbackLogger
from keyboard import feedback_reasons_kb, feedback_thanks_kb, main_menu
import prompts
from context.context_manager import ContextManager
from aiogram.exceptions import TelegramBadRequest

router = Router()


@router.callback_query(F.data.startswith('feedback_good_'))
async def handle_good_fb(c: types.CallbackQuery, feedback_logger: FeedbackLogger, state: FSMContext):
    response_text = c.message.text or c.message.caption or ''
    new_markup = remove_feedback_buttons(c.message.reply_markup)
    await c.answer('Спасибо за 👍!')
    await c.message.edit_reply_markup(reply_markup=new_markup)
    await feedback_logger.log_feedback(
        user_id=c.from_user.id,
        query='',
        response=response_text,
        rating='good'
    )

@router.callback_query(F.data.startswith('feedback_bad_'))
async def handle_bad_fb(c: types.CallbackQuery, state: FSMContext, bot: Bot):
    await c.answer('Спасибо за обратную связь!')
    data = await state.get_data()    
    quick_action_msg_id = data.get('quick_action_msg_id')
    await c.message.edit_reply_markup(reply_markup=remove_feedback_buttons(c.message.reply_markup))
    await bot.edit_message_text(
        chat_id=c.from_user.id,
        message_id=quick_action_msg_id,
        text='Что было не так?',
        reply_markup=feedback_reasons_kb(c.message.message_id)
    )
    response_text = c.message.text or c.message.caption or ''
    await state.update_data(
        pending_feedback_rating='bad',
        pending_response_message_id=c.message.message_id,
        pending_response_preview=response_text
    )


@router.message(UserState.waiting_for_feedback, F.text)
async def handle_detailed_feedback(
    message: types.Message,
    state: FSMContext,
    feedback_logger: FeedbackLogger,
    bot: Bot
):
    data = await state.get_data()
    feedback_text = (message.text or "").strip()
    if not feedback_text:
        await message.answer('Пожалуйста, напишите отзыв текстом')
        return

    await feedback_logger.log_feedback(
        user_id=message.from_user.id,
        query="",
        response=data.get('pending_response_preview', ''),
        rating="bad",
        feedback_text=feedback_text,
        reason_code=data.get('pending_reason_code', ''),
        metadata={
            "response_message_id": data.get('pending_response_message_id')
        }
    )
    try:
        await message.delete()
    except Exception:
        pass
    response_message_id = data.get('pending_response_message_id')
    quick_action_msg_id = data.get('quick_action_msg_id')
    if quick_action_msg_id:
        await bot.edit_message_text(
            chat_id=message.from_user.id,
            message_id=quick_action_msg_id,
            text='✅ Спасибо за отзыв!',
            reply_markup=feedback_thanks_kb()
        )

    await state.clear()
    await state.set_state(UserState.waiting_for_code)
    await state.update_data(quick_action_msg_id=quick_action_msg_id, pending_response_message_id=response_message_id,)

@router.callback_query(F.data.startswith('feedback_reason:'))
async def feedback_reason(c: types.CallbackQuery, state: FSMContext, feedback_logger: FeedbackLogger, bot: Bot):
    _, message_id, reason_code = c.data.split(':', 2)
    data = await state.get_data()    
    quick_action_msg_id = data.get('quick_action_msg_id')
    response_message_id = data.get('pending_response_message_id')
    await c.message.edit_reply_markup(reply_markup=None)
    if reason_code != 'other':
        await feedback_logger.log_feedback(
            user_id=c.from_user.id,
            query="",
            response=data.get('pending_response_preview', ''),
            rating="bad",
            feedback_text='',
            reason_code=reason_code,
            metadata={
                "response_message_id": data.get('pending_response_message_id')
            }
        )
        if quick_action_msg_id:
            await bot.edit_message_text(
                chat_id=c.from_user.id,
                message_id=quick_action_msg_id,
                text='✅ Спасибо за отзыв!',
                reply_markup=feedback_thanks_kb()
            )

        await state.clear()
        await state.set_state(UserState.waiting_for_code)
        await state.update_data(quick_action_msg_id=quick_action_msg_id, pending_response_message_id=response_message_id)
        await c.answer()
        return
    elif reason_code == 'other':
        await state.update_data(
        pending_reason_code=reason_code,
        pending_response_message_id=message_id)
        await state.set_state(UserState.waiting_for_feedback)
        if quick_action_msg_id:
            await bot.edit_message_text(chat_id=c.from_user.id, message_id=quick_action_msg_id, text='Понял. Пожалуйста, напишите в 1-2 предложениях, что было не так.')
    await c.answer()
    return

@router.message(UserState.waiting_for_feedback)
async def handle_non_text_feedback(message: types.Message):
    await message.answer('Пожалуйста, опишите проблему текстом.')

@router.callback_query(F.data == 'feedback_back_to_menu')
async def handle_back_to_menu(
    c: types.CallbackQuery,
    context_manager: ContextManager,
    state: FSMContext,
    bot: Bot,
):
    user = c.from_user
    data = await state.get_data()

    response_message_id = data.get('pending_response_message_id')

    username = (
        f"{user.first_name} {user.last_name}"
        if user.last_name
        else (f"@{user.username}" if user.username else user.first_name or "Коллега")
    )

    text = prompts.TEXTS['start'].format(username=username)

    context = await context_manager.get_context(user.id)
    has_context = context is not None and context.code is not None
    content_kind = (context.metadata or {}).get("detected_kind", "code") if has_context else None
    if response_message_id:
        try:
            await bot.edit_message_reply_markup(
                chat_id=user.id,
                message_id=response_message_id,
                reply_markup=None
            )
        except Exception:
            pass
    try:
        await c.message.edit_text(
            text,
            reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
            parse_mode="Markdown"
        )
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e).lower():
            raise
    await state.set_state(UserState.waiting_for_code)
    await c.answer()