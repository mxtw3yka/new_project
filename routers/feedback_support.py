from typing import Iterable

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext

from logger import main_logger


async def reset_feedback_pending(state: FSMContext, *, drop_ui: bool = False):
    payload = {
        'pending_feedback_rating': None,
        'pending_reason_code': None,
        'pending_response_preview': None,
        'pending_response_message_id': None,
    }
    if drop_ui:
        payload.update(
            feedback_host_msg_id=None,
            feedback_host_kind=None,
            feedback_ui_message_ids=[],
        )
    await state.update_data(**payload)
    


async def clear_feedback_ui_state(state: FSMContext):
    await state.update_data(
        feedback_host_msg_id=None,
        feedback_host_kind=None,
        feedback_ui_message_ids=[],
    )
    main_logger.info(
        'feedback state cleared: feedback_host_msg_id=None feedback_host_kind=None feedback_ui_message_ids=[]'
    )


def collect_feedback_ui_ids(data: dict) -> set[int]:
    ids: set[int] = set()

    raw_ids = data.get('feedback_ui_message_ids') or []
    if isinstance(raw_ids, (list, tuple, set)):
        for msg_id in raw_ids:
            if isinstance(msg_id, int) and msg_id > 0:
                ids.add(msg_id)

    feedback_host_msg_id = data.get('feedback_host_msg_id')
    if isinstance(feedback_host_msg_id, int) and feedback_host_msg_id > 0:
        ids.add(feedback_host_msg_id)

    return ids


async def register_feedback_ui_messages(state: FSMContext, *message_ids: int):
    data = await state.get_data()
    ids = collect_feedback_ui_ids(data)

    for msg_id in message_ids:
        if isinstance(msg_id, int) and msg_id > 0:
            ids.add(msg_id)
    main_logger.info(
        'feedback register: feedback_host_msg_id=%s feedback_ui_message_ids=%s added=%s',
        data.get('feedback_host_msg_id'),
        sorted(ids),
        [m for m in message_ids if isinstance(m, int) and m > 0],
    )
    await state.update_data(feedback_ui_message_ids=sorted(ids))


async def cleanup_feedback_ui(
    bot: Bot,
    chat_id: int,
    state: FSMContext,
    *,
    preserve_ids: Iterable[int] | None = None,
) -> set[int]:
    
    data = await state.get_data()
    ids_to_delete = collect_feedback_ui_ids(data)
    preserved = {
        msg_id
        for msg_id in (preserve_ids or [])
        if isinstance(msg_id, int) and msg_id > 0
    }
    main_logger.info(
        'feedback cleanup start: feedback_host_msg_id=%s feedback_ui_message_ids=%s preserve_ids=%s',
        data.get('feedback_host_msg_id'),
        sorted(ids_to_delete),
        sorted(preserved),
    )
    failed_ids: set[int] = set()

    for msg_id in sorted(ids_to_delete - preserved):
        try:
            await bot.delete_message(chat_id=chat_id, message_id=msg_id)
            main_logger.info(
                'feedback cleanup: deleted chat_id=%s message_id=%s',
                chat_id,
                msg_id,
            )
        except TelegramBadRequest as e:
            failed_ids.add(msg_id)
            main_logger.warning(
                'feedback cleanup: failed to delete chat_id=%s message_id=%s error=%s',
                chat_id,
                msg_id,
                e,
            )
        except Exception:
            failed_ids.add(msg_id)
            main_logger.exception(
                'feedback cleanup: unexpected delete error chat_id=%s message_id=%s',
                chat_id,
                msg_id,
            )

    remaining_ids = sorted((ids_to_delete & preserved) | failed_ids)
    feedback_host_msg_id = data.get('feedback_host_msg_id')

    await state.update_data(
        feedback_ui_message_ids=remaining_ids,
        feedback_host_msg_id=(
            feedback_host_msg_id
            if feedback_host_msg_id in remaining_ids
            else None
        ),
        feedback_host_kind=(
            data.get('feedback_host_kind')
            if feedback_host_msg_id in remaining_ids
            else None
        ),
    )

    if remaining_ids:
        main_logger.warning(
            'feedback cleanup: remaining undeleted ids chat_id=%s ids=%s',
            chat_id,
            remaining_ids,
        )
    else:
        main_logger.info('feedback cleanup: no remaining ids chat_id=%s', chat_id)
    return failed_ids

async def cleanup_feedback_before_new_action(
    bot: Bot,
    chat_id: int,
    state: FSMContext,
    *,
    preserve_ids: Iterable[int] | None = None,
) -> None:
    data = await state.get_data()

    has_feedback_ui = bool(collect_feedback_ui_ids(data))
    has_feedback_pending = any(
        data.get(key)
        for key in (
            'pending_feedback_rating',
            'pending_reason_code',
            'pending_response_preview',
            'pending_response_message_id',
        )
    )

    if not has_feedback_ui and not has_feedback_pending:
        return

    await cleanup_feedback_ui(
        bot,
        chat_id,
        state,
        preserve_ids=preserve_ids,
    )
    await reset_feedback_pending(state)

    post_cleanup_data = await state.get_data()
    if not post_cleanup_data.get('feedback_ui_message_ids') and not post_cleanup_data.get('feedback_host_msg_id'):
        await clear_feedback_ui_state(state)

    main_logger.info(
        'feedback exit: cleaned before new action chat_id=%s preserve_ids=%s',
        chat_id,
        sorted(
            msg_id
            for msg_id in (preserve_ids or [])
            if isinstance(msg_id, int) and msg_id > 0
        ),
    )