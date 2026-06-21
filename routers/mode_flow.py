from aiogram import Bot, F, Router, types
from aiogram.fsm.context import FSMContext

import prompts
from context.context_manager import ContextManager
from keyboard import cancel_inline_kb, quick_actions_keyboard
from routers.feedback_support import cleanup_feedback_before_new_action
from routers.typing_helpers import (
    require_callback_data,
    require_callback_message,
    require_user,
    valid_message_ids,
)
from routers.ui_flow_helpers import deactivate_previous_response_markup
from states import UserState

router = Router()


@router.callback_query(F.data.startswith("mode:"))
async def process_mode_selection(
    c: types.CallbackQuery,
    state: FSMContext,
    bot: Bot,
    context_manager: ContextManager,
) -> None:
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

    _, mode_key = callback_data.split(":", 1)
    mode_key = mode_key.strip()

    await deactivate_previous_response_markup(
        state=state,
        chat_id=user.id,
        bot=bot,
    )

    mode_data = prompts.MODES.get(mode_key)
    if not mode_data:
        await c.answer("Режим не найден", show_alert=True)
        return

    title = mode_data.get("title")
    mode_title = title.strip() if isinstance(title, str) else mode_key

    await state.update_data(selected_mode=mode_key)
    await state.set_state(UserState.waiting_for_code)

    context = await context_manager.get_context(user.id)
    if context and context.code:
        await context_manager.save_context(
            user.id,
            context.code,
            mode_key,
            language=context.language,
            is_from_file=context.is_from_file,
            metadata=context.metadata,
        )
        text = (
            f"Выбран режим: {mode_title}\n\n"
            "📁 У вас уже есть сохранённый код.\n"
            "Отправьте новый или используйте существующий."
        )
        kb = quick_actions_keyboard(mode_key)
    else:
        text = f"Выбран режим: {mode_title}\n\nТеперь пришлите код (текстом или файлом)"
        kb = cancel_inline_kb()

    data = await state.get_data()
    last_download_message_id = data.get("last_download_message_id")

    try:
        if last_download_message_id and msg.message_id < last_download_message_id:
            try:
                await msg.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await msg.answer(text, parse_mode="Markdown", reply_markup=kb)
        else:
            edited = await msg.edit_text(text, parse_mode="Markdown", reply_markup=kb)
            if not isinstance(edited, types.Message):
                await msg.answer(text, parse_mode="Markdown", reply_markup=kb)
    except Exception:
        await msg.answer(text, parse_mode="Markdown", reply_markup=kb)

    await c.answer()