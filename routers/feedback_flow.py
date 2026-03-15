from aiogram import types, Router, F, Bot
from states import UserState
from aiogram.fsm.context import FSMContext
from routers.ui_flow_helpers import remove_feedback_buttons
from feedback.log_feedback import FeedbackLogger
from keyboard import main_menu

router = Router()

@router.callback_query(F.data.startswith('feedback_'))
async def handle_feedback(
    callback: types.CallbackQuery,
    feedback_logger: FeedbackLogger,
    state: FSMContext,
    bot: Bot
):
    rating = callback.data.replace('feedback_', '').split('_')[0]
    response_text = callback.message.text or callback.message.caption or ''
    await feedback_logger.log_feedback(
        user_id=callback.from_user.id,
        query='',
        response=response_text[:500],
        rating=rating
    )
    data = await state.get_data()
    quick_action_msg_id = data.get('quick_action_msg_id')

    new_markup = remove_feedback_buttons(callback.message.reply_markup)

    if rating == 'good':
        await callback.answer('Спасибо за 👍!')
        await callback.message.edit_reply_markup(reply_markup=new_markup)
    else:
        await callback.answer('Спасибо за обратную связь!')
        await callback.message.edit_reply_markup(reply_markup=new_markup)
        if quick_action_msg_id:
            try:
                await bot.delete_message(callback.from_user.id, quick_action_msg_id)
            except Exception:
                pass
        await callback.message.answer('Что можно улучшить? Напишите кратко:')
        await state.set_state(UserState.waiting_for_feedback)
        await state.update_data(quick_action_msg_id=None)

@router.message(UserState.waiting_for_feedback)
async def handle_detailed_feedback(
    message: types.Message,
    state: FSMContext,
    feedback_logger: FeedbackLogger
):
    await feedback_logger.log_feedback(
        user_id=message.from_user.id,
        query="",
        response="",
        rating="bad_detailed",
        feedback_text=message.text
    )
    await message.answer(
        '✅ Спасибо за отзыв!',
        reply_markup=main_menu()
    )
    await state.clear()
    await state.set_state(UserState.waiting_for_code)