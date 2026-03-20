from aiogram.fsm.context import FSMContext
from aiogram import types, Router, F, Bot
from states import UserState
import prompts
from keyboard import cancel_inline_kb, quick_actions_keyboard
from routers.ui_flow_helpers import deactivate_previous_response_markup
from context.context_manager import ContextManager
from routers.feedback_support import cleanup_feedback_before_new_action


router = Router()


@router.callback_query(F.data.startswith("mode:"))
async def process_mode_selection(c: types.CallbackQuery, state: FSMContext, bot: Bot, context_manager: ContextManager):
    
    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        c.from_user.id,
        state,
        preserve_ids={data.get("main_menu_msg_id"), c.message.message_id},
    )
    
    _, mode_key = c.data.split(":", 1)
    mode_key = mode_key.strip()

    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
        bot=bot
    )

    mode_data = None
    for key, data in prompts.MODES.items():
        if key.strip() == mode_key:
            mode_data = data
            break

    if not mode_data or 'title' not in mode_data:
        await c.answer('Режим не найден', show_alert=True)
        return

    mode_title = mode_data["title"].strip()
    await state.update_data(selected_mode=mode_key)
    await state.set_state(UserState.waiting_for_code)

    context = await context_manager.get_context(c.from_user.id)
    if context and context.code:
        await context_manager.save_context(
            c.from_user.id,
            context.code,
            mode_key,
            language=context.language,
            is_from_file=context.is_from_file,
            metadata=context.metadata
        )
        text = f"Выбран режим: {mode_title}\n\n📁 У вас уже есть сохранённый код.\nОтправьте новый или используйте существующий."
        kb = quick_actions_keyboard(mode_title)
    else:
        text = f"Выбран режим: {mode_title}\n\nТеперь пришлите код (текстом или файлом)"
        kb = cancel_inline_kb()

    data = await state.get_data()
    last_download_message_id = data.get("last_download_message_id")

    try:
        if last_download_message_id and c.message.message_id < last_download_message_id:
            try:
                await c.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await c.message.answer(text, parse_mode="Markdown", reply_markup=kb)
        else:
            await c.message.edit_text(text, parse_mode="Markdown", reply_markup=kb)
    except Exception:
        await c.message.answer(text, parse_mode="Markdown", reply_markup=kb)

    await c.answer()